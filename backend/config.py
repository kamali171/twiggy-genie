"""Application configuration loaded safely from environment variables."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = Path(__file__).resolve().parent
# Load backend/.env first (if present), then project-root .env for any unset defaults.
load_dotenv(BACKEND_DIR / ".env", override=False)
load_dotenv(BASE_DIR / ".env", override=False)

APP_NAME = os.getenv("APP_NAME", "Twiggy Genie")
APP_VERSION = "1.0.0"
APP_ENV = os.getenv("APP_ENV", "development").strip()

# Working dataset directory (NEVER point writes at twiggy_genie_v1/)
# Resolve relative paths against project root so execution works from either root or backend/.
_raw_data_dir = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data")))
DATA_DIR = (_raw_data_dir if _raw_data_dir.is_absolute() else (BASE_DIR / _raw_data_dir)).resolve()
ORIGINAL_DATASET_DIR = (BASE_DIR / "twiggy_genie_v1").resolve()


def resolve_database_url(
    raw_url: str | None,
    app_env: str = "development",
    base_dir: Path = BASE_DIR,
    data_dir: Path = DATA_DIR,
) -> str:
    """Resolve and validate DATABASE_URL for production and local development.

    - In production (`APP_ENV=production`), DATABASE_URL is required, must NOT use SQLite,
      and must be a PostgreSQL URL normalized for psycopg v3 (`postgresql+psycopg://`).
    - In non-production environments (local development), a missing or empty DATABASE_URL
      defaults to the local SQLite database inside `data_dir`.
    """
    is_production = (app_env or "").strip().lower() == "production"
    cleaned = (raw_url or "").strip()

    if not cleaned:
        if is_production:
            raise RuntimeError(
                "Invalid production database configuration: DATABASE_URL is required when "
                "APP_ENV=production. Configure a Neon PostgreSQL URL; SQLite fallback is disabled."
            )
        default_db = (data_dir / "twiggy_genie.db").as_posix()
        return f"sqlite:///{default_db}"

    lower = cleaned.lower()
    if lower.startswith("sqlite:") or lower.startswith("sqlite+"):
        if is_production:
            raise RuntimeError(
                "Invalid production database configuration: SQLite DATABASE_URL is not allowed "
                "when APP_ENV=production. Configure a Neon PostgreSQL URL instead."
            )
        if cleaned.startswith("sqlite:///") and not cleaned.startswith("sqlite:////"):
            sqlite_rel = cleaned[len("sqlite:///"):]
            sqlite_path = Path(sqlite_rel)
            if sqlite_rel != ":memory:" and not sqlite_path.is_absolute():
                return f"sqlite:///{(base_dir / sqlite_path).resolve().as_posix()}"
        return cleaned

    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg://" + cleaned[len("postgres://"):]
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg://" + cleaned[len("postgresql://"):]
    if cleaned.startswith("postgresql+psycopg://"):
        return cleaned

    if is_production:
        raise RuntimeError(
            "Invalid production database configuration: DATABASE_URL must be a PostgreSQL URL "
            "(postgres://, postgresql://, or postgresql+psycopg://) when APP_ENV=production."
        )
    return cleaned


# Database URL (validated strictly in production; defaults to local SQLite only outside production)
DATABASE_URL = resolve_database_url(
    raw_url=os.getenv("DATABASE_URL"),
    app_env=APP_ENV,
    base_dir=BASE_DIR,
    data_dir=DATA_DIR,
)

# Server hosts & ports
BACKEND_HOST = os.getenv("BACKEND_HOST", "127.0.0.1")
BACKEND_PORT = int(os.getenv("BACKEND_PORT", "8000"))
MCP_HOST = os.getenv("MCP_HOST", "127.0.0.1")
MCP_PORT = int(os.getenv("MCP_PORT", "8001"))

# CORS
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000",
    ).split(",")
    if origin.strip()
]
CORS_ORIGIN_REGEX = os.getenv("CORS_ORIGIN_REGEX", "").strip() or None

# LLM Configuration (optional - falls back to deterministic LangGraph NLP engine)
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "auto").lower()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3-flash-preview").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b").strip()

# Commerce Pricing & Safety Rules
GST_RATE = float(os.getenv("GST_RATE", "0.05"))
BASE_DELIVERY_FEE = float(os.getenv("BASE_DELIVERY_FEE", "30.0"))
FREE_DELIVERY_THRESHOLD = float(os.getenv("FREE_DELIVERY_THRESHOLD", "500.0"))
HIGH_VALUE_ORDER_THRESHOLD = float(os.getenv("HIGH_VALUE_ORDER_THRESHOLD", "2000.0"))

# Public shared demo account credentials (evaluators & testers can explore safely without signing up)
PUBLIC_DEMO_ENABLED = os.getenv("PUBLIC_DEMO_ENABLED", "true").strip().lower() not in {"0", "false", "no", "off"}
DEMO_USER_EMAIL = os.getenv("DEMO_USER_EMAIL", "demo@twiggygenie.ai").strip().lower()
DEMO_USER_NAME = os.getenv("DEMO_USER_NAME", "Aarav Nair").strip()
DEMO_USER_PASSWORD = os.getenv("DEMO_USER_PASSWORD", "TwiggyDemo!2026")
DEMO_USER_CITY = os.getenv("DEMO_USER_CITY", "Bengaluru").strip()
