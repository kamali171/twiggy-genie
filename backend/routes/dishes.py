"""Dish search and personalized recommendations routes."""

from __future__ import annotations

import json
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.database import get_db
from backend.models import Dish, User, UserRepeatFood
from backend.schemas import DishDetailOut, DishOut
from backend.services import commerce_service as cs
from backend.services.auth_service import get_current_user
from backend.services.dish_enrichment_service import (
    DESCRIPTION_SOURCE_LABELS,
    extract_portion_variant,
    parse_dish_ingredients,
)

router = APIRouter(prefix="/api", tags=["Dishes & Recommendations"])


def _parse_csv_list(val: str | None) -> list[str]:
    if not val:
        return []
    return [x.strip() for x in val.split(",") if x.strip()]


@router.get("/dishes", response_model=list[DishOut])
def search_dishes(
    q: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    restaurant_id: str | None = None,
    diet: str | None = None,
    jain_friendly: bool | None = None,
    exclude_allergens: str | None = None,
    strict_allergen_safe: bool = False,
    min_price: float | None = Query(default=None, ge=0),
    max_price: float | None = Query(default=None, gt=0),
    exact_price: float | None = Query(default=None, gt=0),
    max_prep_minutes: int | None = Query(default=None, gt=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta: int | None = Query(default=None, gt=0),
    only_open: bool = False,
    limit: int = Query(default=24, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    excl = _parse_csv_list(exclude_allergens)
    if not excl and exclude_allergens is None:
        try:
            excl = json.loads(current_user.allergens_json or "[]")
        except Exception:
            excl = []
    return cs.search_dishes(
        db=db,
        query=q,
        city=city,
        cuisine=cuisine,
        restaurant_id=restaurant_id,
        diet=diet,
        jain_friendly=jain_friendly,
        exclude_allergens=excl,
        strict_allergen_safe=strict_allergen_safe,
        min_price=min_price,
        max_price=max_price,
        exact_price=exact_price,
        max_prep_minutes=max_prep_minutes,
        min_rating=min_rating,
        min_spice=min_spice,
        max_spice=max_spice,
        max_eta=max_eta,
        only_open=only_open,
        limit=limit,
        offset=offset,
        user_lat=current_user.lat,
        user_lng=current_user.lng,
    )


@router.get("/recommendations")
def recommendations(
    q: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    diet: str | None = None,
    exclude_allergens: str | None = None,
    max_price: float | None = Query(default=None, gt=0),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta: int | None = Query(default=None, gt=0),
    strict_allergen_safe: bool = False,
    limit: int = Query(default=8, ge=1, le=30),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return cs.get_recommendations(
        db=db,
        user=current_user,
        query=q,
        city=city,
        cuisine=cuisine,
        diet=diet,
        exclude_allergens=_parse_csv_list(exclude_allergens),
        max_price=max_price,
        min_spice=min_spice,
        max_spice=max_spice,
        max_eta=max_eta,
        strict_allergen_safe=strict_allergen_safe,
        limit=limit,
    )


@router.get("/dishes/{dish_id}", response_model=DishDetailOut)
def get_dish_details(
    dish_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return full real catalog details for a single dish (never invents missing fields)."""
    clean_id = dish_id.strip().upper()
    dish = db.scalar(
        select(Dish).options(joinedload(Dish.restaurant)).where(Dish.id == clean_id)
    )
    if not dish:
        raise HTTPException(status_code=404, detail=f"Dish '{clean_id}' not found.")

    try:
        user_allergens = json.loads(current_user.allergens_json or "[]")
    except Exception:
        user_allergens = []

    rest = dish.restaurant
    data = cs._dish_dict(dish, rest, user_allergens, current_user.lat, current_user.lng)

    # Source-backed portion/variant ONLY from DB column or literal parenthetical tags in dish.name
    portion_info = dish.portion_variant or extract_portion_variant(dish.name)
    ingredients = parse_dish_ingredients(dish.ingredients_json)
    desc = (dish.description or "").strip() or None
    desc_source = dish.description_source if desc else None
    desc_source_label = DESCRIPTION_SOURCE_LABELS.get(desc_source, desc_source) if desc_source else None

    is_saved = bool(
        db.scalar(
            select(UserRepeatFood.id).where(
                UserRepeatFood.user_id == current_user.id,
                UserRepeatFood.dish_id == dish.id,
            )
        )
    )

    rest_data = cs._restaurant_dict(rest, current_user.lat, current_user.lng) if rest else None
    return {
        **data,
        # Honest nulls when absent in the source dataset — UI renders "Not provided by restaurant"
        "description": desc,
        "description_source": desc_source,
        "description_source_label": desc_source_label,
        "ingredients": ingredients,
        "serving_size": (dish.serving_size or "").strip() or None,
        "portion_info": portion_info,
        "category": (dish.category or "").strip() or None,
        "restaurant": rest_data,
        "is_repeat_saved": is_saved,
    }
