from abc import ABC, abstractmethod
from typing import List, Optional, Tuple, Dict
from .models import Meeting, TranscriptSegment, MeetingMinutes, MeetingType


class AudioRecorderPort(ABC):
    @abstractmethod
    def start_recording(self, meeting_id: str, meeting_type: MeetingType) -> None:
        """Inicia la captura continua de audio en segundo plano."""
        pass

    @abstractmethod
    def stop_recording(self) -> Tuple[str, int]:
        """Detiene la grabación y devuelve (ruta_archivo_audio, duracion_segundos)."""
        pass

    @abstractmethod
    def get_current_levels(self) -> Dict[str, float]:
        """Devuelve niveles RMS actuales (0.0 a 1.0) para los vúmetros de la UI."""
        pass


class STTEnginePort(ABC):
    @abstractmethod
    def transcribe(
        self, 
        audio_path: str, 
        meeting_type: MeetingType,
        language: Optional[str] = "es",
        cancel_event: Optional[object] = None
    ) -> List[TranscriptSegment]:
        """Transcribe el archivo de audio local separando oradores por canal."""
        pass


class LLMEnginePort(ABC):
    @abstractmethod
    def synthesize_minutes(
        self,
        scratchpad_notes: str,
        transcript_text: str,
        template_name: str = "standard",
        custom_instructions: Optional[str] = None,
        force_fallback: bool = False,
    ) -> MeetingMinutes:
        """Combina las notas manuales con la transcripción íntegra para generar el acta."""
        pass


class MeetingRepositoryPort(ABC):
    @abstractmethod
    def save(self, meeting: Meeting) -> None:
        """Persiste o actualiza una reunión en base de datos local."""
        pass

    @abstractmethod
    def get_by_id(self, meeting_id: str) -> Optional[Meeting]:
        """Recupera una reunión completa con sus actas y transcripciones."""
        pass

    @abstractmethod
    def list_all(self, limit: int = 50) -> List[Meeting]:
        """Lista el historial de reuniones ordenadas cronológicamente."""
        pass

    @abstractmethod
    def search(self, query: str) -> List[Meeting]:
        """Busca texto completo en actas y transcripciones mediante FTS."""
        pass

    @abstractmethod
    def delete(self, meeting_id: str) -> None:
        """Elimina la reunión y sus archivos asociados."""
        pass
