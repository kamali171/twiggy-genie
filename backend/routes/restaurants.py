"""Restaurant discovery, details, and menu routes with dynamic allergen evaluation."""

from __future__ import annotations

import json
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Dish, Restaurant, User
from backend.schemas import MenuResponse, RestaurantOut
from backend.services import commerce_service as cs
from backend.services.auth_service import get_current_user
from backend.services.safety import (
    build_allergen_notice,
    check_allergen_safety,
    extract_restaurant_cross_contact,
    normalize_allergens,
    sanitize_untrusted_text,
)

router = APIRouter(prefix="/api/restaurants", tags=["Restaurants"])


def _parse_csv_list(val: str | None) -> list[str]:
    if not val:
        return []
    return [x.strip() for x in val.split(",") if x.strip()]


def _get_user_allergens(user: User) -> list[str]:
    try:
        return normalize_allergens(json.loads(user.allergens_json or "[]"))
    except Exception:
        return []


def _attach_user_allergen_counts(
    restaurants: list[dict],
    db: Session,
    user_allergens: list[str],
) -> list[dict]:
    if not restaurants:
        return restaurants
    rest_ids = [r["id"] for r in restaurants]
    rows = db.execute(
        select(Dish.restaurant_id, Dish.name, Dish.allergens_json, Dish.allergen_status)
        .where(Dish.restaurant_id.in_(rest_ids))
    ).all()
    by_rest: dict[str, list[tuple[str, str, str]]] = {}
    for rid, d_name, d_alg, d_status in rows:
        by_rest.setdefault(rid, []).append((d_name, d_alg, d_status))
    for r in restaurants:
        r_cc = {
            "status": r.get("cross_contact_status", "unverified"),
            "label": r.get("cross_contact_label", "Cross-contact unverified"),
            "info": r.get("cross_contact_info"),
        }
        c_cnt = u_cnt = nc_cnt = 0
        for d_name, d_alg, d_status in by_rest.get(r["id"], []):
            try:
                parsed = json.loads(d_alg or "[]")
            except Exception:
                parsed = []
            check = check_allergen_safety(
                parsed,
                d_status,
                user_allergens,
                d_name,
                restaurant_cross_contact=r_cc,
            )
            if check["status"] == "conflict":
                c_cnt += 1
            elif check["status"] == "unknown":
                u_cnt += 1
            elif check["status"] == "no_listed_conflict":
                nc_cnt += 1
        r["allergen_conflict_count"] = c_cnt
        r["allergen_unknown_count"] = u_cnt
        r["allergen_no_conflict_count"] = nc_cnt
    return restaurants


@router.get("", response_model=list[RestaurantOut])
def list_restaurants(
    q: str | None = Query(default=None, description="Search by name, cuisine, city, or ID"),
    city: str | None = None,
    cuisine: str | None = None,
    only_open: bool = False,
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_price_band: int | None = Query(default=None, ge=1, le=4),
    min_price: float | None = Query(default=None, ge=0),
    max_price: float | None = Query(default=None, ge=0),
    max_distance_km: float | None = Query(default=None, gt=0),
    sort_by: str = Query(default="rating", pattern="^(rating|distance|eta)$"),
    diet: str | None = None,
    exclude_allergens: str | None = Query(default=None, description="Comma-separated allergens"),
    limit: int = Query(default=30, ge=1, le=120),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    excl = _parse_csv_list(exclude_allergens)
    user_allergens = _get_user_allergens(current_user)
    results = cs.search_restaurants(
        db=db,
        query=q,
        city=city,
        cuisine=cuisine,
        only_open=only_open,
        min_rating=min_rating,
        max_price_band=max_price_band,
        min_price=min_price,
        max_price=max_price,
        max_distance_km=max_distance_km,
        sort_by=sort_by,
        diet=diet,
        exclude_allergens=excl,
        user_allergens=user_allergens,
        limit=limit,
        offset=offset,
        user_lat=current_user.lat,
        user_lng=current_user.lng,
    )
    return results


@router.get("/{restaurant_id}", response_model=RestaurantOut)
def restaurant_details(
    restaurant_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        data = cs.get_restaurant_details(db, restaurant_id, current_user.lat, current_user.lng)
        user_allergens = _get_user_allergens(current_user)
        return _attach_user_allergen_counts([data], db, user_allergens)[0]
    except cs.CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/{restaurant_id}/menu", response_model=MenuResponse)
def restaurant_menu(
    restaurant_id: str,
    q: str | None = None,
    diet: str | None = None,
    exclude_allergens: str | None = None,
    strict_allergen_safe: bool = False,
    min_price: float | None = Query(default=None, ge=0),
    max_price: float | None = Query(default=None, gt=0),
    exact_price: float | None = Query(default=None, gt=0),
    max_prep_minutes: int | None = Query(default=None, gt=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        excl = _parse_csv_list(exclude_allergens)
        user_allergens = _get_user_allergens(current_user)
        effective_eval_allergens = normalize_allergens(excl + user_allergens)

        data = cs.get_menu(
            db=db,
            restaurant_id=restaurant_id,
            diet=diet,
            exclude_allergens=excl,
            strict_allergen_safe=strict_allergen_safe,
            min_price=min_price,
            max_price=max_price,
            exact_price=exact_price,
            max_prep_minutes=max_prep_minutes,
            min_rating=min_rating,
            min_spice=min_spice,
            max_spice=max_spice,
            query=q,
            user_lat=current_user.lat,
            user_lng=current_user.lng,
        )

        # Re-evaluate every visible dish against the customer's active allergen profile so
        # ALLERGEN CONFLICT / UNKNOWN / NO LISTED CONFLICT / RESTAURANT CROSS-CONTACT show accurately.
        if effective_eval_allergens:
            rest = db.get(Restaurant, restaurant_id.strip().upper())
            r_cc = extract_restaurant_cross_contact(sanitize_untrusted_text(rest.description)[0]) if rest else None
            updated_dishes = []
            for item in data["dishes"]:
                check = check_allergen_safety(
                    item.get("allergens") or [],
                    item.get("allergen_status") or "unknown",
                    effective_eval_allergens,
                    item.get("name") or "",
                    restaurant_cross_contact=r_cc,
                )
                item["safety_status"] = check["status"]
                item["safety_label"] = check["label"]
                item["safety_blocked"] = bool(check.get("blocked"))
                item["safety_warning"] = check["warning"]
                item["allergen_conflicts"] = check["conflicts"]
                item["cross_contact_status"] = check["cross_contact_status"]
                item["cross_contact_label"] = check["cross_contact_label"]
                item["cross_contact_info"] = check["cross_contact_info"]
                updated_dishes.append(item)
            data["dishes"] = updated_dishes
            data["allergen_notice"] = build_allergen_notice(effective_eval_allergens, updated_dishes, r_cc)
        return data
    except cs.CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
