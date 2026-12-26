"""Repeat Foods API routes — persistent, authenticated, user-isolated saved dishes."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.database import get_db
from backend.models import Dish, Restaurant, User, UserRepeatFood, UserRepeatFoodCategory
from backend.schemas import (
    RepeatFoodAddToCartRequest,
    RepeatFoodCreateRequest,
    RepeatFoodOut,
    RepeatFoodSaveResponse,
)
from backend.services import commerce_service as cs
from backend.services.auth_service import get_current_user
from backend.services.image_service import get_dish_image_url
from backend.services.safety import (
    check_allergen_safety,
    estimate_delivery_eta,
    extract_restaurant_cross_contact,
    matches_diet,
    normalize_allergens,
    sanitize_untrusted_text,
)

router = APIRouter(prefix="/api/repeat-foods", tags=["Repeat Foods"])

VALID_MEAL_CATEGORIES = ("morning", "afternoon", "evening", "night", "sweet")


class FavouriteToggleRequest(BaseModel):
    is_favourite: bool | None = None


class CategoriesUpdateRequest(BaseModel):
    categories: list[Literal["morning", "afternoon", "evening", "night", "sweet"]] = Field(default_factory=list)


def _load_repeat_row(db: Session, user_id: str, dish_id: str) -> UserRepeatFood | None:
    clean_id = dish_id.strip().upper()
    return db.scalars(
        select(UserRepeatFood)
        .options(
            joinedload(UserRepeatFood.dish).joinedload(Dish.restaurant),
            joinedload(UserRepeatFood.restaurant),
            joinedload(UserRepeatFood.categories),
        )
        .where(
            UserRepeatFood.user_id == user_id,
            UserRepeatFood.dish_id == clean_id,
        )
    ).unique().first()


def _serialize_repeat_food(row: UserRepeatFood, user: User) -> dict:
    d = row.dish
    r = row.restaurant or (d.restaurant if d else None)
    user_allergens = normalize_allergens(json.loads(user.allergens_json or "[]"))
    dish_allergens = json.loads(d.allergens_json or "[]") if d else []
    clean_desc = sanitize_untrusted_text(r.description)[0] if r else ""
    r_cc = extract_restaurant_cross_contact(clean_desc) if r else None

    safety = check_allergen_safety(
        dish_allergens,
        d.allergen_status if d else "unknown",
        user_allergens,
        d.name if d else "",
        restaurant_cross_contact=r_cc,
    )

    current_price = round(float(d.price), 2) if d else round(float(row.saved_price), 2)
    saved_price = round(float(row.saved_price), 2)
    price_diff = round(current_price - saved_price, 2)
    price_changed = abs(price_diff) >= 0.01

    available = bool(d and r and r.is_open)
    unavailable_reason = None
    if not d:
        unavailable_reason = "This dish is no longer available on the menu."
    elif not r or not r.is_open:
        unavailable_reason = f"{r.name if r else 'Restaurant'} is currently closed and not accepting orders."
    elif not matches_diet(d.veg_type, d.jain_friendly, user.diet):
        unavailable_reason = f"Does not match your current '{user.diet}' dietary preference."

    eta = None
    if d and r:
        eta, _ = estimate_delivery_eta(d.prep_minutes, r.lat, r.lng, user.lat, user.lng, r.city)

    cat_order = {c: i for i, c in enumerate(VALID_MEAL_CATEGORIES)}
    cats = sorted(
        {c.category for c in (row.categories or []) if c.category in cat_order},
        key=lambda x: cat_order[x],
    )

    return {
        "id": row.id,
        "dish_id": row.dish_id,
        "restaurant_id": row.restaurant_id,
        "name": d.name if d else row.dish_id,
        "restaurant_name": r.name if r else row.restaurant_id,
        "restaurant_city": r.city if r else "",
        "restaurant_cuisine": r.cuisine if r else "",
        "restaurant_rating": float(r.rating) if r else None,
        "restaurant_is_open": bool(r.is_open) if r else False,
        "veg_type": d.veg_type if d else "veg",
        "jain_friendly": bool(d.jain_friendly) if d else False,
        "spice_level": int(d.spice_level) if d else 0,
        "allergens": dish_allergens,
        "allergen_status": d.allergen_status if d else "unknown",
        "prep_minutes": int(d.prep_minutes) if d else 0,
        "rating": float(d.rating) if d else 0.0,
        "eta_minutes": eta,
        "image_url": get_dish_image_url(row.dish_id, d.name if d else None),
        "saved_price": saved_price,
        "price": current_price,
        "price_changed": price_changed,
        "price_diff": price_diff,
        "available": available,
        "unavailable_reason": unavailable_reason,
        "safety_status": safety["status"],
        "safety_label": safety["label"],
        "safety_blocked": bool(safety.get("blocked")),
        "safety_warning": safety["warning"],
        "cross_contact_status": safety["cross_contact_status"],
        "cross_contact_label": safety["cross_contact_label"],
        "cross_contact_info": safety["cross_contact_info"],
        "is_favourite": bool(getattr(row, "is_favourite", False)),
        "categories": cats,
        "is_uncategorized": len(cats) == 0,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


@router.get("/categories/summary")
def repeat_food_category_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(UserRepeatFood)
        .options(
            joinedload(UserRepeatFood.dish).joinedload(Dish.restaurant),
            joinedload(UserRepeatFood.restaurant),
            joinedload(UserRepeatFood.categories),
        )
        .where(UserRepeatFood.user_id == current_user.id)
    ).unique().all()

    counts = {
        "all": len(rows),
        "veg": 0,
        "nonveg": 0,
        "sweet": 0,
        "favourites": 0,
        "morning": 0,
        "afternoon": 0,
        "evening": 0,
        "night": 0,
        "uncategorized": 0,
    }
    for row in rows:
        veg_type = row.dish.veg_type if row.dish else None
        if veg_type == "veg":
            counts["veg"] += 1
        elif veg_type == "nonveg":
            counts["nonveg"] += 1
        if getattr(row, "is_favourite", False):
            counts["favourites"] += 1
        cats = {c.category for c in (row.categories or []) if c.category in VALID_MEAL_CATEGORIES}
        rest = row.restaurant or (row.dish.restaurant if row.dish else None)
        is_dessert = bool(rest and (rest.cuisine or "").strip().lower() == "desserts")
        if is_dessert or "sweet" in cats:
            counts["sweet"] += 1
        manual_meal_cats = cats - {"sweet"}
        if not manual_meal_cats and not is_dessert and "sweet" not in cats:
            counts["uncategorized"] += 1
        for c in manual_meal_cats:
            counts[c] += 1
    return {"counts": counts, "total_saved": len(rows)}


@router.get("", response_model=list[RepeatFoodOut])
def list_repeat_foods(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(UserRepeatFood)
        .options(
            joinedload(UserRepeatFood.dish).joinedload(Dish.restaurant),
            joinedload(UserRepeatFood.restaurant),
            joinedload(UserRepeatFood.categories),
        )
        .where(UserRepeatFood.user_id == current_user.id)
        .order_by(UserRepeatFood.updated_at.desc(), UserRepeatFood.created_at.desc())
    ).unique().all()
    return [_serialize_repeat_food(row, current_user) for row in rows]


@router.put("/{dish_id}/favourite", response_model=RepeatFoodOut)
def toggle_repeat_food_favourite(
    dish_id: str,
    payload: FavouriteToggleRequest = FavouriteToggleRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _load_repeat_row(db, current_user.id, dish_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Dish '{dish_id}' is not in your Repeat Foods list.")
    if payload.is_favourite is None:
        row.is_favourite = not bool(row.is_favourite)
    else:
        row.is_favourite = bool(payload.is_favourite)
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    refreshed = _load_repeat_row(db, current_user.id, dish_id)
    return _serialize_repeat_food(refreshed, current_user)


@router.put("/{dish_id}/categories", response_model=RepeatFoodOut)
def set_repeat_food_categories(
    dish_id: str,
    payload: CategoriesUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _load_repeat_row(db, current_user.id, dish_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Dish '{dish_id}' is not in your Repeat Foods list.")
    desired = {c for c in payload.categories if c in VALID_MEAL_CATEGORIES}
    existing_map = {c.category: c for c in list(row.categories or [])}

    for cat_key, cat_obj in existing_map.items():
        if cat_key not in desired:
            db.delete(cat_obj)
    for cat_key in desired:
        if cat_key not in existing_map:
            db.add(UserRepeatFoodCategory(id=str(uuid.uuid4()), repeat_food_id=row.id, category=cat_key))
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row, ["categories"])
    return _serialize_repeat_food(row, current_user)


@router.post("/{dish_id}/categories/{category}", response_model=RepeatFoodOut)
def add_repeat_food_category(
    dish_id: str,
    category: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cat = category.strip().lower()
    if cat not in VALID_MEAL_CATEGORIES:
        raise HTTPException(status_code=400, detail=f"Invalid category '{category}'. Use: {', '.join(VALID_MEAL_CATEGORIES)}.")
    row = _load_repeat_row(db, current_user.id, dish_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Dish '{dish_id}' is not in your Repeat Foods list.")
    existing = {c.category for c in (row.categories or [])}
    if cat not in existing:
        db.add(UserRepeatFoodCategory(id=str(uuid.uuid4()), repeat_food_id=row.id, category=cat))
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(row, ["categories"])
    return _serialize_repeat_food(row, current_user)


@router.delete("/{dish_id}/categories/{category}", response_model=RepeatFoodOut)
def remove_repeat_food_category(
    dish_id: str,
    category: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cat = category.strip().lower()
    row = _load_repeat_row(db, current_user.id, dish_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Dish '{dish_id}' is not in your Repeat Foods list.")
    for c in list(row.categories or []):
        if c.category == cat:
            db.delete(c)
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row, ["categories"])
    return _serialize_repeat_food(row, current_user)


@router.post("", response_model=RepeatFoodSaveResponse, status_code=status.HTTP_201_CREATED)
def save_repeat_food(
    payload: RepeatFoodCreateRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    clean_dish_id = payload.dish_id.strip().upper()
    dish = db.scalar(
        select(Dish).options(joinedload(Dish.restaurant)).where(Dish.id == clean_dish_id)
    )
    if not dish:
        raise HTTPException(status_code=404, detail=f"Dish '{clean_dish_id}' not found.")

    existing = db.scalars(
        select(UserRepeatFood)
        .options(
            joinedload(UserRepeatFood.dish).joinedload(Dish.restaurant),
            joinedload(UserRepeatFood.restaurant),
            joinedload(UserRepeatFood.categories),
        )
        .where(
            UserRepeatFood.user_id == current_user.id,
            UserRepeatFood.dish_id == dish.id,
        )
    ).unique().first()
    if existing:
        existing.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(existing)
        response.status_code = status.HTTP_200_OK
        return {
            "ok": True,
            "already_saved": True,
            "item": _serialize_repeat_food(existing, current_user),
        }

    row = UserRepeatFood(
        id=str(uuid.uuid4()),
        user_id=current_user.id,
        dish_id=dish.id,
        restaurant_id=dish.restaurant_id,
        saved_price=round(float(dish.price), 2),
    )
    db.add(row)
    db.commit()
    loaded = db.scalars(
        select(UserRepeatFood)
        .options(
            joinedload(UserRepeatFood.dish).joinedload(Dish.restaurant),
            joinedload(UserRepeatFood.restaurant),
            joinedload(UserRepeatFood.categories),
        )
        .where(UserRepeatFood.id == row.id)
    ).unique().first()
    return {
        "ok": True,
        "already_saved": False,
        "item": _serialize_repeat_food(loaded, current_user),
    }


@router.delete("/{dish_id}")
def delete_repeat_food(
    dish_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    clean_id = dish_id.strip().upper()
    row = db.scalar(
        select(UserRepeatFood).where(
            UserRepeatFood.user_id == current_user.id,
            UserRepeatFood.dish_id == clean_id,
        )
    )
    if not row:
        raise HTTPException(status_code=404, detail=f"Dish '{clean_id}' is not in your Repeat Foods list.")
    db.delete(row)
    db.commit()
    return {"ok": True, "dish_id": clean_id, "removed": True}


@router.post("/{dish_id}/add-to-cart")
def repeat_food_add_to_cart(
    dish_id: str,
    payload: RepeatFoodAddToCartRequest = RepeatFoodAddToCartRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Safely re-check latest dish, restaurant availability, price, diet & allergens, then add to cart.

    Never places an order directly — explicit confirmation remains mandatory.
    """
    clean_id = dish_id.strip().upper()
    saved = db.scalar(
        select(UserRepeatFood).where(
            UserRepeatFood.user_id == current_user.id,
            UserRepeatFood.dish_id == clean_id,
        )
    )
    dish = db.scalar(
        select(Dish).options(joinedload(Dish.restaurant)).where(Dish.id == clean_id)
    )
    if not dish:
        raise HTTPException(
            status_code=404,
            detail=f"Dish '{clean_id}' is no longer available in the catalog.",
        )

    old_price = round(float(saved.saved_price), 2) if saved else round(float(dish.price), 2)
    current_price = round(float(dish.price), 2)
    price_diff = round(current_price - old_price, 2)
    price_changed = abs(price_diff) >= 0.01

    try:
        # Reuses central commerce_service guardrails: open status, diet, allergen conflict & unknown blocking!
        cart = cs.manage_cart(
            db=db,
            user=current_user,
            action="add",
            dish_id=dish.id,
            quantity=payload.quantity,
            replace_cart=payload.replace_cart,
        )
    except cs.CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return {
        "ok": True,
        "dish_id": dish.id,
        "dish_name": dish.name,
        "saved_price": old_price,
        "current_price": current_price,
        "price_changed": price_changed,
        "price_diff": price_diff,
        "cart": cart,
    }
