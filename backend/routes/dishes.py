"""Dish search and personalized recommendations routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import User
from backend.schemas import DishOut
from backend.services import commerce_service as cs
from backend.services.auth_service import get_current_user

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
    max_price: float | None = Query(default=None, gt=0),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta: int | None = Query(default=None, gt=0),
    only_open: bool = True,
    limit: int = Query(default=24, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return cs.search_dishes(
        db=db,
        query=q,
        city=city,
        cuisine=cuisine,
        restaurant_id=restaurant_id,
        diet=diet,
        jain_friendly=jain_friendly,
        exclude_allergens=_parse_csv_list(exclude_allergens),
        strict_allergen_safe=strict_allergen_safe,
        max_price=max_price,
        min_spice=min_spice,
        max_spice=max_spice,
        max_eta=max_eta,
        only_open=only_open,
        limit=limit,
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
