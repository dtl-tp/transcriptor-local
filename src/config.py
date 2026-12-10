from pathlib import Path
from typing import Any, Dict, Optional
import os
import yaml

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT_DIR / "config.yaml"


class AppConfig:
    def __init__(self, raw: Dict[str, Any]):
        self.raw = raw
        self.app_name = raw.get("app", {}).get("name", "Transcriptor")
        self.host = raw.get("app", {}).get("host", "127.0.0.1")
        self.port = raw.get("app", {}).get("port", 8765)
        self.auto_open_browser = raw.get("app", {}).get("auto_open_browser", True)

        # Audio
        audio_cfg = raw.get("audio", {})
        self.sample_rate = audio_cfg.get("sample_rate", 16000)
        self.mic_device = audio_cfg.get("mic_device", None)
        self.speaker_loopback_device = audio_cfg.get("speaker_loopback_device", None)
        self.chunk_duration_sec = audio_cfg.get("chunk_duration_sec", 1.0)

        # STT
        stt_cfg = raw.get("stt", {})
        self.stt_engine = stt_cfg.get("engine", "faster-whisper")
        self.stt_model_size = stt_cfg.get("model_size", "base")
        self.stt_device = stt_cfg.get("device", "cpu")
        self.stt_compute_type = stt_cfg.get("compute_type", "int8")
        self.stt_beam_size = stt_cfg.get("beam_size", 5)
        self.stt_vad_filter = stt_cfg.get("vad_filter", True)
        self.stt_vad_turn_isolation = stt_cfg.get("vad_turn_isolation", True)
        self.stt_default_language = stt_cfg.get("default_language", "es")

        # LLM
        llm_cfg = raw.get("llm", {})
        self.llm_engine = llm_cfg.get("engine", "ollama")
        self.llm_provider = self.llm_engine
        self.llm_endpoint = llm_cfg.get("endpoint", "http://127.0.0.1:11434")
        self.llm_model = llm_cfg.get("model", "qwen2.5:1.5b")
        self.llm_temperature = llm_cfg.get("temperature", 0.2)
        self.app_host = self.host
        self.app_port = self.port

        # Storage paths
        storage_cfg = raw.get("storage", {})
        self.base_dir = ROOT_DIR
        env_data_dir = os.environ.get("TRANSCRIPTOR_DATA_DIR", "").strip()
        if env_data_dir:
            data_root = Path(env_data_dir).expanduser().resolve()
            self.db_path = data_root / Path(storage_cfg.get("db_path", "data/transcriptor.db")).name
            self.audio_dir = data_root / Path(storage_cfg.get("audio_dir", "data/audio")).name
            self.transcripts_dir = data_root / Path(storage_cfg.get("transcripts_dir", "data/transcripts")).name
            self.minutes_dir = data_root / Path(storage_cfg.get("minutes_dir", "data/minutes")).name
        else:
            self.db_path = ROOT_DIR / storage_cfg.get("db_path", "data/transcriptor.db")
            self.audio_dir = ROOT_DIR / storage_cfg.get("audio_dir", "data/audio")
            self.transcripts_dir = ROOT_DIR / storage_cfg.get("transcripts_dir", "data/transcripts")
            self.minutes_dir = ROOT_DIR / storage_cfg.get("minutes_dir", "data/minutes")

        # Ensure directories exist
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.transcripts_dir.mkdir(parents=True, exist_ok=True)
        self.minutes_dir.mkdir(parents=True, exist_ok=True)


def load_config() -> AppConfig:
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    else:
        data = {}
    return AppConfig(data)


config = load_config()
