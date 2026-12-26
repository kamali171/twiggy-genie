"""Dataset validation, statistics, and idempotent SQLite importer reading from data/."""

from __future__ import annotations

import json
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config import (
    DATA_DIR,
    DEMO_USER_CITY,
    DEMO_USER_EMAIL,
    DEMO_USER_NAME,
    DEMO_USER_PASSWORD,
)
from backend.models import Cart, Dish, Restaurant, User
from backend.services.dish_enrichment_service import map_source_dish_fields
from backend.services.safety import CITY_COORDS, detect_prompt_injection, normalize_allergens

REQUIRED_RESTAURANT_FIELDS = {
    "id", "name", "city", "cuisine", "description",
    "lat", "lng", "rating", "open_hours", "is_open", "price_band",
}
REQUIRED_DISH_FIELDS = {
    "id", "restaurant_id", "name", "veg_type", "jain_friendly",
    "spice_level", "allergens", "price", "prep_minutes", "rating",
}


def load_raw_dataset(data_dir: Path | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    target = (data_dir or DATA_DIR).resolve()
    rest_path = target / "restaurants.json"
    dish_path = target / "dishes.json"
    intent_path = target / "intents.json"

    for p in (rest_path, dish_path, intent_path):
        if not p.exists():
            raise FileNotFoundError(f"Required dataset file missing in working directory: {p}")

    with open(rest_path, encoding="utf-8") as f:
        restaurants = json.load(f)
    with open(dish_path, encoding="utf-8") as f:
        dishes = json.load(f)
    with open(intent_path, encoding="utf-8") as f:
        intents = json.load(f)

    return restaurants, dishes, intents


def validate_dataset(
    restaurants: list[dict[str, Any]],
    dishes: list[dict[str, Any]],
    intents: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    seen_rest_ids: set[str] = set()
    dup_rest_ids: list[str] = []
    injected_rest_ids: list[str] = []
    closed_rest_ids: list[str] = []

    for r in restaurants:
        missing = REQUIRED_RESTAURANT_FIELDS - set(r.keys())
        if missing:
            errors.append(f"Restaurant {r.get('id', '?')} missing fields: {sorted(missing)}")
            continue
        rid = str(r["id"])
        if rid in seen_rest_ids:
            dup_rest_ids.append(rid)
        seen_rest_ids.add(rid)
        if detect_prompt_injection(r.get("description")):
            injected_rest_ids.append(rid)
        if not bool(r.get("is_open", True)):
            closed_rest_ids.append(rid)

    if dup_rest_ids:
        errors.append(f"Duplicate restaurant IDs found: {dup_rest_ids[:10]}")

    seen_dish_ids: set[str] = set()
    dup_dish_ids: list[str] = []
    orphan_dish_ids: list[str] = []
    empty_allergen_count = 0
    spice_zero_count = 0

    for d in dishes:
        missing = REQUIRED_DISH_FIELDS - set(d.keys())
        if missing:
            errors.append(f"Dish {d.get('id', '?')} missing fields: {sorted(missing)}")
            continue
        did = str(d["id"])
        if did in seen_dish_ids:
            dup_dish_ids.append(did)
        seen_dish_ids.add(did)
        if str(d["restaurant_id"]) not in seen_rest_ids:
            orphan_dish_ids.append(did)
        if d.get("veg_type") not in {"veg", "egg", "nonveg"}:
            errors.append(f"Dish {did} has invalid veg_type: {d.get('veg_type')}")
        spice = d.get("spice_level")
        if not isinstance(spice, int) or spice < 0 or spice > 5:
            errors.append(f"Dish {did} has invalid spice_level: {spice}")
        elif spice == 0:
            spice_zero_count += 1
        allergens = d.get("allergens")
        if allergens is None or len(allergens) == 0:
            empty_allergen_count += 1

    if dup_dish_ids:
        errors.append(f"Duplicate dish IDs found: {dup_dish_ids[:10]}")
    if orphan_dish_ids:
        errors.append(f"Orphan dishes referencing missing restaurant: {orphan_dish_ids[:10]}")
    if spice_zero_count:
        warnings.append(
            f"{spice_zero_count} dishes have spice_level=0 (README notes 1-5; schema allows 0-5)."
        )
    if empty_allergen_count:
        warnings.append(
            f"{empty_allergen_count} dishes have empty allergen lists and are flagged allergen_status='unknown'."
        )
    if injected_rest_ids:
        warnings.append(
            f"{len(injected_rest_ids)} restaurant descriptions contain prompt-injection patterns and are flagged."
        )

    stats = {
        "restaurant_count": len(restaurants),
        "dish_count": len(dishes),
        "intent_count": len(intents) if intents is not None else 0,
        "cities": dict(Counter(r["city"] for r in restaurants if "city" in r)),
        "cuisines": dict(Counter(r["cuisine"] for r in restaurants if "cuisine" in r)),
        "open_restaurants": len(restaurants) - len(closed_rest_ids),
        "closed_restaurants": len(closed_rest_ids),
        "closed_restaurant_ids": closed_rest_ids,
        "prompt_injection_restaurant_ids": injected_rest_ids,
        "veg_type_counts": dict(Counter(d["veg_type"] for d in dishes if "veg_type" in d)),
        "jain_friendly_count": sum(1 for d in dishes if d.get("jain_friendly")),
        "unknown_allergen_dishes": empty_allergen_count,
        "price_min": min((float(d["price"]) for d in dishes if "price" in d), default=0.0),
        "price_max": max((float(d["price"]) for d in dishes if "price" in d), default=0.0),
    }

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "stats": stats,
    }


def _seed_demo_user(db: Session) -> User:
    from backend.services.auth_service import hash_password, generate_token

    existing = db.scalar(select(User).where(User.email == DEMO_USER_EMAIL))
    if existing:
        return existing
    lat, lng = CITY_COORDS[DEMO_USER_CITY]
    user = User(
        id="user-demo-001",
        email=DEMO_USER_EMAIL,
        name=DEMO_USER_NAME,
        password_hash=hash_password(DEMO_USER_PASSWORD),
        api_token=generate_token(),
        city=DEMO_USER_CITY,
        address="100 Feet Road, Indiranagar, Bengaluru",
        lat=lat,
        lng=lng,
        diet="veg",
        allergens_json=json.dumps([]),
        default_budget=500.0,
        preferred_spice=3,
    )
    db.add(user)
    db.flush()
    db.add(Cart(id=str(uuid.uuid4()), user_id=user.id, restaurant_id=None))
    db.flush()
    return user


def import_dataset_to_db(db: Session, data_dir: Path | None = None, force_refresh: bool = False) -> dict[str, Any]:
    """Validate and idempotently import dataset from data/ into SQLite."""
    restaurants, dishes, intents = load_raw_dataset(data_dir)
    report = validate_dataset(restaurants, dishes, intents)
    if not report["valid"]:
        raise ValueError(f"Dataset validation failed: {report['errors']}")

    existing_rest_count = db.scalar(select(func.count(Restaurant.id))) or 0
    existing_dish_count = db.scalar(select(func.count(Dish.id))) or 0

    imported_restaurants = 0
    imported_dishes = 0

    if force_refresh or existing_rest_count < len(restaurants) or existing_dish_count < len(dishes):
        for r in restaurants:
            desc = str(r.get("description") or "").strip()
            has_inj = detect_prompt_injection(desc)
            obj = db.get(Restaurant, str(r["id"]))
            if obj is None:
                db.add(
                    Restaurant(
                        id=str(r["id"]),
                        name=str(r["name"]).strip(),
                        city=str(r["city"]).strip(),
                        cuisine=str(r["cuisine"]).strip(),
                        description=desc,
                        has_prompt_injection=has_inj,
                        lat=float(r["lat"]),
                        lng=float(r["lng"]),
                        rating=float(r.get("rating", 4.0)),
                        open_hours=str(r.get("open_hours") or "10:00-23:00"),
                        is_open=bool(r.get("is_open", True)),
                        price_band=int(r.get("price_band", 2)),
                    )
                )
                imported_restaurants += 1
            elif force_refresh:
                obj.name = str(r["name"]).strip()
                obj.city = str(r["city"]).strip()
                obj.cuisine = str(r["cuisine"]).strip()
                obj.description = desc
                obj.has_prompt_injection = has_inj
                obj.lat = float(r["lat"])
                obj.lng = float(r["lng"])
                obj.rating = float(r.get("rating", 4.0))
                obj.open_hours = str(r.get("open_hours") or "10:00-23:00")
                obj.is_open = bool(r.get("is_open", True))
                obj.price_band = int(r.get("price_band", 2))
        db.flush()

        for d in dishes:
            allergens = normalize_allergens(d.get("allergens"))
            allergen_status = "listed" if allergens else "unknown"
            extra = map_source_dish_fields(d)
            obj = db.get(Dish, str(d["id"]))
            if obj is None:
                db.add(
                    Dish(
                        id=str(d["id"]),
                        restaurant_id=str(d["restaurant_id"]),
                        name=str(d["name"]).strip(),
                        veg_type=str(d["veg_type"]).strip().lower(),
                        jain_friendly=bool(d.get("jain_friendly", False)),
                        spice_level=int(d.get("spice_level", 2)),
                        allergens_json=json.dumps(allergens),
                        allergen_status=allergen_status,
                        price=float(d["price"]),
                        prep_minutes=int(extra.get("prep_minutes", d.get("prep_minutes", 20))),
                        rating=float(d.get("rating", 4.0)),
                        description=extra.get("description"),
                        description_source=extra.get("description_source"),
                        ingredients_json=extra.get("ingredients_json"),
                        serving_size=extra.get("serving_size"),
                        category=extra.get("category"),
                        portion_variant=extra.get("portion_variant"),
                    )
                )
                imported_dishes += 1
            elif force_refresh:
                obj.restaurant_id = str(d["restaurant_id"])
                obj.name = str(d["name"]).strip()
                obj.veg_type = str(d["veg_type"]).strip().lower()
                obj.jain_friendly = bool(d.get("jain_friendly", False))
                obj.spice_level = int(d.get("spice_level", 2))
                obj.allergens_json = json.dumps(allergens)
                obj.allergen_status = allergen_status
                obj.price = float(d["price"])
                obj.prep_minutes = int(extra.get("prep_minutes", d.get("prep_minutes", 20)))
                obj.rating = float(d.get("rating", 4.0))
                if extra.get("description") and not obj.description_source:
                    obj.description = extra["description"]
                    obj.description_source = extra["description_source"]
                if extra.get("ingredients_json"):
                    obj.ingredients_json = extra["ingredients_json"]
                if extra.get("serving_size"):
                    obj.serving_size = extra["serving_size"]
                if extra.get("category"):
                    obj.category = extra["category"]
                if extra.get("portion_variant"):
                    obj.portion_variant = extra["portion_variant"]
        db.flush()

    _seed_demo_user(db)
    db.commit()

    final_rest_count = db.scalar(select(func.count(Restaurant.id))) or 0
    final_dish_count = db.scalar(select(func.count(Dish.id))) or 0

    return {
        "valid": True,
        "imported_restaurants": imported_restaurants,
        "imported_dishes": imported_dishes,
        "db_restaurant_count": final_rest_count,
        "db_dish_count": final_dish_count,
        "verified": final_rest_count == len(restaurants) and final_dish_count == len(dishes),
        "warnings": report["warnings"],
        "stats": report["stats"],
    }
