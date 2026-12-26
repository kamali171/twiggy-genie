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
APP_ENV = os.getenv("APP_ENV", "development")

# Working dataset directory (NEVER point writes at twiggy_genie_v1/)
# Resolve relative paths against project root so execution works from either root or backend/.
_raw_data_dir = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data")))
DATA_DIR = (_raw_data_dir if _raw_data_dir.is_absolute() else (BASE_DIR / _raw_data_dir)).resolve()
ORIGINAL_DATASET_DIR = (BASE_DIR / "twiggy_genie_v1").resolve()

# Database URL (defaults to SQLite inside data/; normalizes postgres:// / postgresql:// for psycopg v3)
_default_db = (DATA_DIR / "twiggy_genie.db").as_posix()
_raw_db_url = os.getenv("DATABASE_URL", f"sqlite:///{_default_db}").strip()
if _raw_db_url.startswith("sqlite:///") and not _raw_db_url.startswith("sqlite:////"):
    _sqlite_rel = _raw_db_url[len("sqlite:///"):]
    _sqlite_path = Path(_sqlite_rel)
    if _sqlite_rel != ":memory:" and not _sqlite_path.is_absolute():
        DATABASE_URL = f"sqlite:///{(BASE_DIR / _sqlite_path).resolve().as_posix()}"
    else:
        DATABASE_URL = _raw_db_url
elif _raw_db_url.startswith("postgres://"):
    DATABASE_URL = "postgresql+psycopg://" + _raw_db_url[len("postgres://"):]
elif _raw_db_url.startswith("postgresql://"):
    DATABASE_URL = "postgresql+psycopg://" + _raw_db_url[len("postgresql://"):]
else:
    DATABASE_URL = _raw_db_url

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

# Default demo user credentials (for smooth local onboarding)
DEMO_USER_EMAIL = "demo@twiggygenie.ai"
DEMO_USER_NAME = "Aarav Nair"
DEMO_USER_PASSWORD = "TwiggyDemo!2026"
DEMO_USER_CITY = "Bengaluru"
