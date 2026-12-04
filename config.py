"""Application configuration. All secrets come from environment variables (.env)."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY")
    INSTANCE_DIR = BASE_DIR / "instance"
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL") or f"sqlite:///{INSTANCE_DIR / 'aii.db'}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Uploads are stored outside /static so they are never publicly served.
    UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR") or INSTANCE_DIR / "uploads")
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_UPLOAD_MB", "10")) * 1024 * 1024
    ALLOWED_DATASET_EXTENSIONS = {"csv", "tsv"}

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", False)
    REMEMBER_COOKIE_HTTPONLY = True
    WTF_CSRF_TIME_LIMIT = None

    # LLM adapter (Google Gemini by default via GEMINI_API_KEY; optional OpenAI-compatible override).
    GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "").strip()
    LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip() or GEMINI_API_KEY
    LLM_MODEL = os.getenv("LLM_MODEL", "").strip() or GEMINI_MODEL or ("gemini-3.5-flash-lite" if LLM_API_KEY else "")
    _raw_api_base = os.getenv("LLM_API_BASE", "").strip().rstrip("/")
    if not _raw_api_base or (_raw_api_base == "https://api.openai.com/v1" and (
        GEMINI_API_KEY or LLM_API_KEY.startswith("AIza") or "gemini" in LLM_MODEL.lower()
    )):
        LLM_API_BASE = GEMINI_API_BASE
    else:
        LLM_API_BASE = _raw_api_base
    LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "60"))

    # Prompt optimizer (base paper). Path or HF id of a fine-tuned Flan-T5 checkpoint.
    PROMPT_OPTIMIZER_MODEL = os.getenv("PROMPT_OPTIMIZER_MODEL", "")

    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", True)


class TestingConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False
    GEMINI_API_KEY = ""
    GEMINI_MODEL = ""
    LLM_MODEL = ""
    LLM_API_KEY = ""
    PROMPT_OPTIMIZER_MODEL = ""


CONFIGS = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}
