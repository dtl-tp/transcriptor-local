import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import traceback
import wave
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

import numpy as np

from ...config import ROOT_DIR, config
from ...domain.models import MeetingType
from ...domain.ports import AudioRecorderPort


class MacOSAudioRecorder(AudioRecorderPort):
    """
    Grabador de audio de alta fidelidad para macOS Apple Silicon (macOS 14.2+).
    - Canal 0 (Izquierdo): Micrófono local ("Tú") mediante sounddevice (PortAudio universal2).
    - Canal 1 (Derecho): Audio del sistema ("Interlocutores") mediante helper nativo Swift
      basado en Core Audio Process Taps (AudioHardwareCreateProcessTap), sin drivers virtuales.
    - Sincronización estricta por reloj de pared (wall-clock frame alignment) idéntica a WASAPI:
      genera un WAV estéreo 16 kHz / 16-bit PCM bit-a-bit compatible con FasterWhisperSTTAdapter.
    - Resiliencia ante Bluetooth/AirPods (A2DP <-> HFP): reinicio automático del subproceso tap
      y detección de silencio absoluto inicial por permisos TCC (NSAudioCaptureUsageDescription).
    - Fallback automático Opción A -> Opción B: usa binario precompilado o compila main.swift
      localmente con swiftc si no existe binario distribuido.
    """

    CHUNK_SIZE = 1024
    CHUNK_BYTES = CHUNK_SIZE * 2  # 2 bytes por muestra Int16 mono
    MAX_TAP_RESTARTS = 5

    def __init__(
        self,
        tap_binary_path: Optional[Path] = None,
        subprocess_factory: Optional[Callable[..., Any]] = None,
        mic_stream_factory: Optional[Callable[..., Any]] = None,
        clock: Callable[[], float] = time.perf_counter,
        sample_rate: Optional[int] = None,
        audio_dir: Optional[Path] = None,
        restart_delay_sec: float = 0.5,
    ):
        self._tap_binary_path = Path(tap_binary_path) if tap_binary_path else None
        self._subprocess_factory = subprocess_factory or subprocess.Popen
        self._mic_stream_factory = mic_stream_factory
        self._clock = clock
        self._sample_rate = int(sample_rate or config.sample_rate)
        self._audio_dir = Path(audio_dir) if audio_dir else config.audio_dir
        self._restart_delay_sec = max(0.0, float(restart_delay_sec))

        self._is_recording = False
        self._meeting_id: Optional[str] = None
        self._meeting_type: MeetingType = MeetingType.VIRTUAL
        self._output_file: Optional[Path] = None
        self._start_time: float = 0.0
        self._master_t0: float = 0.0

        # Vúmetros RMS en tiempo real (0.0 a 1.0) y diagnóstico TCC
        self._mic_level: float = 0.0
        self._loopback_level: float = 0.0
        self._tcc_silence_warning: bool = False
        self._tap_events: list[Dict[str, Any]] = []

        # Hilos, colas y subproceso del helper Swift
        self._audio_queue: queue.Queue = queue.Queue()
        self._threads: list[threading.Thread] = []
        self._writer_thread: Optional[threading.Thread] = None
        self._tap_proc: Optional[Any] = None
        self._proc_lock = threading.Lock()

    def get_current_levels(self) -> Dict[str, Any]:
        return {
            "mic": round(self._mic_level, 3),
            "loopback": round(self._loopback_level, 3),
            "is_recording": self._is_recording,
            "tcc_warning": self._tcc_silence_warning,
        }

    def is_recording(self) -> bool:
        return self._is_recording

    def start_recording(self, meeting_id: str, meeting_type: MeetingType, **kwargs) -> None:
        if self._is_recording:
            return

        self._audio_dir.mkdir(parents=True, exist_ok=True)
        self._meeting_id = meeting_id
        self._meeting_type = meeting_type
        self._is_recording = True
        self._start_time = time.time()
        self._master_t0 = self._clock()
        self._output_file = self._audio_dir / f"meeting_{meeting_id}.wav"
        self._mic_level = 0.0
        self._loopback_level = 0.0
        self._tcc_silence_warning = False
        self._tap_events = []

        # Iniciar hilo escritor a disco
        self._audio_queue = queue.Queue()
        self._writer_thread = threading.Thread(
            target=self._disk_writer_loop, name="macos-disk-writer", daemon=True
        )
        self._writer_thread.start()

        # Iniciar hilos de captura
        self._threads = []

        if meeting_type == MeetingType.VIRTUAL:
            loopback_thread = threading.Thread(
                target=self._loopback_capture_loop, name="macos-system-tap", daemon=True
            )
            loopback_thread.start()
            self._threads.append(loopback_thread)

        mic_thread = threading.Thread(
            target=self._mic_capture_loop, name="macos-mic-capture", daemon=True
        )
        mic_thread.start()
        self._threads.append(mic_thread)

        print(
            f"[macOS Recorder] Grabación sincronizada iniciada para reunión {meeting_id} "
            f"(Tipo: {meeting_type.value}, SR: {self._sample_rate}Hz)"
        )

    def stop_recording(self) -> Tuple[str, int]:
        if not self._is_recording:
            return str(self._output_file or ""), 0

        self._is_recording = False
        t_stop = self._clock()
        duration = int(time.time() - self._start_time)

        # Detener subproceso Swift de forma limpia para desbloquear lecturas de stdout
        self._terminate_tap_process()

        # Esperar a que finalicen los hilos de captura
        for t in self._threads:
            t.join(timeout=2.0)

        # Señal de fin con marca temporal precisa para alineación final
        self._audio_queue.put((None, t_stop, None))
        if self._writer_thread:
            self._writer_thread.join(timeout=3.0)

        self._mic_level = 0.0
        self._loopback_level = 0.0

        print(
            f"[macOS Recorder] Grabación finalizada y sincronizada en "
            f"{self._output_file} ({duration}s)"
        )
        return str(self._output_file), duration

    # ------------------------------------------------------------------
    # Resolución de binario helper Swift (Opción A + Fallback Opción B)
    # ------------------------------------------------------------------

    def resolve_tap_binary(self) -> Path:
        """
        Resuelve la ruta del ejecutable `transcriptor-audio-tap`:
        1. Ruta explícita inyectada o variable TRANSCRIPTOR_AUDIO_TAP_BIN.
        2. Binario precompilado del paquete (`bin/transcriptor-audio-tap` o `macos/audio-tap/...`).
        3. Fallback automático Opción B: compila `macos/audio-tap/main.swift` localmente con `swiftc`
           en `data/bin/transcriptor-audio-tap` (sin cuarentena de Gatekeeper).
        """
        if self._tap_binary_path is not None:
            return self._tap_binary_path

        env_bin = os.environ.get("TRANSCRIPTOR_AUDIO_TAP_BIN")
        if env_bin:
            p = Path(env_bin)
            if p.exists():
                return p

        candidates = [
            ROOT_DIR / "bin" / "transcriptor-audio-tap",
            ROOT_DIR / "macos" / "audio-tap" / "transcriptor-audio-tap",
            ROOT_DIR / "data" / "bin" / "transcriptor-audio-tap",
        ]
        for candidate in candidates:
            if candidate.exists() and os.access(candidate, os.X_OK):
                return candidate

        # Fallback automático Opción B: compilar localmente si hay swiftc disponible en macOS
        swift_source = ROOT_DIR / "macos" / "audio-tap" / "main.swift"
        swiftc = shutil.which("swiftc")
        if sys.platform == "darwin" and swift_source.exists() and swiftc:
            out_bin = ROOT_DIR / "data" / "bin" / "transcriptor-audio-tap"
            out_bin.parent.mkdir(parents=True, exist_ok=True)
            print(f"[macOS Recorder] Compilando helper Swift localmente (Opción B): {out_bin}")
            cmd = [
                swiftc,
                "-O",
                "-target",
                "arm64-apple-macos14.2",
                "-framework",
                "CoreAudio",
                "-framework",
                "AVFoundation",
                "-framework",
                "AudioToolbox",
                "-framework",
                "Foundation",
                str(swift_source),
                "-o",
                str(out_bin),
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if result.returncode == 0 and out_bin.exists():
                out_bin.chmod(0o755)
                print("[macOS Recorder] Helper Swift compilado exitosamente en local.")
                return out_bin
            raise RuntimeError(
                f"Falló la compilación local del helper Swift (exit {result.returncode}): "
                f"{result.stderr.strip()}"
            )

        raise FileNotFoundError(
            "No se encontró el binario 'transcriptor-audio-tap' ni 'swiftc' para compilarlo."
        )

    # ------------------------------------------------------------------
    # Captura de Micrófono (Canal 0 - Izquierdo)
    # ------------------------------------------------------------------

    def _mic_capture_loop(self) -> None:
        """Captura micrófono local (Canal 0) mediante sounddevice (PortAudio) o factory inyectada."""
        try:
            if self._mic_stream_factory is not None:
                stream_ctx = self._mic_stream_factory(
                    samplerate=self._sample_rate,
                    channels=1,
                    blocksize=self.CHUNK_SIZE,
                )
            else:
                import sounddevice as sd

                stream_ctx = sd.InputStream(
                    samplerate=self._sample_rate,
                    channels=1,
                    dtype="float32",
                    blocksize=self.CHUNK_SIZE,
                )

            with stream_ctx as stream:
                while self._is_recording:
                    t_capture = self._clock()
                    read_result = stream.read(self.CHUNK_SIZE)
                    # sounddevice.InputStream.read() devuelve (ndarray, overflowed)
                    if isinstance(read_result, tuple):
                        data = read_result[0]
                    else:
                        data = read_result

                    raw_samples = np.asarray(data, dtype=np.float32).flatten()
                    if raw_samples.size == 0:
                        continue

                    # Preamplificación suave (+8 dB) idéntica a WASAPI para nivelar la voz local
                    boosted = (np.tanh(raw_samples * 2.5) * 0.95).astype(np.float32)
                    rms = float(np.sqrt(np.mean(boosted**2)))
                    self._mic_level = min(1.0, rms * 4.0)
                    self._audio_queue.put((0, t_capture, boosted))
        except Exception as e:
            print(f"[macOS Recorder] Error en captura de micrófono: {e}")
            traceback.print_exc()
            self._mic_level = 0.0
            self._fallback_silence_loop(channel=0)

    # ------------------------------------------------------------------
    # Captura de Audio del Sistema (Canal 1 - Derecho vía Core Audio Tap)
    # ------------------------------------------------------------------

    def _loopback_capture_loop(self) -> None:
        """Captura audio del sistema (Canal 1) leyendo PCM int16 desde el helper Swift."""
        restarts = 0
        try:
            tap_bin = self.resolve_tap_binary()
        except Exception as e:
            print(f"[macOS Recorder] Helper de audio del sistema no disponible: {e}. Activando respaldo...")
            self._loopback_level = 0.0
            self._fallback_silence_loop(channel=1)
            return

        while self._is_recording and restarts <= self.MAX_TAP_RESTARTS:
            cmd = [
                str(tap_bin),
                "--sample-rate",
                str(self._sample_rate),
                "--exclude-pid",
                str(os.getpid()),
            ]
            proc = None
            stderr_thread = None
            try:
                proc = self._subprocess_factory(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    bufsize=0,
                )
                with self._proc_lock:
                    self._tap_proc = proc

                if proc.stderr is not None:
                    stderr_thread = threading.Thread(
                        target=self._tap_stderr_loop,
                        args=(proc.stderr,),
                        name="macos-tap-stderr",
                        daemon=True,
                    )
                    stderr_thread.start()

                pending = bytearray()
                stdout = proc.stdout
                while self._is_recording and stdout is not None:
                    chunk = stdout.read(self.CHUNK_BYTES - len(pending))
                    if not chunk:
                        break
                    pending.extend(chunk)
                    while len(pending) >= self.CHUNK_BYTES:
                        t_capture = self._clock()
                        frame_bytes = bytes(pending[: self.CHUNK_BYTES])
                        del pending[: self.CHUNK_BYTES]

                        samples_i16 = np.frombuffer(frame_bytes, dtype="<i2")
                        samples_f32 = (samples_i16.astype(np.float32) / 32768.0)
                        rms = float(np.sqrt(np.mean(samples_f32**2)))
                        if rms > 0.0005:
                            self._tcc_silence_warning = False
                        self._loopback_level = min(1.0, rms * 5.0)
                        self._audio_queue.put((1, t_capture, samples_f32))
            except Exception as e:
                print(f"[macOS Recorder] Error leyendo stream Core Audio Tap: {e}")
                traceback.print_exc()
            finally:
                self._terminate_tap_process(target_proc=proc)
                if stderr_thread is not None:
                    stderr_thread.join(timeout=1.0)

            if not self._is_recording:
                return

            restarts += 1
            self._loopback_level = 0.0
            if restarts <= self.MAX_TAP_RESTARTS:
                print(
                    f"[macOS Recorder] El helper Core Audio Tap terminó inesperadamente. "
                    f"Reintento {restarts}/{self.MAX_TAP_RESTARTS} en {self._restart_delay_sec}s..."
                )
                if self._restart_delay_sec > 0:
                    time.sleep(self._restart_delay_sec)

        if self._is_recording:
            print("[macOS Recorder] Límite de reintentos del tap alcanzado. Continuando con silencio de respaldo en Canal 1.")
            self._loopback_level = 0.0
            self._fallback_silence_loop(channel=1)

    def _tap_stderr_loop(self, stderr_stream: Any) -> None:
        """Consume eventos JSON de diagnóstico emitidos por el helper Swift en stderr."""
        try:
            for raw_line in iter(stderr_stream.readline, b""):
                if not raw_line:
                    break
                line = (
                    raw_line.decode("utf-8", errors="replace").strip()
                    if isinstance(raw_line, (bytes, bytearray))
                    else str(raw_line).strip()
                )
                if not line:
                    continue
                try:
                    evt = json.loads(line)
                    self._tap_events.append(evt)
                    event_name = evt.get("event", "unknown")
                    if event_name == "tcc_silence_suspected":
                        self._tcc_silence_warning = True
                        print(f"[macOS AudioTap][TCC] {evt.get('message', '')}")
                    elif event_name == "error":
                        print(f"[macOS AudioTap][ERROR] {evt}")
                    else:
                        print(f"[macOS AudioTap] {event_name}: {evt}")
                except json.JSONDecodeError:
                    print(f"[macOS AudioTap] {line}")
        except Exception:
            pass

    def _terminate_tap_process(self, target_proc: Optional[Any] = None) -> None:
        with self._proc_lock:
            proc = target_proc if target_proc is not None else self._tap_proc
            if proc is not None and proc is self._tap_proc:
                self._tap_proc = None

        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=1.5)
                except Exception:
                    proc.kill()
                    try:
                        proc.wait(timeout=1.0)
                    except Exception:
                        pass
        except Exception:
            pass
        finally:
            for pipe_name in ("stdout", "stderr"):
                pipe = getattr(proc, pipe_name, None)
                if pipe is not None:
                    try:
                        pipe.close()
                    except Exception:
                        pass

    def _fallback_silence_loop(self, channel: int) -> None:
        """Genera silencio sincronizado si un dispositivo falla, protegiendo el WAV estéreo."""
        while self._is_recording:
            t_now = self._clock()
            time.sleep(0.064)
            data = np.zeros(self.CHUNK_SIZE, dtype=np.float32)
            self._audio_queue.put((channel, t_now, data))

    # ------------------------------------------------------------------
    # Escritor WAV con alineación temporal estricta (wall-clock)
    # ------------------------------------------------------------------

    def _disk_writer_loop(self) -> None:
        """
        Escribe muestras con alineación temporal estricta (frame-accurate alignment):
        - Canal 0 (Izquierdo): Micrófono ("Tú").
        - Canal 1 (Derecho): Audio del sistema ("Interlocutor").
        Mantiene el mismo formato exacto que WASAPIAudioRecorder (WAV 16 kHz, 16-bit PCM).
        """
        if not self._output_file:
            return

        is_stereo = (self._meeting_type == MeetingType.VIRTUAL)
        sample_rate = self._sample_rate

        with wave.open(str(self._output_file), "wb") as wf:
            wf.setnchannels(2 if is_stereo else 1)
            wf.setsampwidth(2)  # 16-bit PCM
            wf.setframerate(sample_rate)

            ch_buffers = {0: bytearray(), 1: bytearray()}
            ch_frames_written = {0: 0, 1: 0}
            chunk_size = self.CHUNK_SIZE
            chunk_bytes = self.CHUNK_BYTES

            while True:
                item = self._audio_queue.get()
                if item[0] is None:
                    t_stop = item[1]
                    break

                channel, t_capture, data = item
                target_frame = max(0, int((t_capture - self._master_t0) * sample_rate))
                cur_frame = ch_frames_written[channel]

                if target_frame > cur_frame:
                    gap_frames = target_frame - cur_frame
                    if gap_frames < sample_rate * 60:
                        ch_buffers[channel].extend(b"\x00\x00" * gap_frames)
                        ch_frames_written[channel] = target_frame

                clipped = np.clip(data, -1.0, 1.0)
                pcm = (clipped * 32767).astype("<i2").tobytes()
                ch_buffers[channel].extend(pcm)
                ch_frames_written[channel] += len(data)

                if is_stereo:
                    while min(len(ch_buffers[0]), len(ch_buffers[1])) >= chunk_bytes:
                        s0 = np.frombuffer(ch_buffers[0][:chunk_bytes], dtype="<i2")
                        s1 = np.frombuffer(ch_buffers[1][:chunk_bytes], dtype="<i2")
                        stereo = np.empty((chunk_size, 2), dtype="<i2")
                        stereo[:, 0] = s0
                        stereo[:, 1] = s1
                        wf.writeframes(stereo.tobytes())
                        del ch_buffers[0][:chunk_bytes]
                        del ch_buffers[1][:chunk_bytes]
                else:
                    while len(ch_buffers[0]) >= chunk_bytes:
                        wf.writeframes(ch_buffers[0][:chunk_bytes])
                        del ch_buffers[0][:chunk_bytes]

            # Vaciado final alineado al instante exacto de detención
            total_frames = max(
                max(ch_frames_written[0], ch_frames_written[1] if is_stereo else 0),
                max(0, int((t_stop - self._master_t0) * sample_rate)),
            )

            for ch in ([0, 1] if is_stereo else [0]):
                cur_frame = ch_frames_written[ch]
                if total_frames > cur_frame:
                    gap = total_frames - cur_frame
                    if gap < sample_rate * 60:
                        ch_buffers[ch].extend(b"\x00\x00" * gap)
                        ch_frames_written[ch] = total_frames

            if is_stereo:
                rem_samples = min(len(ch_buffers[0]), len(ch_buffers[1])) // 2
                if rem_samples > 0:
                    rem_bytes = rem_samples * 2
                    s0 = np.frombuffer(ch_buffers[0][:rem_bytes], dtype="<i2")
                    s1 = np.frombuffer(ch_buffers[1][:rem_bytes], dtype="<i2")
                    stereo = np.empty((rem_samples, 2), dtype="<i2")
                    stereo[:, 0] = s0
                    stereo[:, 1] = s1
                    wf.writeframes(stereo.tobytes())
            else:
                if len(ch_buffers[0]) > 0:
                    wf.writeframes(ch_buffers[0])

    # ------------------------------------------------------------------
    # Diagnóstico de dispositivos y prueba de micrófono para la UI
    # ------------------------------------------------------------------

    def get_available_devices(self) -> Dict:
        """Lista dispositivos de entrada y salida disponibles en macOS vía sounddevice."""
        microphones = []
        speakers = []
        try:
            import sounddevice as sd

            for idx, dev in enumerate(sd.query_devices()):
                entry = {"id": str(idx), "name": dev.get("name", f"Device {idx}")}
                if dev.get("max_input_channels", 0) > 0:
                    microphones.append(entry)
                if dev.get("max_output_channels", 0) > 0:
                    speakers.append(entry)
        except Exception as e:
            print(f"[macOS Recorder] No se pudieron listar dispositivos de audio: {e}")

        return {"microphones": microphones, "speakers": speakers}

    def test_microphone_level(self, device_id: Optional[str] = None) -> float:
        """Mide el nivel RMS del micrófono durante ~0.3s para el diagnóstico de la UI."""
        try:
            import sounddevice as sd

            dev = int(device_id) if device_id is not None and str(device_id).isdigit() else None
            frames = int(self._sample_rate * 0.3)
            recording = sd.rec(
                frames,
                samplerate=self._sample_rate,
                channels=1,
                dtype="float32",
                device=dev,
            )
            sd.wait()
            samples = np.asarray(recording, dtype=np.float32).flatten()
            if samples.size == 0:
                return 0.0
            rms = float(np.sqrt(np.mean(samples**2)))
            return round(min(1.0, rms * 5.0), 3)
        except Exception as e:
            print(f"[macOS Recorder] Error probando micrófono: {e}")
            return 0.0
