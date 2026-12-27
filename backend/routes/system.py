"""Health, metadata, and dataset statistics routes."""

from __future__ import annotations

from functools import lru_cache

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config import APP_NAME, APP_VERSION, GEMINI_API_KEY, GROQ_API_KEY, LLM_PROVIDER, MCP_HOST, MCP_PORT
from backend.database import get_db
from backend.models import Dish, Restaurant
from backend.services.dataset_loader import load_raw_dataset, validate_dataset
from backend.services.safety import CITY_COORDS

router = APIRouter(prefix="/api", tags=["System"])


@lru_cache(maxsize=1)
def _cached_dataset_report() -> dict:
    """Cache validation of immutable catalog JSON files once per process."""
    restaurants, dishes, intents = load_raw_dataset()
    report = validate_dataset(restaurants, dishes, intents)
    return {
        "valid": report["valid"],
        "warnings": report["warnings"],
        "stats": report["stats"],
        "cities": sorted(CITY_COORDS.keys()),
        "cuisines": sorted(report["stats"]["cuisines"].keys()),
    }


@router.get("/health")
def health(db: Session = Depends(get_db)):
    row = db.execute(
        select(
            select(func.count(Restaurant.id)).scalar_subquery(),
            select(func.count(Dish.id)).scalar_subquery(),
        )
    ).one()
    rest_count, dish_count = int(row[0] or 0), int(row[1] or 0)
    llm_configured = bool(GEMINI_API_KEY or GROQ_API_KEY)
    return {
        "status": "ok",
        "app": APP_NAME,
        "version": APP_VERSION,
        "restaurants_loaded": rest_count,
        "dishes_loaded": dish_count,
        "mcp_endpoint": f"http://{MCP_HOST}:{MCP_PORT}/mcp",
        "llm_provider": LLM_PROVIDER,
        "llm_api_key_configured": llm_configured,
    }


@router.get("/dataset/stats")
def dataset_stats(db: Session = Depends(get_db)):
    base = _cached_dataset_report()
    row = db.execute(
        select(
            select(func.count(Restaurant.id)).scalar_subquery(),
            select(func.count(Dish.id)).scalar_subquery(),
        )
    ).one()
    db_rest, db_dish = int(row[0] or 0), int(row[1] or 0)
    return {
        **base,
        "db_counts": {"restaurants": db_rest, "dishes": db_dish},
    }
