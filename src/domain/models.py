from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional
import datetime
import uuid


class MeetingType(str, Enum):
    VIRTUAL = "virtual"       # Teams, Zoom, Google Meet (Mic + Loopback de altavoces)
    IN_PERSON = "in_person"   # Reunión presencial (Solo Micrófono local)


class MeetingStatus(str, Enum):
    RECORDING = "recording"
    RECORDED = "recorded"
    QUEUED = "queued"
    TRANSCRIBING = "transcribing"
    TRANSCRIBED = "transcribed"
    SYNTHESIZING = "synthesizing"
    COMPLETED = "completed"
    ERROR = "error"


@dataclass
class TranscriptSegment:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    meeting_id: str = ""
    speaker_channel: int = 0      # 0 = Micrófono Local ("Tú"), 1 = Audio del Sistema ("Interlocutor")
    speaker_label: str = "Tú"
    start_sec: float = 0.0
    end_sec: float = 0.0
    text: str = ""

    @property
    def formatted_timestamp(self) -> str:
        total_seconds = int(self.start_sec)
        hours = total_seconds // 3600
        minutes = (total_seconds % 3600) // 60
        seconds = total_seconds % 60
        if hours > 0:
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"


@dataclass
class MeetingMinutes:
    executive_summary: List[str] = field(default_factory=list)
    key_decisions: List[str] = field(default_factory=list)
    action_items: List[str] = field(default_factory=list) # e.g. "- [ ] [Nombre]: Tarea"
    topics_discussed: List[str] = field(default_factory=list)
    raw_markdown: str = ""


@dataclass
class Meeting:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    title: str = "Nueva Reunión"
    meeting_type: MeetingType = MeetingType.VIRTUAL
    status: MeetingStatus = MeetingStatus.RECORDING
    started_at: datetime.datetime = field(default_factory=datetime.datetime.now)
    ended_at: Optional[datetime.datetime] = None
    duration_seconds: int = 0
    audio_file_path: Optional[str] = None
    scratchpad_notes: str = ""                # Apuntes manuales rápidos tomados por el usuario
    minutes: Optional[MeetingMinutes] = None  # Acta estructurada
    segments: List[TranscriptSegment] = field(default_factory=list) # Transcripción palabra por palabra
    is_favorite: bool = False

    @property
    def full_verbatim_transcript(self) -> str:
        """Devuelve el documento íntegro de la transcripción con oradores y tiempos."""
        if not self.segments:
            return "Transcripción no disponible o sin segmentos de audio detectados."
        
        lines = []
        for s in self.segments:
            lines.append(f"[{s.formatted_timestamp}] {s.speaker_label}: {s.text}")
        return "\n\n".join(lines)

    @property
    def full_markdown_transcript(self) -> str:
        """Genera un documento Markdown estructurado de la transcripción con oradores y tiempos."""
        if not self.segments:
            return f"# Transcripción: {self.title}\n\n*Transcripción no disponible o sin segmentos de audio detectados.*"

        mins = self.duration_seconds // 60
        secs = self.duration_seconds % 60
        dur_str = f"{mins}m {secs}s" if mins > 0 else f"{secs}s"
        date_str = self.started_at.strftime('%Y-%m-%d %H:%M') if self.started_at else ""

        lines = [
            f"# Transcripción: {self.title}",
            "",
            f"- **Fecha:** {date_str}",
            f"- **Duración:** {dur_str}",
            f"- **Tipo de reunión:** {self.meeting_type.value}",
            f"- **Total de intervenciones:** {len(self.segments)}",
            "",
            "---",
            "",
            "## Registro Cronológico por Orador",
            ""
        ]

        for s in self.segments:
            lines.append(f"> `[{s.formatted_timestamp}]` **{s.speaker_label}**\n>\n> {s.text}\n")

        return "\n".join(lines)
