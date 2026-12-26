"""Source field mapping, portion extraction, and safe metadata-grounded dish enrichment.

Strict honesty rules:
- Never invents ingredients, allergens, serving sizes, preparation methods, health claims,
  or restaurant claims.
- Only enriches descriptions from verified database metadata (name, cuisine, veg_type,
  jain_friendly, spice_level, prep_minutes, literal variant, allergen status/list).
- Tracks description_source explicitly:
    * 'dataset_provided'
    * 'restaurant_provided'
    * 'ai_generated_metadata'
- Persists enriched descriptions in SQLite/PostgreSQL so they are never regenerated per request.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.models import Dish
from backend.services.safety import normalize_allergens, sanitize_untrusted_text

# Field-name aliases for source CSV/JSON/restaurant payload ingestion
SOURCE_FIELD_MAP: dict[str, tuple[str, ...]] = {
    "description": ("description", "dish_description", "about", "summary"),
    "ingredients": ("ingredients", "ingredient_list", "contents"),
    "prep_minutes": ("prep_minutes", "preparation_time", "prep_time"),
    "serving_size": ("serving_size", "portion_size", "serve_size"),
    "portion_variant": ("portion_variant", "variant", "size"),
    "cuisine": ("cuisine", "cuisine_type"),
    "category": ("category", "dish_category", "course"),
}

# Disallowed hallucinated claims when source ingredients/methods are absent
FORBIDDEN_TERMS = (
    "deep-fried",
    "deep fried",
    "tandoor",
    "charcoal",
    "slow-cooked",
    "slow cooked",
    "simmered",
    "pan-seared",
    "wood-fired",
    "marinated overnight",
    "ghee-roasted",
    "sugar syrup",
    "aromatic syrup",
    "protein-rich",
    "high-protein",
    "low-calorie",
    "low calorie",
    "low-fat",
    "nutritious",
    "healthy",
    "health benefit",
    "immunity",
    "award-winning",
    "famous",
    "legendary",
    "secret blend",
    "signature recipe",
    "family recipe",
    "best in town",
    "handcrafted",
    "organic",
)

SPICE_LABELS = {
    0: "no spice (0/5)",
    1: "very mild spice (1/5)",
    2: "mild-to-medium spice (2/5)",
    3: "medium spice (3/5)",
    4: "high spice (4/5)",
    5: "very high spice (5/5)",
}

DIET_LABELS = {
    "veg": "vegetarian",
    "egg": "eggetarian",
    "nonveg": "non-vegetarian",
}

DESCRIPTION_SOURCE_LABELS = {
    "dataset_provided": "Dataset provided",
    "restaurant_provided": "Restaurant provided",
    "ai_generated_metadata": "AI-generated from verified metadata",
}


def extract_portion_variant(dish_name: str, explicit_variant: str | None = None) -> str | None:
    """Extract literal variant/portion tags encoded in a dish name, e.g. 'Veg Thali (Coastal) (Combo)'."""
    if explicit_variant and str(explicit_variant).strip():
        return str(explicit_variant).strip()[:80]
    tags = [t.strip() for t in re.findall(r"\(([^)]+)\)", dish_name or "") if t.strip()]
    return ", ".join(tags)[:80] if tags else None


def map_source_dish_fields(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize alternate source field names into canonical Dish column values."""
    mapped: dict[str, Any] = {}
    for canonical, aliases in SOURCE_FIELD_MAP.items():
        val = None
        for key in aliases:
            candidate = raw.get(key)
            if candidate is not None and str(candidate).strip() != "":
                val = candidate
                break
        if val is None:
            continue
        if canonical == "ingredients":
            if isinstance(val, list):
                items = [str(x).strip() for x in val if str(x).strip()]
            else:
                items = [x.strip() for x in re.split(r"[;,]", str(val)) if x.strip()]
            mapped["ingredients_json"] = json.dumps(items) if items else None
        elif canonical == "prep_minutes":
            m = re.search(r"\d+", str(val))
            if m:
                mapped["prep_minutes"] = int(m.group(0))
        elif canonical == "description":
            clean, _ = sanitize_untrusted_text(str(val))
            if clean:
                mapped["description"] = clean
                mapped["description_source"] = "dataset_provided"
        elif canonical in {"serving_size", "category", "portion_variant"}:
            mapped[canonical] = str(val).strip()[:80]
        elif canonical == "cuisine":
            mapped["cuisine"] = str(val).strip()[:80]
    if "portion_variant" not in mapped and raw.get("name"):
        pv = extract_portion_variant(str(raw["name"]))
        if pv:
            mapped["portion_variant"] = pv
    return mapped


def get_base_dish_name(dish_name: str) -> str:
    return re.sub(r"\s*\([^)]*\)", "", dish_name or "").strip() or (dish_name or "").strip()


def validate_enriched_description(text: str, min_words: int = 12, max_words: int = 65) -> tuple[bool, str | None]:
    """Validate that an AI-generated description stays concise and avoids fabricated claims."""
    if not text or not text.strip():
        return False, "empty"
    cleaned = " ".join(text.strip().split())
    words = cleaned.split()
    if len(words) < min_words:
        return False, f"too_short:{len(words)}"
    if len(words) > max_words:
        return False, f"too_long:{len(words)}"
    low = cleaned.lower()
    for term in FORBIDDEN_TERMS:
        if term in low:
            return False, f"forbidden_term:{term}"
    return True, None


def build_verified_fact_suffix(dish: Dish) -> str:
    """Build a strictly factual per-dish tail sentence from verified DB attributes."""
    spice_text = SPICE_LABELS.get(int(dish.spice_level), f"spice level {dish.spice_level}/5")
    prep = int(dish.prep_minutes)
    allergens = normalize_allergens(json.loads(dish.allergens_json or "[]"))
    if dish.allergen_status == "listed" and allergens:
        allergen_note = f"listed allergens: {', '.join(allergens)}"
    else:
        allergen_note = "allergen details are incomplete and require verification"
    return (
        f"Catalog details list an estimated preparation time of {prep} minutes, "
        f"{spice_text}, and {allergen_note}."
    )


def compose_full_description(base_sentence: str, dish: Dish) -> str:
    """Combine a verified metadata-grounded base description with exact per-dish attributes."""
    base = " ".join((base_sentence or "").strip().split())
    if base and not base.endswith((".", "!", "?")):
        base += "."
    suffix = build_verified_fact_suffix(dish)
    combined = f"{base} {suffix}".strip()
    return combined


def parse_dish_ingredients(ingredients_json: str | None) -> list[str] | None:
    if not ingredients_json:
        return None
    try:
        parsed = json.loads(ingredients_json)
        if isinstance(parsed, list):
            cleaned = [str(x).strip() for x in parsed if str(x).strip()]
            return cleaned or None
    except Exception:
        return None
    return None


def compute_metadata_coverage(db: Session) -> dict[str, Any]:
    """Return exact counts of populated vs missing fields across all dishes in the DB."""
    dishes = db.scalars(select(Dish).options(joinedload(Dish.restaurant))).all()
    total = len(dishes)
    src_counts: dict[str, int] = {}
    with_desc = 0
    with_ingredients = 0
    with_serving_size = 0
    with_portion = 0
    with_category = 0
    unknown_allergens = 0
    incomplete_meta = 0
    word_counts: list[int] = []

    for d in dishes:
        if d.description and d.description.strip():
            with_desc += 1
            src = d.description_source or "unspecified"
            src_counts[src] = src_counts.get(src, 0) + 1
            word_counts.append(len(d.description.split()))
        if parse_dish_ingredients(d.ingredients_json):
            with_ingredients += 1
        if d.serving_size and d.serving_size.strip():
            with_serving_size += 1
        if d.portion_variant and d.portion_variant.strip():
            with_portion += 1
        if d.category and d.category.strip():
            with_category += 1
        if d.allergen_status != "listed":
            unknown_allergens += 1
        if (
            not parse_dish_ingredients(d.ingredients_json)
            or not (d.serving_size and d.serving_size.strip())
            or d.allergen_status != "listed"
        ):
            incomplete_meta += 1

    return {
        "total_dishes": total,
        "with_description": with_desc,
        "missing_description": total - with_desc,
        "description_sources": src_counts,
        "avg_description_words": round(sum(word_counts) / len(word_counts), 1) if word_counts else 0.0,
        "min_description_words": min(word_counts) if word_counts else 0,
        "max_description_words": max(word_counts) if word_counts else 0,
        "with_ingredients": with_ingredients,
        "missing_ingredients": total - with_ingredients,
        "with_serving_size": with_serving_size,
        "missing_serving_size": total - with_serving_size,
        "with_portion_variant": with_portion,
        "missing_portion_variant": total - with_portion,
        "with_category": with_category,
        "missing_category": total - with_category,
        "unknown_allergen_dishes": unknown_allergens,
        "incomplete_metadata_dishes": incomplete_meta,
    }


def backfill_portion_variants(db: Session) -> int:
    """Populate portion_variant from literal parenthetical tags in dish.name (zero guessing)."""
    dishes = db.scalars(select(Dish)).all()
    updated = 0
    for d in dishes:
        pv = extract_portion_variant(d.name)
        if d.portion_variant != pv:
            d.portion_variant = pv
            updated += 1
    if updated:
        db.commit()
    return updated


def enrich_descriptions_with_llm(
    db: Session,
    force: bool = False,
    batch_size: int = 25,
    preferred_provider: str | None = None,
) -> dict[str, Any]:
    """Generate and persist 30-60 word metadata-grounded descriptions using live Gemini/Groq.

    Respects priority: never overwrites 'dataset_provided' or 'restaurant_provided' descriptions.
    Groups dishes by (name, cuisine, veg_type, jain_friendly) so we only call the LLM once per
    distinct verified profile (~230 profiles for 3,000 dishes), then appends exact per-dish
    spice/prep/allergen facts.
    """
    from langchain_core.messages import HumanMessage, SystemMessage
    from ai_agent.llm_provider import invoke_llm_with_failover

    backfill_portion_variants(db)
    dishes = db.scalars(select(Dish).options(joinedload(Dish.restaurant))).all()

    targets: list[Dish] = []
    for d in dishes:
        if d.description_source in {"dataset_provided", "restaurant_provided"}:
            continue
        if not force and d.description and d.description_source == "ai_generated_metadata":
            continue
        targets.append(d)

    if not targets:
        return {"enriched": 0, "skipped_existing": len(dishes), "failed_profiles": 0, "providers_used": []}

    # Group by distinct verified profile
    profiles: dict[tuple[str, str, str, bool], list[Dish]] = {}
    for d in targets:
        cuisine = d.restaurant.cuisine if d.restaurant else "Indian"
        key = (d.name.strip(), cuisine.strip(), d.veg_type.strip().lower(), bool(d.jain_friendly))
        profiles.setdefault(key, []).append(d)

    profile_keys = sorted(profiles.keys())
    base_texts: dict[tuple[str, str, str, bool], str] = {}
    providers_used: set[str] = set()
    failed_profiles: list[dict[str, Any]] = []

    sys_msg = SystemMessage(
        content=(
            "You write ultra-faithful, natural catalog blurbs for food ordering listings. "
            "RULES — VIOLATING ANY RULE IS FORBIDDEN:\n"
            "1. Write EXACTLY 1 to 2 natural sentences (16 to 28 words total) per dish.\n"
            "2. Use ONLY the verified metadata provided for each item: dish name, cuisine, "
            "dietary classification (vegetarian / eggetarian / non-vegetarian / Jain-friendly), "
            "and literal variant/portion tag if present in parentheses.\n"
            "3. DO NOT invent or mention ingredients not stated in the dish name itself, "
            "cooking/preparation methods (no deep-fried, tandoor, slow-cooked, simmered, wood-fired, "
            "roasted, steamed, ghee, syrup, spices), textures, accompaniments, nutritional/health "
            "benefits, or restaurant claims (no famous, legendary, award-winning, signature, family recipe).\n"
            "4. DO NOT mention spice level, prep time, price, or allergens (those are appended verbatim later).\n"
            "5. Return ONLY a valid JSON object mapping each integer index string (\"0\", \"1\", ...) "
            "to its concise catalog blurb string. No markdown fences or commentary."
        )
    )

    for start in range(0, len(profile_keys), batch_size):
        chunk = profile_keys[start : start + batch_size]
        payload = []
        for idx, (name, cuisine, veg_type, jain) in enumerate(chunk):
            variant = extract_portion_variant(name)
            payload.append({
                "idx": str(idx),
                "name": name,
                "cuisine": cuisine,
                "diet": DIET_LABELS.get(veg_type, veg_type),
                "jain_friendly": jain,
                "variant": variant,
            })
        user_msg = HumanMessage(
            content="Write strictly metadata-grounded catalog blurbs (16-28 words each) as JSON:\n"
            + json.dumps(payload, ensure_ascii=False)
        )
        res = invoke_llm_with_failover(
            [sys_msg, user_msg],
            force_provider=preferred_provider,
            purpose="dish_description_enrichment",
        )
        if not res.get("ok"):
            for k in chunk:
                failed_profiles.append({"profile": k, "reason": res.get("fallback_reason")})
            continue
        providers_used.add(f"{res.get('provider')}:{res.get('model')}")
        raw = str(res.get("content") or "").strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I | re.S).strip()
        m = re.search(r"\{.*\}", raw, flags=re.S)
        if not m:
            for k in chunk:
                failed_profiles.append({"profile": k, "reason": "invalid_json"})
            continue
        try:
            parsed = json.loads(m.group(0))
        except Exception:
            for k in chunk:
                failed_profiles.append({"profile": k, "reason": "json_parse_error"})
            continue

        for idx, key in enumerate(chunk):
            blurb = str(parsed.get(str(idx)) or "").strip()
            ok, err = validate_enriched_description(blurb, min_words=10, max_words=38)
            if ok:
                base_texts[key] = blurb
            else:
                failed_profiles.append({"profile": key, "reason": err, "text": blurb})

    now = datetime.now(timezone.utc)
    enriched_count = 0
    for key, dish_list in profiles.items():
        base = base_texts.get(key)
        if not base:
            continue
        for d in dish_list:
            full_desc = compose_full_description(base, d)
            d.description = full_desc
            d.description_source = "ai_generated_metadata"
            d.description_updated_at = now
            enriched_count += 1

    db.commit()
    return {
        "total_profiles": len(profile_keys),
        "enriched_profiles": len(base_texts),
        "enriched_dishes": enriched_count,
        "failed_profiles": len(failed_profiles),
        "failures_sample": failed_profiles[:10],
        "providers_used": sorted(providers_used),
    }
