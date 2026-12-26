"""Separate ID-keyed image mapping service for dishes and restaurants.

- Dishes: data/dish_images.json -> exact dish_id -> /images/dishes/{slug}.jpg
- Restaurants: data/restaurant_images.json -> exact restaurant_id -> /images/restaurants/{cuisine}.svg

Never reuses random dish photos as restaurant covers and never picks images by array index.
Keeps twiggy_genie_v1/, data/dishes.json, and data/restaurants.json completely untouched.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from backend.config import DATA_DIR

FALLBACK_DISH_IMAGE_URL = "/images/dishes/placeholder.svg"
FALLBACK_RESTAURANT_IMAGE_URL = "/images/restaurants/placeholder.svg"

_DISH_MAPPING_FILE = Path(DATA_DIR) / "dish_images.json"
_RESTAURANT_MAPPING_FILE = Path(DATA_DIR) / "restaurant_images.json"


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


@lru_cache(maxsize=1)
def load_image_mapping() -> dict[str, Any]:
    """Load and cache dish-ID image mappings once per process."""
    if not _DISH_MAPPING_FILE.exists():
        return {"by_dish_id": {}, "catalog": {}, "fallback_image": FALLBACK_DISH_IMAGE_URL}
    with open(_DISH_MAPPING_FILE, encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=1)
def load_restaurant_image_mapping() -> dict[str, Any]:
    """Load and cache dedicated restaurant-ID cover mappings once per process."""
    if not _RESTAURANT_MAPPING_FILE.exists():
        return {"by_restaurant_id": {}, "fallback_image": FALLBACK_RESTAURANT_IMAGE_URL}
    with open(_RESTAURANT_MAPPING_FILE, encoding="utf-8") as f:
        return json.load(f)


def get_dish_image_url(dish_id: str | None, dish_name: str | None = None) -> str:
    """Return the exact mapped dish image URL by dish ID (consistent across all views)."""
    data = load_image_mapping()
    by_id: dict[str, str] = data.get("by_dish_id") or {}
    if dish_id and dish_id in by_id:
        return by_id[dish_id]

    # Exact base-name fallback only if a new unmapped dish ID shares an exact catalog dish name
    if dish_name:
        base = re.sub(r"\s*\([^)]*\)\s*", "", dish_name).strip()
        catalog: dict[str, dict[str, Any]] = data.get("catalog") or {}
        if base in catalog and catalog[base].get("local_path"):
            return catalog[base]["local_path"]

    return data.get("fallback_image") or FALLBACK_DISH_IMAGE_URL


def get_restaurant_image_url(restaurant_id: str | None, cuisine: str | None = None) -> str:
    """Return the dedicated cover image URL mapped strictly by restaurant_id.

    Never borrows an individual dish photo as a restaurant cover.
    Falls back to a neutral restaurant placeholder if unmapped.
    """
    data = load_restaurant_image_mapping()
    by_rest: dict[str, str] = data.get("by_restaurant_id") or {}
    if restaurant_id and restaurant_id in by_rest:
        return by_rest[restaurant_id]

    return data.get("fallback_image") or FALLBACK_RESTAURANT_IMAGE_URL


def get_image_coverage_stats() -> dict[str, Any]:
    """Return summary stats for health checks and verification."""
    dish_data = load_image_mapping()
    rest_data = load_restaurant_image_mapping()
    return {
        "total_dishes": dish_data.get("total_dishes", 0),
        "mapped_dishes": len(dish_data.get("by_dish_id") or {}),
        "missing_dishes": dish_data.get("missing_dishes", 0),
        "mapped_restaurants": len(rest_data.get("by_restaurant_id") or {}),
        "unique_dish_images": len(dish_data.get("catalog") or {}),
        "fallback_dish_image": dish_data.get("fallback_image") or FALLBACK_DISH_IMAGE_URL,
        "fallback_restaurant_image": rest_data.get("fallback_image") or FALLBACK_RESTAURANT_IMAGE_URL,
    }
