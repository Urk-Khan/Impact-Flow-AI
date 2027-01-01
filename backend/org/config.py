"""Environment-backed settings for the championship MVP."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent.parent


def _bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


class Settings:
    """Live settings read from the environment on each access."""

    @property
    def data_dir(self) -> Path:
        return Path(os.getenv("DATA_DIR", str(ROOT / "data"))).resolve()

    @property
    def library_dir(self) -> Path:
        return self.data_dir / "library"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "impactflow.db"

    @property
    def jobs_dir(self) -> Path:
        return self.data_dir / "jobs"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    @property
    def ai_provider(self) -> str:
        explicit = (os.getenv("AI_PROVIDER") or "").strip().lower()
        if explicit:
            return explicit
        if _bool("AI_MOCK", False):
            return "mock"
        if os.getenv("GEMINI_API_KEY", "").strip():
            return "gemini"
        if os.getenv("OPENAI_API_KEY", "").strip():
            return "openai"
        return "mock"

    @property
    def gemini_api_key(self) -> str:
        return os.getenv("GEMINI_API_KEY", "").strip()

    @property
    def openai_api_key(self) -> str:
        return os.getenv("OPENAI_API_KEY", "").strip()

    @property
    def cartesia_api_key(self) -> str:
        return os.getenv("CARTESIA_API_KEY", "").strip()

    @property
    def cartesia_voice_id(self) -> str:
        return os.getenv("CARTESIA_VOICE_ID", "").strip()

    @property
    def cartesia_model(self) -> str:
        return os.getenv("CARTESIA_MODEL", "sonic-3.6").strip()

    @property
    def gemini_model(self) -> str:
        return os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()

    @property
    def gemini_fallback_model(self) -> str:
        return os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.1-flash-lite").strip()

    @property
    def openai_model(self) -> str:
        return os.getenv("OPENAI_MODEL", "gpt-4.1-mini").strip()

    @property
    def gemini_tts_model(self) -> str:
        return os.getenv("GEMINI_TTS_MODEL", "gemini-3.8-flash-lite-tts").strip()

    @property
    def spend_cap_usd(self) -> float:
        return _float("AI_SPEND_CAP_USD", 10.0)

    @property
    def agent_max_steps(self) -> int:
        return _int("AGENT_MAX_STEPS", 16)

    @property
    def agent_timeout_sec(self) -> int:
        return _int("AGENT_TIMEOUT_SEC", 180)

    @property
    def max_output_tokens(self) -> int:
        return _int("AI_MAX_OUTPUT_TOKENS", 2048)

    @property
    def app_password(self) -> str:
        return os.getenv("APP_PASSWORD", "")

    @property
    def session_secret(self) -> str:
        return os.getenv("SESSION_SECRET", "") or os.getenv("APP_PASSWORD", "") or "dev-only-session-secret"

    @property
    def auth_enabled(self) -> bool:
        return bool(self.app_password)

    @property
    def generate_sample_library(self) -> bool:
        return _bool("GENERATE_SAMPLE_LIBRARY", True)

    @property
    def preanalyse_on_startup(self) -> bool:
        return _bool("PREANALYSE_ON_STARTUP", True)

    @property
    def max_upload_mb(self) -> int:
        return _int("MAX_UPLOAD_MB", 80)

    @property
    def live_upload_max_sec(self) -> float:
        return _float("LIVE_UPLOAD_MAX_SEC", 30.0)

    @property
    def min_free_disk_mb(self) -> int:
        return _int("MIN_FREE_DISK_MB", 500)

    @property
    def render_concurrency(self) -> int:
        return max(1, _int("RENDER_CONCURRENCY", 1))

    @property
    def skip_remotion(self) -> bool:
        return _bool("SKIP_REMOTION", False)

    @property
    def whisper_model(self) -> str:
        return os.getenv("WHISPER_MODEL", "tiny").strip() or "tiny"

    @property
    def cookie_secure(self) -> bool:
        return _bool("COOKIE_SECURE", False)

    @property
    def gemini_input_usd_per_m(self) -> float:
        return _float("GEMINI_INPUT_USD_PER_M", 0.30)

    @property
    def gemini_output_usd_per_m(self) -> float:
        return _float("GEMINI_OUTPUT_USD_PER_M", 2.50)

    @property
    def openai_input_usd_per_m(self) -> float:
        return _float("OPENAI_INPUT_USD_PER_M", 0.40)

    @property
    def openai_output_usd_per_m(self) -> float:
        return _float("OPENAI_OUTPUT_USD_PER_M", 1.60)


settings = Settings()
