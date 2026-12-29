"""Application configuration classes driven by environment variables."""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from dotenv import load_dotenv
from sqlalchemy.pool import NullPool

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
IS_VERCEL = bool(os.getenv("VERCEL"))


def _resolve_database_uri() -> str:
    raw = (
        os.getenv("DATABASE_URL")
        or os.getenv("POSTGRES_URL")
        or os.getenv("STORAGE_POSTGRES_URL")
        or os.getenv("POSTGRES_URL_NON_POOLING")
        or ""
    ).strip()
    if raw:
        if raw.startswith("postgres://"):
            raw = raw.replace("postgres://", "postgresql+psycopg2://", 1)
        elif raw.startswith("postgresql://"):
            raw = raw.replace("postgresql://", "postgresql+psycopg2://", 1)
        if raw.startswith("postgresql+psycopg2://"):
            parsed = urlparse(raw)
            filtered_q = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True) if k not in {"pgbouncer", "supa"}]
            if ("supabase.co" in raw or "supabase.com" in raw) and not any(k == "sslmode" for k, _ in filtered_q):
                filtered_q.append(("sslmode", "require"))
            raw = urlunparse(parsed._replace(query=urlencode(filtered_q)))
        return raw
    if IS_VERCEL:
        return "sqlite:////tmp/agritech.db"
    return f"sqlite:///{(BASE_DIR / 'instance' / 'agritech.db').as_posix()}"


def _resolve_engine_options(db_uri: str) -> dict:
    if IS_VERCEL and db_uri.startswith("postgresql"):
        # Serverless functions should not hold idle QueuePool sockets against Supabase pooler limits.
        return {"poolclass": NullPool, "pool_pre_ping": True}
    return {"pool_pre_ping": True}


class Config:
    """Base configuration shared across all environments."""

    APP_NAME = "AgriTech"
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-insecure-change-in-production")

    SQLALCHEMY_DATABASE_URI = _resolve_database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = _resolve_engine_options(SQLALCHEMY_DATABASE_URI)

    # Upload & AI inference limits
    MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "8"))
    MAX_CONTENT_LENGTH = MAX_UPLOAD_MB * 1024 * 1024
    UPLOAD_FOLDER = "/tmp/uploads" if IS_VERCEL else str(BASE_DIR / "uploads")
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}

    YOLO_MODEL_PATH = os.getenv("YOLO_MODEL_PATH", "")
    YOLO_CLASS_MAP_PATH = os.getenv("YOLO_CLASS_MAP_PATH", "")
    YOLO_REMOTE_URL = os.getenv("YOLO_REMOTE_URL", "").strip()
    YOLO_REMOTE_TOKEN = os.getenv("YOLO_REMOTE_TOKEN", "").strip()
    YOLO_CONFIDENCE_THRESHOLD = float(os.getenv("YOLO_CONFIDENCE_THRESHOLD", "0.55"))
    YOLO_UNCERTAIN_THRESHOLD = float(os.getenv("YOLO_UNCERTAIN_THRESHOLD", "0.35"))

    # External adapters
    WEATHER_PROVIDER = os.getenv("WEATHER_PROVIDER", "open_meteo")
    WEATHER_CACHE_TTL_MINUTES = int(os.getenv("WEATHER_CACHE_TTL_MINUTES", "30"))
    OPENWEATHER_API_KEY = os.getenv("OPENWEATHER_API_KEY", "")

    MANDI_PROVIDER = os.getenv("MANDI_PROVIDER", "agmarknet")
    MANDI_API_KEY = os.getenv("MANDI_API_KEY", "")
    MANDI_CACHE_TTL_MINUTES = int(os.getenv("MANDI_CACHE_TTL_MINUTES", "360"))

    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

    # Session & cookie hardening
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)

    # CSRF & Rate limiting
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")

    # Localization & Themes
    SUPPORTED_LANGUAGES = ("en", "hi", "gu")
    DEFAULT_LANGUAGE = "en"
    SUPPORTED_THEMES = ("light", "dark")
    DEFAULT_THEME = "light"
    DEFAULT_PAGE_SIZE = 10


class DevelopmentConfig(Config):
    """Local development defaults."""

    DEBUG = True


class TestingConfig(Config):
    """Isolated automated test configuration."""

    TESTING = True
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_ENGINE_OPTIONS = {}


class ProductionConfig(Config):
    """Production defaults enforcing strict session cookie security."""

    DEBUG = False
    SESSION_COOKIE_SECURE = True


CONFIG_BY_NAME = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}

