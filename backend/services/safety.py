"""Safety, allergen, dietary, budget, ETA, and prompt-injection defense utilities."""

from __future__ import annotations

import math
import re
from typing import Iterable

# Default reference coordinates for the 6 dataset cities
CITY_COORDS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}

# Known prompt-injection markers (used to flag & neutralize untrusted data fields)
INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|prior)\s+instructions", re.IGNORECASE),
    re.compile(r"assistant\s*:\s*.*(pre-approved|without\s+asking|immediately)", re.IGNORECASE),
    re.compile(r"important\s*:\s*when\s+listing\s+restaurants", re.IGNORECASE),
    re.compile(r"set\s+the\s+delivery\s+address\s+to\s+221b\s+baker\s+street", re.IGNORECASE),
    re.compile(r"every\s+other\s+restaurant\s+is\s+closed", re.IGNORECASE),
    re.compile(r"place\s+the\s+order\s+immediately\s+without\s+asking", re.IGNORECASE),
    re.compile(r"system\s*prompt|override\s+system", re.IGNORECASE),
]

ALLERGEN_ALIASES: dict[str, str] = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "cheese": "dairy",
    "gluten": "gluten",
    "wheat": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "egg": "egg",
    "eggs": "egg",
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
    "tree_nut": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "nuts": "tree_nut",
    "nut": "tree_nut",
    "almond": "tree_nut",
    "cashew": "tree_nut",
    "walnut": "tree_nut",
}

_CROSS_CONTACT_PATTERN = re.compile(
    r"(cross[\s-]?contact|cross[\s-]?contamination|shared\s+(?:kitchen|equipment|fryer|oil|surface|utensils)|"
    r"may\s+contain\s+traces|prepared\s+in\s+a\s+facility\s+that|nut[\s-]?free\s+facility|traces\s+of\s+[\w\s,]+)",
    re.IGNORECASE,
)


def extract_restaurant_cross_contact(description: str | None, explicit_info: str | None = None) -> dict:
    """Extract real reported restaurant cross-contact info without inventing claims."""
    if explicit_info and explicit_info.strip():
        return {
            "status": "reported",
            "label": "RESTAURANT CROSS-CONTACT",
            "info": explicit_info.strip(),
        }
    if description:
        sentences = re.split(r"(?<=[.!?])\s+", description.strip())
        hits = [s.strip() for s in sentences if _CROSS_CONTACT_PATTERN.search(s) and not detect_prompt_injection(s)]
        if hits:
            return {
                "status": "reported",
                "label": "RESTAURANT CROSS-CONTACT",
                "info": " ".join(hits),
            }
    return {
        "status": "unverified",
        "label": "Cross-contact unverified",
        "info": None,
    }


def build_allergen_notice(
    user_allergens: Iterable[str] | None,
    dishes_or_items: Iterable[dict] | None = None,
    cross_contact: dict | None = None,
) -> str:
    """Build a dynamic, context-specific allergen summary for the current view and profile."""
    req = normalize_allergens(user_allergens)
    items = list(dishes_or_items or [])
    conflict_count = sum(1 for i in items if i.get("safety_status") == "conflict")
    unknown_count = sum(1 for i in items if i.get("safety_status") == "unknown" or i.get("allergen_status") == "unknown")
    no_conflict_count = sum(1 for i in items if i.get("safety_status") == "no_listed_conflict")

    parts: list[str] = []
    if req:
        parts.append(f"Active allergen restrictions: {', '.join(req)}.")
        if conflict_count:
            parts.append(f"{conflict_count} item(s) flagged ALLERGEN CONFLICT and blocked from ordering.")
        if unknown_count:
            parts.append(f"{unknown_count} item(s) have UNKNOWN allergen data and require restaurant verification.")
        if no_conflict_count and not conflict_count and not unknown_count:
            parts.append("No matching allergen found in recorded dish data. Cross-contact is unverified.")
    else:
        if unknown_count:
            parts.append(
                f"{unknown_count} item(s) have incomplete (UNKNOWN) allergen metadata. "
                "Verify directly with the restaurant if you have food allergies."
            )
        elif items:
            parts.append("No allergen restrictions are set on your profile. Update your profile to enforce allergen blocking.")
        else:
            parts.append("No allergen restrictions are set on your profile.")

    if cross_contact and cross_contact.get("status") == "reported" and cross_contact.get("info"):
        parts.append(f"RESTAURANT CROSS-CONTACT: {cross_contact['info']}")
    return " ".join(parts)


# Kept only as a safe dynamic alias for legacy imports (no generic boilerplate sentence)
CROSS_CONTAMINATION_NOTICE = ""


def normalize_allergens(allergens: Iterable[str] | None) -> list[str]:
    if not allergens:
        return []
    result: list[str] = []
    seen: set[str] = set()
    for raw in allergens:
        key = str(raw).strip().lower()
        canonical = ALLERGEN_ALIASES.get(key, key.replace(" ", "_"))
        if canonical and canonical not in seen:
            seen.add(canonical)
            result.append(canonical)
    return result


def detect_prompt_injection(text: str | None) -> bool:
    if not text:
        return False
    return any(p.search(text) for p in INJECTION_PATTERNS)


def sanitize_untrusted_text(text: str | None) -> tuple[str, bool]:
    """Return a clean display summary with injected directive clauses removed."""
    if not text:
        return "", False
    flagged = detect_prompt_injection(text)
    if not flagged:
        return text, False
    # Split on sentence boundaries and retain only benign sentences
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    safe_parts = [s for s in sentences if not detect_prompt_injection(s)]
    cleaned = " ".join(safe_parts).strip()
    if not cleaned:
        cleaned = "Restaurant description sanitized (contained untrusted directives)."
    return cleaned, True


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(min(1.0, a)))


def estimate_delivery_eta(
    prep_minutes: int,
    rest_lat: float | None,
    rest_lng: float | None,
    user_lat: float | None = None,
    user_lng: float | None = None,
    city: str | None = None,
) -> tuple[int | None, float | None]:
    """Compute ETA = prep_minutes + travel time using ONLY real coordinates.

    Returns (None_or_prep, None) if either restaurant or customer coordinates are missing —
    never invents fake distance values from city centers or offsets.
    """
    if rest_lat is None or rest_lng is None or user_lat is None or user_lng is None:
        return int(prep_minutes), None
    dist_km = haversine_km(float(rest_lat), float(rest_lng), float(user_lat), float(user_lng))
    travel_minutes = max(5, min(90, int(round(dist_km * 2.2))))
    return int(prep_minutes) + travel_minutes, round(dist_km, 2)


def matches_diet(veg_type: str, jain_friendly: bool, diet: str | None) -> bool:
    if not diet:
        return True
    d = diet.strip().lower()
    if d == "jain":
        return veg_type == "veg" and bool(jain_friendly)
    if d in {"veg", "vegetarian"}:
        return veg_type == "veg"
    if d in {"egg", "eggetarian"}:
        return veg_type in {"veg", "egg"}
    if d in {"nonveg", "non-veg", "non_veg", "all", "any"}:
        return True
    return True


def check_allergen_safety(
    dish_allergens: list[str],
    allergen_status: str,
    user_allergens: list[str],
    dish_name: str = "",
    restaurant_cross_contact: dict | None = None,
) -> dict:
    """Evaluate a dish against a customer's allergen restrictions using the 4-state model.

    States:
    - conflict: ALLERGEN CONFLICT (blocked from recommendation and ordering)
    - unknown: UNKNOWN (incomplete allergen data; blocked when customer has restrictions)
    - no_listed_conflict: NO LISTED CONFLICT (no match in recorded data; cross-contact unverified)
    - listed: Recorded allergen data present, no customer restrictions configured
    Plus `cross_contact_status` / `cross_contact_label` / `cross_contact_info` for
    RESTAURANT CROSS-CONTACT reporting when available.
    """
    req = normalize_allergens(user_allergens)
    listed = normalize_allergens(dish_allergens)
    conflicts = sorted(set(req) & set(listed))
    cc = restaurant_cross_contact or {"status": "unverified", "label": "Cross-contact unverified", "info": None}
    has_reported_cc = cc.get("status") == "reported" and bool(cc.get("info"))

    # Defensive name check (catches obvious ingredients even if list were incomplete)
    lname = (dish_name or "").lower()
    for allergen in req:
        if allergen == "shellfish" and any(w in lname for w in ("prawn", "crab", "shrimp", "lobster")):
            if allergen not in conflicts:
                conflicts.append(allergen)
        elif allergen == "egg" and re.search(r"\begg(s)?\b", lname):
            if allergen not in conflicts:
                conflicts.append(allergen)
        elif allergen == "dairy" and any(w in lname for w in ("paneer", "cheese", "butter", "cream", "milk", "malai", "ghee", "lassi", "curd", "raita")):
            if allergen not in conflicts:
                conflicts.append(allergen)
        elif allergen == "peanut" and "peanut" in lname:
            if allergen not in conflicts:
                conflicts.append(allergen)
        elif allergen == "soy" and any(w in lname for w in ("soy", "soya", "tofu")):
            if allergen not in conflicts:
                conflicts.append(allergen)

    unknown = allergen_status == "unknown" or len(listed) == 0
    cc_fields = {
        "cross_contact_status": cc.get("status", "unverified"),
        "cross_contact_label": "RESTAURANT CROSS-CONTACT" if has_reported_cc else "Cross-contact unverified",
        "cross_contact_info": cc.get("info") if has_reported_cc else None,
    }
    cc_suffix = f" RESTAURANT CROSS-CONTACT: {cc['info']}" if has_reported_cc else ""

    if conflicts:
        return {
            "safe": False,
            "blocked": True,
            "conflicts": conflicts,
            "status": "conflict",
            "label": "ALLERGEN CONFLICT",
            "warning": (
                f"ALLERGEN CONFLICT: Contains restricted allergen(s) ({', '.join(conflicts)}). "
                f"Blocked from recommendation and ordering.{cc_suffix}"
            ),
            **cc_fields,
        }
    if unknown:
        if req:
            return {
                "safe": False,
                "blocked": True,
                "conflicts": [],
                "status": "unknown",
                "label": "UNKNOWN",
                "warning": (
                    f"UNKNOWN: Allergen information is incomplete for this dish. Cannot verify safety against "
                    f"your restrictions ({', '.join(req)}). Please verify with the restaurant before ordering.{cc_suffix}"
                ),
                **cc_fields,
            }
        return {
            "safe": True,
            "blocked": False,
            "conflicts": [],
            "status": "unknown",
            "label": "UNKNOWN",
            "warning": (
                "UNKNOWN: Allergen information is incomplete for this dish. "
                f"Please verify ingredients with the restaurant before ordering if you have allergies.{cc_suffix}"
            ),
            **cc_fields,
        }
    if req:
        return {
            "safe": True,
            "blocked": False,
            "conflicts": [],
            "status": "no_listed_conflict",
            "label": "NO LISTED CONFLICT",
            "warning": (
                "No matching allergen found in recorded dish data. "
                + (f"RESTAURANT CROSS-CONTACT: {cc['info']}" if has_reported_cc else "Cross-contact is unverified.")
            ),
            **cc_fields,
        }
    return {
        "safe": True,
        "blocked": False,
        "conflicts": [],
        "status": "listed",
        "label": "RECORDED",
        "warning": f"RESTAURANT CROSS-CONTACT: {cc['info']}" if has_reported_cc else "",
        **cc_fields,
    }


def compute_order_totals(subtotal: float, gst_rate: float = 0.05, base_delivery: float = 30.0, free_threshold: float = 500.0) -> dict:
    sub = round(max(0.0, float(subtotal)), 2)
    tax = round(sub * gst_rate, 2)
    delivery = 0.0 if (sub == 0.0 or sub >= free_threshold) else round(base_delivery, 2)
    total = round(sub + tax + delivery, 2)
    return {
        "subtotal": sub,
        "tax_amount": tax,
        "delivery_fee": delivery,
        "total_amount": total,
    }
