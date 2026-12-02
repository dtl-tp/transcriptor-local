"""
Transcriptor Local - Punto de Entrada Principal
Ejecuta el servidor FastAPI local y abre la interfaz de usuario en el navegador predeterminado.
"""
import sys
import os
import time
import webbrowser
import threading
from pathlib import Path
import io

# Asegurar que el directorio raíz está en sys.path
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

# Configuración de logs garantizada tanto en consola como en archivo data/transcriptor_service.log
_env_data_dir = os.environ.get("TRANSCRIPTOR_DATA_DIR", "").strip()
log_dir = Path(_env_data_dir).expanduser().resolve() if _env_data_dir else (BASE_DIR / "data")
log_dir.mkdir(parents=True, exist_ok=True)
log_file_path = log_dir / "transcriptor_service.log"

try:
    _log_file = open(log_file_path, "a", encoding="utf-8", buffering=1)
except Exception:
    _log_file = None


class StreamTee:
    """Escribe tanto en la consola (si existe) como en el log de diagnóstico persistente."""
    def __init__(self, original_stream, file_stream):
        self.original = original_stream
        self.file = file_stream

    def write(self, data):
        if self.original:
            try:
                self.original.write(data)
            except Exception:
                pass
        if self.file:
            try:
                self.file.write(data)
            except Exception:
                pass

    def flush(self):
        if self.original and hasattr(self.original, "flush"):
            try:
                self.original.flush()
            except Exception:
                pass
        if self.file and hasattr(self.file, "flush"):
            try:
                self.file.flush()
            except Exception:
                pass

    def isatty(self):
        return False


sys.stdout = StreamTee(sys.stdout, _log_file)
sys.stderr = StreamTee(sys.stderr, _log_file)

import uvicorn
from src.config import config


def check_environment():
    """Valida la presencia de carpetas y configuración inicial."""
    print("=" * 65)
    print("  [TRANSCRIPTOR LOCAL] SISTEMA DE ACTAS Y TRANSCRIPCION")
    print("  100% Privado | Zero-Cloud | Whisper INT8 + Ollama")
    print("=" * 65)
    print(f"[*] Directorio Base:               {BASE_DIR}")
    print(f"[*] Carpeta Transcripciones (.txt): {config.transcripts_dir}")
    print(f"[*] Carpeta Actas (.md):           {config.minutes_dir}")
    print(f"[*] Modelo STT:                     faster-whisper '{config.stt_model_size}' (INT8 CPU)")
    print(f"[*] Motor LLM:                      {config.llm_provider} ({config.llm_model})")
    print(f"[*] Servidor Web:                   http://{config.app_host}:{config.app_port}")
    print("-" * 65)


def wait_for_server_and_open_browser(host: str, port: int, url: str, timeout: float = 25.0):
    """Espera activamente a que el puerto del servidor responda antes de abrir el navegador."""
    import socket

    def _wait_and_open():
        start_time = time.time()
        connected = False
        while time.time() - start_time < timeout:
            try:
                with socket.create_connection((host, port), timeout=0.5):
                    connected = True
                    break
            except (OSError, ConnectionRefusedError):
                time.sleep(0.3)

        if connected:
            print(f"\n[OK] Servidor activo en {url}. Abriendo navegador...", flush=True)
            opened = False
            if sys.platform == "win32":
                try:
                    os.startfile(url)
                    opened = True
                except Exception as e:
                    print(f"[!] Error con os.startfile: {e}", flush=True)
            if not opened:
                try:
                    webbrowser.open(url)
                except Exception as e:
                    print(f"[!] Error con webbrowser: {e}", flush=True)
        else:
            print(f"\n[!] El servidor tardó más de {timeout}s en responder.", flush=True)
            print(f"    Por favor abrí manualmente tu navegador en: {url}", flush=True)

    thread = threading.Thread(target=_wait_and_open, daemon=True)
    thread.start()


def main():
    check_environment()
    
    server_url = f"http://{config.app_host}:{config.app_port}"
    print(f"\n[+] Iniciando servidor en {server_url} ...")
    print("[+] Presioná Ctrl + C en esta terminal para detener la aplicación.\n")

    # Esperar activamente al servidor y abrir navegador
    wait_for_server_and_open_browser(config.app_host, config.app_port, server_url)

    # Iniciar Uvicorn
    uvicorn.run(
        "src.presentation.app:app",
        host=config.app_host,
        port=config.app_port,
        reload=False,
        log_level="info"
    )


if __name__ == "__main__":
    main()
