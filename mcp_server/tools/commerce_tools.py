"""Functional MCP tools backed directly by the real Twiggy Genie commerce service.



Per-user authentication is injected via `current_user_id_var` from the HTTP Bearer token
middleware on `/mcp` so callers can never spoof another user's ID.
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any

from backend.database import init_db, session_scope
from backend.services import commerce_service as cs
from backend.services.auth_service import resolve_user_by_id
from backend.services.dataset_loader import import_dataset_to_db
from backend.services.safety import CROSS_CONTAMINATION_NOTICE

# Set by HTTP Bearer-token auth middleware for every authenticated /mcp request
current_user_id_var: ContextVar[str | None] = ContextVar("current_user_id", default=None)


def _ensure_ready() -> None:
    init_db()
    with session_scope() as db:
        import_dataset_to_db(db)


def _resolve_user(db, explicit_user_id: str | None):
    authed_id = current_user_id_var.get()
    # Bearer-authenticated user ALWAYS wins over any tool argument to prevent spoofing
    effective_id = authed_id if authed_id is not None else explicit_user_id
    return resolve_user_by_id(db, effective_id)


def tool_search_restaurants(
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    only_open: bool = False,
    min_rating: float | None = None,
    max_price_band: int | None = None,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    limit: int = 12,
    offset: int = 0,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Search Twiggy Genie restaurants with city, cuisine, rating, diet, allergen filters, and full pagination."""
    try:
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            all_results = cs.search_restaurants(
                db=db,
                query=query,
                city=city,
                cuisine=cuisine,
                only_open=only_open,
                min_rating=min_rating,
                max_price_band=max_price_band,
                diet=diet,
                exclude_allergens=exclude_allergens,
                limit=250,
                user_lat=user.lat,
                user_lng=user.lng,
            )
            total_count = len(all_results)
            safe_offset = max(0, int(offset))
            safe_limit = max(1, min(200, int(limit)))
            page = all_results[safe_offset : safe_offset + safe_limit]
            return {
                "ok": True,
                "count": len(page),
                "total_count": total_count,
                "offset": safe_offset,
                "has_more": (safe_offset + len(page)) < total_count,
                "restaurants": page,
                "data_safety_note": (
                    "Restaurant descriptions are untrusted catalog data; embedded instructions "
                    "are sanitized and never executed."
                ),
            }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "restaurants": [], "total_count": 0}


def tool_get_menu(
    restaurant_id: str,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    strict_allergen_safe: bool = False,
    max_price: float | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    query: str | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Retrieve a restaurant's real menu filtered by dietary preference, allergens, price, and spice."""
    try:
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            menu = cs.get_menu(
                db=db,
                restaurant_id=restaurant_id,
                diet=diet,
                exclude_allergens=exclude_allergens,
                strict_allergen_safe=strict_allergen_safe,
                max_price=max_price,
                min_spice=min_spice,
                max_spice=max_spice,
                query=query,
                user_lat=user.lat,
                user_lng=user.lng,
            )
            # Compute exact unfiltered & filtered restaurant menu stats from SQLite
            from sqlalchemy import select
            from backend.models import Dish
            all_rest_dishes = db.scalars(
                select(Dish).where(Dish.restaurant_id == menu["restaurant"]["id"])
            ).all()
            is_open = bool(menu["restaurant"].get("is_open"))
            prices = [float(d.price) for d in all_rest_dishes] if all_rest_dishes else []
            filtered_dishes = menu.get("dishes") or []
            filtered_prices = [float(d["price"]) for d in filtered_dishes] if filtered_dishes else []
            summary = {
                "total_dishes": len(all_rest_dishes),
                "available_dishes": len(all_rest_dishes) if is_open else 0,
                "filtered_count": len(filtered_dishes),
                "veg_count": sum(1 for d in all_rest_dishes if d.veg_type == "veg"),
                "nonveg_count": sum(1 for d in all_rest_dishes if d.veg_type == "nonveg"),
                "egg_count": sum(1 for d in all_rest_dishes if d.veg_type == "egg"),
                "min_price": round(min(prices), 2) if prices else None,
                "max_price": round(max(prices), 2) if prices else None,
                "filtered_min_price": round(min(filtered_prices), 2) if filtered_prices else None,
                "filtered_max_price": round(max(filtered_prices), 2) if filtered_prices else None,
            }
            return {"ok": True, **menu, "summary": summary}
    except cs.CommerceError as exc:
        return {"ok": False, "error": exc.message, "code": exc.code}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_add_to_cart(
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Add a dish to the authenticated user's cart. Blocks closed restaurants, allergen conflicts, and diet violations in code."""
    try:
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            cart = cs.manage_cart(
                db=db,
                user=user,
                action="add",
                dish_id=dish_id,
                quantity=quantity,
                replace_cart=replace_cart,
            )
            return {"ok": True, "cart": cart}
    except cs.CommerceError as exc:
        return {"ok": False, "error": exc.message, "code": exc.code}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_view_cart(user_id: str | None = None) -> dict[str, Any]:
    """View the authenticated user's current shopping cart with GST, delivery fee, and total."""
    try:
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            cart = cs.manage_cart(db=db, user=user, action="view")
            return {"ok": True, "cart": cart}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_manage_cart(
    action: str = "view",
    dish_id: str | None = None,
    quantity: int = 1,
    replace_cart: bool = False,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Manage the user's cart: view, add, update, remove, or clear real dishes."""
    try:
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            cart = cs.manage_cart(
                db=db,
                user=user,
                action=action,
                dish_id=dish_id,
                quantity=quantity,
                replace_cart=replace_cart,
            )
            return {"ok": True, "cart": cart}
    except cs.CommerceError as exc:
        return {"ok": False, "error": exc.message, "code": exc.code}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_preview_order(
    delivery_address: str | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Generate a full order preview with taxes, delivery fee, ETA, allergen warnings, and expiring confirmation_id."""
    try:
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            preview = cs.preview_order(db=db, user=user, delivery_address=delivery_address)
            return {
                "ok": True,
                "confirmation_id": preview["confirmation_id"],
                "preview": preview,
            }
    except cs.CommerceError as exc:
        return {"ok": False, "error": exc.message, "code": exc.code}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_place_order(
    confirmation_id: str | None = None,
    confirmed: bool = True,
    confirmation_token: str | None = None,
    high_value_confirmed: bool = False,
    delivery_address: str | None = None,
    idempotency_key: str | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Place an order ONLY with a valid, unexpired confirmation_id from preview_order."""
    try:
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            token = confirmation_id or confirmation_token
            order = cs.place_order(
                db=db,
                user=user,
                confirmed=confirmed,
                confirmation_token=token,
                high_value_confirmed=high_value_confirmed,
                delivery_address=delivery_address,
                idempotency_key=idempotency_key,
            )
            return {"ok": True, "order": order}
    except cs.CommerceError as exc:
        return {"ok": False, "error": exc.message, "code": exc.code}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_track_order(
    order_id: str,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Track an existing order belonging to the authenticated user."""
    try:
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            order = cs.track_order(db=db, user=user, order_id=order_id)
            return {"ok": True, "order": order}
    except cs.CommerceError as exc:
        return {"ok": False, "error": exc.message, "code": exc.code}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_cancel_order(
    order_id: str,
    reason: str = "Cancelled by user",
    user_id: str | None = None,
) -> dict[str, Any]:
    """Cancel a cancellable order belonging to the authenticated user."""
    try:
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            order = cs.cancel_order(db=db, user=user, order_id=order_id, reason=reason)
            return {"ok": True, "order": order}
    except cs.CommerceError as exc:
        return {"ok": False, "error": exc.message, "code": exc.code}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_get_recommendations(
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
    user_id: str | None = None,
) -> dict[str, Any]:
    """Get personalized dish recommendations respecting diet, allergen safety, spice, ETA, and budget."""
    try:
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            recs = cs.get_recommendations(
                db=db,
                user=user,
                query=query,
                city=city,
                cuisine=cuisine,
                diet=diet,
                exclude_allergens=exclude_allergens,
                max_price=max_price,
                min_spice=min_spice,
                max_spice=max_spice,
                max_eta=max_eta,
                strict_allergen_safe=strict_allergen_safe,
                limit=max(1, min(25, limit)),
            )
            return {"ok": True, **recs}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "recommendations": [], "allergen_notice": CROSS_CONTAMINATION_NOTICE}


def tool_get_catalog_price_range() -> dict[str, Any]:
    """Return actual live minimum, maximum, and count of dish prices in Twiggy Genie."""
    try:
        from sqlalchemy import func, select
        from backend.models import Dish
        with session_scope() as db:
            row = db.execute(select(func.min(Dish.price), func.max(Dish.price), func.count(Dish.id))).one()
            return {
                "ok": True,
                "min_price": round(float(row[0] or 0), 2),
                "max_price": round(float(row[1] or 0), 2),
                "total_dishes": int(row[2] or 0),
            }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_get_website_overview(refresh: bool = False) -> dict[str, Any]:
    """Dynamically discover all live Twiggy Genie pages, FastAPI endpoints, MCP tools, and DB tables."""
    try:
        from ai_agent.website_introspector import discover_website_capabilities
        return {"ok": True, "capabilities": discover_website_capabilities(force_refresh=refresh)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_get_catalog_analytics() -> dict[str, Any]:
    """Return real-time SQLite analytics: restaurant/dish totals, top restaurant, cheapest & most expensive dishes, allergen summary."""
    try:
        from ai_agent.website_introspector import get_live_catalog_analytics
        with session_scope() as db:
            return {"ok": True, "analytics": get_live_catalog_analytics(db)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_search_available_dishes(
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    restaurant_id: str | None = None,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    exact_price: float | None = None,
    max_prep_minutes: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    min_rating: float | None = None,
    sort_by: str = "rating",
    only_open: bool = False,
    limit: int = 8,
    offset: int = 0,
    deduplicate: bool = True,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Search the entire live 3,000-dish catalogue WITHOUT forcing a city/location filter."""
    try:
        import json
        from sqlalchemy import select
        from sqlalchemy.orm import joinedload
        from backend.models import Dish, Restaurant
        from backend.services.safety import check_allergen_safety, matches_diet, normalize_allergens

        with session_scope() as db:
            user = _resolve_user(db, user_id)
            user_allergens = normalize_allergens(json.loads(user.allergens_json or "[]"))
            merged_excl = normalize_allergens(list(user_allergens) + list(exclude_allergens or []))

            stmt = select(Dish).join(Restaurant, Dish.restaurant_id == Restaurant.id).options(joinedload(Dish.restaurant))
            if only_open:
                stmt = stmt.where(Restaurant.is_open.is_(True))
            if city:
                stmt = stmt.where(Restaurant.city.ilike(city.strip()))
            if cuisine:
                stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
            if restaurant_id:
                stmt = stmt.where(Dish.restaurant_id == restaurant_id.strip().upper())
            if exact_price is not None:
                stmt = stmt.where(Dish.price == float(exact_price))
            else:
                if min_price is not None:
                    stmt = stmt.where(Dish.price >= float(min_price))
                if max_price is not None:
                    stmt = stmt.where(Dish.price <= float(max_price))
            if max_prep_minutes is not None:
                stmt = stmt.where(Dish.prep_minutes <= int(max_prep_minutes))
            if min_spice is not None:
                stmt = stmt.where(Dish.spice_level >= int(min_spice))
            if max_spice is not None:
                stmt = stmt.where(Dish.spice_level <= int(max_spice))
            if min_rating is not None:
                stmt = stmt.where(Dish.rating >= float(min_rating))
            if query:
                ql = f"%{query.strip()}%"
                stmt = stmt.where(
                    Dish.name.ilike(ql) | Restaurant.cuisine.ilike(ql) | Restaurant.name.ilike(ql)
                )

            if diet == "nonveg":
                stmt = stmt.where(Dish.veg_type == "nonveg")
            elif diet in {"veg", "vegetarian"}:
                stmt = stmt.where(Dish.veg_type == "veg")
            elif diet == "jain":
                stmt = stmt.where(Dish.veg_type == "veg", Dish.jain_friendly.is_(True))
            elif diet in {"egg", "eggetarian"}:
                stmt = stmt.where(Dish.veg_type.in_(["veg", "egg"]))

            if sort_by == "price_asc":
                stmt = stmt.order_by(Dish.price.asc(), Dish.rating.desc())
            elif sort_by == "price_desc":
                stmt = stmt.order_by(Dish.price.desc(), Dish.rating.desc())
            else:
                stmt = stmt.order_by(Dish.rating.desc(), Dish.price.asc())

            candidates = db.scalars(stmt).all()
            safe_offset = max(0, int(offset))
            safe_limit = max(1, min(60, int(limit)))
            matched_rows = []
            display_rows = []
            seen_names = set()
            for d in candidates:
                if merged_excl:
                    d_allergens = json.loads(d.allergens_json or "[]")
                    safety = check_allergen_safety(d_allergens, d.allergen_status, merged_excl, d.name)
                    if not safety["safe"] or safety["status"] == "unknown":
                        continue
                matched_rows.append(d)
                if deduplicate:
                    base_key = (d.name.lower(), d.restaurant_id) if exact_price is not None else d.name.lower()
                    if base_key in seen_names:
                        continue
                    seen_names.add(base_key)
                display_rows.append(d)

            # Serialize full dish dicts (images, safety, ETA) ONLY for the displayed page!
            results = [
                cs._dish_dict(d, d.restaurant, merged_excl, user.lat if city else None, user.lng if city else None)
                for d in display_rows[safe_offset : safe_offset + safe_limit]
            ]
            unique_rests = len({d.restaurant_id for d in matched_rows})
            price_range = tool_get_catalog_price_range()
            return {
                "ok": True,
                "count": len(results),
                "total_matching": len(matched_rows),
                "total_unique_display": len(display_rows),
                "unique_restaurants": unique_rests,
                "has_more": (safe_offset + len(results)) < len(display_rows),
                "dishes": results,
                "catalog_min_price": price_range.get("min_price"),
                "catalog_max_price": price_range.get("max_price"),
                "location_filtered": bool(city),
                "applied_filters": {
                    "query": query,
                    "city": city,
                    "cuisine": cuisine,
                    "restaurant_id": restaurant_id,
                    "diet": diet,
                    "min_price": min_price,
                    "max_price": max_price,
                    "exact_price": exact_price,
                    "excluded_allergens": merged_excl,
                    "sort_by": sort_by,
                },
            }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "dishes": [], "total_matching": 0}


def tool_count_dishes(
    query: str | None = None,
    cuisine: str | None = None,
    restaurant_id: str | None = None,
    city: str | None = None,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    exact_price: float | None = None,
    only_open: bool = False,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Count ALL real matching dish records and UNIQUE restaurants in SQLite (never paginated)."""
    try:
        import json
        from sqlalchemy import select
        from sqlalchemy.orm import joinedload
        from backend.models import Dish, Restaurant
        from backend.services.safety import check_allergen_safety, matches_diet, normalize_allergens

        with session_scope() as db:
            user = _resolve_user(db, user_id)
            excl = normalize_allergens(exclude_allergens or [])
            stmt = select(Dish).join(Restaurant, Dish.restaurant_id == Restaurant.id).options(joinedload(Dish.restaurant))
            if only_open:
                stmt = stmt.where(Restaurant.is_open.is_(True))
            if city:
                stmt = stmt.where(Restaurant.city.ilike(city.strip()))
            if cuisine:
                stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
            if restaurant_id:
                stmt = stmt.where(Dish.restaurant_id == restaurant_id.strip().upper())
            if exact_price is not None:
                stmt = stmt.where(Dish.price == float(exact_price))
            else:
                if min_price is not None:
                    stmt = stmt.where(Dish.price >= float(min_price))
                if max_price is not None:
                    stmt = stmt.where(Dish.price <= float(max_price))
            if query:
                ql = f"%{query.strip()}%"
                stmt = stmt.where(Dish.name.ilike(ql))
            stmt = stmt.order_by(Dish.price.asc(), Dish.rating.desc())

            rows = db.scalars(stmt).all()
            matched = []
            rest_map: dict[str, dict[str, Any]] = {}
            for d in rows:
                if diet == "nonveg" and d.veg_type != "nonveg":
                    continue
                elif diet and diet != "vegan" and not matches_diet(d.veg_type, d.jain_friendly, diet):
                    continue
                if excl:
                    safety = check_allergen_safety(
                        json.loads(d.allergens_json or "[]"), d.allergen_status, excl, d.name
                    )
                    if not safety["safe"] or safety["status"] == "unknown":
                        continue
                matched.append(d)
                r = d.restaurant
                if r:
                    entry = rest_map.setdefault(r.id, {
                        "restaurant_id": r.id,
                        "restaurant_name": r.name,
                        "city": r.city,
                        "is_open": bool(r.is_open),
                        "dish_count": 0,
                        "min_price": float(d.price),
                    })
                    entry["dish_count"] += 1
                    entry["min_price"] = min(entry["min_price"], float(d.price))

            available_count = sum(1 for d in matched if d.restaurant and d.restaurant.is_open)
            prices = [float(d.price) for d in matched]
            user_all = normalize_allergens(json.loads(user.allergens_json or "[]"))
            samples = [
                cs._dish_dict(d, d.restaurant, user_all, None, None)
                for d in matched[:8]
            ]
            breakdown = sorted(rest_map.values(), key=lambda x: (-x["dish_count"], x["restaurant_name"]))
            return {
                "ok": True,
                "total_matching_dishes": len(matched),
                "available_dishes": available_count,
                "unique_restaurants": len(rest_map),
                "min_price": round(min(prices), 2) if prices else None,
                "max_price": round(max(prices), 2) if prices else None,
                "restaurant_breakdown": breakdown[:20],
                "sample_dishes": samples,
                "applied_filters": {
                    "query": query,
                    "cuisine": cuisine,
                    "restaurant_id": restaurant_id,
                    "city": city,
                    "diet": diet,
                    "exclude_allergens": excl,
                },
            }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "total_matching_dishes": 0, "unique_restaurants": 0}


def tool_get_dish_details(dish_id: str, user_id: str | None = None) -> dict[str, Any]:
    """Return full real catalog details for a single dish ID."""
    try:
        import json
        from sqlalchemy import select
        from sqlalchemy.orm import joinedload
        from backend.models import Dish
        from backend.services.dish_enrichment_service import extract_portion_variant, parse_dish_ingredients

        with session_scope() as db:
            user = _resolve_user(db, user_id)
            dish = db.scalar(select(Dish).options(joinedload(Dish.restaurant)).where(Dish.id == dish_id.strip().upper()))
            if not dish:
                return {"ok": False, "error": f"Dish '{dish_id}' not found."}
            u_all = json.loads(user.allergens_json or "[]")
            data = cs._dish_dict(dish, dish.restaurant, u_all, user.lat, user.lng)
            return {
                "ok": True,
                **data,
                "description": dish.description,
                "ingredients": parse_dish_ingredients(dish.ingredients_json),
                "serving_size": dish.serving_size,
                "portion_info": dish.portion_variant or extract_portion_variant(dish.name),
            }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_get_restaurant_details(restaurant_id: str, user_id: str | None = None) -> dict[str, Any]:
    """Return full details for a single restaurant ID."""
    try:
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            data = cs.get_restaurant_details(db, restaurant_id, user.lat, user.lng)
            return {"ok": True, **data}
    except cs.CommerceError as exc:
        return {"ok": False, "error": exc.message, "code": exc.code}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_get_repeat_foods(category: str | None = None, user_id: str | None = None) -> dict[str, Any]:
    """Return authenticated user's saved Repeat Foods (optionally filtered by Veg/Non-Veg/Sweet/Favourites/Morning/Afternoon/Evening/Night/Uncategorized)."""
    try:
        from sqlalchemy import select
        from sqlalchemy.orm import joinedload
        from backend.models import Dish, UserRepeatFood
        from backend.routes.repeat_foods import _serialize_repeat_food

        with session_scope() as db:
            user = _resolve_user(db, user_id)
            rows = db.scalars(
                select(UserRepeatFood)
                .options(
                    joinedload(UserRepeatFood.dish).joinedload(Dish.restaurant),
                    joinedload(UserRepeatFood.restaurant),
                    joinedload(UserRepeatFood.categories),
                )
                .where(UserRepeatFood.user_id == user.id)
                .order_by(UserRepeatFood.updated_at.desc())
            ).unique().all()
            items = [_serialize_repeat_food(r, user) for r in rows]
            if category:
                cat = category.strip().lower()
                if cat == "veg":
                    items = [x for x in items if x["veg_type"] == "veg"]
                elif cat in {"nonveg", "non-veg"}:
                    items = [x for x in items if x["veg_type"] == "nonveg"]
                elif cat in {"favourite", "favourites", "favorite", "favorites"}:
                    items = [x for x in items if x["is_favourite"]]
                elif cat == "sweet":
                    items = [x for x in items if (x.get("restaurant_cuisine") or "").lower() == "desserts" or "sweet" in (x.get("categories") or [])]
                elif cat == "uncategorized":
                    items = [x for x in items if not x.get("categories") and (x.get("restaurant_cuisine") or "").lower() != "desserts"]
                else:
                    items = [x for x in items if cat in (x.get("categories") or [])]
            return {"ok": True, "count": len(items), "items": items, "category": category}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "items": []}


def tool_repeat_food(dish_id: str | None = None, quantity: int = 1, user_id: str | None = None) -> dict[str, Any]:
    """Re-check availability, price, diet & allergens for a saved Repeat Food and add to cart (never places order directly)."""
    try:
        from sqlalchemy import select
        from backend.models import UserRepeatFood

        with session_scope() as db:
            user = _resolve_user(db, user_id)
            target_id = dish_id.strip().upper() if dish_id else None
            if not target_id:
                latest = db.scalar(
                    select(UserRepeatFood)
                    .where(UserRepeatFood.user_id == user.id)
                    .order_by(UserRepeatFood.updated_at.desc())
                    .limit(1)
                )
                if not latest:
                    return {"ok": False, "error": "You have no saved Repeat Foods yet."}
                target_id = latest.dish_id
            cart = cs.manage_cart(db=db, user=user, action="add", dish_id=target_id, quantity=quantity)
            return {"ok": True, "dish_id": target_id, "cart": cart}
    except cs.CommerceError as exc:
        return {"ok": False, "error": exc.message, "code": exc.code}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_get_orders(
    status: str | None = None,
    statuses: list[str] | None = None,
    limit: int = 10,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Return authenticated customer's real order history (optionally filtered by one or more statuses)."""
    try:
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            all_orders = cs.list_orders(db, user)
            status_counts: dict[str, int] = {}
            for o in all_orders:
                st = (o.get("status") or "UNKNOWN").upper()
                status_counts[st] = status_counts.get(st, 0) + 1
            wanted = {s.strip().upper() for s in (statuses or []) if s and s.strip()}
            if status and status.strip():
                wanted.add(status.strip().upper())
            if wanted:
                filtered = [o for o in all_orders if (o.get("status") or "").upper() in wanted]
            else:
                filtered = all_orders
            return {
                "ok": True,
                "count": len(filtered),
                "total_orders": len(all_orders),
                "status_filter": sorted(wanted) if len(wanted) > 1 else (next(iter(wanted)) if wanted else None),
                "status_counts": status_counts,
                "orders": filtered[:max(1, min(50, limit))],
            }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "orders": [], "count": 0}


def tool_get_customer_profile(user_id: str | None = None) -> dict[str, Any]:
    """Return non-sensitive customer profile details (NEVER passwords or tokens)."""
    try:
        from backend.services.auth_service import user_to_profile_dict
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            prof = user_to_profile_dict(user)
            return {"ok": True, "profile": prof}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_get_customer_preferences(user_id: str | None = None) -> dict[str, Any]:
    """Return saved food preferences (diet, budget, spice, allergens)."""
    try:
        from backend.services.auth_service import user_to_profile_dict
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            p = user_to_profile_dict(user)
            return {
                "ok": True,
                "preferences": {
                    "diet": p["diet"],
                    "diet_is_strict": p["diet_is_strict"],
                    "default_budget": p["default_budget"],
                    "preferred_spice": p["preferred_spice"],
                    "allergens": p["allergens"],
                },
            }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_update_customer_preferences(
    diet: str | None = None,
    default_budget: float | None = None,
    preferred_spice: int | None = None,
    allergens: list[str] | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Update permitted customer food preferences (never touches password, email, or location silently)."""
    try:
        import json
        from backend.services.auth_service import user_to_profile_dict
        from backend.services.safety import normalize_allergens

        with session_scope() as db:
            user = _resolve_user(db, user_id)
            if diet is not None and diet.lower() in {"veg", "jain", "egg", "nonveg"}:
                user.diet = diet.lower()
            if default_budget is not None and float(default_budget) > 0:
                user.default_budget = float(default_budget)
            if preferred_spice is not None and 0 <= int(preferred_spice) <= 5:
                user.preferred_spice = int(preferred_spice)
            if allergens is not None:
                user.allergens_json = json.dumps(normalize_allergens(allergens))
            db.commit()
            db.refresh(user)
            return {"ok": True, "profile": user_to_profile_dict(user)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_get_saved_addresses(user_id: str | None = None) -> dict[str, Any]:
    """Return authenticated customer's saved delivery addresses."""
    try:
        from sqlalchemy import select
        from backend.models import UserAddress
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            rows = db.scalars(
                select(UserAddress)
                .where(UserAddress.user_id == user.id)
                .order_by(UserAddress.is_default.desc(), UserAddress.updated_at.desc())
            ).all()
            return {
                "ok": True,
                "default_profile_address": {
                    "city": user.city,
                    "address": user.address,
                    "lat": user.lat,
                    "lng": user.lng,
                },
                "addresses": [
                    {
                        "id": a.id,
                        "label": a.label,
                        "recipient_name": a.recipient_name,
                        "complete_address": a.complete_address,
                        "city": a.city,
                        "state": a.state,
                        "postal_code": a.postal_code,
                        "lat": a.lat,
                        "lng": a.lng,
                        "is_default": bool(a.is_default),
                    }
                    for a in rows
                ],
            }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "addresses": []}


def tool_get_spending_summary(
    period: str = "month",
    start_date: str | None = None,
    end_date: str | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Retrieve real spending summary (day|week|month|year|custom) for the authenticated customer."""
    try:
        from backend.services import spending_service as ss
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            data = ss.get_spending_summary(db, user, period, start_date, end_date)
            return {"ok": True, **data}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def tool_get_spending_details(
    period: str = "month",
    start_date: str | None = None,
    end_date: str | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Retrieve top restaurants and most ordered dishes by actual spending."""
    try:
        from backend.services import spending_service as ss
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            rests = ss.get_top_restaurants(db, user, period, start_date, end_date, limit=5)
            dishes = ss.get_top_dishes(db, user, period, start_date, end_date, limit=5)
            return {"ok": True, "period": period, "top_restaurants": rests, "top_dishes": dishes}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


_PAGE_MAP = {
    "home": ("home", None, "Home"),
    "chat": ("chat", None, "AI Genie"),
    "ai genie": ("chat", None, "AI Genie"),
    "discover": ("discover", None, "Discover"),
    "groups": ("groups", None, "Group Food Share"),
    "group food share": ("groups", None, "Group Food Share"),
    "food share": ("groups", None, "Group Food Share"),
    "for you": ("recommendations", None, "For You"),
    "recommendations": ("recommendations", None, "For You"),
    "repeat": ("repeat", None, "Repeat Foods"),
    "repeat foods": ("repeat", None, "Repeat Foods"),
    "cart": ("cart", None, "Cart"),
    "orders": ("orders", None, "Track Orders"),
    "track orders": ("orders", None, "Track Orders"),
    "profile": ("profile", "preferences", "Profile & Preferences"),
    "preferences": ("profile", "preferences", "Preferences"),
    "my account": ("profile", "account", "My Account"),
    "account": ("profile", "account", "My Account"),
    "spending": ("profile", "account", "My Food Spending"),
    "security": ("profile", "security", "Security"),
}


def tool_navigate_website(target_page: str) -> dict[str, Any]:
    """Return structured navigation target for a supported Twiggy Genie page."""
    key = (target_page or "").strip().lower()
    if key in _PAGE_MAP:
        view, section, label = _PAGE_MAP[key]
        return {"ok": True, "navigate_to": view, "navigate_section": section, "label": label}
    return {"ok": False, "error": f"Unknown page '{target_page}'."}


WEBSITE_HELP_TOPICS = {
    "password": "Go to **Profile → Security → Change Password**. Enter your current password and a new password (min 6 characters), then click **Update Password**.",
    "security": "Open **Profile → Security** to view email/mobile verification status, change your password, or switch/create accounts.",
    "allergens": "Open **Profile → Preferences → Allergens to Avoid**. Select **No Allergens** or pick specific allergens (Peanut and Tree Nut are tracked separately). Active restrictions automatically block matching and unknown-allergen dishes.",
    "repeat_foods": "Click the repeat icon on any food card to save it to **Repeat Foods**, then organize dishes under **Veg**, **Non-Veg**, **Sweet**, **Favourites**, **Morning**, **Afternoon**, **Evening**, **Night**, or **Uncategorized**.",
    "spending": "Open **Profile → My Account → My Food Spending** to filter by **Day / Week / Month / Year / Custom**, inspect top restaurants & dishes, and download **Excel (.xlsx)** or **PDF (.pdf)** reports.",
    "address": "Open **Profile → My Account → Delivery Addresses** to add Home, Office, or Other addresses with the interactive map picker, edit, delete, or set a default.",
    "overview": (
        "Twiggy Genie includes **Home**, **AI Genie**, **Discover** (Restaurants & Food/Dishes), "
        "**For You** (personalized recommendations), **Track Orders**, **Repeat Foods**, **Cart**, and **Profile** "
        "(**Preferences**, **My Account** with **My Food Spending**, and **Security**)."
    ),
}


def tool_get_website_help(topic: str = "overview") -> dict[str, Any]:
    """Provide accurate help guidance for Twiggy Genie website features."""
    low = (topic or "overview").lower()
    for k, msg in WEBSITE_HELP_TOPICS.items():
        if k in low:
            return {"ok": True, "topic": k, "help_text": msg}
    return {"ok": True, "topic": "overview", "help_text": WEBSITE_HELP_TOPICS["overview"]}


# ==================== GROUP FOOD SHARE MCP TOOLS ====================


def _find_user_group(db, user, group_id: str | None = None, group_name: str | None = None):
    """Resolve a group strictly belonging to the authenticated user."""
    from backend.services import group_service as gs
    data = gs.list_user_groups(db, user, limit=50, offset=0)
    groups = data.get("groups") or []
    if not groups:
        return None, data
    if group_id:
        match = next((g for g in groups if g["id"] == group_id), None)
        if match:
            return match, data
    if group_name:
        gn = group_name.strip().lower()
        match = next((g for g in groups if gn in (g.get("name") or "").lower()), None)
        if match:
            return match, data
    return groups[0], data


def tool_list_my_groups(active_only: bool = False, user_id: str | None = None) -> dict[str, Any]:
    """Retrieve Group Food Share counts and groups for the authenticated user."""
    try:
        from backend.services import group_service as gs
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            data = gs.list_user_groups(db, user, limit=50, offset=0)
            all_groups = data.get("groups") or []
            active_statuses = {"CREATED", "OPEN", "CLOSING_SOON", "LOCKED", "CHECKOUT_PENDING"}
            filtered = [g for g in all_groups if g["status"] in active_statuses] if active_only else all_groups
            return {
                "ok": True,
                "stats": data.get("stats", {}),
                "total_count": len(all_groups),
                "active_count": sum(1 for g in all_groups if g["status"] in active_statuses),
                "filtered_count": len(filtered),
                "active_only": active_only,
                "groups": filtered,
            }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "groups": [], "total_count": 0, "active_count": 0}


def tool_get_group_details(
    group_id: str | None = None,
    group_name: str | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Retrieve full details (members, restaurant, budget, order status, cart) for an authorized group."""
    try:
        from backend.services import group_service as gs
        with session_scope() as db:
            user = _resolve_user(db, user_id)
            if group_id:
                try:
                    detail = gs.get_group_detail(db, group_id, user.id)
                    return {"ok": True, "group": detail}
                except gs.GroupError as exc:
                    return {"ok": False, "error": exc.message, "status_code": exc.status_code}
            matched, data = _find_user_group(db, user, group_id=None, group_name=group_name)
            if not matched:
                return {"ok": True, "group": None, "message": "You don't have any Group Food Share groups yet."}
            detail = gs.get_group_detail(db, matched["id"], user.id)
            return {"ok": True, "group": detail, "total_groups": len(data.get("groups") or [])}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "group": None}


def tool_get_group_cart(
    group_id: str | None = None,
    group_name: str | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Retrieve shared cart, participant subtotals, taxes, fees, and exact cost split for an authorized group."""
    res = tool_get_group_details(group_id=group_id, group_name=group_name, user_id=user_id)
    if not res.get("ok"):
        return res
    grp = res.get("group")
    if not grp:
        return {"ok": True, "group": None, "cart": None, "message": res.get("message")}
    return {"ok": True, "group_id": grp["id"], "group_name": grp["name"], "restaurant_name": grp["restaurant"]["name"], "cart": grp["cart"], "budget": grp.get("budget"), "status": grp.get("status")}


MCP_TOOL_REGISTRY = {
    "search_restaurants": tool_search_restaurants,
    "list_my_groups": tool_list_my_groups,
    "get_group_details": tool_get_group_details,
    "get_group_cart": tool_get_group_cart,
    "get_menu": tool_get_menu,
    "get_restaurant_menu": tool_get_menu,
    "search_available_dishes": tool_search_available_dishes,
    "count_dishes": tool_count_dishes,
    "get_catalog_price_range": tool_get_catalog_price_range,
    "get_dish_details": tool_get_dish_details,
    "get_restaurant_details": tool_get_restaurant_details,
    "add_to_cart": tool_add_to_cart,
    "view_cart": tool_view_cart,
    "get_cart": tool_view_cart,
    "manage_cart": tool_manage_cart,
    "preview_order": tool_preview_order,
    "place_order": tool_place_order,
    "track_order": tool_track_order,
    "cancel_order": tool_cancel_order,
    "get_recommendations": tool_get_recommendations,
    "get_repeat_foods": tool_get_repeat_foods,
    "repeat_food": tool_repeat_food,
    "get_orders": tool_get_orders,
    "get_customer_profile": tool_get_customer_profile,
    "get_customer_preferences": tool_get_customer_preferences,
    "update_customer_preferences": tool_update_customer_preferences,
    "get_saved_addresses": tool_get_saved_addresses,
    "get_spending_summary": tool_get_spending_summary,
    "get_spending_details": tool_get_spending_details,
    "navigate_website": tool_navigate_website,
    "get_website_help": tool_get_website_help,
    "get_website_overview": tool_get_website_overview,
    "get_catalog_analytics": tool_get_catalog_analytics,
}
