"""Restaurant discovery, details, and menu routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import User
from backend.schemas import MenuResponse, RestaurantOut
from backend.services import commerce_service as cs
from backend.services.auth_service import get_current_user

router = APIRouter(prefix="/api/restaurants", tags=["Restaurants"])


def _parse_csv_list(val: str | None) -> list[str]:
    if not val:
        return []
    return [x.strip() for x in val.split(",") if x.strip()]


@router.get("", response_model=list[RestaurantOut])
def list_restaurants(
    q: str | None = Query(default=None, description="Search by name, cuisine, city, or ID"),
    city: str | None = None,
    cuisine: str | None = None,
    only_open: bool = False,
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_price_band: int | None = Query(default=None, ge=1, le=4),
    diet: str | None = None,
    exclude_allergens: str | None = Query(default=None, description="Comma-separated allergens"),
    limit: int = Query(default=30, ge=1, le=120),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return cs.search_restaurants(
        db=db,
        query=q,
        city=city,
        cuisine=cuisine,
        only_open=only_open,
        min_rating=min_rating,
        max_price_band=max_price_band,
        diet=diet,
        exclude_allergens=_parse_csv_list(exclude_allergens),
        limit=limit,
        user_lat=current_user.lat,
        user_lng=current_user.lng,
    )


@router.get("/{restaurant_id}", response_model=RestaurantOut)
def restaurant_details(
    restaurant_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return cs.get_restaurant_details(db, restaurant_id, current_user.lat, current_user.lng)
    except cs.CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/{restaurant_id}/menu", response_model=MenuResponse)
def restaurant_menu(
    restaurant_id: str,
    q: str | None = None,
    diet: str | None = None,
    exclude_allergens: str | None = None,
    strict_allergen_safe: bool = False,
    max_price: float | None = Query(default=None, gt=0),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return cs.get_menu(
            db=db,
            restaurant_id=restaurant_id,
            diet=diet,
            exclude_allergens=_parse_csv_list(exclude_allergens),
            strict_allergen_safe=strict_allergen_safe,
            max_price=max_price,
            min_spice=min_spice,
            max_spice=max_spice,
            query=q,
            user_lat=current_user.lat,
            user_lng=current_user.lng,
        )
    except cs.CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
