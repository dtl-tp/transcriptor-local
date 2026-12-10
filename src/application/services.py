import sys
import datetime
import threading
import queue
import time
from pathlib import Path
from typing import List, Optional, Tuple, Dict
import soundfile as sf

from ..domain.models import Meeting, MeetingMinutes, MeetingType, MeetingStatus, TranscriptSegment
from ..domain.ports import AudioRecorderPort, STTEnginePort, LLMEnginePort, MeetingRepositoryPort
from ..domain.minutes_templates import (
    extract_action_items_from_markdown,
    get_template_by_id,
    load_templates,
    save_custom_template,
)
from ..config import config


class MeetingService:
    def __init__(
        self,
        recorder: AudioRecorderPort,
        stt: STTEnginePort,
        llm: LLMEnginePort,
        repository: MeetingRepositoryPort
    ):
        self.recorder = recorder
        self.stt = stt
        self.llm = llm
        self.repo = repository
        self.active_meeting_id: Optional[str] = None

        # Control de procesamiento bajo demanda con soporte de cancelación cooperativa
        self._processing_threads: Dict[str, threading.Thread] = {}
        self._cancel_events: Dict[str, threading.Event] = {}
        self._lock = threading.Lock()

    def start_meeting(
        self,
        title: str,
        meeting_type: MeetingType,
        mic_device_id: Optional[str] = None,
        loopback_device_id: Optional[str] = None
    ) -> Meeting:
        # Recuperación inteligente de estados huérfanos o reuniones activas previas
        if self.active_meeting_id:
            if getattr(self.recorder, "is_recording", lambda: False)():
                print(f"[Service] Finalizando automáticamente grabación previa activa: {self.active_meeting_id}")
                try:
                    self.stop_meeting(self.active_meeting_id)
                except Exception as e:
                    print(f"[Service] Error al detener reunión previa: {e}")
            else:
                print(f"[Service] Limpiando identificador de reunión inactiva previa: {self.active_meeting_id}")
                self.active_meeting_id = None

        meeting = Meeting(
            title=title or f"Reunión {datetime.datetime.now().strftime('%d/%m/%Y %H:%M')}",
            meeting_type=meeting_type,
            status=MeetingStatus.RECORDING,
            started_at=datetime.datetime.now()
        )
        self.repo.save(meeting)
        self.active_meeting_id = meeting.id
        if hasattr(self.recorder, "start_recording"):
            self.recorder.start_recording(meeting.id, meeting_type)
        return meeting

    def update_scratchpad(self, meeting_id: str, notes: str) -> None:
        meeting = self.repo.get_by_id(meeting_id)
        if meeting:
            meeting.scratchpad_notes = notes
            self.repo.save(meeting)

    def stop_meeting(self, meeting_id: str) -> Meeting:
        """
        Detiene la captura de hardware de forma inmediata (<100ms).
        Guarda el archivo de audio con estado RECORDED (Grabada).
        El usuario tiene el control total para decidir cuándo procesar con IA.
        """
        meeting = self.repo.get_by_id(meeting_id)
        if not meeting:
            raise ValueError(f"Reunión no encontrada: {meeting_id}")

        # 1. Detener hardware de audio de inmediato
        audio_path, duration = self.recorder.stop_recording()
        meeting.ended_at = datetime.datetime.now()
        meeting.duration_seconds = duration
        meeting.audio_file_path = audio_path
        meeting.status = MeetingStatus.RECORDED
        self.repo.save(meeting)

        # Liberar estado para permitir nueva grabación sin bloqueo
        if self.active_meeting_id == meeting_id:
            self.active_meeting_id = None

        print(f"[Service] Reunión {meeting_id} detenida exitosamente ({duration}s). Estado: RECORDED (lista para procesar).")
        return meeting

    def stop_and_process_meeting(self, meeting_id: str) -> Meeting:
        """Alias retrocompatible: finaliza la grabación y la deja lista para procesar."""
        return self.stop_meeting(meeting_id)

    def process_meeting(self, meeting_id: str) -> Meeting:
        """
        Inicia el procesamiento (Whisper + LLM + Compresión) bajo demanda para una reunión.
        Se ejecuta en un hilo de fondo dedicado con bandera de cancelación cooperativa.
        """
        meeting = self.repo.get_by_id(meeting_id)
        if not meeting:
            raise ValueError(f"Reunión no encontrada: {meeting_id}")

        with self._lock:
            # Si ya se está procesando actualmente, retornar de inmediato
            existing_thread = self._processing_threads.get(meeting_id)
            if existing_thread and existing_thread.is_alive():
                print(f"[Service] La reunión {meeting_id} ya se encuentra en procesamiento.")
                return meeting

            # Actualizar estado inmediatamente en base de datos para sincronización instantánea con la UI
            meeting.status = MeetingStatus.TRANSCRIBING
            self.repo.save(meeting)

            cancel_event = threading.Event()
            self._cancel_events[meeting_id] = cancel_event

            thread = threading.Thread(
                target=self._run_meeting_pipeline,
                args=(meeting_id, cancel_event),
                name=f"ProcessMeeting-{meeting_id[:8]}",
                daemon=True
            )
            self._processing_threads[meeting_id] = thread
            thread.start()

        return meeting

    def _get_data_dir(self) -> Path:
        db_path = getattr(self.repo, "db_path", None)
        if db_path:
            return Path(db_path).parent
        return config.db_path.parent

    def cancel_processing(self, meeting_id: str) -> Meeting:
        """
        Cancela inmediatamente el procesamiento de una reunión en curso,
        liberando CPU y memoria al instante para el usuario.
        """
        meeting = self.repo.get_by_id(meeting_id)
        if not meeting:
            raise ValueError(f"Reunión no encontrada: {meeting_id}")

        with self._lock:
            cancel_event = self._cancel_events.get(meeting_id)
            if cancel_event:
                print(f"[Service] Enviando señal de cancelación para reunión {meeting_id}...")
                cancel_event.set()

        # Revertir estado a TRANSCRIBED si ya hay segmentos o RECORDED en caso contrario
        meeting.status = MeetingStatus.TRANSCRIBED if meeting.segments else MeetingStatus.RECORDED
        self.repo.save(meeting)
        print(f"[Service] Procesamiento cancelado para reunión {meeting_id}. Estado: {meeting.status.value}.")
        return meeting

    def save_client_minutes(
        self,
        meeting_id: str,
        raw_markdown: str,
        engine: str = "chrome-nano",
        template_id: str = "standard",
    ) -> Meeting:
        """
        Guarda el acta generada localmente en el navegador (Chrome Gemini Nano)
        y marca la reunión como COMPLETED.
        """
        meeting = self.repo.get_by_id(meeting_id)
        if not meeting:
            raise ValueError(f"Reunión no encontrada: {meeting_id}")

        clean_md = (raw_markdown or "").strip()
        if not clean_md:
            raise ValueError("El contenido del acta no puede estar vacío.")

        meeting.minutes = MeetingMinutes(
            executive_summary=[],
            key_decisions=[],
            action_items=extract_action_items_from_markdown(clean_md),
            topics_discussed=[],
            raw_markdown=clean_md,
        )
        meeting.status = MeetingStatus.COMPLETED
        self.repo.save(meeting)
        print(f"[Service] Acta guardada para reunión {meeting_id} (motor={engine}, plantilla={template_id}).")
        return meeting

    def synthesize_minutes_backend(
        self,
        meeting_id: str,
        engine: str = "ollama",
        template_id: str = "standard",
    ) -> Meeting:
        """
        Genera o regenera el acta en el backend usando Ollama o el respaldo extractivo determinista.
        """
        meeting = self.repo.get_by_id(meeting_id)
        if not meeting:
            raise ValueError(f"Reunión no encontrada: {meeting_id}")

        tpl = get_template_by_id(self._get_data_dir(), template_id)
        meeting.status = MeetingStatus.SYNTHESIZING
        self.repo.save(meeting)

        try:
            minutes = self.llm.synthesize_minutes(
                scratchpad_notes=meeting.scratchpad_notes,
                transcript_text=meeting.full_verbatim_transcript,
                template_name=template_id,
                custom_instructions=tpl["instructions"],
                force_fallback=(engine == "fallback"),
            )
            meeting.minutes = minutes
            meeting.status = MeetingStatus.COMPLETED
            self.repo.save(meeting)
            print(f"[Service] Acta sintetizada en backend para reunión {meeting_id} (motor={engine}, plantilla={template_id}).")
            return meeting
        except Exception:
            meeting.status = MeetingStatus.TRANSCRIBED if meeting.segments else MeetingStatus.ERROR
            self.repo.save(meeting)
            raise

    def get_minutes_templates(self) -> List[Dict]:
        """Retorna las 5 plantillas predefinidas seguidas de la plantilla personalizada."""
        return load_templates(self._get_data_dir())

    def update_custom_template(
        self,
        name: str,
        instructions: str,
        description: str = "Plantilla personalizada del usuario",
    ) -> Dict:
        """Persiste la plantilla personalizada en data_dir/minutes_templates.json."""
        return save_custom_template(
            data_dir=self._get_data_dir(),
            name=name,
            instructions=instructions,
            description=description,
        )

    def _run_meeting_pipeline(self, meeting_id: str, cancel_event: threading.Event) -> None:
        """
        Pipeline asíncrono bajo demanda (Paso 1 desacoplado):
        Whisper STT -> Compresión Opus -> TRANSCRIBED.
        Verifica cancel_event en cada etapa para responder al instante si el usuario cancela.
        """
        try:
            if sys.platform == "win32":
                try:
                    import ctypes
                    kernel32 = ctypes.windll.kernel32
                    kernel32.GetCurrentThread.restype = ctypes.c_void_p
                    kernel32.SetThreadPriority.argtypes = [ctypes.c_void_p, ctypes.c_int]
                    h = kernel32.GetCurrentThread()
                    kernel32.SetThreadPriority(h, -1) # THREAD_PRIORITY_BELOW_NORMAL
                except Exception as e:
                    print(f"[Worker] Aviso al configurar prioridad en Windows: {e}")

            meeting = self.repo.get_by_id(meeting_id)
            if not meeting:
                return

            audio_path = meeting.audio_file_path
            has_valid_audio = audio_path and Path(audio_path).exists() and Path(audio_path).stat().st_size > 44

            if cancel_event.is_set():
                meeting.status = MeetingStatus.TRANSCRIBED if meeting.segments else MeetingStatus.RECORDED
                self.repo.save(meeting)
                return

            # 1. Transcripción con Whisper local
            if has_valid_audio:
                meeting.status = MeetingStatus.TRANSCRIBING
                self.repo.save(meeting)
                print(f"[Worker] Transcribiendo con Whisper: {audio_path}...")
                segments = self.stt.transcribe(audio_path, meeting.meeting_type, cancel_event=cancel_event)

                if cancel_event.is_set():
                    print(f"[Worker] Cancelación completada tras transcripción: {meeting_id}")
                    meeting.status = MeetingStatus.TRANSCRIBED if meeting.segments else MeetingStatus.RECORDED
                    self.repo.save(meeting)
                    return

                meeting.segments = segments
                self.repo.save(meeting)
            else:
                print(f"[Worker] No se detectó audio válido para transcribir ({audio_path}).")
                meeting.segments = []

            if cancel_event.is_set():
                meeting.status = MeetingStatus.TRANSCRIBED if meeting.segments else MeetingStatus.RECORDED
                self.repo.save(meeting)
                return

            # 2. Compresión de audio WAV -> Opus (OGG) para reducir 90% de espacio en disco
            if has_valid_audio and Path(audio_path).suffix.lower() == ".wav":
                try:
                    compressed_path = self._compress_wav_to_opus(audio_path)
                    meeting.audio_file_path = compressed_path
                except Exception as e:
                    print(f"[Worker] Error comprimiendo audio a Opus: {e}")

            # 3. Finalización de transcripción (el acta se genera bajo demanda en Paso 2)
            meeting.status = MeetingStatus.TRANSCRIBED
            self.repo.save(meeting)
            print(f"[Worker] Transcripción de reunión {meeting_id} completada. Estado: TRANSCRIBED.")

        except Exception as e:
            print(f"[Worker] Error procesando reunión {meeting_id}: {e}")
            if not cancel_event.is_set():
                meeting.status = MeetingStatus.ERROR
                self.repo.save(meeting)
        finally:
            with self._lock:
                self._cancel_events.pop(meeting_id, None)
                self._processing_threads.pop(meeting_id, None)

    def _compress_wav_to_opus(self, wav_path: str) -> str:
        """
        Comprime el archivo WAV a Opus encapsulado en OGG.
        Reduce el tamaño de ~260 MB por hora a ~25-28 MB sin pérdida perceptible.
        Elimina el archivo WAV original tras verificar la compresión exitosa.
        """
        wav_p = Path(wav_path)
        if not wav_p.exists() or wav_p.stat().st_size <= 44:
            return wav_path

        ogg_p = wav_p.with_suffix(".ogg")
        data, sr = sf.read(str(wav_p))
        sf.write(str(ogg_p), data, sr, format="OGG", subtype="OPUS")

        if ogg_p.exists() and ogg_p.stat().st_size > 0:
            original_mb = wav_p.stat().st_size / (1024 * 1024)
            compressed_mb = ogg_p.stat().st_size / (1024 * 1024)
            savings = (1 - (compressed_mb / original_mb)) * 100 if original_mb > 0 else 0
            print(f"[Compressor] Audio optimizado: {original_mb:.1f}MB -> {compressed_mb:.1f}MB (-{savings:.0f}%)")
            try:
                wav_p.unlink()
            except Exception as err:
                print(f"[Compressor] Aviso al limpiar WAV temporal: {err}")
            return str(ogg_p)
        return wav_path

    # Gestión del Almacenamiento (Storage Management)
    def get_storage_stats(self) -> Dict:
        """Retorna estadísticas de espacio usado por grabaciones de audio."""
        audio_dir = config.audio_dir
        total_bytes = 0
        file_count = 0
        old_bytes_7d = 0
        old_count_7d = 0
        now_ts = time.time()
        seven_days_sec = 7 * 86400

        if audio_dir.exists():
            for p in audio_dir.glob("*.*"):
                if p.suffix.lower() in [".wav", ".ogg", ".opus", ".mp3"]:
                    sz = p.stat().st_size
                    total_bytes += sz
                    file_count += 1
                    if (now_ts - p.stat().st_mtime) > seven_days_sec:
                        old_bytes_7d += sz
                        old_count_7d += 1

        return {
            "total_audio_mb": round(total_bytes / (1024 * 1024), 2),
            "total_audio_files": file_count,
            "old_audio_7d_mb": round(old_bytes_7d / (1024 * 1024), 2),
            "old_audio_7d_count": old_count_7d
        }

    def cleanup_old_audios(self, days_threshold: int = 7) -> Dict:
        """
        Elimina archivos de audio de reuniones con más de N días de antigüedad.
        MANTIENE el 100% de las actas, notas y transcripciones palabra por palabra.
        """
        cutoff = datetime.datetime.now() - datetime.timedelta(days=days_threshold)
        meetings = self.repo.list_all()
        freed_bytes = 0
        deleted_count = 0

        for m in meetings:
            if m.started_at < cutoff and m.audio_file_path:
                p = Path(m.audio_file_path)
                if p.exists():
                    freed_bytes += p.stat().st_size
                    try:
                        p.unlink()
                    except Exception as e:
                        print(f"[Storage] Error borrando {p}: {e}")
                m.audio_file_path = None
                self.repo.save(m)
                deleted_count += 1

        return {
            "freed_mb": round(freed_bytes / (1024 * 1024), 2),
            "deleted_count": deleted_count
        }

    def delete_meeting_audio(self, meeting_id: str) -> bool:
        """Elimina únicamente el archivo de audio de una reunión, conservando el texto."""
        m = self.repo.get_by_id(meeting_id)
        if not m or not m.audio_file_path:
            return False
        p = Path(m.audio_file_path)
        if p.exists():
            try:
                p.unlink()
            except Exception as e:
                print(f"[Storage] Error al borrar audio individual: {e}")
        m.audio_file_path = None
        self.repo.save(m)
        return True

    def get_available_devices(self) -> Dict:
        if hasattr(self.recorder, "get_available_devices"):
            return self.recorder.get_available_devices()
        return {"microphones": [], "speakers": []}

    def test_microphone_level(self, device_id: Optional[str] = None) -> float:
        if hasattr(self.recorder, "test_microphone_level"):
            return self.recorder.test_microphone_level(device_id)
        return 0.0

    def get_audio_levels(self) -> Dict[str, float]:
        return self.recorder.get_current_levels()

    def get_meeting(self, meeting_id: str) -> Optional[Meeting]:
        return self.repo.get_by_id(meeting_id)

    def list_meetings(self) -> List[Meeting]:
        return self.repo.list_all()

    def search_meetings(self, query: str) -> List[Meeting]:
        return self.repo.search(query)

    def delete_meeting(self, meeting_id: str) -> None:
        self.repo.delete(meeting_id)
