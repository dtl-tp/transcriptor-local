import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from src.domain.models import MeetingType, TranscriptSegment
from src.infrastructure.stt.whisper_adapter import (
    FasterWhisperSTTAdapter,
    TARGET_STT_SAMPLE_RATE,
    _filter_cross_channel_echo,
    _merge_vad_chunks,
    _resample_to_16k,
)


def _write_test_wav(path: Path, stereo: np.ndarray, sample_rate: int = 16000) -> None:
    pcm = (np.clip(stereo, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())


class TestWhisperSTTSync(unittest.TestCase):
    """Tests unitarios de sincronización VAD por turnos, resampleo 16kHz, anti-eco y rollback."""

    def test_resample_48k_to_16k_preserves_duration(self):
        """48 kHz (típico de OGG Opus) -> 16 kHz conserva la duración exacta sin desfase 3x."""
        duration_sec = 3.0
        audio_48k = np.sin(
            2.0 * np.pi * 440.0 * (np.arange(int(48000 * duration_sec), dtype=np.float32) / 48000.0)
        ).astype(np.float32)

        out = _resample_to_16k(audio_48k, orig_sr=48000, target_sr=TARGET_STT_SAMPLE_RATE)
        self.assertEqual(len(out), int(16000 * duration_sec))
        self.assertEqual(out.dtype, np.float32)

    def test_merge_vad_chunks_never_bridges_long_silences(self):
        """
        Reproduce el bug real:
        - Carraspeo en 00:05 y voz en 03:19 (194s de silencio) -> NUNCA deben unirse.
        - Pregunta en 03:17 y respuesta en 03:45 (28s de silencio) -> NUNCA deben unirse.
        - Pausa corta intra-frase <= 1.5s -> SÍ se agrupa en un solo turno continuo.
        """
        sr = 16000
        chunks = [
            {"start": 5 * sr, "end": 6 * sr},         # 00:05 carraspeo
            {"start": 197 * sr, "end": 200 * sr},     # 03:17 inicio frase
            {"start": int(200.8 * sr), "end": 205 * sr},  # +0.8s pausa corta -> agrupar
            {"start": 225 * sr, "end": 230 * sr},     # 03:45 respuesta tras silencio largo
        ]

        turns = _merge_vad_chunks(chunks, sample_rate=sr, max_gap_sec=1.5, max_turn_sec=28.0)
        self.assertEqual(
            turns,
            [
                (5 * sr, 6 * sr),
                (197 * sr, 205 * sr),
                (225 * sr, 230 * sr),
            ],
        )

    def test_isolated_turns_keep_exact_offsets_and_never_drag_timestamps(self):
        """
        Cada turno VAD se decodifica por separado con `vad_filter=False` y mantiene
        su timestamp real (~199.0s), sin arrastrar jamás al carraspeo inicial (5.0s).
        """
        sr = 16000
        total_frames = 210 * sr
        stereo = np.zeros((total_frames, 2), dtype=np.float32)
        # Canal 0: pico corto en 5s y habla real en 199s-205s
        stereo[5 * sr : int(5.4 * sr), 0] = 0.25
        t_voice = np.arange(6 * sr, dtype=np.float32) / sr
        stereo[199 * sr : 205 * sr, 0] = (0.35 * np.sin(2.0 * np.pi * 300.0 * t_voice)).astype(np.float32)

        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "sync_bug.wav"
            _write_test_wav(wav_path, stereo, sample_rate=sr)

            adapter = FasterWhisperSTTAdapter()
            calls = []

            class _FakeModel:
                def transcribe(self, audio, **kwargs):
                    calls.append((len(audio), kwargs.get("vad_filter")))
                    # Whisper siempre devuelve tiempos relativos al inicio del slice recibido
                    return [SimpleNamespace(start=0.1, end=3.5, text="Pues en las cuentas")], None

            vad_chunks = [
                {"start": 5 * sr, "end": int(5.5 * sr)},
                {"start": 199 * sr, "end": 205 * sr},
            ]

            with (
                mock.patch.object(adapter, "_get_model", return_value=_FakeModel()),
                mock.patch.object(adapter, "_get_vad_speech_chunks", return_value=vad_chunks),
                mock.patch("src.infrastructure.stt.whisper_adapter.config.stt_vad_turn_isolation", True),
                mock.patch("src.infrastructure.stt.whisper_adapter.config.stt_vad_filter", True),
            ):
                segments = adapter.transcribe(str(wav_path), MeetingType.VIRTUAL, language="es")

        self.assertEqual(len(calls), 2)
        self.assertTrue(all(vad_flag is False for _, vad_flag in calls))
        self.assertEqual(segments[0].start_sec, 5.1)
        self.assertEqual(segments[1].start_sec, 199.1)

    def test_legacy_rollback_flag_uses_classic_vad_mode(self):
        """Con vad_turn_isolation=False (rollback en config.yaml), usa la ruta clásica de faster-whisper."""
        sr = 16000
        stereo = np.zeros((4 * sr, 2), dtype=np.float32)
        t = np.arange(2 * sr, dtype=np.float32) / sr
        stereo[sr : 3 * sr, 0] = (0.3 * np.sin(2.0 * np.pi * 400.0 * t)).astype(np.float32)

        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "rollback.wav"
            _write_test_wav(wav_path, stereo, sample_rate=sr)

            adapter = FasterWhisperSTTAdapter()
            calls = []

            class _FakeModel:
                def transcribe(self, audio, **kwargs):
                    calls.append((len(audio), kwargs.get("vad_filter")))
                    return [SimpleNamespace(start=1.0, end=2.5, text="Modo clásico")], None

            with (
                mock.patch.object(adapter, "_get_model", return_value=_FakeModel()),
                mock.patch("src.infrastructure.stt.whisper_adapter.config.stt_vad_turn_isolation", False),
                mock.patch("src.infrastructure.stt.whisper_adapter.config.stt_vad_filter", True),
            ):
                segments = adapter.transcribe(str(wav_path), MeetingType.VIRTUAL, language="es")

        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0][1], "Debe invocar model.transcribe(..., vad_filter=True) en modo rollback")
        self.assertEqual(segments[0].text, "Modo clásico")

    def test_cross_channel_echo_filter_keeps_louder_channel(self):
        """Descarta el duplicado de menor energía cuando la voz de la llamada se cuela por el micro."""
        sr = 16000
        ch0 = np.zeros(10 * sr, dtype=np.float32)
        ch1 = np.zeros(10 * sr, dtype=np.float32)
        # Canal 1 (Llamada) mucho más fuerte que el sangrado en Canal 0 (Mic)
        ch1[2 * sr : 5 * sr] = 0.40
        ch0[2 * sr : 5 * sr] = 0.04

        segs = [
            TranscriptSegment(
                speaker_channel=0,
                speaker_label="Tú (Micrófono)",
                start_sec=2.1,
                end_sec=4.8,
                text="Si te quedan 5000 euros pues bueno 5000 euros no pasa nada",
            ),
            TranscriptSegment(
                speaker_channel=1,
                speaker_label="Interlocutor (Llamada)",
                start_sec=2.0,
                end_sec=4.9,
                text="Si te quedan 5.000 euros, pues bueno, 5.000 euros no pasa nada.",
            ),
        ]

        filtered = _filter_cross_channel_echo(segs, ch0, ch1, sample_rate=sr)
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0].speaker_channel, 1)


if __name__ == "__main__":
    unittest.main()
