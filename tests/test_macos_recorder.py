import json
import os
import queue
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path
from typing import List, Optional
from unittest import mock

import numpy as np

from src.domain.models import MeetingType
from src.domain.ports import AudioRecorderPort
from src.infrastructure.audio.macos_recorder import MacOSAudioRecorder


class _QueueByteStream:
    """Stream binario bloqueante basado en cola para simular pipes POSIX stdout/stderr."""

    def __init__(self):
        self._q: queue.Queue[Optional[bytes]] = queue.Queue()
        self._buf = bytearray()
        self._closed = False

    def feed(self, data: bytes) -> None:
        if not self._closed:
            self._q.put(data)

    def eof(self) -> None:
        self._q.put(None)

    def close(self) -> None:
        self._closed = True
        self._q.put(None)

    def read(self, n: int = -1) -> bytes:
        if self._closed and not self._buf:
            return b""
        while not self._buf:
            item = self._q.get()
            if item is None:
                self._closed = True
                return b""
            self._buf.extend(item)
        if n < 0 or n >= len(self._buf):
            out = bytes(self._buf)
            self._buf.clear()
            return out
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def readline(self) -> bytes:
        while True:
            nl_idx = self._buf.find(b"\n")
            if nl_idx != -1:
                out = bytes(self._buf[: nl_idx + 1])
                del self._buf[: nl_idx + 1]
                return out
            if self._closed:
                if self._buf:
                    out = bytes(self._buf)
                    self._buf.clear()
                    return out
                return b""
            item = self._q.get()
            if item is None:
                self._closed = True
                continue
            self._buf.extend(item)


class _FakeTapProcess:
    """Simula un subproceso `transcriptor-audio-tap` con stdout PCM y stderr JSON."""

    def __init__(self, cmd: List[str]):
        self.cmd = cmd
        self.stdout = _QueueByteStream()
        self.stderr = _QueueByteStream()
        self._returncode: Optional[int] = None
        self.terminated = False
        self.killed = False

    def poll(self) -> Optional[int]:
        return self._returncode

    def terminate(self) -> None:
        self.terminated = True
        if self._returncode is None:
            self._returncode = 0
        self.stdout.close()
        self.stderr.close()

    def kill(self) -> None:
        self.killed = True
        if self._returncode is None:
            self._returncode = -9
        self.stdout.close()
        self.stderr.close()

    def wait(self, timeout: Optional[float] = None) -> int:
        return self._returncode if self._returncode is not None else 0


class _FakeMicStream:
    """Simula `sounddevice.InputStream` devolviendo bloques float32 desde una lista."""

    def __init__(self, chunks: List[np.ndarray], delay_sec: float = 0.005):
        self._chunks = list(chunks)
        self._idx = 0
        self._delay_sec = delay_sec
        self._stop = threading.Event()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self._stop.set()
        return False

    def read(self, frames: int):
        time.sleep(self._delay_sec)
        if self._idx < len(self._chunks):
            chunk = self._chunks[self._idx]
            self._idx += 1
        else:
            chunk = np.zeros((frames, 1), dtype=np.float32)
        return chunk, False


def _make_sine_f32(freq_hz: float, frames: int, sample_rate: int = 16000, amp: float = 0.3) -> np.ndarray:
    t = np.arange(frames, dtype=np.float32) / float(sample_rate)
    return (amp * np.sin(2.0 * np.pi * freq_hz * t)).astype(np.float32).reshape(-1, 1)


def _make_sine_i16_bytes(freq_hz: float, frames: int, sample_rate: int = 16000, amp: int = 12000) -> bytes:
    t = np.arange(frames, dtype=np.float32) / float(sample_rate)
    samples = (amp * np.sin(2.0 * np.pi * freq_hz * t)).astype("<i2")
    return samples.tobytes()


class TestMacOSAudioRecorderContract(unittest.TestCase):
    """Tests de contrato y simulación de streams PCM para MacOSAudioRecorder (ejecutables en Windows y CI)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.fake_bin = self.tmp_dir / "transcriptor-audio-tap"
        self.fake_bin.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_virtual_stereo_recording_handles_partial_pipe_chunks_and_levels(self):
        """
        Verifica contrato completo VIRTUAL:
        - Canal 0 (Izquierdo) = Micrófono con preamplificación.
        - Canal 1 (Derecho) = System Audio PCM int16 ensamblado desde lecturas parciales impares.
        - WAV estéreo 16 kHz / 16-bit válido y niveles RMS activos -> 0 al detener.
        """
        mic_chunks = [_make_sine_f32(440.0, 1024, amp=0.25) for _ in range(60)]
        raw_tap_pcm = _make_sine_i16_bytes(880.0, 1024 * 12, amp=14000)
        created_procs: List[_FakeTapProcess] = []

        def fake_popen(cmd, **kwargs):
            proc = _FakeTapProcess(cmd)
            created_procs.append(proc)
            proc.stderr.feed((json.dumps({"event": "started", "sample_rate": 16000}) + "\n").encode("utf-8"))

            def _feeder():
                step = 333  # tamaño impar para forzar ensamblado seguro de muestras Int16 (2 bytes)
                for offset in range(0, len(raw_tap_pcm), step):
                    if proc.terminated:
                        break
                    proc.stdout.feed(raw_tap_pcm[offset : offset + step])
                    time.sleep(0.004)

            threading.Thread(target=_feeder, daemon=True).start()
            return proc

        rec = MacOSAudioRecorder(
            tap_binary_path=self.fake_bin,
            subprocess_factory=fake_popen,
            mic_stream_factory=lambda **kw: _FakeMicStream(mic_chunks, delay_sec=0.005),
            sample_rate=16000,
            audio_dir=self.tmp_dir,
            restart_delay_sec=0.02,
        )
        self.assertIsInstance(rec, AudioRecorderPort)
        self.addCleanup(rec.stop_recording)

        rec.start_recording("virtual-test", MeetingType.VIRTUAL)
        deadline = time.time() + 1.0
        levels_during = rec.get_current_levels()
        while time.time() < deadline:
            levels_during = rec.get_current_levels()
            if levels_during["mic"] > 0.05 and levels_during["loopback"] > 0.05:
                break
            time.sleep(0.01)

        self.assertTrue(levels_during["is_recording"])
        self.assertGreater(levels_during["mic"], 0.05)
        self.assertGreater(levels_during["loopback"], 0.05)
        self.assertFalse(levels_during["tcc_warning"])

        wav_path, _duration = rec.stop_recording()
        levels_after = rec.get_current_levels()
        self.assertFalse(levels_after["is_recording"])
        self.assertEqual(levels_after["mic"], 0.0)
        self.assertEqual(levels_after["loopback"], 0.0)

        self.assertEqual(len(created_procs), 1)
        self.assertIn("--sample-rate", created_procs[0].cmd)
        self.assertIn("16000", created_procs[0].cmd)
        self.assertIn("--exclude-pid", created_procs[0].cmd)
        self.assertTrue(created_procs[0].terminated)

        out_path = Path(wav_path)
        self.assertTrue(out_path.exists())
        self.assertGreater(out_path.stat().st_size, 44)

        with wave.open(str(out_path), "rb") as wf:
            self.assertEqual(wf.getnchannels(), 2)
            self.assertEqual(wf.getsampwidth(), 2)
            self.assertEqual(wf.getframerate(), 16000)
            frames = wf.readframes(wf.getnframes())

        stereo = np.frombuffer(frames, dtype="<i2").reshape(-1, 2)
        ch0_rms = float(np.sqrt(np.mean((stereo[:, 0].astype(np.float32) / 32768.0) ** 2)))
        ch1_rms = float(np.sqrt(np.mean((stereo[:, 1].astype(np.float32) / 32768.0) ** 2)))
        self.assertGreater(ch0_rms, 0.05, "Canal 0 (Micrófono) debe contener señal grabada")
        self.assertGreater(ch1_rms, 0.05, "Canal 1 (System Tap) debe contener señal grabada")

    def test_wall_clock_alignment_pads_delayed_system_channel(self):
        """
        Verifica sincronización wall-clock:
        si el Canal 1 (System Tap) empieza ~0.25s después que el Canal 0 (Mic),
        los primeros ~0.15s del Canal 1 deben quedar rellenados con ceros exactos
        y la señal debe aparecer alineada a partir de ~0.25s.
        """
        mic_chunks = [_make_sine_f32(300.0, 1024, amp=0.3) for _ in range(8)]
        tap_pcm = _make_sine_i16_bytes(700.0, 1024 * 4, amp=16000)

        def fake_popen(cmd, **kwargs):
            proc = _FakeTapProcess(cmd)

            def _delayed_feeder():
                time.sleep(0.25)
                for i in range(0, len(tap_pcm), 2048):
                    proc.stdout.feed(tap_pcm[i : i + 2048])
                    time.sleep(0.01)

            threading.Thread(target=_delayed_feeder, daemon=True).start()
            return proc

        rec = MacOSAudioRecorder(
            tap_binary_path=self.fake_bin,
            subprocess_factory=fake_popen,
            mic_stream_factory=lambda **kw: _FakeMicStream(mic_chunks, delay_sec=0.04),
            sample_rate=16000,
            audio_dir=self.tmp_dir,
            restart_delay_sec=0.02,
        )

        rec.start_recording("sync-test", MeetingType.VIRTUAL)
        time.sleep(0.45)
        wav_path, _ = rec.stop_recording()

        with wave.open(wav_path, "rb") as wf:
            self.assertEqual(wf.getnchannels(), 2)
            raw = wf.readframes(wf.getnframes())

        stereo = np.frombuffer(raw, dtype="<i2").reshape(-1, 2)
        early_ch0 = np.abs(stereo[:2400, 0]).max()
        early_ch1 = np.abs(stereo[:2400, 1]).max()
        late_ch1 = np.abs(stereo[3600:, 1]).max()

        self.assertGreater(int(early_ch0), 500)
        self.assertEqual(int(early_ch1), 0, "Canal 1 debe rellenar con silencio el retraso inicial")
        self.assertGreater(int(late_ch1), 3000, "Canal 1 debe contener señal tras el offset wall-clock")

    def test_in_person_recording_is_mono_and_skips_tap_subprocess(self):
        """En reuniones presenciales (IN_PERSON) NO se lanza el tap y el WAV es mono."""
        popen_called = False

        def forbidden_popen(cmd, **kwargs):
            nonlocal popen_called
            popen_called = True
            raise AssertionError("No debe lanzarse transcriptor-audio-tap en modo IN_PERSON")

        mic_chunks = [_make_sine_f32(500.0, 1024, amp=0.2) for _ in range(4)]
        rec = MacOSAudioRecorder(
            tap_binary_path=self.fake_bin,
            subprocess_factory=forbidden_popen,
            mic_stream_factory=lambda **kw: _FakeMicStream(mic_chunks, delay_sec=0.005),
            sample_rate=16000,
            audio_dir=self.tmp_dir,
        )

        rec.start_recording("inperson-test", MeetingType.IN_PERSON)
        time.sleep(0.08)
        wav_path, _ = rec.stop_recording()

        self.assertFalse(popen_called)
        with wave.open(wav_path, "rb") as wf:
            self.assertEqual(wf.getnchannels(), 1)
            self.assertEqual(wf.getsampwidth(), 2)
            self.assertEqual(wf.getframerate(), 16000)
            mono = np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2")
        self.assertGreater(int(np.abs(mono).max()), 500)

    def test_tcc_silence_warning_sets_and_clears_on_real_audio(self):
        """
        Verifica diagnóstico TCC:
        1. Evento `tcc_silence_suspected` en stderr activa `tcc_warning=True`.
        2. Al llegar PCM no-cero en stdout, `tcc_warning` vuelve automáticamente a `False`.
        """
        proc_holder: List[_FakeTapProcess] = []

        def fake_popen(cmd, **kwargs):
            proc = _FakeTapProcess(cmd)
            proc_holder.append(proc)
            return proc

        rec = MacOSAudioRecorder(
            tap_binary_path=self.fake_bin,
            subprocess_factory=fake_popen,
            mic_stream_factory=lambda **kw: _FakeMicStream([], delay_sec=0.01),
            sample_rate=16000,
            audio_dir=self.tmp_dir,
        )

        rec.start_recording("tcc-test", MeetingType.VIRTUAL)
        deadline = time.time() + 1.0
        while not proc_holder and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(len(proc_holder), 1)
        proc = proc_holder[0]

        proc.stdout.feed(b"\x00\x00" * 1024)
        proc.stderr.feed(
            (
                json.dumps({
                    "event": "tcc_silence_suspected",
                    "message": "Verifica permiso NSAudioCaptureUsageDescription",
                })
                + "\n"
            ).encode("utf-8")
        )
        time.sleep(0.08)
        self.assertTrue(rec.get_current_levels()["tcc_warning"])
        self.assertTrue(any(e.get("event") == "tcc_silence_suspected" for e in rec._tap_events))

        proc.stdout.feed(_make_sine_i16_bytes(600.0, 1024, amp=10000))
        time.sleep(0.08)
        self.assertFalse(rec.get_current_levels()["tcc_warning"])

        rec.stop_recording()

    def test_tap_subprocess_auto_restarts_after_unexpected_eof(self):
        """
        Simula un corte abrupto del helper Swift (ej. reset Bluetooth A2DP <-> HFP):
        MacOSAudioRecorder debe relanzarlo automáticamente sin abortar la grabación.
        """
        launch_count = 0

        def fake_popen(cmd, **kwargs):
            nonlocal launch_count
            launch_count += 1
            proc = _FakeTapProcess(cmd)
            if launch_count == 1:
                proc.stdout.feed(_make_sine_i16_bytes(440.0, 1024, amp=8000))
                proc.stdout.eof()
                proc.stderr.eof()
            else:
                def _steady():
                    for _ in range(4):
                        proc.stdout.feed(_make_sine_i16_bytes(880.0, 1024, amp=12000))
                        time.sleep(0.01)

                threading.Thread(target=_steady, daemon=True).start()
            return proc

        rec = MacOSAudioRecorder(
            tap_binary_path=self.fake_bin,
            subprocess_factory=fake_popen,
            mic_stream_factory=lambda **kw: _FakeMicStream([_make_sine_f32(300.0, 1024)] * 6, delay_sec=0.01),
            sample_rate=16000,
            audio_dir=self.tmp_dir,
            restart_delay_sec=0.02,
        )

        rec.start_recording("restart-test", MeetingType.VIRTUAL)
        time.sleep(0.18)
        wav_path, _ = rec.stop_recording()

        self.assertGreaterEqual(launch_count, 2, "Debe auto-relanzar el subproceso tras EOF prematuro")
        self.assertTrue(Path(wav_path).exists())
        self.assertGreater(Path(wav_path).stat().st_size, 44)

    def test_stop_recording_is_idempotent_and_resolve_binary_env(self):
        """Verifica idempotencia de stop_recording y resolución vía TRANSCRIPTOR_AUDIO_TAP_BIN."""
        rec = MacOSAudioRecorder(audio_dir=self.tmp_dir)
        path, dur = rec.stop_recording()
        self.assertEqual(path, "")
        self.assertEqual(dur, 0)

        with mock.patch.dict(os.environ, {"TRANSCRIPTOR_AUDIO_TAP_BIN": str(self.fake_bin)}):
            resolved = rec.resolve_tap_binary()
            self.assertEqual(resolved, self.fake_bin)

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TRANSCRIPTOR_AUDIO_TAP_BIN", None)
            with (
                mock.patch("src.infrastructure.audio.macos_recorder.ROOT_DIR", self.tmp_dir / "empty_root"),
                mock.patch("shutil.which", return_value=None),
            ):
                with self.assertRaises(FileNotFoundError):
                    rec.resolve_tap_binary()


if __name__ == "__main__":
    unittest.main()
