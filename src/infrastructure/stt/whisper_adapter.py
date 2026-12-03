import os
import re
import wave
from difflib import SequenceMatcher
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from ...config import config
from ...domain.models import MeetingType, TranscriptSegment
from ...domain.ports import STTEnginePort

TARGET_STT_SAMPLE_RATE = 16000


def _resample_to_16k(
    audio: np.ndarray,
    orig_sr: int,
    target_sr: int = TARGET_STT_SAMPLE_RATE,
) -> np.ndarray:
    """
    Re-muestrea un canal mono float32 a 16 kHz cuando la fuente no está a 16 kHz
    (por ejemplo, al re-procesar grabaciones comprimidas OGG Opus que decodifican a 48 kHz).
    - Para factores enteros exactos (ej. 48000 -> 16000, factor 3), promedia bloques de k muestras
      como filtro anti-aliasing ligero sin dependencias externas.
    - Para factores no enteros, usa interpolación lineal vectorizada con NumPy.
    """
    if len(audio) == 0 or orig_sr == target_sr or orig_sr <= 0:
        return np.ascontiguousarray(audio, dtype=np.float32)

    audio_f32 = np.asarray(audio, dtype=np.float32)
    if orig_sr > target_sr and orig_sr % target_sr == 0:
        factor = orig_sr // target_sr
        usable = (len(audio_f32) // factor) * factor
        if usable == 0:
            return np.zeros(0, dtype=np.float32)
        return np.ascontiguousarray(
            audio_f32[:usable].reshape(-1, factor).mean(axis=1),
            dtype=np.float32,
        )

    out_len = max(1, int(round(len(audio_f32) * (target_sr / float(orig_sr)))))
    x_old = np.linspace(0.0, 1.0, num=len(audio_f32), endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=out_len, endpoint=False)
    return np.ascontiguousarray(np.interp(x_new, x_old, audio_f32), dtype=np.float32)


def _merge_vad_chunks(
    speech_chunks: List[Dict[str, int]],
    sample_rate: int = TARGET_STT_SAMPLE_RATE,
    max_gap_sec: float = 1.5,
    max_turn_sec: float = 28.0,
) -> List[Tuple[int, int]]:
    """
    Agrupa intervalos Silero VAD [{'start': s, 'end': e}] en turnos de habla continuos
    conservando sus límites reales en la línea temporal original:
    - Solo fusiona chunks consecutivos separados por <= max_gap_sec (pausas breves).
    - Nunca fusiona intervenciones separadas por silencios largos (evita arrastre de timestamps).
    - Limita cada turno a max_turn_sec (<= 28s, dentro de la ventana nativa de 30s de Whisper).
    """
    if not speech_chunks:
        return []

    max_gap_samples = int(max_gap_sec * sample_rate)
    max_turn_samples = int(max_turn_sec * sample_rate)

    turns: List[Tuple[int, int]] = []
    cur_start = int(speech_chunks[0]["start"])
    cur_end = int(speech_chunks[0]["end"])

    for chunk in speech_chunks[1:]:
        nxt_start = int(chunk["start"])
        nxt_end = int(chunk["end"])
        gap = nxt_start - cur_end
        merged_len = nxt_end - cur_start

        if gap <= max_gap_samples and merged_len <= max_turn_samples:
            cur_end = max(cur_end, nxt_end)
        else:
            turns.append((cur_start, cur_end))
            cur_start = nxt_start
            cur_end = nxt_end

    turns.append((cur_start, cur_end))
    return turns


def _normalize_text_for_echo(text: str) -> str:
    cleaned = re.sub(r"[^\w\sáéíóúüñ]", "", text.lower(), flags=re.UNICODE)
    return re.sub(r"\s+", " ", cleaned).strip()


def _segment_rms(audio: np.ndarray, start_sec: float, end_sec: float, sample_rate: int) -> float:
    if len(audio) == 0:
        return 0.0
    s_idx = max(0, min(len(audio), int(start_sec * sample_rate)))
    e_idx = max(s_idx + 1, min(len(audio), int(end_sec * sample_rate)))
    sl = audio[s_idx:e_idx]
    if len(sl) == 0:
        return 0.0
    return float(np.sqrt(np.mean(sl**2)))


def _filter_cross_channel_echo(
    segments: List[TranscriptSegment],
    ch0_audio: np.ndarray,
    ch1_audio: np.ndarray,
    sample_rate: int = TARGET_STT_SAMPLE_RATE,
    max_time_diff_sec: float = 2.5,
    similarity_threshold: float = 0.85,
) -> List[TranscriptSegment]:
    """
    Elimina duplicados evidentes por sangrado acústico (eco de altavoz hacia el micrófono):
    si dos segmentos de canales distintos ocurren dentro de ±2.5s y tienen >= 4 palabras
    con similitud >= 0.85, conserva el del canal con mayor energía RMS real en ese tramo.
    """
    if len(segments) < 2:
        return segments

    ordered = sorted(segments, key=lambda s: (s.start_sec, s.end_sec))
    norm_texts = [_normalize_text_for_echo(s.text) for s in ordered]
    drop_indices = set()

    for i in range(len(ordered)):
        if i in drop_indices:
            continue
        seg_a = ordered[i]
        txt_a = norm_texts[i]
        if len(txt_a.split()) < 4:
            continue

        for j in range(i + 1, len(ordered)):
            if j in drop_indices:
                continue
            seg_b = ordered[j]
            if seg_b.start_sec - seg_a.end_sec > max_time_diff_sec:
                break
            if seg_a.speaker_channel == seg_b.speaker_channel:
                continue

            txt_b = norm_texts[j]
            if len(txt_b.split()) < 4:
                continue

            ratio = SequenceMatcher(None, txt_a, txt_b).ratio()
            if ratio >= similarity_threshold:
                audio_a = ch0_audio if seg_a.speaker_channel == 0 else ch1_audio
                audio_b = ch0_audio if seg_b.speaker_channel == 0 else ch1_audio
                rms_a = _segment_rms(audio_a, seg_a.start_sec, seg_a.end_sec, sample_rate)
                rms_b = _segment_rms(audio_b, seg_b.start_sec, seg_b.end_sec, sample_rate)

                loser = j if rms_a >= rms_b else i
                drop_indices.add(loser)
                print(
                    f"[STT] Eco entre canales descartado (sim={ratio:.2f}, canal "
                    f"{ordered[loser].speaker_channel} @ {ordered[loser].start_sec:.1f}s)"
                )
                if loser == i:
                    break

    return [seg for idx, seg in enumerate(ordered) if idx not in drop_indices]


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
                print(
                    f"[STT] Cargando modelo Whisper '{self._model_size}' desde {model_source} "
                    f"en {self._device} (cuantizado {self._compute_type}, cpu_threads=2)..."
                )
                self._model = WhisperModel(
                    model_source,
                    device=self._device,
                    compute_type=self._compute_type,
                    cpu_threads=2,
                )
                print("[STT] Modelo Whisper cargado exitosamente.")
            except ImportError:
                print("[STT] faster-whisper no está instalado. Ejecute: pip install faster-whisper")
                return None
        return self._model

    def _get_vad_speech_chunks(
        self,
        norm_audio: np.ndarray,
        threshold: float = 0.40,
        min_speech_duration_ms: int = 250,
        min_silence_duration_ms: int = 800,
        speech_pad_ms: int = 250,
    ) -> List[Dict[str, int]]:
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        opts = VadOptions(
            threshold=threshold,
            min_speech_duration_ms=min_speech_duration_ms,
            min_silence_duration_ms=min_silence_duration_ms,
            speech_pad_ms=speech_pad_ms,
        )
        return get_speech_timestamps(norm_audio, opts, sampling_rate=TARGET_STT_SAMPLE_RATE)

    def _transcribe_isolated_turns(
        self,
        model,
        norm_audio: np.ndarray,
        channel_idx: int,
        label: str,
        language: Optional[str],
        beam: int,
        prompt: str,
        cancel_event: Optional[object],
    ) -> List[TranscriptSegment]:
        """
        Opción 1 (aislamiento de turnos VAD):
        Detecta intervalos de voz con Silero VAD, agrupa solo pausas cortas (<= 1.5s) y
        transcribe cada turno de forma independiente sumando su offset temporal exacto.
        Evita el bug de concatenación de faster-whisper donde silencios largos eliminados
        arrastran timestamps varios minutos hacia atrás.
        """
        speech_chunks = self._get_vad_speech_chunks(norm_audio, threshold=0.40)

        # Si el Canal 0 (Micrófono) no detectó voz con 0.40 pero hay señal, reintentar con umbral más sensible
        if channel_idx == 0 and not speech_chunks and float(np.max(np.abs(norm_audio))) > 0.01:
            print(f"[STT] Reintentando Silero VAD con umbral sensible (0.25) en canal {channel_idx} ({label})...")
            speech_chunks = self._get_vad_speech_chunks(
                norm_audio,
                threshold=0.25,
                min_speech_duration_ms=200,
                min_silence_duration_ms=800,
                speech_pad_ms=250,
            )

        turns = _merge_vad_chunks(
            speech_chunks,
            sample_rate=TARGET_STT_SAMPLE_RATE,
            max_gap_sec=1.5,
            max_turn_sec=28.0,
        )
        print(
            f"[STT] Canal {channel_idx} ({label}): {len(speech_chunks)} bloques VAD -> "
            f"{len(turns)} turnos independientes."
        )

        ch_segments: List[TranscriptSegment] = []
        for start_sample, end_sample in turns:
            if cancel_event and getattr(cancel_event, "is_set", lambda: False)():
                print(f"[STT] Cancelación recibida durante canal {channel_idx}.")
                return ch_segments

            turn_audio = np.ascontiguousarray(norm_audio[start_sample:end_sample], dtype=np.float32)
            if len(turn_audio) < int(0.15 * TARGET_STT_SAMPLE_RATE):
                continue

            offset_sec = start_sample / float(TARGET_STT_SAMPLE_RATE)
            turn_end_sec = end_sample / float(TARGET_STT_SAMPLE_RATE)

            segments_gen, _ = model.transcribe(
                turn_audio,
                language=language,
                beam_size=beam,
                vad_filter=False,
                initial_prompt=prompt,
                condition_on_previous_text=False,
            )
            for s in segments_gen:
                if cancel_event and getattr(cancel_event, "is_set", lambda: False)():
                    print(f"[STT] Cancelación recibida durante canal {channel_idx}.")
                    return ch_segments
                text = s.text.strip()
                if not text:
                    continue
                abs_start = max(offset_sec, min(turn_end_sec, offset_sec + float(s.start)))
                abs_end = max(abs_start, min(turn_end_sec, offset_sec + float(s.end)))
                ch_segments.append(
                    TranscriptSegment(
                        speaker_channel=channel_idx,
                        speaker_label=label,
                        start_sec=round(abs_start, 2),
                        end_sec=round(abs_end, 2),
                        text=text,
                    )
                )

        return ch_segments

    def transcribe(
        self,
        audio_path: str,
        meeting_type: MeetingType,
        language: Optional[str] = "es",
        cancel_event: Optional[object] = None,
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
                    text="[Aviso: Instale faster-whisper con 'pip install faster-whisper' para transcripción automática en CPU].",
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
        turn_isolation = getattr(config, "stt_vad_turn_isolation", True)
        # Parámetros legacy para rollback vía config.yaml (vad_turn_isolation: false)
        legacy_vad_params = dict(threshold=0.25, min_silence_duration_ms=1200, speech_pad_ms=400) if vad else None

        def _prepare_channel(channel_data: np.ndarray) -> np.ndarray:
            if sample_rate != TARGET_STT_SAMPLE_RATE:
                print(f"[STT] Resampleando canal de {sample_rate}Hz -> {TARGET_STT_SAMPLE_RATE}Hz...")
                return _resample_to_16k(channel_data, sample_rate, TARGET_STT_SAMPLE_RATE)
            return np.ascontiguousarray(channel_data, dtype=np.float32)

        def _transcribe_stream(
            channel_data_16k: np.ndarray,
            channel_idx: int,
            label: str,
        ) -> List[TranscriptSegment]:
            norm_audio = _normalize_speech(channel_data_16k)
            max_amp = float(np.max(np.abs(norm_audio))) if len(norm_audio) > 0 else 0.0

            if max_amp < 0.003:
                print(f"[STT] Canal {channel_idx} ({label}) silencioso (amplitud máxima {max_amp:.5f}). Omitiendo.")
                return []

            ch_segments: List[TranscriptSegment] = []
            mode_label = "isolated-vad-turns" if (vad and turn_isolation) else f"legacy-vad={vad}"
            print(
                f"[STT] Transcribiendo canal {channel_idx} ({label}) "
                f"[beam={beam}, mode={mode_label}, amp={max_amp:.3f}]..."
            )

            try:
                if vad and turn_isolation:
                    ch_segments = self._transcribe_isolated_turns(
                        model=model,
                        norm_audio=norm_audio,
                        channel_idx=channel_idx,
                        label=label,
                        language=language,
                        beam=beam,
                        prompt=prompt,
                        cancel_event=cancel_event,
                    )
                else:
                    segments_gen, _ = model.transcribe(
                        norm_audio,
                        language=language,
                        beam_size=beam,
                        vad_filter=vad,
                        vad_parameters=legacy_vad_params,
                        initial_prompt=prompt,
                        condition_on_previous_text=False,
                    )
                    for s in segments_gen:
                        if cancel_event and getattr(cancel_event, "is_set", lambda: False)():
                            print(f"[STT] Cancelación recibida durante canal {channel_idx}.")
                            return ch_segments
                        if s.text.strip():
                            ch_segments.append(
                                TranscriptSegment(
                                    speaker_channel=channel_idx,
                                    speaker_label=label,
                                    start_sec=round(s.start, 2),
                                    end_sec=round(s.end, 2),
                                    text=s.text.strip(),
                                )
                            )
            except Exception as e_tx:
                print(f"[STT] Error en pasada inicial canal {channel_idx}: {e_tx}")

            # Respaldo de seguridad para Canal 0 (Tú / Micrófono):
            # Si el filtro VAD fue demasiado estricto y devolvió 0 segmentos pero había audio claro
            if channel_idx == 0 and len(ch_segments) == 0 and max_amp > 0.01:
                print(
                    f"[STT] ⚠️ VAD descartó canal de micrófono ({label}). "
                    f"Reintentando decodificación directa Whisper sin VAD..."
                )
                try:
                    segments_gen, _ = model.transcribe(
                        norm_audio,
                        language=language,
                        beam_size=beam,
                        vad_filter=False,
                        initial_prompt=prompt,
                        condition_on_previous_text=False,
                    )
                    for s in segments_gen:
                        if cancel_event and getattr(cancel_event, "is_set", lambda: False)():
                            return ch_segments
                        if s.text.strip():
                            ch_segments.append(
                                TranscriptSegment(
                                    speaker_channel=channel_idx,
                                    speaker_label=label,
                                    start_sec=round(s.start, 2),
                                    end_sec=round(s.end, 2),
                                    text=s.text.strip(),
                                )
                            )
                    print(f"[STT] ✅ Respaldo sin VAD rescató {len(ch_segments)} segmentos del micrófono.")
                except Exception as e_fb:
                    print(f"[STT] Error en pasada de respaldo sin VAD canal 0: {e_fb}")

            return ch_segments

        if n_channels >= 2 and meeting_type == MeetingType.VIRTUAL:
            ch_mic_16k = _prepare_channel(audio_data[:, 0])
            ch_sys_16k = _prepare_channel(audio_data[:, 1])

            mic_segs = _transcribe_stream(ch_mic_16k, 0, "Tú (Micrófono)")
            if cancel_event and getattr(cancel_event, "is_set", lambda: False)():
                return mic_segs

            sys_segs = _transcribe_stream(ch_sys_16k, 1, "Interlocutor (Llamada)")
            segments = mic_segs + sys_segs
            segments = _filter_cross_channel_echo(segments, ch_mic_16k, ch_sys_16k, TARGET_STT_SAMPLE_RATE)
            segments.sort(key=lambda s: (s.start_sec, s.end_sec))
        else:
            mono_raw = audio_data[:, 0] if audio_data.ndim > 1 else audio_data
            mono_16k = _prepare_channel(mono_raw)
            segments = _transcribe_stream(mono_16k, 0, "Orador")

        print(f"[STT] Transcripción completada: {len(segments)} segmentos detectados en total.")
        return segments
