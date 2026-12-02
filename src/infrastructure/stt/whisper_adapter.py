import os
import wave
import numpy as np
from pathlib import Path
from typing import List, Optional
from ...domain.models import TranscriptSegment, MeetingType
from ...domain.ports import STTEnginePort
from ...config import config


def _normalize_speech(audio: np.ndarray, target_speech_rms: float = 0.12) -> np.ndarray:
    """
    Normalización inteligente orientada a voz (Speech-Aware Loudness Normalization).
    - Evita el fallo de normalización por pico simple donde un golpe de teclado o clic impide amplificar la voz.
    - Analiza bloques de 100ms para identificar secciones activas de habla.
    - Aplica ganancia suave adaptativa (hasta +26 dB) y saturación suave analógica (np.tanh) sin clipping digital.
    """
    if len(audio) == 0:
        return audio

    frame_size = 1600  # 100ms a 16 kHz
    n_frames = len(audio) // frame_size
    if n_frames == 0:
        max_val = float(np.max(np.abs(audio)))
        return ((audio / max_val) * 0.95).astype(np.float32) if max_val > 0.005 else audio

    truncated = audio[: n_frames * frame_size]
    frames = truncated.reshape(n_frames, frame_size)
    frame_rms = np.sqrt(np.mean(frames**2, axis=1))

    # Estimación de suelo de ruido (percentil 20 inferior)
    sorted_rms = np.sort(frame_rms)
    noise_floor = np.mean(sorted_rms[: max(1, int(n_frames * 0.2))])

    # Detección de tramas con voz activa
    speech_thresh = max(float(noise_floor) * 2.0, 0.003)
    active_frames = frame_rms[frame_rms > speech_thresh]

    if len(active_frames) > 0:
        mean_speech_rms = float(np.mean(active_frames))
        if mean_speech_rms > 0.001:
            gain = target_speech_rms / mean_speech_rms
            gain = max(0.8, min(gain, 20.0))  # Límite seguro de ganancia
            boosted = audio * gain
            peak = float(np.max(np.abs(boosted)))
            if peak > 0.95:
                boosted = np.tanh(boosted * 1.05) * 0.95
            return boosted.astype(np.float32)

    max_val = float(np.max(np.abs(audio)))
    if max_val > 0.005:
        return ((audio / max_val) * 0.95).astype(np.float32)
    return audio


class FasterWhisperSTTAdapter(STTEnginePort):
    def __init__(self):
        self._model = None
        self._model_size = config.stt_model_size
        self._device = config.stt_device
        self._compute_type = config.stt_compute_type

    def _get_model(self):
        if self._model is None:
            try:
                from faster_whisper import WhisperModel
                from ...config import ROOT_DIR

                local_dir = ROOT_DIR / "models" / f"faster-whisper-{self._model_size}"
                if not local_dir.exists():
                    local_dir = ROOT_DIR / "models" / self._model_size

                model_source = str(local_dir) if local_dir.exists() else self._model_size
                print(f"[STT] Cargando modelo Whisper '{self._model_size}' desde {model_source} en {self._device} (cuantizado {self._compute_type}, cpu_threads=2)...")
                self._model = WhisperModel(
                    model_source,
                    device=self._device,
                    compute_type=self._compute_type,
                    cpu_threads=2
                )
                print("[STT] Modelo Whisper cargado exitosamente.")
            except ImportError:
                print("[STT] faster-whisper no está instalado. Ejecute: pip install faster-whisper")
                return None
        return self._model

    def transcribe(
        self,
        audio_path: str,
        meeting_type: MeetingType,
        language: Optional[str] = "es",
        cancel_event: Optional[object] = None
    ) -> List[TranscriptSegment]:
        path = Path(audio_path)
        if not path.exists():
            print(f"[STT] Archivo de audio no encontrado: {audio_path}")
            return []

        if cancel_event and getattr(cancel_event, "is_set", lambda: False)():
            print("[STT] Transcripción cancelada antes de iniciar.")
            return []

        model = self._get_model()
        if not model:
            return [
                TranscriptSegment(
                    speaker_channel=0,
                    speaker_label="Tú",
                    start_sec=0.0,
                    end_sec=5.0,
                    text="[Aviso: Instale faster-whisper con 'pip install faster-whisper' para transcripción automática en CPU]."
                )
            ]

        # Leer audio soportando WAV y OGG Opus
        audio_data = None
        sample_rate = config.sample_rate
        n_channels = 1

        try:
            import soundfile as sf
            data, sr = sf.read(str(path), dtype="float32")
            sample_rate = sr
            n_channels = 1 if data.ndim == 1 else data.shape[1]
            audio_data = data
        except Exception as e_sf:
            try:
                with wave.open(str(path), "rb") as wf:
                    n_channels = wf.getnchannels()
                    sample_rate = wf.getframerate()
                    n_frames = wf.getnframes()
                    audio_bytes = wf.readframes(n_frames)
                raw = np.frombuffer(audio_bytes, dtype=np.int16).astype(np.float32) / 32768.0
                audio_data = raw.reshape(-1, n_channels) if n_channels > 1 else raw
            except Exception as e_wv:
                print(f"[STT] Error crítico leyendo audio {path}: {e_sf} / {e_wv}")
                return []

        segments: List[TranscriptSegment] = []
        prompt = "Transcripción de reunión en español. Conversación profesional sobre tecnología, proyectos, actualidad y acuerdos."
        beam = getattr(config, "stt_beam_size", 5)
        vad = getattr(config, "stt_vad_filter", True)
        # Parámetros calibrados de VAD: umbral generoso de 0.25 y pausas naturales de 1200ms
        vad_params = dict(threshold=0.25, min_silence_duration_ms=1200, speech_pad_ms=400) if vad else None

        def _transcribe_stream(
            channel_data: np.ndarray,
            channel_idx: int,
            label: str
        ) -> List[TranscriptSegment]:
            norm_audio = _normalize_speech(channel_data)
            max_amp = float(np.max(np.abs(norm_audio))) if len(norm_audio) > 0 else 0.0

            if max_amp < 0.003:
                print(f"[STT] Canal {channel_idx} ({label}) silencioso (amplitud máxima {max_amp:.5f}). Omitiendo.")
                return []

            ch_segments = []
            print(f"[STT] Transcribiendo canal {channel_idx} ({label}) [beam={beam}, vad={vad}, amp={max_amp:.3f}]...")

            try:
                segments_gen, _ = model.transcribe(
                    norm_audio,
                    language=language,
                    beam_size=beam,
                    vad_filter=vad,
                    vad_parameters=vad_params,
                    initial_prompt=prompt,
                    condition_on_previous_text=False
                )
                for s in segments_gen:
                    if cancel_event and getattr(cancel_event, "is_set", lambda: False)():
                        print(f"[STT] Cancelación recibida durante canal {channel_idx}.")
                        return ch_segments
                    if s.text.strip():
                        ch_segments.append(TranscriptSegment(
                            speaker_channel=channel_idx,
                            speaker_label=label,
                            start_sec=round(s.start, 2),
                            end_sec=round(s.end, 2),
                            text=s.text.strip()
                        ))
            except Exception as e_tx:
                print(f"[STT] Error en pasada inicial canal {channel_idx}: {e_tx}")

            # Respaldo de seguridad para Canal 0 (Tú / Micrófono):
            # Si el filtro VAD fue demasiado estricto y devolvió 0 segmentos pero había audio claro
            if channel_idx == 0 and len(ch_segments) == 0 and max_amp > 0.01:
                print(f"[STT] ⚠️ VAD descartó canal de micrófono ({label}). Reintentando decodificación directa Whisper sin VAD...")
                try:
                    segments_gen, _ = model.transcribe(
                        norm_audio,
                        language=language,
                        beam_size=beam,
                        vad_filter=False,
                        initial_prompt=prompt,
                        condition_on_previous_text=False
                    )
                    for s in segments_gen:
                        if cancel_event and getattr(cancel_event, "is_set", lambda: False)():
                            return ch_segments
                        if s.text.strip():
                            ch_segments.append(TranscriptSegment(
                                speaker_channel=channel_idx,
                                speaker_label=label,
                                start_sec=round(s.start, 2),
                                end_sec=round(s.end, 2),
                                text=s.text.strip()
                            ))
                    print(f"[STT] ✅ Respaldo sin VAD rescató {len(ch_segments)} segmentos del micrófono.")
                except Exception as e_fb:
                    print(f"[STT] Error en pasada de respaldo sin VAD canal 0: {e_fb}")

            return ch_segments

        if n_channels >= 2 and meeting_type == MeetingType.VIRTUAL:
            # Canal 0: Micrófono ("Tú")
            ch_mic_raw = np.ascontiguousarray(audio_data[:, 0])
            # Canal 1: Audio de la llamada ("Interlocutor")
            ch_sys_raw = np.ascontiguousarray(audio_data[:, 1])

            mic_segs = _transcribe_stream(ch_mic_raw, 0, "Tú (Micrófono)")
            if cancel_event and getattr(cancel_event, "is_set", lambda: False)():
                return mic_segs

            sys_segs = _transcribe_stream(ch_sys_raw, 1, "Interlocutor (Llamada)")
            segments = mic_segs + sys_segs
            segments.sort(key=lambda s: s.start_sec)
        else:
            # Presencial o mono
            mono_raw = audio_data[:, 0] if audio_data.ndim > 1 else audio_data
            segments = _transcribe_stream(np.ascontiguousarray(mono_raw), 0, "Orador")

        print(f"[STT] Transcripción completada: {len(segments)} segmentos detectados en total.")
        return segments
