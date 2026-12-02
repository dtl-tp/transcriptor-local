import sys
from typing import Optional
from ...domain.ports import AudioRecorderPort


def create_audio_recorder(platform: Optional[str] = None) -> AudioRecorderPort:
    """
    Selecciona e instancia el adaptador de captura de audio según el sistema operativo.
    Usa imports perezosos (lazy) para evitar cargar dependencias nativas de otra plataforma.
    """
    target = platform or sys.platform

    if target == "win32":
        from .wasapi_recorder import WASAPIAudioRecorder
        return WASAPIAudioRecorder()

    if target == "darwin":
        try:
            from .macos_recorder import MacOSAudioRecorder
        except ImportError as exc:
            raise NotImplementedError(
                "MacOSAudioRecorder aún no está disponible en esta versión (pendiente T3)."
            ) from exc
        return MacOSAudioRecorder()

    raise NotImplementedError(
        f"Plataforma de audio no soportada: '{target}'. Soportadas: 'win32', 'darwin'."
    )
