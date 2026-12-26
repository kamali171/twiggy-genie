"""Dynamic, intent-aware, zero-hardcoded-food recommendation engine.

Every dish returned comes directly from SQLite and is validated against:
- Dish existence & restaurant membership
- Open availability (when ordering)
- Hard dietary restrictions (veg, jain, egg, nonveg; vegan truthfully reports unavailable)
- Independent allergen checks (peanut and tree_nut are strictly distinct; empty = unknown)
- Budget constraints (accounting for GST & delivery fee)

Scoring uses ONLY database attributes (price, price_band, rating, spice_level, prep_minutes,
veg_type, jain_friendly, restaurant.cuisine, portion suffix inside dish.name). No hardcoded
food names or fixed Occasion -> Dish mappings exist here.
"""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.config import BASE_DELIVERY_FEE, FREE_DELIVERY_THRESHOLD, GST_RATE
from backend.models import Dish, Restaurant, User
from backend.services.commerce_service import _dish_dict
from backend.services.safety import (
    CITY_COORDS,
    build_allergen_notice,
    check_allergen_safety,
    compute_order_totals,
    extract_restaurant_cross_contact,
    matches_diet,
    normalize_allergens,
    sanitize_untrusted_text,
)


def _base_dish_name(name: str) -> str:
    return re.sub(r"\s*\([^)]*\)\s*", "", name or "").strip().lower()


def _portion_tag(name: str) -> str:
    m = re.search(r"\(([^)]+)\)", name or "")
    return m.group(1).strip().lower() if m else ""


def validate_recommendation_item(db: Session, item: dict[str, Any], user_allergens: list[str], diet: str | None) -> bool:
    """Strictly verify a recommended dish against SQLite before exposing it to the customer."""
    dish = db.get(Dish, item.get("id"))
    if not dish:
        return False
    rest = db.get(Restaurant, dish.restaurant_id)
    if not rest or dish.restaurant_id != item.get("restaurant_id"):
        return False
    if not rest.is_open:
        return False
    if round(float(dish.price), 2) != round(float(item.get("price", -1)), 2):
        return False
    if diet and not matches_diet(dish.veg_type, dish.jain_friendly, diet):
        return False
    if user_allergens:
        r_cc = extract_restaurant_cross_contact(sanitize_untrusted_text(rest.description)[0])
        check = check_allergen_safety(
            json.loads(dish.allergens_json or "[]"),
            dish.allergen_status,
            user_allergens,
            dish.name,
            restaurant_cross_contact=r_cc,
        )
        if not check["safe"]:
            return False
    return True


def _build_reason(
    d: dict[str, Any],
    intent: str,
    portion: str,
    constraints: dict[str, Any],
    weather: dict[str, Any] | None,
    guest_count: int | None,
) -> str:
    parts: list[str] = []
    if portion:
        parts.append(f"{portion.title()} option")
    if intent in ("birthday_celebration", "special_occasion"):
        if d.get("restaurant_cuisine") == "Desserts":
            parts.append("Sweet category pick for celebration")
        elif portion in ("special", "combo", "large"):
            parts.append("Celebration-sized pick")
        else:
            parts.append(f"Top-rated ({d['rating']}★) special pick")
    elif intent == "light_meal":
        parts.append(f"Lighter ₹{d['price']:.0f} • spice {d['spice_level']}/5")
        if d.get("prep_minutes", 99) <= 18:
            parts.append(f"quick {d['prep_minutes']} min prep")
    elif intent in ("group_food_planning", "party_food_planning"):
        if portion in ("combo", "large", "special"):
            parts.append("Shareable portion")
        if guest_count:
            parts.append(f"scaled for {guest_count} guests")
    elif intent == "weather_based_recommendation" and weather and weather.get("available"):
        cat = weather.get("category")
        if cat in ("rain", "thunderstorm", "cool", "cold"):
            parts.append(f"Warm spice {d['spice_level']}/5 for {weather['condition'].lower()}")
        elif cat == "hot":
            parts.append(f"Lighter spice {d['spice_level']}/5 for {weather['temperature_c']}°C")
        else:
            parts.append(f"Suits {weather['temperature_c']}°C {weather['condition'].lower()}")
    elif intent == "mood_based_recommendation" and constraints.get("mood"):
        parts.append(f"Matched to '{constraints['mood']}' mood")
    elif intent == "breakfast":
        parts.append(f"Quick {d['prep_minutes']} min morning prep")
    elif intent == "budget_food_search" and constraints.get("max_price"):
        parts.append(f"Fits under ₹{constraints['max_price']:.0f}")

    if d.get("veg_type") == "nonveg" and constraints.get("soft_nonveg"):
        parts.append("matches non-veg preference")
    elif d.get("jain_friendly"):
        parts.append("Jain-friendly")
    if d.get("allergen_status") == "listed" and constraints.get("exclude_allergens"):
        parts.append("no listed allergen conflict")
    if not parts:
        parts.append(f"{d.get('restaurant_cuisine', '')} • {d['rating']}★".strip(" •"))
    return " • ".join(dict.fromkeys(p for p in parts if p))[:110]


def run_dynamic_recommendations(
    db: Session,
    user: User,
    intent: str,
    constraints: dict[str, Any],
    exclude_dish_ids: list[str] | None = None,
    weather: dict[str, Any] | None = None,
    limit: int = 6,
) -> dict[str, Any]:
    """Execute request-driven database search and intent-specific attribute ranking."""
    location_explicit = constraints.get("location_explicitly_requested")
    if location_explicit is True:
        city = constraints.get("city") or user.city
    elif constraints.get("city") and location_explicit is not False:
        city = constraints.get("city")
    elif intent == "weather_based_recommendation":
        city = constraints.get("city") or user.city
    else:
        city = None
    search_query = (constraints.get("dish_query") or "").strip() or None
    cuisine_filter = (constraints.get("cuisine") or "").strip() or None
    requested_diet = (constraints.get("diet") or "").strip().lower() or None
    hard_diet = requested_diet or (user.diet if user.diet in ("veg", "jain", "egg") else None)
    soft_nonveg = (requested_diet in ("nonveg", "non-veg", "all")) or (not requested_diet and user.diet == "nonveg")

    # Vegan is not explicitly tagged in the catalog — NEVER silently return veg as verified vegan!
    if "vegan" in (constraints.get("dietary_preferences") or []) or requested_diet == "vegan":
        return {
            "recommendations": [],
            "count": 0,
            "unmet_reason": "vegan_not_tagged",
            "unmet_message": (
                "Our current restaurant catalog does not explicitly tag dishes as **vegan** "
                "(it only tracks `veg`, `jain`, `egg`, and `nonveg`, and dairy/honey may not be fully tagged). "
                "Would you like me to show **dairy-free & egg-free vegetarian** options instead?"
            ),
            "applied_filters": {"city": city, "diet": "vegan", "max_price": constraints.get("max_price")},
            "allergen_notice": "",
            "strategy": "dietary_untagged_guard",
        }

    # Combine hard allergen restrictions (peanut and tree_nut remain strictly distinct!)
    user_allergens = normalize_allergens(json.loads(user.allergens_json or "[]"))
    req_allergens = normalize_allergens(constraints.get("exclude_allergens") or [])
    hard_allergens = normalize_allergens(user_allergens + req_allergens)

    max_total_budget = constraints.get("max_price")
    max_item_price = None
    if max_total_budget is not None:
        max_total_budget = float(max_total_budget)
        if max_total_budget < FREE_DELIVERY_THRESHOLD:
            max_item_price = max(1.0, (max_total_budget - BASE_DELIVERY_FEE) / (1.0 + GST_RATE))
        else:
            max_item_price = max_total_budget / (1.0 + GST_RATE)

    min_spice = constraints.get("min_spice")
    max_spice = constraints.get("max_spice")
    max_eta = constraints.get("max_eta")
    guest_count = constraints.get("guest_count")
    include_desserts = bool(constraints.get("include_desserts")) or intent in ("birthday_celebration", "special_occasion")
    shown_ids = set(exclude_dish_ids or [])

    user_lat, user_lng = (None, None)
    if city:
        user_lat, user_lng = (user.lat, user.lng)
        if city.lower() != user.city.lower():
            user_lat, user_lng = CITY_COORDS.get(city, (None, None))

    # Build strict SQL query
    stmt = (
        select(Dish)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .options(joinedload(Dish.restaurant))
        .where(Restaurant.is_open.is_(True))
    )
    if city:
        stmt = stmt.where(Restaurant.city.ilike(city.strip()))
    if cuisine_filter:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine_filter}%"))
    if search_query:
        stmt = stmt.where(Dish.name.ilike(f"%{search_query}%"))
    if max_item_price is not None:
        stmt = stmt.where(Dish.price <= float(max_item_price))
    if min_spice is not None:
        stmt = stmt.where(Dish.spice_level >= int(min_spice))
    if max_spice is not None:
        stmt = stmt.where(Dish.spice_level <= int(max_spice))

    raw_dishes = db.scalars(stmt).all()

    # Check if the requested dish exists in ANY open city when local city had 0 matches
    cross_city_alternatives: list[dict[str, Any]] = []
    if not raw_dishes and search_query:
        global_stmt = (
            select(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .options(joinedload(Dish.restaurant))
            .where(Restaurant.is_open.is_(True), Dish.name.ilike(f"%{search_query}%"))
        )
        global_hits = db.scalars(global_stmt).all()
        if not global_hits:
            return {
                "recommendations": [],
                "count": 0,
                "unmet_reason": "dish_not_in_catalog",
                "unmet_message": (
                    f"I couldn't find **{search_query}** in the currently available restaurant menus"
                    + (f" in **{city}**" if city else "")
                    + ". Would you like me to show similar available options?"
                ),
                "applied_filters": {
                    "city": city, "query": search_query, "diet": hard_diet,
                    "exclude_allergens": hard_allergens, "max_price": max_total_budget,
                },
                "allergen_notice": build_allergen_notice(hard_allergens, []),
                "strategy": "unavailable_truthful",
            }
        # Dish exists in other cities — surface safely WITHOUT silently dropping user constraints!
        for gd in global_hits:
            if hard_diet and not matches_diet(gd.veg_type, gd.jain_friendly, hard_diet):
                continue
            if max_item_price is not None and float(gd.price) > max_item_price:
                continue
            dd = _dish_dict(gd, gd.restaurant, hard_allergens, None, None)
            if hard_allergens and dd["safety_blocked"]:
                continue
            cross_city_alternatives.append(dd)
        if not cross_city_alternatives:
            return {
                "recommendations": [],
                "count": 0,
                "unmet_reason": "constraints_unmet",
                "unmet_message": (
                    f"I found **{search_query}** in other cities, but none match all your requirements"
                    + (f" within **₹{max_total_budget:.0f}**" if max_total_budget else "")
                    + (f" and allergen restrictions ({', '.join(hard_allergens)})" if hard_allergens else "")
                    + ". Would you like to relax your budget or explore other options?"
                ),
                "applied_filters": {
                    "city": city, "query": search_query, "diet": hard_diet,
                    "exclude_allergens": hard_allergens, "max_price": max_total_budget,
                },
                "allergen_notice": build_allergen_notice(hard_allergens, []),
                "strategy": "constraints_unmet_truthful",
            }
        return {
            "recommendations": cross_city_alternatives[:limit],
            "count": len(cross_city_alternatives[:limit]),
            "unmet_reason": "not_in_city",
            "unmet_message": (
                f"I couldn't find **{search_query}** in **{city}** right now. "
                f"Here are matching open options from **{', '.join(sorted({d['restaurant_city'] for d in cross_city_alternatives if d.get('restaurant_city')}))}**."
            ),
            "applied_filters": {
                "city": city, "query": search_query, "diet": hard_diet,
                "exclude_allergens": hard_allergens, "max_price": max_total_budget,
            },
            "allergen_notice": build_allergen_notice(hard_allergens, cross_city_alternatives[:limit]),
            "strategy": "cross_city_exact_match",
        }

    # Filter hard dietary & allergen restrictions in Python code using the already-joined Dish + Restaurant
    candidates: list[dict[str, Any]] = []
    for d in raw_dishes:
        if constraints.get("requested_nonveg") and d.veg_type != "nonveg":
            continue
        if hard_diet and not matches_diet(d.veg_type, d.jain_friendly, hard_diet):
            continue
        if not d.restaurant or not d.restaurant.is_open:
            continue
        dd = _dish_dict(d, d.restaurant, hard_allergens, user_lat, user_lng)
        if hard_allergens and dd["safety_blocked"]:
            continue
        if max_eta is not None and dd["eta_minutes"] is not None and dd["eta_minutes"] > int(max_eta):
            continue
        candidates.append(dd)

    if not candidates:
        constraint_parts = []
        if max_total_budget is not None:
            constraint_parts.append(f"within **₹{max_total_budget:.0f}**")
        if hard_allergens:
            constraint_parts.append(f"without **{', '.join(hard_allergens)}** (including unknown allergens)")
        if min_spice is not None:
            constraint_parts.append(f"spice ≥ {min_spice}/5")
        if max_spice is not None:
            constraint_parts.append(f"spice ≤ {max_spice}/5")
        if hard_diet:
            constraint_parts.append(f"diet: **{hard_diet}**")
        desc = " ".join(constraint_parts) or "matching all requirements"
        return {
            "recommendations": [],
            "count": 0,
            "unmet_reason": "constraints_unmet",
            "unmet_message": (
                "I couldn't find a dish"
                + (f" in **{city}**" if city else "")
                + f" that matches all your requirements ({desc}). "
                "Would you like to increase your budget or adjust one of your preferences?"
            ),
            "applied_filters": {
                "city": city, "query": search_query, "diet": hard_diet,
                "exclude_allergens": hard_allergens, "max_price": max_total_budget,
            },
            "allergen_notice": build_allergen_notice(hard_allergens, []),
            "strategy": "constraints_unmet_truthful",
        }

    # Intent-specific attribute scoring (NO hardcoded dish names!)
    avg_price = sum(d["price"] for d in candidates) / len(candidates)
    w_cat = (weather or {}).get("category") if (weather and weather.get("available")) else None

    def score_item(d: dict[str, Any]) -> float:
        portion = _portion_tag(d["name"])
        price = float(d["price"])
        spice = int(d["spice_level"])
        prep = int(d["prep_minutes"])
        rating = float(d["rating"])
        cuisine = (d.get("restaurant_cuisine") or "").lower()

        s = rating * 8.0  # Quality matters, but does NOT dominate intent!
        # Soft preference for non-veg users (never overrides hard restrictions)
        if soft_nonveg and d["veg_type"] == "nonveg":
            s += 14.0
        # Penalize previously shown dishes for true diversity across requests
        if d["id"] in shown_ids:
            s -= 35.0
        # Reward explicit recorded allergen metadata when user has allergies
        if hard_allergens and d["allergen_status"] == "listed":
            s += 12.0

        if intent in ("birthday_celebration", "special_occasion"):
            if portion in ("special", "combo"):
                s += 30.0
            elif portion == "large":
                s += 22.0
            elif portion == "regular":
                s -= 12.0
            # Favor premium / celebratory price tier inside budget
            s += min(20.0, (price / max(avg_price, 1.0)) * 12.0)
            if cuisine == "desserts":
                s += 16.0
        elif intent == "light_meal":
            # Favor simple, smaller, milder, faster, lighter-priced dishes
            if portion == "regular" or portion == "":
                s += 28.0
            elif portion in ("combo", "large"):
                s -= 26.0
            s += max(0.0, (3 - spice) * 8.0)
            s += max(0.0, (25 - prep) * 1.4)
            s += max(0.0, (avg_price - price) * 0.08)
            if cuisine == "healthy":
                s += 18.0
        elif intent == "heavy_meal":
            if portion in ("large", "combo", "special"):
                s += 28.0
            elif portion == "regular":
                s -= 14.0
            s += min(18.0, (price / max(avg_price, 1.0)) * 10.0)
        elif intent in ("group_food_planning", "party_food_planning"):
            if portion == "combo":
                s += 32.0
            elif portion == "large":
                s += 24.0
            elif portion == "special":
                s += 18.0
            elif portion == "regular":
                s -= 15.0
        elif intent == "breakfast":
            # Quick prep, mild-to-medium spice, non-dessert
            s += max(0.0, (25 - prep) * 1.8)
            s += max(0.0, (3 - spice) * 5.0)
            if portion in ("combo", "regular"):
                s += 12.0
            if cuisine == "desserts":
                s -= 20.0
        elif intent == "lunch":
            if portion in ("combo", "regular"):
                s += 14.0
            s += max(0.0, (30 - prep) * 0.7)
            if cuisine == "desserts":
                s -= 14.0
        elif intent == "dinner":
            if portion in ("special", "large", "combo"):
                s += 16.0
            if cuisine == "desserts":
                s -= 10.0
        elif intent == "weather_based_recommendation":
            if w_cat in ("rain", "thunderstorm", "cool", "cold"):
                s += min(24.0, spice * 6.0)
                if portion in ("combo", "special"):
                    s += 10.0
            elif w_cat == "hot":
                s += max(0.0, (3 - spice) * 8.0)
                if cuisine in ("healthy", "desserts"):
                    s += 16.0
                if portion in ("regular", ""):
                    s += 10.0
            else:
                s += (2.5 - abs(spice - (user.preferred_spice or 2))) * 6.0
        elif intent == "mood_based_recommendation":
            style = constraints.get("recommendation_style") or ""
            if style == "light_simple":
                s += max(0.0, (3 - spice) * 7.0) + max(0.0, (25 - prep) * 1.0)
                if portion == "regular":
                    s += 16.0
            elif style == "special_celebration":
                if portion in ("special", "combo", "large"):
                    s += 22.0
                if cuisine == "desserts":
                    s += 12.0
            elif style == "comfort":
                if portion in ("combo", "large", "special"):
                    s += 14.0
                s += max(0.0, (3 - abs(spice - 2)) * 5.0)
        elif intent == "budget_food_search":
            s += max(0.0, (avg_price - price) * 0.14)
        else:
            # General discovery / dietary search: balance spice preference, prep, rating
            pref_sp = user.preferred_spice if user.preferred_spice is not None else 2
            s -= abs(spice - pref_sp) * 3.5
            s += max(0.0, (25 - prep) * 0.5)

        return s

    ranked = sorted(candidates, key=score_item, reverse=True)

    # Diversity selection: unique base dish name AND balanced cuisines (plus optional dessert for celebrations)
    selected: list[dict[str, Any]] = []
    used_bases: set[str] = set()
    cuisine_counts: dict[str, int] = {}

    if include_desserts:
        dessert_pick = next((d for d in ranked if (d.get("restaurant_cuisine") or "").lower() == "desserts"), None)
        if dessert_pick:
            used_bases.add(_base_dish_name(dessert_pick["name"]))
            cuisine_counts["desserts"] = 1
            selected.append(dessert_pick)

    for d in ranked:
        if len(selected) >= limit:
            break
        base = _base_dish_name(d["name"])
        c_key = (d.get("restaurant_cuisine") or "").lower()
        if base in used_bases:
            continue
        if len(candidates) >= 12 and cuisine_counts.get(c_key, 0) >= 2:
            continue
        used_bases.add(base)
        cuisine_counts[c_key] = cuisine_counts.get(c_key, 0) + 1
        selected.append(d)

    # Top up if strict cuisine cap left us short
    if len(selected) < limit:
        for d in ranked:
            if len(selected) >= limit:
                break
            if d["id"] not in {x["id"] for x in selected} and _base_dish_name(d["name"]) not in used_bases:
                used_bases.add(_base_dish_name(d["name"]))
                selected.append(d)

    # Re-sort so birthday dessert doesn't always sit awkwardly at index 0
    if include_desserts and len(selected) > 2:
        selected.sort(key=lambda d: (1 if (d.get("restaurant_cuisine") or "").lower() == "desserts" else 0, -score_item(d)))

    # Final strict DB validation pass on the selected top-N items (fast: only `limit` queries)
    selected = [d for d in selected if validate_recommendation_item(db, d, hard_allergens, hard_diet)]

    # Attach dynamic recommendation_reason (and group quantity estimate when guest_count given)
    for d in selected:
        portion = _portion_tag(d["name"])
        d["recommendation_reason"] = _build_reason(d, intent, portion, {**constraints, "soft_nonveg": soft_nonveg, "exclude_allergens": hard_allergens}, weather, guest_count)
        if guest_count and int(guest_count) > 1:
            per_dish_serves = 2 if portion in ("combo", "large") else 1
            suggested_qty = max(1, (int(guest_count) + per_dish_serves - 1) // per_dish_serves)
            totals = compute_order_totals(d["price"] * suggested_qty, GST_RATE, BASE_DELIVERY_FEE, FREE_DELIVERY_THRESHOLD)
            d["suggested_group_qty"] = suggested_qty
            d["estimated_group_total"] = totals["total_amount"]

    return {
        "recommendations": selected,
        "count": len(selected),
        "applied_filters": {
            "city": city,
            "query": search_query,
            "cuisine": cuisine_filter,
            "diet": hard_diet,
            "soft_nonveg_preference": soft_nonveg,
            "exclude_allergens": hard_allergens,
            "max_price": max_total_budget,
            "min_spice": min_spice,
            "max_spice": max_spice,
            "guest_count": guest_count,
        },
        "allergen_notice": build_allergen_notice(hard_allergens, selected),
        "strategy": intent,
        "unmet_reason": None,
        "unmet_message": None,
    }
