import sys
import threading
import queue
import time
import wave
import traceback
import numpy as np
from pathlib import Path
from typing import Dict, Optional, Tuple
from ...domain.models import MeetingType
from ...domain.ports import AudioRecorderPort
from ...config import config


class WASAPIAudioRecorder(AudioRecorderPort):
    """
    Grabador de audio de alta fidelidad para Windows usando WASAPI Loopback y Micrófono.
    - Sigue la arquitectura de hardware directa de soundcard con reloj sincronizado por hardware.
    - Sincronización precisa por tiempo de reloj de pared (wall-clock frame alignment):
      Elimina el desfase o lag entre micrófono e interlocutores causado por el 'silence collapse' de WASAPI.
    - Hilo keep-alive de altavoces: reproduce silencio continuo para mantener activa la bomba de reloj del endpoint.
    - Inicialización COM explícita (CoInitializeEx) por hilo para evitar el error 0x800401f0 en reuniones consecutivas.
    - Grabación dual estéreo: Canal 0 (Izquierdo) = Micrófono ("Tú"), Canal 1 (Derecho) = Loopback ("Interlocutores").
    """

    def __init__(self):
        self._is_recording = False
        self._meeting_id: Optional[str] = None
        self._meeting_type: MeetingType = MeetingType.VIRTUAL
        self._output_file: Optional[Path] = None
        self._start_time: float = 0.0
        self._master_t0: float = 0.0

        # Vúmetros RMS en tiempo real (0.0 a 1.0)
        self._mic_level: float = 0.0
        self._loopback_level: float = 0.0

        # Hilos y colas
        self._audio_queue: queue.Queue = queue.Queue()
        self._threads = []
        self._writer_thread: Optional[threading.Thread] = None
        self._keepalive_thread: Optional[threading.Thread] = None

    def get_current_levels(self) -> Dict[str, float]:
        return {
            "mic": round(self._mic_level, 3),
            "loopback": round(self._loopback_level, 3),
            "is_recording": self._is_recording
        }

    def start_recording(self, meeting_id: str, meeting_type: MeetingType, **kwargs) -> None:
        if self._is_recording:
            return

        self._meeting_id = meeting_id
        self._meeting_type = meeting_type
        self._is_recording = True
        self._start_time = time.time()
        self._master_t0 = time.perf_counter()
        self._output_file = config.audio_dir / f"meeting_{meeting_id}.wav"

        # Iniciar hilo escritor a disco
        self._audio_queue = queue.Queue()
        self._writer_thread = threading.Thread(target=self._disk_writer_loop, daemon=True)
        self._writer_thread.start()

        # Iniciar hilos de captura y soporte
        self._threads = []

        if meeting_type == MeetingType.VIRTUAL:
            # Keep-alive para mantener activa la bomba de reloj de WASAPI Loopback
            self._keepalive_thread = threading.Thread(target=self._speaker_keepalive_loop, daemon=True)
            self._keepalive_thread.start()
            self._threads.append(self._keepalive_thread)

            loopback_thread = threading.Thread(target=self._loopback_capture_loop, daemon=True)
            loopback_thread.start()
            self._threads.append(loopback_thread)

        mic_thread = threading.Thread(target=self._mic_capture_loop, daemon=True)
        mic_thread.start()
        self._threads.append(mic_thread)

        print(f"[WASAPI Recorder] Grabación sincronizada iniciada para reunión {meeting_id} (Tipo: {meeting_type.value})")

    def stop_recording(self) -> Tuple[str, int]:
        if not self._is_recording:
            return str(self._output_file or ""), 0

        self._is_recording = False
        t_stop = time.perf_counter()
        duration = int(time.time() - self._start_time)

        # Esperar a que terminen los hilos de captura
        for t in self._threads:
            t.join(timeout=1.5)

        # Señal de fin con marca de tiempo precisa para alineación final
        self._audio_queue.put((None, t_stop, None))
        if self._writer_thread:
            self._writer_thread.join(timeout=3.0)

        print(f"[WASAPI Recorder] Grabación finalizada y sincronizada en {self._output_file} ({duration}s)")
        return str(self._output_file), duration

    def is_recording(self) -> bool:
        return self._is_recording

    def _speaker_keepalive_loop(self) -> None:
        """
        Mantiene activo el reloj del motor de audio de Windows WASAPI emitiendo silencio continuo.
        Evita que el dispositivo loopback suspenda o retrase la entrega de paquetes durante silencios.
        """
        import ctypes
        if sys.platform == "win32":
            try:
                ctypes.windll.ole32.CoInitializeEx(None, 0)
            except Exception:
                pass
        try:
            import soundcard as sc
            speakers = sc.default_speaker()
            silence = np.zeros(1024, dtype=np.float32)
            with speakers.player(samplerate=config.sample_rate, channels=1, blocksize=1024) as player:
                while self._is_recording:
                    player.play(silence)
        except Exception as e:
            print(f"[WASAPI Recorder] Keep-alive de altavoces no disponible (modo pasivo): {e}")
        finally:
            if sys.platform == "win32":
                try:
                    ctypes.windll.ole32.CoUninitialize()
                except Exception:
                    pass

    def _mic_capture_loop(self) -> None:
        """Captura micrófono (Canal 0) usando soundcard con inicialización COM segura."""
        import ctypes
        try:
            if sys.platform == "win32":
                ctypes.windll.ole32.CoInitializeEx(None, 0)

            import soundcard as sc
            mic = sc.default_microphone()
            print(f"[WASAPI Recorder] Micrófono activo: {mic.name}")
            with mic.recorder(samplerate=config.sample_rate, channels=1, blocksize=1024) as recorder:
                while self._is_recording:
                    t_capture = time.perf_counter()
                    data = recorder.record(numframes=1024)
                    raw_samples = data.flatten()
                    # Preamplificación limpia (+8 dB) para nivelar la voz del usuario con el audio digital de la llamada
                    boosted = (np.tanh(raw_samples * 2.5) * 0.95).astype(np.float32)
                    rms = float(np.sqrt(np.mean(boosted**2)))
                    self._mic_level = min(1.0, rms * 4.0)
                    self._audio_queue.put((0, t_capture, boosted))
        except Exception as e:
            print(f"[WASAPI Recorder] Error en captura de micrófono: {e}")
            traceback.print_exc()
            self._fallback_silence_loop(channel=0)
        finally:
            if sys.platform == "win32":
                try:
                    ctypes.windll.ole32.CoUninitialize()
                except Exception:
                    pass

    def _loopback_capture_loop(self) -> None:
        """Captura audio del sistema / auriculares (WASAPI Loopback - Canal 1)."""
        import ctypes
        try:
            if sys.platform == "win32":
                ctypes.windll.ole32.CoInitializeEx(None, 0)

            import soundcard as sc
            speakers = sc.default_speaker()
            print(f"[WASAPI Recorder] Salida de audio activa: {speakers.name}")

            loopback_dev = None
            try:
                loopback_dev = sc.get_microphone(id=speakers.name, include_loopback=True)
            except Exception:
                try:
                    loopback_dev = sc.get_microphone(id=speakers.id, include_loopback=True)
                except Exception:
                    pass

            if not loopback_dev:
                # Búsqueda de cualquier loopback disponible
                for m in sc.all_microphones(include_loopback=True):
                    if getattr(m, 'isloopback', False):
                        loopback_dev = m
                        break

            if not loopback_dev:
                raise RuntimeError("No se detectó dispositivo loopback disponible.")

            with loopback_dev.recorder(samplerate=config.sample_rate, channels=1, blocksize=1024) as loopback:
                while self._is_recording:
                    t_capture = time.perf_counter()
                    data = loopback.record(numframes=1024)
                    rms = float(np.sqrt(np.mean(data**2)))
                    self._loopback_level = min(1.0, rms * 5.0)
                    self._audio_queue.put((1, t_capture, data.flatten()))
        except Exception as e:
            print(f"[WASAPI Recorder] Error en loopback WASAPI: {e}. Activando respaldo continuo...")
            traceback.print_exc()
            self._loopback_level = 0.0
            self._fallback_silence_loop(channel=1)
        finally:
            if sys.platform == "win32":
                try:
                    ctypes.windll.ole32.CoUninitialize()
                except Exception:
                    pass

    def _fallback_silence_loop(self, channel: int) -> None:
        """Generador suave en caso de dispositivos no disponibles para pruebas."""
        while self._is_recording:
            t_now = time.perf_counter()
            time.sleep(0.064)
            data = np.zeros(1024, dtype=np.float32)
            self._audio_queue.put((channel, t_now, data))

    def _disk_writer_loop(self) -> None:
        """
        Escribe muestras con alineación temporal estricta (frame-accurate alignment).
        - Canal 0 (Izquierdo): Micrófono ("Tú").
        - Canal 1 (Derecho): Loopback ("Interlocutor").
        Garantiza sincronización perfecta entre ambos canales sin importar latencias iniciales o silencios.
        """
        if not self._output_file:
            return

        is_stereo = (self._meeting_type == MeetingType.VIRTUAL)
        sample_rate = config.sample_rate

        with wave.open(str(self._output_file), "wb") as wf:
            wf.setnchannels(2 if is_stereo else 1)
            wf.setsampwidth(2)  # 16-bit PCM
            wf.setframerate(sample_rate)

            ch_buffers = {0: bytearray(), 1: bytearray()}
            ch_frames_written = {0: 0, 1: 0}
            CHUNK_SIZE = 1024
            CHUNK_BYTES = CHUNK_SIZE * 2  # 2 bytes por muestra 16-bit

            while True:
                item = self._audio_queue.get()
                if item[0] is None:
                    # Señal de fin recibida
                    t_stop = item[1]
                    break

                channel, t_capture, data = item
                target_frame = max(0, int((t_capture - self._master_t0) * sample_rate))
                cur_frame = ch_frames_written[channel]

                # Rellenar con ceros (silencio) si hay desfase o brecha de inicio
                if target_frame > cur_frame:
                    gap_frames = target_frame - cur_frame
                    # Limitar gap máximo por seguridad
                    if gap_frames < sample_rate * 60:
                        ch_buffers[channel].extend(b"\x00\x00" * gap_frames)
                        ch_frames_written[channel] = target_frame

                pcm = (data * 32767).astype(np.int16).tobytes()
                ch_buffers[channel].extend(pcm)
                ch_frames_written[channel] += len(data)

                # Escritura en streaming a disco
                if is_stereo:
                    while min(len(ch_buffers[0]), len(ch_buffers[1])) >= CHUNK_BYTES:
                        s0 = np.frombuffer(ch_buffers[0][:CHUNK_BYTES], dtype=np.int16)
                        s1 = np.frombuffer(ch_buffers[1][:CHUNK_BYTES], dtype=np.int16)
                        stereo = np.empty((CHUNK_SIZE, 2), dtype=np.int16)
                        stereo[:, 0] = s0
                        stereo[:, 1] = s1
                        wf.writeframes(stereo.tobytes())
                        del ch_buffers[0][:CHUNK_BYTES]
                        del ch_buffers[1][:CHUNK_BYTES]
                else:
                    while len(ch_buffers[0]) >= CHUNK_BYTES:
                        chunk = ch_buffers[0][:CHUNK_BYTES]
                        wf.writeframes(chunk)
                        del ch_buffers[0][:CHUNK_BYTES]

            # Vaciado final con alineación al tiempo exacto de detención
            total_frames = max(
                max(ch_frames_written[0], ch_frames_written[1] if is_stereo else 0),
                int((t_stop - self._master_t0) * sample_rate)
            )

            for ch in ([0, 1] if is_stereo else [0]):
                cur_frame = ch_frames_written[ch]
                if total_frames > cur_frame:
                    gap = total_frames - cur_frame
                    ch_buffers[ch].extend(b"\x00\x00" * gap)
                    ch_frames_written[ch] = total_frames

            if is_stereo:
                rem_samples = min(len(ch_buffers[0]), len(ch_buffers[1])) // 2
                if rem_samples > 0:
                    rem_bytes = rem_samples * 2
                    s0 = np.frombuffer(ch_buffers[0][:rem_bytes], dtype=np.int16)
                    s1 = np.frombuffer(ch_buffers[1][:rem_bytes], dtype=np.int16)
                    stereo = np.empty((rem_samples, 2), dtype=np.int16)
                    stereo[:, 0] = s0
                    stereo[:, 1] = s1
                    wf.writeframes(stereo.tobytes())
            else:
                if len(ch_buffers[0]) > 0:
                    wf.writeframes(ch_buffers[0])

