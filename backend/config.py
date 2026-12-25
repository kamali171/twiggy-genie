"""Application configuration loaded safely from environment variables."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

APP_NAME = os.getenv("APP_NAME", "Twiggy Genie")
APP_VERSION = "1.0.0"
APP_ENV = os.getenv("APP_ENV", "development")

# Working dataset directory (NEVER point writes at twiggy_genie_v1/)
DATA_DIR = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data"))).resolve()
ORIGINAL_DATASET_DIR = (BASE_DIR / "twiggy_genie_v1").resolve()

# Database URL (defaults to SQLite inside data/)
_default_db = (DATA_DIR / "twiggy_genie.db").as_posix()
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{_default_db}")

# Server hosts & ports
BACKEND_HOST = os.getenv("BACKEND_HOST", "127.0.0.1")
BACKEND_PORT = int(os.getenv("BACKEND_PORT", "8080"))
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

# LLM Configuration (optional - falls back to deterministic LangGraph NLP engine)
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "auto").lower()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()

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
