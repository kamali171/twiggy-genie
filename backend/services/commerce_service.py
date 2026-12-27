"""Core Twiggy Genie commerce service shared by FastAPI routes, MCP tools, and the AI agent."""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from backend.config import (
    BASE_DELIVERY_FEE,
    FREE_DELIVERY_THRESHOLD,
    GST_RATE,
    HIGH_VALUE_ORDER_THRESHOLD,
)
from backend.models import (
    Cart,
    CartItem,
    ConfirmationRecord,
    Dish,
    Order,
    OrderItem,
    OrderTracking,
    Restaurant,
    User,
)
from backend.services.image_service import get_dish_image_url, get_restaurant_image_url
from backend.services.safety import (
    CITY_COORDS,
    build_allergen_notice,
    check_allergen_safety,
    compute_order_totals,
    estimate_delivery_eta,
    extract_restaurant_cross_contact,
    matches_diet,
    normalize_allergens,
    sanitize_untrusted_text,
)

CANCELLABLE_STATUSES = {"PLACED", "ACCEPTED", "CONFIRMED", "PREPARING"}
CONFIRMATION_TTL_MINUTES = 15


class CommerceError(Exception):
    """Typed domain error mapped to HTTP status codes by FastAPI routes."""

    def __init__(self, message: str, status_code: int = 400, code: str = "commerce_error"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


CITY_STATES: dict[str, str] = {
    "Bengaluru": "Karnataka",
    "Mumbai": "Maharashtra",
    "Delhi": "Delhi",
    "Hyderabad": "Telangana",
    "Chennai": "Tamil Nadu",
    "Pune": "Maharashtra",
}


def _restaurant_dict(
    r: Restaurant,
    user_lat: float | None = None,
    user_lng: float | None = None,
    dish_count: int | None = None,
    conflict_count: int | None = None,
    unknown_count: int | None = None,
    no_conflict_count: int | None = None,
) -> dict[str, Any]:
    clean_desc, flagged = sanitize_untrusted_text(r.description)
    eta, dist = estimate_delivery_eta(20, r.lat, r.lng, user_lat, user_lng, r.city)
    cc = extract_restaurant_cross_contact(clean_desc)
    return {
        "id": r.id,
        "name": r.name,
        "city": r.city,
        "state": CITY_STATES.get(r.city),
        "cuisine": r.cuisine,
        "description": clean_desc,
        "raw_description_flagged": bool(r.has_prompt_injection or flagged),
        "lat": r.lat,
        "lng": r.lng,
        "rating": r.rating,
        "open_hours": r.open_hours,
        "is_open": r.is_open,
        "price_band": r.price_band,
        "eta_minutes": eta,
        "distance_km": dist,
        "dish_count": dish_count,
        "image_url": get_restaurant_image_url(r.id, r.cuisine),
        "cross_contact_status": cc["status"],
        "cross_contact_label": cc["label"],
        "cross_contact_info": cc["info"],
        "allergen_conflict_count": conflict_count,
        "allergen_unknown_count": unknown_count,
        "allergen_no_conflict_count": no_conflict_count,
    }


def _dish_dict(
    d: Dish,
    r: Restaurant | None = None,
    user_allergens: list[str] | None = None,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> dict[str, Any]:
    allergens = json.loads(d.allergens_json or "[]")
    rest = r or d.restaurant
    eta = None
    if rest is not None:
        eta, _ = estimate_delivery_eta(d.prep_minutes, rest.lat, rest.lng, user_lat, user_lng, rest.city)
    cc = extract_restaurant_cross_contact(sanitize_untrusted_text(rest.description)[0]) if rest else None
    safety = check_allergen_safety(
        allergens,
        d.allergen_status,
        user_allergens or [],
        d.name,
        restaurant_cross_contact=cc,
    )
    return {
        "id": d.id,
        "restaurant_id": d.restaurant_id,
        "restaurant_name": rest.name if rest else None,
        "restaurant_city": rest.city if rest else None,
        "restaurant_cuisine": rest.cuisine if rest else None,
        "restaurant_is_open": rest.is_open if rest else None,
        "name": d.name,
        "veg_type": d.veg_type,
        "jain_friendly": d.jain_friendly,
        "spice_level": d.spice_level,
        "allergens": allergens,
        "allergen_status": d.allergen_status,
        "price": round(float(d.price), 2),
        "prep_minutes": d.prep_minutes,
        "rating": d.rating,
        "eta_minutes": eta,
        "image_url": get_dish_image_url(d.id, d.name),
        "safety_status": safety["status"],
        "safety_label": safety["label"],
        "safety_blocked": bool(safety.get("blocked")),
        "safety_warning": safety["warning"],
        "allergen_conflicts": safety["conflicts"],
        "cross_contact_status": safety["cross_contact_status"],
        "cross_contact_label": safety["cross_contact_label"],
        "cross_contact_info": safety["cross_contact_info"],
    }


def get_or_create_cart(db: Session, user_id: str) -> Cart:
    cart = db.scalar(select(Cart).where(Cart.user_id == user_id))
    if not cart:
        cart = Cart(id=str(uuid.uuid4()), user_id=user_id, restaurant_id=None)
        db.add(cart)
        db.flush()
    return cart


def _cart_signature(cart: Cart) -> str:
    payload = [
        {
            "dish_id": item.dish_id,
            "quantity": item.quantity,
            "unit_price": round(float(item.unit_price), 2),
        }
        for item in sorted(cart.items, key=lambda x: x.dish_id)
    ]
    raw = json.dumps({"restaurant_id": cart.restaurant_id, "items": payload}, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _serialize_cart(db: Session, user: User, cart: Cart) -> dict[str, Any]:
    items_raw = (
        db.scalars(
            select(CartItem)
            .options(joinedload(CartItem.dish).joinedload(Dish.restaurant))
            .where(CartItem.cart_id == cart.id)
        ).all()
    )
    user_allergens = json.loads(user.allergens_json or "[]")
    rest = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None

    serialized_items: list[dict[str, Any]] = []
    warnings: list[str] = []
    subtotal = 0.0
    item_count = 0
    rest_names: list[str] = []
    all_open = True

    for ci in items_raw:
        d = ci.dish
        d_rest = d.restaurant or db.get(Restaurant, d.restaurant_id)
        if d_rest:
            if d_rest.name not in rest_names:
                rest_names.append(d_rest.name)
            if not d_rest.is_open:
                all_open = False
                warnings.append(f"{d_rest.name} is currently closed and cannot accept orders.")
        allergens = json.loads(d.allergens_json or "[]")
        d_cc = extract_restaurant_cross_contact(sanitize_untrusted_text(d_rest.description)[0]) if d_rest else None
        safety = check_allergen_safety(allergens, d.allergen_status, user_allergens, d.name, restaurant_cross_contact=d_cc)
        line_total = round(float(ci.unit_price) * ci.quantity, 2)
        subtotal += line_total
        item_count += ci.quantity
        if safety["warning"]:
            warnings.append(f"{d.name}: {safety['warning']}")
        if not matches_diet(d.veg_type, d.jain_friendly, user.diet):
            warnings.append(f"{d.name}: may not match your '{user.diet}' dietary preference.")
        serialized_items.append(
            {
                "id": ci.id,
                "dish_id": ci.dish_id,
                "dish_name": d.name,
                "restaurant_id": d.restaurant_id,
                "restaurant_name": d_rest.name if d_rest else d.restaurant_id,
                "restaurant_cuisine": d_rest.cuisine if d_rest else None,
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "spice_level": d.spice_level,
                "allergens": allergens,
                "allergen_status": d.allergen_status,
                "quantity": ci.quantity,
                "unit_price": round(float(ci.unit_price), 2),
                "line_total": line_total,
                "image_url": get_dish_image_url(ci.dish_id, d.name),
                "safety_status": safety["status"],
                "safety_label": safety["label"],
                "safety_blocked": bool(safety.get("blocked")),
                "safety_warning": safety["warning"],
                "cross_contact_status": safety["cross_contact_status"],
                "cross_contact_label": safety["cross_contact_label"],
                "cross_contact_info": safety["cross_contact_info"],
            }
        )

    if not rest_names and rest and not rest.is_open:
        all_open = False
        warnings.append(f"{rest.name} is currently closed and cannot accept orders.")

    combined_rest_name = " + ".join(rest_names) if rest_names else (rest.name if rest else None)
    totals = compute_order_totals(subtotal, GST_RATE, BASE_DELIVERY_FEE, FREE_DELIVERY_THRESHOLD)
    return {
        "cart_id": cart.id,
        "user_id": user.id,
        "customer_name": user.name,
        "customer_email": user.email,
        "customer_city": user.city,
        "delivery_address": user.address,
        "restaurant_id": cart.restaurant_id,
        "restaurant_name": combined_rest_name,
        "restaurant_is_open": all_open if serialized_items else (rest.is_open if rest else None),
        "items": serialized_items,
        "item_count": item_count,
        "subtotal": totals["subtotal"],
        "tax_amount": totals["tax_amount"],
        "delivery_fee": totals["delivery_fee"],
        "total_amount": totals["total_amount"],
        "warnings": list(dict.fromkeys(warnings)),
        "allergen_notice": build_allergen_notice(
            user_allergens,
            serialized_items,
            extract_restaurant_cross_contact(sanitize_untrusted_text(rest.description)[0]) if rest else None,
        ),
    }


def _serialize_order(db: Session, order: Order, duplicate_prevented: bool = False) -> dict[str, Any]:
    rest = db.get(Restaurant, order.restaurant_id)
    owner = db.get(User, order.user_id)
    items = db.scalars(select(OrderItem).where(OrderItem.order_id == order.id)).all()
    events = db.scalars(
        select(OrderTracking).where(OrderTracking.order_id == order.id).order_by(OrderTracking.timestamp.asc())
    ).all()
    return {
        "id": order.id,
        "user_id": order.user_id,
        "customer_name": owner.name if owner else None,
        "restaurant_id": order.restaurant_id,
        "restaurant_name": rest.name if rest else order.restaurant_id,
        "restaurant_city": rest.city if rest else None,
        "restaurant_lat": rest.lat if rest else None,
        "restaurant_lng": rest.lng if rest else None,
        "status": order.status,
        "subtotal": round(float(order.subtotal), 2),
        "tax_amount": round(float(order.tax_amount), 2),
        "delivery_fee": round(float(order.delivery_fee), 2),
        "total_amount": round(float(order.total_amount), 2),
        "delivery_address": order.delivery_address,
        "eta_minutes": order.eta_minutes,
        "created_at": order.created_at,
        "items": [
            {
                "dish_id": i.dish_id,
                "dish_name": i.dish_name,
                "quantity": i.quantity,
                "unit_price": round(float(i.unit_price), 2),
                "line_total": round(float(i.line_total), 2),
                "image_url": get_dish_image_url(i.dish_id, i.dish_name),
            }
            for i in items
        ],
        "tracking_events": [
            {"status": e.status, "note": e.note, "timestamp": e.timestamp} for e in events
        ],
        "duplicate_prevented": duplicate_prevented,
    }


# ==================== PUBLIC / CATALOG ====================
def search_restaurants(
    db: Session,
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    only_open: bool = False,
    min_rating: float | None = None,
    max_price_band: int | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    max_distance_km: float | None = None,
    sort_by: str = "rating",
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    user_allergens: list[str] | None = None,
    limit: int = 20,
    offset: int = 0,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> list[dict[str, Any]]:
    stmt = select(Restaurant)
    if city:
        stmt = stmt.where(func.lower(Restaurant.city) == city.strip().lower())
    if cuisine:
        stmt = stmt.where(func.lower(Restaurant.cuisine).contains(cuisine.strip().lower()))
    if only_open:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= float(min_rating))
    if max_price_band is not None:
        stmt = stmt.where(Restaurant.price_band <= int(max_price_band))
    if query:
        q = query.strip().lower()
        stmt = stmt.where(
            func.lower(Restaurant.name).contains(q)
            | func.lower(Restaurant.cuisine).contains(q)
            | func.lower(Restaurant.city).contains(q)
            | func.lower(Restaurant.id).contains(q)
        )
    stmt = stmt.order_by(Restaurant.is_open.desc(), Restaurant.rating.desc())
    restaurants = db.scalars(stmt).all()
    if not restaurants:
        return []

    rest_ids = [r.id for r in restaurants]
    dish_counts = dict(
        db.execute(
            select(Dish.restaurant_id, func.count(Dish.id))
            .where(Dish.restaurant_id.in_(rest_ids))
            .group_by(Dish.restaurant_id)
        ).all()
    )

    excl = normalize_allergens(exclude_allergens)
    u_allergens = normalize_allergens(user_allergens)
    has_dish_filter = bool(diet or excl or min_price is not None or max_price is not None)
    eval_allergens = excl if excl else u_allergens

    # Batch-fetch ONLY lightweight dish columns in a single SQL query (fixes 120-240x N+1 on Neon)
    dishes_by_rest: dict[str, list[tuple[Any, ...]]] = {}
    if has_dish_filter or eval_allergens:
        dish_rows = db.execute(
            select(
                Dish.restaurant_id,
                Dish.name,
                Dish.veg_type,
                Dish.jain_friendly,
                Dish.allergens_json,
                Dish.allergen_status,
                Dish.price,
            ).where(Dish.restaurant_id.in_(rest_ids))
        ).all()
        for row in dish_rows:
            dishes_by_rest.setdefault(row[0], []).append(row)

    results: list[dict[str, Any]] = []
    for r in restaurants:
        c_cnt = u_cnt = nc_cnt = 0
        if has_dish_filter or eval_allergens:
            r_dishes = dishes_by_rest.get(r.id, [])
            r_cc = extract_restaurant_cross_contact(sanitize_untrusted_text(r.description)[0])
            has_match = False
            for _rid, d_name, d_veg, d_jain, d_allergens_json, d_allergen_status, d_price in r_dishes:
                try:
                    d_allergens = json.loads(d_allergens_json or "[]")
                except Exception:
                    d_allergens = []
                check = check_allergen_safety(
                    d_allergens, d_allergen_status, eval_allergens, d_name, restaurant_cross_contact=r_cc
                )
                if check["status"] == "conflict":
                    c_cnt += 1
                elif check["status"] == "unknown":
                    u_cnt += 1
                elif check["status"] == "no_listed_conflict":
                    nc_cnt += 1
                if has_dish_filter:
                    if min_price is not None and float(d_price) < float(min_price):
                        continue
                    if max_price is not None and float(d_price) > float(max_price):
                        continue
                    if diet and not matches_diet(d_veg, d_jain, diet):
                        continue
                    if excl and not check["safe"]:
                        continue
                    has_match = True
            if has_dish_filter and not has_match:
                continue

        item = _restaurant_dict(
            r,
            user_lat,
            user_lng,
            dish_counts.get(r.id, 0),
            conflict_count=c_cnt if (has_dish_filter or eval_allergens) else None,
            unknown_count=u_cnt if (has_dish_filter or eval_allergens) else None,
            no_conflict_count=nc_cnt if (has_dish_filter or eval_allergens) else None,
        )
        if max_distance_km is not None and item.get("distance_km") is not None and item["distance_km"] > float(max_distance_km):
            continue
        results.append(item)

    if sort_by == "distance":
        results.sort(key=lambda x: (not x["is_open"], x["distance_km"] if x["distance_km"] is not None else 99999.0))
    elif sort_by == "eta":
        results.sort(key=lambda x: (not x["is_open"], x["eta_minutes"] if x["eta_minutes"] is not None else 9999))
    else:
        results.sort(key=lambda x: (not x["is_open"], -float(x["rating"])))

    return results[max(0, int(offset)) : max(0, int(offset)) + int(limit)]


def get_restaurant_details(
    db: Session,
    restaurant_id: str,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> dict[str, Any]:
    rest = db.get(Restaurant, restaurant_id.strip().upper())
    if not rest:
        raise CommerceError(f"Restaurant '{restaurant_id}' not found.", status_code=404, code="not_found")
    count = db.scalar(select(func.count(Dish.id)).where(Dish.restaurant_id == rest.id)) or 0
    return _restaurant_dict(rest, user_lat, user_lng, count)


def get_menu(
    db: Session,
    restaurant_id: str,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    strict_allergen_safe: bool = False,
    min_price: float | None = None,
    max_price: float | None = None,
    exact_price: float | None = None,
    max_prep_minutes: int | None = None,
    min_rating: float | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    query: str | None = None,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> dict[str, Any]:
    rest = db.get(Restaurant, restaurant_id.strip().upper())
    if not rest:
        raise CommerceError(f"Restaurant '{restaurant_id}' not found.", status_code=404, code="not_found")

    stmt = select(Dish).where(Dish.restaurant_id == rest.id)
    if exact_price is not None:
        stmt = stmt.where(Dish.price == float(exact_price))
    else:
        if min_price is not None:
            stmt = stmt.where(Dish.price >= float(min_price))
        if max_price is not None:
            stmt = stmt.where(Dish.price <= float(max_price))
    if max_prep_minutes is not None:
        stmt = stmt.where(Dish.prep_minutes <= int(max_prep_minutes))
    if min_rating is not None:
        stmt = stmt.where(Dish.rating >= float(min_rating))
    if min_spice is not None:
        stmt = stmt.where(Dish.spice_level >= int(min_spice))
    if max_spice is not None:
        stmt = stmt.where(Dish.spice_level <= int(max_spice))
    if query:
        stmt = stmt.where(func.lower(Dish.name).contains(query.strip().lower()))
    stmt = stmt.order_by(Dish.rating.desc(), Dish.price.asc())

    dishes = db.scalars(stmt).all()
    excl = normalize_allergens(exclude_allergens)
    filtered: list[dict[str, Any]] = []
    for d in dishes:
        if diet and not matches_diet(d.veg_type, d.jain_friendly, diet):
            continue
        allergens = json.loads(d.allergens_json or "[]")
        safety = check_allergen_safety(allergens, d.allergen_status, excl, d.name)
        if excl and not safety["safe"]:
            continue
        if strict_allergen_safe and excl and safety["status"] == "unknown":
            continue
        filtered.append(_dish_dict(d, rest, excl, user_lat, user_lng))

    r_cc = extract_restaurant_cross_contact(sanitize_untrusted_text(rest.description)[0])
    return {
        "restaurant": _restaurant_dict(rest, user_lat, user_lng, len(dishes)),
        "dishes": filtered,
        "total_dishes": len(filtered),
        "allergen_notice": build_allergen_notice(excl, filtered, r_cc),
    }


def search_dishes(
    db: Session,
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    restaurant_id: str | None = None,
    diet: str | None = None,
    jain_friendly: bool | None = None,
    exclude_allergens: list[str] | None = None,
    strict_allergen_safe: bool = False,
    min_price: float | None = None,
    max_price: float | None = None,
    exact_price: float | None = None,
    max_prep_minutes: int | None = None,
    min_rating: float | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    max_eta: int | None = None,
    only_open: bool = True,
    limit: int = 24,
    offset: int = 0,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> list[dict[str, Any]]:
    stmt = select(Dish).join(Restaurant, Dish.restaurant_id == Restaurant.id).options(joinedload(Dish.restaurant))
    if only_open:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    if city:
        stmt = stmt.where(func.lower(Restaurant.city) == city.strip().lower())
    if cuisine:
        stmt = stmt.where(func.lower(Restaurant.cuisine).contains(cuisine.strip().lower()))
    if restaurant_id:
        stmt = stmt.where(Dish.restaurant_id == restaurant_id.strip().upper())
    if jain_friendly is True:
        stmt = stmt.where(Dish.jain_friendly.is_(True))
    if diet:
        dl = diet.strip().lower()
        if dl in {"veg", "vegetarian"}:
            stmt = stmt.where(Dish.veg_type == "veg")
        elif dl == "jain":
            stmt = stmt.where(Dish.veg_type == "veg", Dish.jain_friendly.is_(True))
        elif dl in {"egg", "eggetarian"}:
            stmt = stmt.where(Dish.veg_type.in_(["veg", "egg"]))
    if exact_price is not None:
        stmt = stmt.where(Dish.price == float(exact_price))
    else:
        if min_price is not None:
            stmt = stmt.where(Dish.price >= float(min_price))
        if max_price is not None:
            stmt = stmt.where(Dish.price <= float(max_price))
    if max_prep_minutes is not None:
        stmt = stmt.where(Dish.prep_minutes <= int(max_prep_minutes))
    if min_rating is not None:
        stmt = stmt.where(Dish.rating >= float(min_rating))
    if min_spice is not None:
        stmt = stmt.where(Dish.spice_level >= int(min_spice))
    if max_spice is not None:
        stmt = stmt.where(Dish.spice_level <= int(max_spice))
    if query:
        q = query.strip().lower()
        stmt = stmt.where(
            func.lower(Dish.name).contains(q)
            | func.lower(Restaurant.cuisine).contains(q)
            | func.lower(Restaurant.name).contains(q)
        )
    stmt = stmt.order_by(Dish.rating.desc(), Dish.price.asc())

    excl = normalize_allergens(exclude_allergens)
    # Push LIMIT/OFFSET into SQL when no post-SQL allergen/ETA filter requires Python scanning
    sql_paginated = (not excl) and (max_eta is None)
    if sql_paginated:
        stmt = stmt.offset(max(0, int(offset))).limit(int(limit))

    dishes = db.scalars(stmt).all()
    results: list[dict[str, Any]] = []
    skipped = 0
    for d in dishes:
        if not sql_paginated:
            allergens = json.loads(d.allergens_json or "[]")
            safety = check_allergen_safety(allergens, d.allergen_status, excl, d.name)
            if excl and not safety["safe"]:
                continue
            if strict_allergen_safe and excl and safety["status"] == "unknown":
                continue
        dd = _dish_dict(d, d.restaurant, excl, user_lat, user_lng)
        if max_eta is not None and dd["eta_minutes"] is not None and dd["eta_minutes"] > int(max_eta):
            continue
        if not sql_paginated and skipped < max(0, int(offset)):
            skipped += 1
            continue
        results.append(dd)
        if len(results) >= limit:
            break
    return results


def get_recommendations(
    db: Session,
    user: User | None = None,
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    max_price: float | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    max_eta: int | None = None,
    strict_allergen_safe: bool = False,
    limit: int = 8,
) -> dict[str, Any]:
    # Discover real catalog cities dynamically
    catalog_cities = sorted(
        c for c in db.scalars(select(Restaurant.city).distinct()).all() if c
    )
    catalog_cities_low = {c.lower(): c for c in catalog_cities}

    requested_city = (city or "").strip() or None
    user_city = (user.city if user and user.city else "").strip() or None
    city_note: str | None = None
    effective_city: str | None = None

    if requested_city and requested_city.lower() not in {"all", "any"}:
        if requested_city.lower() in catalog_cities_low:
            effective_city = catalog_cities_low[requested_city.lower()]
        else:
            # Explicit non-catalog city (e.g. Salem): return cross-catalog matches honestly without silently hiding them
            effective_city = None
            city_note = (
                f"No restaurants are listed in {requested_city} yet. "
                f"Showing personalized matches across all {len(catalog_cities)} served cities ({', '.join(catalog_cities)})."
            )
    elif user_city and requested_city is None:
        if user_city.lower() in catalog_cities_low:
            effective_city = catalog_cities_low[user_city.lower()]
        else:
            effective_city = None
            city_note = (
                f"Your saved city ({user_city}) doesn't have restaurants in our catalog yet. "
                f"Showing personalized matches across all {len(catalog_cities)} served cities ({', '.join(catalog_cities)})."
            )

    effective_diet = diet or (user.diet if user else None)
    user_allergens = normalize_allergens(json.loads(user.allergens_json or "[]")) if user else []
    merged_allergens = normalize_allergens(list(user_allergens) + list(exclude_allergens or []))
    user_lat = user.lat if user else None
    user_lng = user.lng if user else None
    if effective_city and (user is None or effective_city.lower() != (user.city or "").lower()):
        user_lat, user_lng = CITY_COORDS.get(effective_city, (None, None))

    candidates = search_dishes(
        db=db,
        query=query,
        city=effective_city,
        cuisine=cuisine,
        diet=effective_diet,
        exclude_allergens=merged_allergens,
        strict_allergen_safe=bool(strict_allergen_safe or merged_allergens),
        max_price=max_price,
        min_spice=min_spice,
        max_spice=max_spice,
        max_eta=max_eta,
        only_open=True,
        limit=120,
        user_lat=user_lat,
        user_lng=user_lng,
    )

    preferred_spice = user.preferred_spice if user else 3
    budget = max_price or (user.default_budget if user else 500.0)

    def score(item: dict[str, Any]) -> float:
        s = float(item["rating"]) * 20.0
        if item.get("safety_status") != "unknown":
            s += 5.0
        if item["price"] <= budget:
            s += 10.0
        s -= abs(int(item["spice_level"]) - preferred_spice) * 1.5
        if item.get("eta_minutes"):
            s -= max(0, item["eta_minutes"] - 20) * 0.3
        return s

    ranked = sorted(candidates, key=score, reverse=True)[:limit]
    unknown_count = sum(1 for item in ranked if item.get("allergen_status") == "unknown")
    return {
        "recommendations": ranked,
        "count": len(ranked),
        "city_note": city_note,
        "available_cities": catalog_cities,
        "applied_filters": {
            "city": effective_city,
            "cuisine": cuisine,
            "diet": effective_diet,
            "excluded_allergens": merged_allergens,
            "max_price": max_price,
            "min_spice": min_spice,
            "max_spice": max_spice,
            "max_eta": max_eta,
        },
        "unknown_allergen_count": unknown_count,
        "allergen_notice": build_allergen_notice(merged_allergens, ranked),
    }


# ==================== CART ====================
def manage_cart(
    db: Session,
    user: User,
    action: str = "view",
    dish_id: str | None = None,
    quantity: int = 1,
    replace_cart: bool = False,
) -> dict[str, Any]:
    action = action.strip().lower()
    cart = get_or_create_cart(db, user.id)

    if action == "view":
        return _serialize_cart(db, user, cart)

    if action == "clear":
        for item in list(cart.items):
            db.delete(item)
        cart.restaurant_id = None
        db.commit()
        return _serialize_cart(db, user, cart)

    if not dish_id:
        raise CommerceError("dish_id is required for add, update, and remove actions.", status_code=400)

    clean_dish_id = dish_id.strip().upper()
    dish = db.get(Dish, clean_dish_id)
    if not dish:
        raise CommerceError(f"Dish '{dish_id}' not found.", status_code=404, code="dish_not_found")
    rest = db.get(Restaurant, dish.restaurant_id)
    if not rest:
        raise CommerceError(f"Restaurant for dish '{dish_id}' not found.", status_code=404)

    if action == "add":
        if quantity < 1 or quantity > 50:
            raise CommerceError("Quantity must be between 1 and 50.", status_code=400)
        if not rest.is_open:
            raise CommerceError(
                f"Cannot add items from '{rest.name}' because the restaurant is currently closed.",
                status_code=409,
                code="restaurant_closed",
            )
        # M5 Guardrail IN CODE: NEVER add a dish that breaks the user's diet
        if not matches_diet(dish.veg_type, dish.jain_friendly, user.diet):
            raise CommerceError(
                f"Dietary safety block: '{dish.name}' ({dish.veg_type}"
                f"{', jain' if dish.jain_friendly else ''}) does not match your '{user.diet}' diet preference.",
                status_code=400,
                code="diet_violation",
            )
        # M5 Guardrail IN CODE: NEVER add a dish containing the user's restricted allergen(s)
        user_allergens = json.loads(user.allergens_json or "[]")
        dish_allergens = json.loads(dish.allergens_json or "[]")
        allergen_check = check_allergen_safety(dish_allergens, dish.allergen_status, user_allergens, dish.name)
        if not allergen_check["safe"]:
            raise CommerceError(
                f"Allergen safety block: '{dish.name}' cannot be added — {allergen_check['warning']}",
                status_code=400,
                code="allergen_violation",
            )
        if replace_cart and cart.restaurant_id and cart.restaurant_id != rest.id:
            for item in list(cart.items):
                db.delete(item)
            db.flush()
            cart.restaurant_id = rest.id
        elif not cart.restaurant_id:
            cart.restaurant_id = rest.id

        existing = db.scalar(
            select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish.id)
        )
        if existing:
            existing.quantity = min(50, existing.quantity + quantity)
            existing.unit_price = dish.price
        else:
            db.add(
                CartItem(
                    id=str(uuid.uuid4()),
                    cart_id=cart.id,
                    dish_id=dish.id,
                    quantity=quantity,
                    unit_price=dish.price,
                )
            )
        db.commit()
        return _serialize_cart(db, user, cart)

    if action == "update":
        existing = db.scalar(
            select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish.id)
        )
        if not existing:
            raise CommerceError(f"Dish '{clean_dish_id}' is not in your cart.", status_code=404)
        if quantity <= 0:
            db.delete(existing)
        else:
            existing.quantity = min(50, quantity)
        db.flush()
        remaining = db.scalar(select(func.count(CartItem.id)).where(CartItem.cart_id == cart.id)) or 0
        if remaining == 0:
            cart.restaurant_id = None
        db.commit()
        return _serialize_cart(db, user, cart)

    if action == "remove":
        existing = db.scalar(
            select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish.id)
        )
        if not existing:
            raise CommerceError(f"Dish '{clean_dish_id}' is not in your cart.", status_code=404)
        db.delete(existing)
        db.flush()
        remaining = db.scalar(select(func.count(CartItem.id)).where(CartItem.cart_id == cart.id)) or 0
        if remaining == 0:
            cart.restaurant_id = None
        db.commit()
        return _serialize_cart(db, user, cart)

    raise CommerceError(f"Unsupported cart action '{action}'. Use add, update, remove, clear, or view.", status_code=400)


# ==================== ORDERS ====================
def preview_order(
    db: Session,
    user: User,
    delivery_address: str | None = None,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> dict[str, Any]:
    cart = get_or_create_cart(db, user.id)
    cart_data = _serialize_cart(db, user, cart)
    if not cart_data["items"]:
        raise CommerceError("Your cart is empty. Add items before previewing an order.", status_code=400, code="empty_cart")

    rest = db.get(Restaurant, cart.restaurant_id)
    if not rest:
        raise CommerceError("Restaurant not found.", status_code=404)
    if not rest.is_open:
        raise CommerceError(
            f"'{rest.name}' is currently closed and cannot accept orders.",
            status_code=409,
            code="restaurant_closed",
        )

    items = db.scalars(select(CartItem).options(joinedload(CartItem.dish)).where(CartItem.cart_id == cart.id)).all()
    # Re-check every cart item against the customer's current allergen restrictions before preview
    current_allergens = json.loads(user.allergens_json or "[]")
    if current_allergens:
        r_cc = extract_restaurant_cross_contact(sanitize_untrusted_text(rest.description)[0])
        for ci in items:
            d = ci.dish
            check = check_allergen_safety(
                json.loads(d.allergens_json or "[]"),
                d.allergen_status,
                current_allergens,
                d.name,
                restaurant_cross_contact=r_cc,
            )
            if not check["safe"]:
                raise CommerceError(
                    f"Allergen safety block: '{d.name}' cannot be previewed or ordered — {check['warning']}",
                    status_code=400,
                    code="allergen_violation",
                )

    max_prep = max((i.dish.prep_minutes for i in items), default=20)
    eta, _ = estimate_delivery_eta(
        max_prep,
        rest.lat,
        rest.lng,
        user_lat if user_lat is not None else user.lat,
        user_lng if user_lng is not None else user.lng,
        rest.city,
    )

    address = (delivery_address or user.address or f"{user.city}").strip()
    total = cart_data["total_amount"]
    high_value = total > HIGH_VALUE_ORDER_THRESHOLD

    sig = _cart_signature(cart)
    token = f"cfm_{secrets.token_urlsafe(18)}"
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=CONFIRMATION_TTL_MINUTES)
    db.add(
        ConfirmationRecord(
            token=token,
            user_id=user.id,
            cart_signature=sig,
            total_amount=total,
            delivery_address=address,
            high_value_required=high_value,
            used=False,
            expires_at=expires_at,
            created_at=now,
        )
    )
    db.commit()

    return {
        "confirmation_id": token,
        "confirmation_token": token,
        "expires_at": expires_at,
        "customer_name": user.name,
        "restaurant_id": rest.id,
        "restaurant_name": rest.name,
        "restaurant_is_open": rest.is_open,
        "items": cart_data["items"],
        "subtotal": cart_data["subtotal"],
        "tax_amount": cart_data["tax_amount"],
        "delivery_fee": cart_data["delivery_fee"],
        "total_amount": total,
        "delivery_address": address,
        "eta_minutes": eta,
        "high_value_confirmation_required": high_value,
        "high_value_threshold": HIGH_VALUE_ORDER_THRESHOLD,
        "allergen_warnings": cart_data["warnings"],
        "allergen_notice": cart_data["allergen_notice"],
        "within_user_budget": total <= float(user.default_budget),
        "user_budget": float(user.default_budget),
    }


def place_order(
    db: Session,
    user: User,
    confirmed: bool = False,
    confirmation_token: str | None = None,
    high_value_confirmed: bool = False,
    delivery_address: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    # 1. Prevent duplicate submissions via idempotency_key
    if idempotency_key:
        existing = db.scalar(select(Order).where(Order.idempotency_key == idempotency_key.strip()))
        if existing:
            if existing.user_id != user.id:
                raise CommerceError("Forbidden: idempotency key belongs to another user.", status_code=403)
            return _serialize_order(db, existing, duplicate_prevented=True)

    # 2. Enforce explicit user confirmation
    if not confirmed:
        raise CommerceError(
            "Explicit order confirmation is required before placing an order. Preview the order first and confirm.",
            status_code=400,
            code="confirmation_required",
        )

    cart = get_or_create_cart(db, user.id)
    db.refresh(cart)
    items = db.scalars(select(CartItem).options(joinedload(CartItem.dish)).where(CartItem.cart_id == cart.id)).all()
    if not items or not cart.restaurant_id:
        raise CommerceError("Your cart is empty.", status_code=400, code="empty_cart")

    rest = db.get(Restaurant, cart.restaurant_id)
    if not rest or not rest.is_open:
        raise CommerceError(
            f"Cannot place order: '{rest.name if rest else cart.restaurant_id}' is currently closed.",
            status_code=409,
            code="restaurant_closed",
        )

    # Re-verify every cart item against the customer's current allergen restrictions before checkout
    current_allergens = json.loads(user.allergens_json or "[]")
    if current_allergens:
        r_cc = extract_restaurant_cross_contact(sanitize_untrusted_text(rest.description)[0])
        for ci in items:
            d = ci.dish
            check = check_allergen_safety(
                json.loads(d.allergens_json or "[]"),
                d.allergen_status,
                current_allergens,
                d.name,
                restaurant_cross_contact=r_cc,
            )
            if not check["safe"]:
                raise CommerceError(
                    f"Allergen safety block: '{d.name}' cannot be ordered — {check['warning']}",
                    status_code=400,
                    code="allergen_violation",
                )

    # 3. Validate confirmation token matches user & cart state
    if not confirmation_token:
        raise CommerceError(
            "A valid confirmation_id from preview_order is required before placing an order.",
            status_code=400,
            code="missing_confirmation_token",
        )
    record = db.get(ConfirmationRecord, confirmation_token.strip())
    if not record or record.user_id != user.id:
        raise CommerceError("Invalid confirmation_id.", status_code=400, code="invalid_confirmation_token")
    if record.expires_at is not None:
        exp = record.expires_at if record.expires_at.tzinfo else record.expires_at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) > exp:
            raise CommerceError(
                "This confirmation_id has expired. Please call preview_order again to get a fresh one.",
                status_code=400,
                code="token_expired",
            )
    if record.used:
        existing_by_token = db.scalar(select(Order).where(Order.confirmation_token == record.token))
        if existing_by_token and existing_by_token.user_id == user.id:
            return _serialize_order(db, existing_by_token, duplicate_prevented=True)
        raise CommerceError("Confirmation token has already been used.", status_code=409, code="token_used")

    current_sig = _cart_signature(cart)
    if record.cart_signature != current_sig:
        raise CommerceError(
            "Your cart has changed since the preview. Please preview the order again before confirming.",
            status_code=409,
            code="cart_changed",
        )

    subtotal = round(sum(float(i.unit_price) * i.quantity for i in items), 2)
    totals = compute_order_totals(subtotal, GST_RATE, BASE_DELIVERY_FEE, FREE_DELIVERY_THRESHOLD)

    # 4. High-value order safety gate (> ₹2,000)
    if totals["total_amount"] > HIGH_VALUE_ORDER_THRESHOLD and not high_value_confirmed:
        raise CommerceError(
            f"This order totals ₹{totals['total_amount']:.2f}, which exceeds ₹{HIGH_VALUE_ORDER_THRESHOLD:.0f}. "
            "Please explicitly confirm high-value checkout (high_value_confirmed=True).",
            status_code=400,
            code="high_value_confirmation_required",
        )

    max_prep = max(i.dish.prep_minutes for i in items)
    eta, _ = estimate_delivery_eta(max_prep, rest.lat, rest.lng, user.lat, user.lng, rest.city)
    address = (delivery_address or record.delivery_address or user.address or user.city).strip()

    order_id = f"ORD-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
    now = datetime.now(timezone.utc)
    order = Order(
        id=order_id,
        user_id=user.id,
        restaurant_id=rest.id,
        status="PLACED",
        subtotal=totals["subtotal"],
        tax_amount=totals["tax_amount"],
        delivery_fee=totals["delivery_fee"],
        total_amount=totals["total_amount"],
        delivery_address=address,
        eta_minutes=eta,
        idempotency_key=idempotency_key.strip() if idempotency_key else None,
        confirmation_token=record.token,
        confirmed_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    db.flush()

    for ci in items:
        db.add(
            OrderItem(
                id=str(uuid.uuid4()),
                order_id=order.id,
                dish_id=ci.dish_id,
                dish_name=ci.dish.name,
                quantity=ci.quantity,
                unit_price=round(float(ci.unit_price), 2),
                line_total=round(float(ci.unit_price) * ci.quantity, 2),
            )
        )
    db.add(
        OrderTracking(
            id=str(uuid.uuid4()),
            order_id=order.id,
            status="PLACED",
            note=f"Order confirmed and sent to {rest.name}. Estimated delivery in {eta} minutes.",
            timestamp=now,
        )
    )
    record.used = True
    for ci in items:
        db.delete(ci)
    cart.restaurant_id = None
    db.commit()
    return _serialize_order(db, order)


def list_orders(db: Session, user: User) -> list[dict[str, Any]]:
    orders = db.scalars(
        select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc())
    ).all()
    if not orders:
        return []

    order_ids = [o.id for o in orders]
    rest_ids = list({o.restaurant_id for o in orders if o.restaurant_id})
    rest_map = (
        {r.id: r for r in db.scalars(select(Restaurant).where(Restaurant.id.in_(rest_ids))).all()}
        if rest_ids
        else {}
    )
    items_by_order: dict[str, list[OrderItem]] = {}
    for oi in db.scalars(select(OrderItem).where(OrderItem.order_id.in_(order_ids))).all():
        items_by_order.setdefault(oi.order_id, []).append(oi)
    events_by_order: dict[str, list[OrderTracking]] = {}
    for ev in db.scalars(
        select(OrderTracking)
        .where(OrderTracking.order_id.in_(order_ids))
        .order_by(OrderTracking.timestamp.asc())
    ).all():
        events_by_order.setdefault(ev.order_id, []).append(ev)

    out: list[dict[str, Any]] = []
    for order in orders:
        rest = rest_map.get(order.restaurant_id)
        items = items_by_order.get(order.id, [])
        events = events_by_order.get(order.id, [])
        out.append(
            {
                "id": order.id,
                "user_id": order.user_id,
                "customer_name": user.name,
                "restaurant_id": order.restaurant_id,
                "restaurant_name": rest.name if rest else order.restaurant_id,
                "restaurant_city": rest.city if rest else None,
                "restaurant_lat": rest.lat if rest else None,
                "restaurant_lng": rest.lng if rest else None,
                "status": order.status,
                "subtotal": round(float(order.subtotal), 2),
                "tax_amount": round(float(order.tax_amount), 2),
                "delivery_fee": round(float(order.delivery_fee), 2),
                "total_amount": round(float(order.total_amount), 2),
                "delivery_address": order.delivery_address,
                "eta_minutes": order.eta_minutes,
                "created_at": order.created_at,
                "items": [
                    {
                        "dish_id": i.dish_id,
                        "dish_name": i.dish_name,
                        "quantity": i.quantity,
                        "unit_price": round(float(i.unit_price), 2),
                        "line_total": round(float(i.line_total), 2),
                        "image_url": get_dish_image_url(i.dish_id, i.dish_name),
                    }
                    for i in items
                ],
                "tracking_events": [
                    {"status": e.status, "note": e.note, "timestamp": e.timestamp}
                    for e in events
                ],
                "duplicate_prevented": False,
            }
        )
    return out


def track_order(db: Session, user: User, order_id: str) -> dict[str, Any]:
    order = db.get(Order, order_id.strip())
    if not order:
        raise CommerceError(f"Order '{order_id}' not found.", status_code=404, code="order_not_found")
    if order.user_id != user.id:
        raise CommerceError("Forbidden: you can only access your own orders.", status_code=403, code="forbidden")
    return _serialize_order(db, order)


def cancel_order(db: Session, user: User, order_id: str, reason: str = "Cancelled by user") -> dict[str, Any]:
    order = db.get(Order, order_id.strip())
    if not order:
        raise CommerceError(f"Order '{order_id}' not found.", status_code=404, code="order_not_found")
    if order.user_id != user.id:
        raise CommerceError("Forbidden: you can only cancel your own orders.", status_code=403, code="forbidden")
    if order.status == "CANCELLED":
        return _serialize_order(db, order)
    if order.status not in CANCELLABLE_STATUSES:
        raise CommerceError(
            f"Order '{order_id}' cannot be cancelled in status '{order.status}'.",
            status_code=409,
            code="cannot_cancel",
        )
    now = datetime.now(timezone.utc)
    order.status = "CANCELLED"
    order.updated_at = now
    db.add(
        OrderTracking(
            id=str(uuid.uuid4()),
            order_id=order.id,
            status="CANCELLED",
            note=f"Order cancelled: {reason.strip() or 'Cancelled by user'}",
            timestamp=now,
        )
    )
    db.commit()
    return _serialize_order(db, order)


ORDER_STATUS_FLOW = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]

ORDER_STATUS_NOTES = {
    "ACCEPTED": "Restaurant accepted your order and queued it for the kitchen.",
    "PREPARING": "Chefs are freshly preparing your dishes.",
    "OUT_FOR_DELIVERY": "Delivery partner picked up your order and is on the way.",
    "DELIVERED": "Order delivered successfully. Enjoy your meal!",
}


def advance_order_status(db: Session, user: User, order_id: str) -> dict[str, Any]:
    """Advance an active order to the next delivery tracking stage (owner-only)."""
    order = db.get(Order, order_id.strip())
    if not order:
        raise CommerceError(f"Order '{order_id}' not found.", status_code=404, code="order_not_found")
    if order.user_id != user.id:
        raise CommerceError("Forbidden: you can only update your own orders.", status_code=403, code="forbidden")
    if order.status == "CANCELLED":
        raise CommerceError("Cancelled orders cannot be advanced.", status_code=409, code="order_cancelled")
    if order.status == "DELIVERED":
        return _serialize_order(db, order)

    try:
        idx = ORDER_STATUS_FLOW.index(order.status)
    except ValueError:
        idx = 0
    next_status = ORDER_STATUS_FLOW[min(idx + 1, len(ORDER_STATUS_FLOW) - 1)]
    now = datetime.now(timezone.utc)
    order.status = next_status
    order.updated_at = now
    db.add(
        OrderTracking(
            id=str(uuid.uuid4()),
            order_id=order.id,
            status=next_status,
            note=ORDER_STATUS_NOTES.get(next_status, f"Order moved to {next_status}."),
            timestamp=now,
        )
    )
    db.commit()
    return _serialize_order(db, order)
