import asyncio
import os
import signal
import threading
import time
import unicodedata
from pathlib import Path
from fastapi import FastAPI, HTTPException, BackgroundTasks, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel
from typing import Optional, List

from ..config import config
from ..domain.models import MeetingType
from ..infrastructure.audio.wasapi_recorder import WASAPIAudioRecorder
from ..infrastructure.stt.whisper_adapter import FasterWhisperSTTAdapter
from ..infrastructure.llm.local_llm_adapter import LocalLLMAdapter
from ..infrastructure.storage.sqlite_repository import SQLiteMeetingRepository
from ..application.services import MeetingService


def _safe_header_filename(title: str, suffix: str) -> str:
    """Genera un nombre de archivo seguro y libre de caracteres no-ASCII para encabezados HTTP."""
    nfkd = unicodedata.normalize("NFKD", title)
    ascii_title = "".join(c for c in nfkd if not unicodedata.combining(c))
    clean = "".join(c for c in ascii_title if c.isalnum() or c in (" ", "-", "_")).strip() or "reunion"
    safe = clean.replace(" ", "_")
    return safe + suffix

app = FastAPI(title="Transcriptor Local", version="1.1.0")

# Inyección de dependencias
recorder = WASAPIAudioRecorder()
stt = FasterWhisperSTTAdapter()
llm = LocalLLMAdapter()
repo = SQLiteMeetingRepository()
service = MeetingService(recorder=recorder, stt=stt, llm=llm, repository=repo)

STATIC_DIR = Path(__file__).parent / "static"


# DTOs
class StartMeetingRequest(BaseModel):
    title: str = "Nueva Reunión"
    meeting_type: MeetingType = MeetingType.VIRTUAL


class ScratchpadUpdateRequest(BaseModel):
    notes: str


class SaveMinutesRequest(BaseModel):
    raw_markdown: str
    engine: str = "chrome-nano"
    template_id: str = "standard"


class SynthesizeMinutesRequest(BaseModel):
    engine: str = "ollama"
    template_id: str = "standard"


class CustomTemplateUpdateRequest(BaseModel):
    name: str = "Personalizada"
    instructions: str
    description: str = "Plantilla personalizada del usuario"


# Endpoints API
@app.get("/api/audio/devices")
def get_audio_devices():
    """Retorna los dispositivos de entrada (micrófono) y salida (loopback) disponibles."""
    return service.get_available_devices()


@app.get("/api/audio/test-mic")
def test_mic(device_id: Optional[str] = None):
    """Mide el nivel de entrada de un micrófono para prueba en vivo antes de grabar."""
    return {"level": service.test_microphone_level(device_id)}


@app.get("/api/audio/levels")
def get_audio_levels():
    return service.get_audio_levels()


@app.get("/api/meetings/active")
def get_active_meeting():
    return {
        "active_meeting_id": service.active_meeting_id,
        "is_recording": getattr(service.recorder, "is_recording", lambda: False)()
    }


@app.get("/api/meetings")
def list_meetings():
    meetings = service.list_meetings()
    return [
        {
            "id": m.id,
            "title": m.title,
            "meeting_type": m.meeting_type.value,
            "status": m.status.value,
            "started_at": m.started_at.strftime("%d/%m/%Y %H:%M"),
            "duration_seconds": m.duration_seconds,
            "is_favorite": m.is_favorite
        }
        for m in meetings
    ]


@app.get("/api/meetings/{meeting_id}")
def get_meeting(meeting_id: str):
    meeting = service.get_meeting(meeting_id)
    if not meeting:
        raise HTTPException(status_code=404, detail="Reunión no encontrada")

    return {
        "id": meeting.id,
        "title": meeting.title,
        "meeting_type": meeting.meeting_type.value,
        "status": meeting.status.value,
        "started_at": meeting.started_at.strftime("%d/%m/%Y %H:%M"),
        "duration_seconds": meeting.duration_seconds,
        "scratchpad_notes": meeting.scratchpad_notes,
        "minutes_markdown": meeting.minutes.raw_markdown if meeting.minutes else "",
        "action_items": meeting.minutes.action_items if meeting.minutes else [],
        "segments": [
            {
                "id": s.id,
                "speaker_channel": s.speaker_channel,
                "speaker_label": s.speaker_label,
                "timestamp": s.formatted_timestamp,
                "start_sec": s.start_sec,
                "end_sec": s.end_sec,
                "text": s.text
            }
            for s in meeting.segments
        ],
        "full_transcript": meeting.full_verbatim_transcript,
        "has_audio": bool(meeting.audio_file_path and Path(meeting.audio_file_path).exists())
    }


@app.get("/api/meetings/{meeting_id}/audio")
def stream_audio(meeting_id: str, download: bool = False):
    meeting = service.get_meeting(meeting_id)
    if not meeting or not meeting.audio_file_path:
        raise HTTPException(status_code=404, detail="Audio no disponible")
    p = Path(meeting.audio_file_path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="Archivo de audio no encontrado")
    media_type = "audio/ogg" if p.suffix.lower() in [".ogg", ".opus"] else "audio/wav"
    filename = _safe_header_filename(meeting.title, p.suffix)
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'} if download else None
    return FileResponse(p, media_type=media_type, headers=headers)


@app.get("/api/meetings/{meeting_id}/transcript/download")
def download_transcript(meeting_id: str, format: str = "md"):
    """Descarga el documento de la transcripción completa en formato Markdown o TXT."""
    meeting = service.get_meeting(meeting_id)
    if not meeting:
        raise HTTPException(status_code=404, detail="Reunión no encontrada")

    if format.lower() == "txt":
        content = f"REUNIÓN: {meeting.title}\nFECHA: {meeting.started_at.strftime('%Y-%m-%d %H:%M')}\n\n{meeting.full_verbatim_transcript}"
        filename = _safe_header_filename(meeting.title, "_transcripcion.txt")
        media_type = "text/plain; charset=utf-8"
    else:
        content = meeting.full_markdown_transcript
        filename = _safe_header_filename(meeting.title, "_transcripcion.md")
        media_type = "text/markdown; charset=utf-8"

    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


@app.get("/api/meetings/{meeting_id}/minutes/download")
def download_minutes(meeting_id: str):
    """Descarga el acta estructurada de la reunión en formato Markdown."""
    meeting = service.get_meeting(meeting_id)
    if not meeting or not meeting.minutes or not meeting.minutes.raw_markdown:
        raise HTTPException(status_code=404, detail="Acta no disponible")

    filename = _safe_header_filename(meeting.title, "_acta.md")
    content = f"# Acta de Reunión: {meeting.title}\n\n- **Fecha:** {meeting.started_at.strftime('%Y-%m-%d %H:%M')}\n- **Tipo:** {meeting.meeting_type.value}\n\n{meeting.minutes.raw_markdown}"
    return Response(
        content=content,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


@app.delete("/api/meetings/{meeting_id}/audio")
def delete_meeting_audio(meeting_id: str):
    """Elimina el archivo de audio para liberar espacio, conservando acta y notas."""
    success = service.delete_meeting_audio(meeting_id)
    if not success:
        raise HTTPException(status_code=404, detail="No se encontró archivo de audio para esta reunión")
    return {"status": "audio_deleted"}


@app.post("/api/meetings/start")
def start_meeting(req: StartMeetingRequest):
    try:
        meeting = service.start_meeting(
            title=req.title,
            meeting_type=req.meeting_type
        )
        return {"id": meeting.id, "title": meeting.title, "status": meeting.status.value}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/meetings/{meeting_id}/scratchpad")
def update_scratchpad(meeting_id: str, req: ScratchpadUpdateRequest):
    service.update_scratchpad(meeting_id, req.notes)
    return {"status": "ok"}


@app.post("/api/meetings/{meeting_id}/stop")
def stop_meeting(meeting_id: str):
    try:
        meeting = service.stop_meeting(meeting_id)
        return {
            "id": meeting.id,
            "status": meeting.status.value,
            "duration": meeting.duration_seconds
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/meetings/{meeting_id}/process")
def process_meeting(meeting_id: str):
    """Inicia la transcripción y generación de acta bajo demanda para una reunión."""
    try:
        meeting = service.process_meeting(meeting_id)
        return {
            "id": meeting.id,
            "status": meeting.status.value
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/meetings/{meeting_id}/cancel")
def cancel_processing(meeting_id: str):
    """Cancela inmediatamente el procesamiento en curso, liberando la CPU."""
    try:
        meeting = service.cancel_processing(meeting_id)
        return {
            "id": meeting.id,
            "status": meeting.status.value
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/meetings/{meeting_id}/minutes")
def save_meeting_minutes(meeting_id: str, req: SaveMinutesRequest):
    """Persiste el acta generada localmente en el cliente (por ejemplo, Chrome Gemini Nano)."""
    try:
        meeting = service.save_client_minutes(
            meeting_id=meeting_id,
            raw_markdown=req.raw_markdown,
            engine=req.engine,
            template_id=req.template_id,
        )
        return {
            "id": meeting.id,
            "status": meeting.status.value,
            "minutes_markdown": meeting.minutes.raw_markdown if meeting.minutes else "",
            "action_items": meeting.minutes.action_items if meeting.minutes else [],
        }
    except ValueError as e:
        status_code = 404 if "no encontrada" in str(e).lower() else 400
        raise HTTPException(status_code=status_code, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/meetings/{meeting_id}/synthesize")
def synthesize_meeting_minutes(meeting_id: str, req: SynthesizeMinutesRequest):
    """Genera o regenera el acta en el backend mediante Ollama o el respaldo extractivo."""
    try:
        meeting = service.synthesize_minutes_backend(
            meeting_id=meeting_id,
            engine=req.engine,
            template_id=req.template_id,
        )
        return {
            "id": meeting.id,
            "status": meeting.status.value,
            "minutes_markdown": meeting.minutes.raw_markdown if meeting.minutes else "",
            "action_items": meeting.minutes.action_items if meeting.minutes else [],
        }
    except ValueError as e:
        status_code = 404 if "no encontrada" in str(e).lower() else 400
        raise HTTPException(status_code=status_code, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/templates")
def get_templates():
    """Devuelve las 5 plantillas predefinidas más la plantilla personalizada."""
    return {"templates": service.get_minutes_templates()}


@app.put("/api/templates/custom")
def update_custom_template(req: CustomTemplateUpdateRequest):
    """Actualiza y persiste la plantilla personalizada del usuario."""
    try:
        updated = service.update_custom_template(
            name=req.name,
            instructions=req.instructions,
            description=req.description,
        )
        return {"template": updated}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/search")
def search_meetings(q: str = ""):
    results = service.search_meetings(q)
    return [
        {
            "id": m.id,
            "title": m.title,
            "meeting_type": m.meeting_type.value,
            "started_at": m.started_at.strftime("%d/%m/%Y %H:%M"),
            "duration_seconds": m.duration_seconds
        }
        for m in results
    ]


@app.delete("/api/meetings/{meeting_id}")
def delete_meeting(meeting_id: str):
    service.delete_meeting(meeting_id)
    return {"status": "deleted"}


# Gestión de Almacenamiento
@app.get("/api/storage")
def get_storage():
    return service.get_storage_stats()


@app.post("/api/storage/cleanup")
def cleanup_storage(days: int = Query(default=7, ge=1)):
    result = service.cleanup_old_audios(days_threshold=days)
    return result


# Diagnóstico y logs
@app.get("/api/system/logs")
def get_system_logs():
    log_file = config.db_path.parent / "transcriptor_service.log"
    if not log_file.exists():
        log_file = Path(__file__).resolve().parent.parent.parent / "data" / "transcriptor_service.log"
    if not log_file.exists():
        return {"lines": ["El archivo de log aún no contiene registros en: " + str(log_file)]}
    try:
        with open(log_file, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        return {"lines": [line.rstrip() for line in lines[-150:]]}
    except Exception as e:
        return {"lines": [f"Error leyendo archivo de log ({log_file}): {e}"]}


@app.post("/api/system/shutdown")
def shutdown_system():
    """Apagado limpio del servidor FastAPI para ejecución sin consola."""
    def _delayed_exit():
        time.sleep(0.5)
        os.kill(os.getpid(), signal.SIGTERM)

    threading.Thread(target=_delayed_exit, daemon=True).start()
    return {"status": "shutting_down", "message": "Servidor apagándose de forma segura"}


# Montar interfaz estática
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
