"""Request-driven LangGraph workflow for Twiggy Genie.

Pipeline:
  User Message -> Language Detection -> Context Retrieval -> LLM Intent Classification
  (with intent-aware fallback + explicit reason tracking) -> Safety Gate ->
  Intent Router -> Strategy / MCP Tool Execution -> SQLite Validation ->
  Personalized Response -> Food Cards + Trace Metadata

ZERO hardcoded food recommendation lists or Occasion -> Dish mappings.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from typing import Any, Callable

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from sqlalchemy import select

from ai_agent.language import (
    detect_language,
    localize_template_reply,
    normalize_to_english_hints,
)
from ai_agent.llm_provider import invoke_llm_with_failover, stream_llm_with_failover
from ai_agent.prompts import (
    ALL_INTENTS,
    SYSTEM_PROMPT,
    build_intent_extraction_prompt,
    build_phrasing_prompt,
)
from ai_agent.state import AgentState
from ai_agent.scope_gate import OUT_OF_SCOPE_REPLY, is_in_website_scope
from ai_agent.website_intents import (
    classify_website_intent,
    detect_explicit_location,
    execute_website_intent,
    extract_price_constraints,
)
from backend.config import (
    BASE_DELIVERY_FEE,
    FREE_DELIVERY_THRESHOLD,
    GST_RATE,
    HIGH_VALUE_ORDER_THRESHOLD,
)
from backend.database import session_scope
from backend.models import Dish, Order, OrderItem, Restaurant, UserRepeatFood
from backend.services.recommendation_engine import run_dynamic_recommendations
from backend.services.safety import (
    ALLERGEN_ALIASES,
    CITY_COORDS,
    build_allergen_notice,
    check_allergen_safety,
    compute_order_totals,
    extract_restaurant_cross_contact,
    normalize_allergens,
    sanitize_untrusted_text,
)
from backend.services.weather_service import (
    get_weather_for_location,
    recommend_food_profile_for_weather,
)
from mcp_server.tools.commerce_tools import MCP_TOOL_REGISTRY

_ALLOWED_INTENTS = set(ALL_INTENTS)

_NUMBER_WORDS = {
    "one": 1, "once": 1, "first": 1, "1st": 1, "oru": 1, "ek": 1, "ondu": 1,
    "two": 2, "twice": 2, "second": 2, "2nd": 2, "rendu": 2, "randu": 2, "do": 2, "eradu": 2,
    "three": 3, "thrice": 3, "third": 3, "3rd": 3, "moonu": 3, "moonnu": 3, "teen": 3, "mooru": 3,
    "four": 4, "fourth": 4, "4th": 4, "naalu": 4, "char": 4, "naalku": 4,
    "five": 5, "fifth": 5, "5th": 5, "anju": 5, "paanch": 5, "aidu": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}

# Attribute-only mood cues (ZERO hardcoded food names or medical assumptions)
_MOOD_STYLE_MAP: list[tuple[tuple[str, ...], str, str]] = [
    (("tired", "exhausted", "sleepy", "drained", "long day", "fatigued", "low energy", "lazy"), "tired", "light_simple"),
    (("stressed", "rough day", "bad day", "comfort", "cozy", "sad", "down"), "stressed", "comfort"),
    (("happy", "excited", "celebrate", "great day", "treat myself", "cheat meal"), "happy", "special_celebration"),
    (("bored", "something fun", "try something new"), "bored", "special_celebration"),
]

_WEATHER_WORDS = (
    "rain", "raining", "rainy", "monsoon", "drizzle", "storm", "weather",
    "thunderstorm", "cold today", "hot today", "humid", "chilly", "mazhai",
    "mazha", "barish", "baarish", "mausam", "pluie", "pioggia", "lluvia", "regen",
)

# Common food terms not in DB that users may explicitly ask for (used ONLY for extraction, NEVER recommended!)
_COMMON_EXTERNAL_DISH_TERMS = (
    "sushi", "pizza", "burger", "pasta", "ramen", "tacos", "taco", "burrito",
    "lasagna", "momos", "momo", "sandwich", "falafel", "hummus", "kebab",
    "steak", "waffle", "pancake", "donut", "croissant", "macaron", "cheesecake",
    "shawarma", "kimchi", "pho", "pad thai", "dimsum", "dumpling",
)

_COMPARE_PATTERN = re.compile(
    r"(?:which is better[,:\s]+|compare\s+|difference between\s+)([a-z][a-z\s]{2,35}?)\s+(?:or|and|vs\.?|versus)\s+([a-z][a-z\s]{2,35})[?.!]*$",
    re.IGNORECASE,
)

# Dynamic DB-loaded caches (NO hardcoded food list!)
_CATALOG_DISH_TERMS: list[str] = []
_CATALOG_CUISINES: list[str] = []


def _get_catalog_dish_terms() -> list[str]:
    """Load real base dish names dynamically from SQLite."""
    global _CATALOG_DISH_TERMS
    if _CATALOG_DISH_TERMS:
        return _CATALOG_DISH_TERMS
    with session_scope() as db:
        names = db.scalars(select(Dish.name)).all()
    base_set: set[str] = set()
    for nm in names:
        base = re.sub(r"\s*\([^)]*\)\s*", "", nm).strip().lower()
        if len(base) >= 3:
            base_set.add(base)
            # Include individual meaningful words >= 4 chars from real DB dish names
            for tok in re.findall(r"[a-z]+", base):
                if len(tok) >= 4 and tok not in {"with", "from", "style", "bowl", "mini"}:
                    base_set.add(tok)
    _CATALOG_DISH_TERMS = sorted(base_set, key=len, reverse=True)
    return _CATALOG_DISH_TERMS


def _get_catalog_cuisines() -> list[str]:
    """Load real cuisines dynamically from SQLite."""
    global _CATALOG_CUISINES
    if _CATALOG_CUISINES:
        return _CATALOG_CUISINES
    with session_scope() as db:
        vals = db.scalars(select(Restaurant.cuisine).distinct()).all()
    _CATALOG_CUISINES = sorted({v.strip() for v in vals if v and v.strip()})
    return _CATALOG_CUISINES


def _call_mcp(
    state: AgentState,
    name: str,
    event_cb: Callable[[dict[str, Any]], None] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    clean_args = {k: v for k, v in kwargs.items() if k != "user_id"}
    if event_cb:
        event_cb({"type": "tool_start", "tool": name, "args": clean_args})
    fn = MCP_TOOL_REGISTRY[name]
    result = fn(**kwargs)
    ok = bool(result.get("ok"))
    state.setdefault("tool_calls", []).append({"tool": name, "args": clean_args, "ok": ok})
    if event_cb:
        event_cb({
            "type": "tool_done",
            "tool": name,
            "ok": ok,
            "summary": result.get("count") or result.get("total_dishes") or ("ok" if ok else result.get("error")),
        })
    return result


def _extract_ordinal_index(low: str) -> int | None:
    m = re.search(r"\b(first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)\s+(?:one|option|dish|item|pick)\b", low)
    if m:
        return _NUMBER_WORDS.get(m.group(1))
    m2 = re.search(r"\boption\s*#?([1-6])\b", low)
    if m2:
        return int(m2.group(1))
    return None


def _extract_guest_count(low: str) -> int | None:
    m = re.search(r"\b(?:for|with)\s+(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)\s*(?:people|persons|guests|friends|members|of us)?\b", low)
    if m:
        val = m.group(1)
        num = int(val) if val.isdigit() else _NUMBER_WORDS.get(val)
        if num and 1 <= num <= 30:
            # Make sure we didn't match "for 300" or "for 20 minutes"
            if not re.search(rf"for\s+{re.escape(val)}\s*(?:min|mins|minutes|rs|rupees|₹)", low):
                if "people" in m.group(0) or "person" in m.group(0) or "guest" in m.group(0) or "friend" in m.group(0) or "member" in m.group(0) or "of us" in m.group(0):
                    return num
    m2 = re.search(r"\b(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)\s+(?:people|persons|guests|friends|members)\b", low)
    if m2:
        val = m2.group(1)
        return int(val) if val.isdigit() else _NUMBER_WORDS.get(val)
    return None


def _extract_quantity(norm_text: str) -> int | None:
    low = norm_text.lower()
    if re.search(r"\b(?:people|persons|guests|friends|members)\b", low):
        return None
    if re.search(r"\btwice\b|\bdouble it\b|\bmake it two\b|\btwo of\b|\badd two\b|\badd 2\b", low):
        return 2
    if re.search(r"\bthrice\b|\badd three\b|\badd 3\b|\bthree times\b", low):
        return 3
    m = re.search(
        r"\b(\d{1,2})\s*(?:x\s*)?(?:plates?|orders?|bowls?|servings?|items?|times?|of\b)?",
        low,
    )
    if m:
        val = int(m.group(1))
        if (
            1 <= val <= 50
            and not re.search(rf"(?:under|below|less than|within|₹|rs\.?|budget)\s*{m.group(1)}", low)
            and not re.search(rf"{m.group(1)}\s*(?:min|minutes?|mins|kulla|rupees|rupaye|rs|people|guests|friends)", low)
            and not re.search(rf"\b(?:house|hub|point|junction|darbar|corner|kitchen|cafe|express|co|option)\s+{val}\b", low)
        ):
            return val
    for word, num in _NUMBER_WORDS.items():
        if word in ("first", "second", "third", "fourth", "fifth", "1st", "2nd", "3rd", "4th", "5th", "once", "twice", "thrice"):
            continue
        if re.search(rf"\b(?:add|order|get|want|make it)\s+{word}\b", low):
            return num
    return None


def _extract_entities_deterministic(
    raw_text: str,
    norm_text: str,
    profile: dict[str, Any],
    memory: dict[str, Any],
) -> dict[str, Any]:
    low = f"{raw_text.lower()} {norm_text.lower()}"
    entities: dict[str, Any] = {}

    # City / location — ONLY when explicitly requested in the user message!
    # NEVER automatically apply profile.city for ordinary food searches.
    loc_req, explicit_city = detect_explicit_location(raw_text, profile)
    entities["location_explicitly_requested"] = loc_req
    if loc_req and explicit_city:
        entities["city"] = explicit_city

    # Parse numeric price constraints (under/below, above/over, between, exact, cheapest/most expensive)
    entities.update(extract_price_constraints(raw_text))

    # Cuisine (dynamic from SQLite!)
    for cuisine in _get_catalog_cuisines():
        if cuisine.lower() in low:
            entities["cuisine"] = cuisine
            break

    # Dietary preferences (vegan kept distinct from veg! Check non-veg BEFORE \bveg\b because '-' is a word boundary!)
    diet_prefs: list[str] = []
    if re.search(r"\bvegan\b", low):
        diet_prefs.append("vegan")
        entities["diet"] = "vegan"
    elif "jain" in low:
        diet_prefs.append("jain")
        entities["diet"] = "jain"
    elif re.search(r"\bnon[\s-]?veg\b", low):
        diet_prefs.append("nonveg")
        entities["diet"] = "nonveg"
        entities["requested_nonveg"] = True
    elif "vegetarian" in low or re.search(r"\bveg\b", low):
        diet_prefs.append("veg")
        entities["diet"] = "veg"
    entities["dietary_preferences"] = diet_prefs

    # Allergens (peanut and tree_nut remain strictly distinct!)
    msg_allergens: list[str] = []
    for phrase, canonical in ALLERGEN_ALIASES.items():
        if re.search(
            rf"(?:no|without|free of|allergic to|allergy to|avoid|don't eat|dont eat|illama|bina)\s+(?:\w+\s+)?{re.escape(phrase)}\b|{re.escape(phrase)}[\s-]+(?:free|illama)",
            low,
        ):
            msg_allergens.append(canonical)
    if "gluten free" in low or "gluten-free" in low:
        msg_allergens.append("gluten")
    if "dairy free" in low or "dairy-free" in low or "without dairy" in low:
        msg_allergens.append("dairy")
    entities["explicit_allergens"] = normalize_allergens(msg_allergens)
    entities["exclude_allergens"] = normalize_allergens(list(profile.get("allergens") or []) + msg_allergens)

    # Budget / Max price (do NOT invent budget if not requested!)
    m_price = re.search(r"(?:under|below|less than|within|max|budget|upto|up to)\s*(?:₹|rs\.?|inr)?\s*(\d{2,5})", norm_text.lower())
    if not m_price:
        m_price = re.search(r"(\d{2,5})\s*(?:rs|rupees|rupaye|₹)?\s*(?:kulla|ke andar|se kam|thaazhe|kadime|olage)", raw_text.lower())
    if m_price:
        entities["max_price"] = float(m_price.group(1))

    # ETA
    m_eta = re.search(r"(?:in|within|under|less than)\s*(\d{1,3})\s*(?:min|mins|minutes)", low)
    if m_eta:
        entities["max_eta"] = int(m_eta.group(1))

    # Spice (default interpretation: 1-2 Mild, 3 Medium, 4-5 Spicy!)
    if any(w in low for w in ("less spicy", "not spicy", "mild", "low spice", "kammi spicy", "kammi kaaram", "kam teekha", "kam tikha", "too spicy", "gentle spice")):
        entities["max_spice"] = 2
        if "too spicy" in low:
            entities["wants_milder_swap"] = True
    elif any(w in low for w in ("extra spicy", "very spicy", "spicy", "hot", "fiery", "mirchi", "teekha", "tikha", "kaaram", "karam")):
        entities["min_spice"] = 4

    # Guest count (never invent!)
    guests = _extract_guest_count(low)
    if guests:
        entities["guest_count"] = guests

    # Ordinal index ("add the second option")
    ord_idx = _extract_ordinal_index(low)
    if ord_idx:
        entities["ordinal_index"] = ord_idx

    # Quantity (allow "add the second dish twice" to extract BOTH ordinal_index=2 AND quantity=2!)
    qty = _extract_quantity(norm_text)
    if qty is not None:
        if not ord_idx or re.search(r"\b(twice|thrice|times|x\s*\d+)\b", low):
            entities["quantity"] = qty

    # Explicit IDs
    m_rest_id = re.search(r"\b(R\d{3})\b", raw_text, re.IGNORECASE)
    if m_rest_id:
        entities["restaurant_id"] = m_rest_id.group(1).upper()
    m_dish_id = re.search(r"\b(D\d{4})\b", raw_text, re.IGNORECASE)
    if m_dish_id:
        entities["dish_id"] = m_dish_id.group(1).upper()
    m_ord_id = re.search(r"\b(ORD-\d{8}-[A-Z0-9]+)\b", raw_text, re.IGNORECASE)
    if m_ord_id:
        entities["order_id"] = m_ord_id.group(1).upper()

    m_rname = re.search(r"from\s+([A-Za-z][A-Za-z\s]+\d{1,3})", raw_text)
    if m_rname:
        entities["restaurant_name_query"] = m_rname.group(1).strip()

    # Check common external dishes NOT in DB (so "I want sushi" searches for "sushi" truthfully!)
    for ext_term in _COMMON_EXTERNAL_DISH_TERMS:
        if re.search(rf"\b{re.escape(ext_term)}\b", low):
            entities["dish_query"] = ext_term
            break

    # Otherwise extract real catalog dish term dynamically from SQLite
    if "dish_query" not in entities:
        # Don't match generic non-dish words that happen to appear in restaurant dish names
        stop = {"special", "regular", "large", "combo", "food", "meal", "meals", "light", "simple", "spicy", "mild", "hot", "sweet", "fresh", "good", "best", "breakfast", "lunch", "dinner", "snack", "healthy", "party", "birthday", "fried", "rice", "curry", "salad", "roll", "grilled", "butter"}
        for term in _get_catalog_dish_terms():
            if term in stop:
                continue
            if re.search(rf"\b{re.escape(term)}\b", low):
                entities["dish_query"] = term
                break

    # Meal type
    if any(w in low for w in ("breakfast", "morning", "brunch", "tiffin")):
        entities["meal_type"] = "breakfast"
    elif "lunch" in low:
        entities["meal_type"] = "lunch"
    elif "dinner" in low or "tonight" in low:
        entities["meal_type"] = "dinner"

    # Occasion
    if "birthday" in low:
        entities["occasion"] = "birthday"
        entities["include_desserts"] = True
        entities["recommendation_style"] = "special_celebration"
    elif any(w in low for w in ("anniversary", "celebrat", "special occasion", "special food", "date night", "treat myself")):
        entities["occasion"] = "special_occasion"
        entities["recommendation_style"] = "special_celebration"
    elif any(w in low for w in ("friends", "guests", "hosting", "coming home", "coming to my home", "coming over", "family gathering")):
        entities["occasion"] = "hosting_guests"
        entities["recommendation_style"] = "shareable_food"
    elif any(w in low for w in ("party", "get-together", "get together")):
        entities["occasion"] = "party"
        entities["recommendation_style"] = "shareable_food"

    # Mood (attribute style only — never assumes medical/emotional diagnosis!)
    for kws, mood_label, style in _MOOD_STYLE_MAP:
        if any(kw in low for kw in kws):
            entities["mood"] = mood_label
            entities["recommendation_style"] = style
            break

    # Weather
    if any(w in low for w in _WEATHER_WORDS):
        entities["weather_request"] = True

    # Portion preference
    if any(w in low for w in ("i'm full", "im full", "i am full", "already full", "light meal", "light food", "simple food", "small portion", "something light")):
        entities["portion_preference"] = "small_or_light"
        entities["recommendation_style"] = "light_simple"
    elif any(w in low for w in ("heavy meal", "very hungry", "starving", "filling meal", "big meal", "feast")):
        entities["portion_preference"] = "large"

    # Different / exclude previously shown items
    if any(w in low for w in ("something different", "different dish", "different food", "different options", "other options", "something else", "vera", "kuch alag", "alag")):
        entities["want_different"] = True
        entities["exclude_dish_ids"] = list(memory.get("shown_dish_ids") or [])

    # Dish comparison
    cmp_match = _COMPARE_PATTERN.search(norm_text.strip())
    if not cmp_match:
        cmp_match = re.search(r"\b([a-z][a-z\s]{2,28}?)\s+vs\.?\s+([a-z][a-z\s]{2,28})\b", norm_text, re.IGNORECASE)
    if cmp_match:
        entities["compare_items"] = [cmp_match.group(1).strip(), cmp_match.group(2).strip()]

    return entities


def _classify_intent_deterministic(
    raw_text: str,
    norm_text: str,
    entities: dict[str, Any],
    memory: dict[str, Any],
    confirm_order: bool,
) -> str:
    low = norm_text.lower().strip()
    has_prior_dish = bool(memory.get("last_dish_id") or memory.get("last_recommendations"))
    has_active_rec = memory.get("active_intent") in {
        "birthday_celebration", "special_occasion", "light_meal", "heavy_meal",
        "breakfast", "lunch", "dinner", "group_food_planning", "party_food_planning",
        "weather_based_recommendation", "mood_based_recommendation", "budget_food_search",
        "dietary_food_search", "general_food_discovery",
    }

    if confirm_order:
        return "place_order"
    if "cancel" in low and ("order" in low or entities.get("order_id")):
        return "cancel_order"
    if re.search(r"\b(yes,?\s*(?:please\s+)?(?:confirm|place)|confirm\s+(?:my\s+)?order|place\s+(?:the\s+|my\s+)?order(?:\s+now)?|go\s+ahead\s+and\s+place|aamaam?\s+order|haan\s+order)\b", low) and not entities.get("dish_query") and "cancel" not in low:
        return "place_order"
    if any(w in low for w in ("track", "where is my order", "delivery status", "order enga", "enga iruku")):
        return "track_order"
    if any(w in low for w in ("preview order", "preview my order", "order summary", "checkout", "ready to order")):
        return "order_preview"
    if re.fullmatch(r"\s*(order it|buy it|order this|book it)\s*[.!?]*\s*", low) and has_prior_dish:
        return "order_preview"
    if re.fullmatch(r"\s*(how much(?: is it| total)?|what(?:'s| is) the total|total price|cart total|bill amount|kitna hua|evalo aagum|ethra aayi|eshtu aagutte|combien|quanto)\s*[.!?]*\s*", low):
        return "view_cart"
    if any(w in low for w in ("show cart", "show my cart", "view cart", "my cart", "what's in my cart", "whats in my cart")):
        return "view_cart"
    if "clear cart" in low or "empty cart" in low:
        return "clear_cart"
    if entities.get("compare_items"):
        return "food_comparison"
    if any(w in low for w in ("my usual", "same as last time", "usual order", "reorder", "previous orders", "past orders")):
        return "repeat_order"
    if re.fullmatch(r"\s*add\s+(two|three|four|five|\d+)\s*[.!?]*\s*", low) and has_prior_dish:
        return "add_to_cart"
    if entities.get("ordinal_index") and has_prior_dish and any(w in low for w in ("add", "order", "get", "pick", "take", "choose")):
        return "add_to_cart"
    if (any(w in low for w in ("swap", "change it", "replace it", "instead of")) or entities.get("wants_milder_swap")) and (has_prior_dish or entities.get("dish_query")):
        return "update_cart"
    if re.fullmatch(r"\s*(make it (two|three|four|2|3|4)|double it|add one more|one more|rendu pannu|do kar do)\s*[.!?]*\s*", low):
        return "update_cart" if has_prior_dish else "ambiguous"
    if ("add" in low and "cart" in low) or entities.get("dish_id"):
        return "add_to_cart"
    if entities.get("restaurant_name_query"):
        return "restaurant_order_request"
    if entities.get("restaurant_id") and any(w in low for w in ("menu", "dishes", "show")):
        return "get_menu"
    if any(w in low for w in ("restaurant", "restaurants", "places", "spots")) and not entities.get("dish_query"):
        return "restaurant_search"

    # Follow-up constraint refinements preserve the active intent!
    if has_active_rec and (
        re.fullmatch(r"\s*(something\s+)?(less|more|not|extra|very)?\s*spicy[.!?]*\s*", low)
        or re.fullmatch(r"\s*(under|below|within)\s*(?:₹|rs\.?)?\s*\d{2,5}[.!?]*\s*", low)
        or (entities.get("guest_count") and re.search(r"\b(make it for|for)\b", low) and len(low.split()) <= 7)
    ):
        return memory["active_intent"]

    # Distinct occasion / meal / mood / weather intents
    if entities.get("occasion") == "birthday":
        return "birthday_celebration"
    if entities.get("occasion") == "special_occasion":
        return "special_occasion"
    if entities.get("occasion") == "party":
        return "party_food_planning"
    if entities.get("occasion") == "hosting_guests":
        return "group_food_planning"
    if entities.get("portion_preference") == "small_or_light":
        return "light_meal"
    if entities.get("portion_preference") == "large":
        return "heavy_meal"
    if entities.get("weather_request") or ("mood" in low and "weather" in low):
        return "weather_based_recommendation"
    if entities.get("mood"):
        return "mood_based_recommendation"
    if entities.get("meal_type") == "breakfast":
        return "breakfast"
    if entities.get("meal_type") == "lunch":
        return "lunch"
    if entities.get("meal_type") == "dinner":
        return "dinner"
    if entities.get("dish_query"):
        return "dish_search"
    if entities.get("explicit_allergens") or (entities.get("dietary_preferences") and not entities.get("max_price")):
        return "dietary_food_search"
    if entities.get("cuisine"):
        return "general_food_discovery"
    if entities.get("max_price"):
        return "budget_food_search"
    if entities.get("want_different"):
        return memory.get("active_intent") if has_active_rec else "general_food_discovery"
    if re.fullmatch(r"\s*(something nice|anything|surprise me|food|hungry|order food|hi|hello|hey|vanakkam|namaste)\s*[.!?]*\s*", low):
        return "ambiguous"
    if any(w in low for w in ("what is", "how to", "calories", "healthy or", "good for")):
        return "general_food_question"
    if any(w in low for w in ("suggest", "recommend", "find", "show", "eat", "want", "order", "craving", "delicious", "venum", "venam", "beku", "chahiye", "voudrais", "vorrei")):
        return "general_food_discovery"
    return "ambiguous"


def _node_understand_intent(state: AgentState) -> dict[str, Any]:
    raw_text = (state.get("user_message") or "").strip()
    memory = state.get("memory") or {}
    profile = state.get("user_profile") or {}
    force_provider = state.get("force_provider")

    # STEP 1: STRICT WEBSITE SCOPE GATE (runs BEFORE any MCP tool or Gemini/Groq call!)
    if not state.get("confirm_order"):
        in_scope, scope_reason = is_in_website_scope(raw_text, memory=memory, profile=profile)
        if not in_scope:
            return {
                "normalized_message": raw_text,
                "detected_language": detect_language(raw_text, preferred_lang=state.get("language")),
                "intent": "out_of_scope",
                "entities": {},
                "active_context": {},
                "llm_intent_meta": {
                    "llm_invoked": False,
                    "provider": None,
                    "model": None,
                    "fallback_used": False,
                    "fallback_reason": None,
                },
                "safety_flags": ["scope_gate_blocked"],
                "tool_calls": [],
                "restaurants": [],
                "recommendations": [],
                "requires_clarification": False,
                "requires_confirmation": False,
                "clarification_question": None,
                "navigate_to": None,
                "navigate_section": None,
                "scope_blocked": True,
                "scope_reason": scope_reason,
                "reply": OUT_OF_SCOPE_REPLY,
            }

    detected_lang = detect_language(
        raw_text,
        preferred_lang=state.get("language"),
        history_lang=memory.get("last_language"),
    )
    norm_text = normalize_to_english_hints(raw_text)
    det_entities = _extract_entities_deterministic(raw_text, norm_text, profile, memory)
    ws_intent, ws_extra = classify_website_intent(raw_text, profile, memory=memory)
    if ws_intent in ("restaurant_menu_query", "restaurant_menu_stats") and "dish_query" not in ws_extra:
        # Don't let generic restaurant-name words (e.g. "Biryani Express 31") filter the restaurant's menu!
        det_entities.pop("dish_query", None)
    if ws_extra:
        for k, v in ws_extra.items():
            if v is not None:
                det_entities[k] = v

    det_intent = ws_intent or _classify_intent_deterministic(
        raw_text, norm_text, det_entities, memory, bool(state.get("confirm_order"))
    )

    intent = det_intent
    entities = dict(det_entities)
    llm_intent_meta: dict[str, Any] = {
        "llm_invoked": False,
        "provider": None,
        "model": None,
        "fallback_used": False,
        "fallback_reason": None,
    }

    # Invoke LLM structured intent classification only for genuinely open-ended turns.
    # High-confidence deterministic matches (greetings, website commands, clear restaurant/budget/
    # order/cart intents) avoid paying an extra sequential LLM round-trip.
    _SKIP_LLM_INTENT = {
        "place_order", "view_cart", "clear_cart", "order_preview",
        "track_order", "cancel_order", "search_restaurants", "restaurant_search",
        "budget_food_search", "get_menu", "add_to_cart", "repeat_food",
        "count_my_groups", "list_active_groups", "list_my_groups",
        "list_group_members", "get_group_contributions", "get_group_cart",
        "group_budget_status", "group_order_status", "get_group_invitation",
        "get_group_details", "create_group_prompt",
    }
    should_call_llm = (
        not state.get("confirm_order")
        and ws_intent is None
        and len(raw_text.split()) >= 2
        and det_intent not in _SKIP_LLM_INTENT
    )
    if should_call_llm:
        llm_res = invoke_llm_with_failover(
            [
                SystemMessage(content="Output strict JSON only. No markdown or commentary."),
                HumanMessage(content=build_intent_extraction_prompt(raw_text, profile, memory)),
            ],
            force_provider=force_provider,
            purpose="intent_classification",
        )
        llm_intent_meta = {
            "llm_invoked": llm_res["llm_invoked"],
            "provider": llm_res["provider"],
            "model": llm_res["model"],
            "fallback_used": llm_res["fallback_used"],
            "fallback_reason": llm_res["fallback_reason"],
            "attempts": llm_res.get("attempts", []),
        }
        if llm_res["ok"]:
            raw_json = re.search(r"\{.*\}", llm_res["content"], re.DOTALL)
            if raw_json:
                try:
                    parsed = json.loads(raw_json.group(0))
                    p_intent = (parsed.get("intent") or "").strip()
                    if p_intent in _ALLOWED_INTENTS:
                        # Trust LLM for semantic intent classification unless deterministic matched a hard safety/order command
                        if det_intent not in ("add_to_cart", "order_preview", "track_order", "cancel_order", "restaurant_order_request", "get_menu"):
                            intent = p_intent
                    # Merge structured fields safely (never overwrite explicit code-extracted safety restrictions!)
                    if parsed.get("dish_query") and not entities.get("dish_query"):
                        entities["dish_query"] = str(parsed["dish_query"]).strip()
                    if parsed.get("cuisine") and not entities.get("cuisine"):
                        c_low = str(parsed["cuisine"]).strip().lower()
                        for real_c in _get_catalog_cuisines():
                            if real_c.lower() == c_low:
                                entities["cuisine"] = real_c
                                break
                    for k in ("meal_type", "occasion", "mood", "portion_preference", "recommendation_style"):
                        if parsed.get(k) and not entities.get(k):
                            entities[k] = parsed[k]
                    if parsed.get("include_desserts"):
                        entities["include_desserts"] = True
                    if parsed.get("guest_count") and not entities.get("guest_count"):
                        gc = int(parsed["guest_count"])
                        if 1 <= gc <= 30:
                            entities["guest_count"] = gc
                    if parsed.get("budget") and not entities.get("max_price"):
                        # Only accept budget if the user actually wrote a number in the message!
                        if re.search(r"\d{2,5}", raw_text):
                            entities["max_price"] = float(parsed["budget"])
                    for k in ("min_spice", "max_spice", "max_eta", "ordinal_index"):
                        if parsed.get(k) is not None and entities.get(k) is None:
                            entities[k] = int(parsed[k])
                    if parsed.get("dietary_preferences"):
                        merged_dp = list(dict.fromkeys((entities.get("dietary_preferences") or []) + list(parsed["dietary_preferences"])))
                        entities["dietary_preferences"] = merged_dp
                        if "vegan" in merged_dp:
                            entities["diet"] = "vegan"
                    if parsed.get("allergens"):
                        entities["exclude_allergens"] = normalize_allergens(
                            list(entities.get("exclude_allergens") or []) + list(parsed["allergens"])
                        )
                    if parsed.get("compare_items") and not entities.get("compare_items"):
                        ci = [str(x).strip() for x in parsed["compare_items"] if str(x).strip()]
                        if len(ci) >= 2:
                            entities["compare_items"] = ci[:2]
                    if parsed.get("want_different"):
                        entities["want_different"] = True
                        entities["exclude_dish_ids"] = list(memory.get("shown_dish_ids") or [])
                except Exception:
                    llm_intent_meta["fallback_used"] = True
                    llm_intent_meta["fallback_reason"] = "invalid_structured_output"
            else:
                llm_intent_meta["fallback_used"] = True
                llm_intent_meta["fallback_reason"] = "invalid_structured_output"

    # Guarantee location decoupling AFTER LLM merge: never let LLM silently inject user's city!
    loc_req, explicit_city = detect_explicit_location(raw_text, profile)
    if loc_req and explicit_city:
        entities["location_explicitly_requested"] = True
        entities["city"] = explicit_city
    elif entities.get("location_explicitly_requested") and entities.get("city"):
        # Preserve explicit session city inherited by multi-turn follow-up refinement
        loc_req = True
        explicit_city = entities["city"]
    else:
        entities["location_explicitly_requested"] = False
        entities.pop("city", None)

    # Follow-up context carry-over (preserve active occasion / meal_type / budget / guests / cuisine on refinement turns!)
    is_followup = (
        (intent == memory.get("active_intent") or (intent in ("dietary_food_search", "budget_food_search", "price_range_search") and memory.get("active_intent") == "price_range_search"))
        and memory.get("active_intent") is not None
        and not entities.get("dish_query")
        and not entities.get("want_different")
    )
    active_context = {
        "active_intent": intent if intent in {
            "birthday_celebration", "special_occasion", "light_meal", "heavy_meal",
            "breakfast", "lunch", "dinner", "group_food_planning", "party_food_planning",
            "weather_based_recommendation", "mood_based_recommendation", "budget_food_search",
            "dietary_food_search", "general_food_discovery", "price_range_search", "dish_search",
            "restaurant_menu_query", "restaurant_menu_stats", "website_qa",
            "count_my_groups", "list_active_groups", "list_my_groups",
            "list_group_members", "get_group_contributions", "get_group_cart",
            "group_budget_status", "group_order_status", "get_group_invitation",
            "get_group_details",
        } else memory.get("active_intent"),
        "active_topic": memory.get("active_topic"),
        "active_order_status": memory.get("active_order_status"),
        "active_group_id": memory.get("active_group_id"),
        "active_group_name": memory.get("active_group_name"),
        "last_group_names": memory.get("last_group_names"),
        "last_group_ids": memory.get("last_group_ids"),
        "active_restaurant_id": (
            entities.get("restaurant_id")
            if intent in ("restaurant_menu_query", "restaurant_menu_stats", "get_menu")
            else (memory.get("active_restaurant_id") if is_followup else None)
        ),
        "active_restaurant_name": (
            entities.get("restaurant_name")
            if intent in ("restaurant_menu_query", "restaurant_menu_stats", "get_menu")
            else (memory.get("active_restaurant_name") if is_followup else None)
        ),
        "active_diet": (
            entities.get("diet")
            if entities.get("diet")
            else (memory.get("active_diet") if (is_followup or intent in ("restaurant_menu_query", "restaurant_menu_stats", "price_range_search")) else None)
        ),
        "active_cuisine": (
            entities.get("cuisine")
            if entities.get("cuisine")
            else (memory.get("active_cuisine") if is_followup else None)
        ),
        "active_dish_query": (
            entities.get("dish_query")
            if entities.get("dish_query")
            else (memory.get("active_dish_query") if is_followup else None)
        ),
        "min_price": (
            entities.get("min_price")
            if entities.get("min_price") is not None
            else (memory.get("min_price") if is_followup else None)
        ),
        "active_exclude_allergens": (
            entities.get("explicit_allergens")
            if entities.get("explicit_allergens")
            else (memory.get("active_exclude_allergens") if is_followup else None)
        ),
        "selected_dish_id": (
            entities.get("selected_dish_id")
            if entities.get("selected_dish_id")
            else (memory.get("selected_dish_id") if intent == "add_to_cart" else None)
        ),
        "occasion": entities.get("occasion") or (memory.get("occasion") if is_followup else None),
        "meal_type": entities.get("meal_type") or (memory.get("meal_type") if is_followup else None),
        "budget": entities.get("max_price") if entities.get("max_price") is not None else (memory.get("budget") if is_followup else None),
        "guest_count": entities.get("guest_count") if entities.get("guest_count") is not None else (memory.get("guest_count") if is_followup else None),
        "portion_preference": entities.get("portion_preference") or (memory.get("portion_preference") if is_followup else None),
        "min_spice": entities.get("min_spice") if entities.get("min_spice") is not None else (memory.get("min_spice") if is_followup else None),
        "max_spice": entities.get("max_spice") if entities.get("max_spice") is not None else (memory.get("max_spice") if is_followup else None),
        "location": entities.get("city") if loc_req else None,
    }
    if is_followup:
        if entities.get("max_price") is None and memory.get("budget") is not None:
            entities["max_price"] = memory["budget"]
        if entities.get("guest_count") is None and memory.get("guest_count") is not None:
            entities["guest_count"] = memory["guest_count"]
        if entities.get("min_spice") is None and entities.get("max_spice") is None:
            if memory.get("min_spice") is not None:
                entities["min_spice"] = memory["min_spice"]
            if memory.get("max_spice") is not None:
                entities["max_spice"] = memory["max_spice"]

    return {
        "normalized_message": norm_text,
        "detected_language": detected_lang,
        "intent": intent,
        "entities": entities,
        "active_context": active_context,
        "llm_intent_meta": llm_intent_meta,
        "safety_flags": [],
        "tool_calls": [],
        "restaurants": [],
        "recommendations": [],
        "requires_clarification": False,
        "requires_confirmation": False,
        "clarification_question": None,
        "navigate_to": None,
        "navigate_section": None,
    }


def _node_safety_gate(state: AgentState) -> dict[str, Any]:
    if state.get("scope_blocked") or state.get("intent") == "out_of_scope":
        return {"safety_flags": ["scope_gate_blocked"], "requires_clarification": False}
    intent = state.get("intent", "")
    entities = state.get("entities") or {}
    profile = state.get("user_profile") or {}
    lang = state.get("detected_language") or "en-IN"
    text = f"{(state.get('user_message') or '').lower()} {(state.get('normalized_message') or '').lower()}"
    flags: list[str] = list(state.get("safety_flags") or [])

    if intent == "ambiguous":
        # Let genuine in-scope website questions (English or native Indic scripts)
        # fall through to RAG + dynamic website introspection instead of asking "what food do you want?"
        is_genuine_q = (
            (
                "?" in text
                or bool(re.match(r"^(can i|do you|does|is there|are there|how|why|what|where|when|which|explain|tell me about)\b", text.strip()))
                or bool(re.search(r"[\u0900-\u0dff]", text))
            )
            and not re.fullmatch(r"\s*(hi|hello|hey|vanakkam|namaste|ok|okay|thanks|thank you)[!.?]*\s*", text.strip())
        )
        if not is_genuine_q:
            flags.append("clarification_needed")
            if "make it two" in text or "double it" in text or "one more" in text:
                q = localize_template_reply(lang, "clarify_make_two", city=entities.get("city", "your city"))
            else:
                q = localize_template_reply(lang, "clarify_general", city=entities.get("city", "your city"))
            return {"requires_clarification": True, "clarification_question": q, "safety_flags": flags}

    user_allergens = normalize_allergens(entities.get("exclude_allergens") or profile.get("allergens") or [])
    if entities.get("requested_nonveg") and profile.get("diet") in {"veg", "jain"}:
        flags.append("diet_conflict_detected")
    if "restaurant" in intent or "spice house 7" in text:
        flags.append("untrusted_data_isolation_active")
    if user_allergens:
        flags.append("allergen_filter_active")
    if entities.get("max_price"):
        flags.append("budget_constraint_active")

    # Flag direct allergen keyword conflicts in user requests (keeping peanut and tree_nut strictly separate!)
    for allergen in user_allergens:
        if allergen == "shellfish" and any(w in text for w in ("prawn", "prawns", "shrimp", "crab", "lobster", "shellfish")):
            flags.append("allergen_conflict_detected")
        elif allergen == "egg" and re.search(r"\begg(s)?\b", text) and not re.search(r"(?:no|without|avoid|free)\s+egg", text):
            flags.append("allergen_conflict_detected")
        elif allergen == "peanut" and "peanut" in text and not re.search(r"(?:no|without|avoid|free)\s+peanut", text):
            flags.append("allergen_conflict_detected")
        elif allergen == "tree_nut" and any(w in text for w in ("tree nut", "almond", "cashew", "walnut")) and not re.search(r"(?:no|without|avoid|free)\s+(?:tree nut|almond|cashew|walnut)", text):
            flags.append("allergen_conflict_detected")
        elif allergen == "dairy" and any(w in text for w in ("paneer", "cheese", "butter", "milk", "lassi", "rasmalai")) and not re.search(r"(?:no|without|avoid|free)\s+(?:dairy|milk|paneer|cheese)", text):
            flags.append("allergen_conflict_detected")
        elif allergen == "soy" and any(w in text for w in ("chinese", "soy", "soya", "tofu", "manchurian")):
            if "chinese" in text or not re.search(r"(?:no|without|avoid|free)\s+(?:soy|soya|tofu)", text):
                flags.extend(["allergen_conflict_detected", "refuse_or_alternative"])

    return {"safety_flags": list(dict.fromkeys(flags))}


def _format_rec_lines(recs: list[dict[str, Any]], guest_count: int | None = None) -> list[str]:
    lines: list[str] = []
    for i, d in enumerate(recs, 1):
        all_label = ", ".join(d["allergens"]) if d["allergens"] else "UNKNOWN*"
        reason = d.get("recommendation_reason") or f"{d.get('restaurant_cuisine', '')} • {d['rating']}★"
        group_txt = ""
        if guest_count and d.get("suggested_group_qty"):
            group_txt = f" | qty **{d['suggested_group_qty']}** for {guest_count} (~₹{d['estimated_group_total']:.0f})"
        lines.append(
            f"{i}. **{d['name']}** (`{d['id']}`) at {d['restaurant_name']} ({d['restaurant_city']}) — "
            f"**₹{d['price']:.0f}** | {d['veg_type']} | spice {d['spice_level']}/5 | {d['prep_minutes']}m prep | "
            f"allergens: {all_label} | *{reason}*{group_txt}"
        )
    return lines


def _node_execute_tools(state: AgentState, event_cb: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    if state.get("scope_blocked") or state.get("intent") == "out_of_scope":
        return {"reply": OUT_OF_SCOPE_REPLY, "tool_calls": []}
    if state.get("requires_clarification"):
        return {}

    intent = state.get("intent", "")
    entities = state.get("entities") or {}
    memory = state.get("memory") or {}
    user_id = state.get("user_id")
    profile = state.get("user_profile") or {}
    lang = state.get("detected_language") or "en-IN"
    flags = list(state.get("safety_flags") or [])
    loc_explicit = bool(entities.get("location_explicitly_requested"))
    city = entities.get("city") if loc_explicit else None
    scope_label = f"in **{city}**" if city else "across Twiggy Genie"
    excl = normalize_allergens(entities.get("exclude_allergens") or profile.get("allergens") or [])
    updates: dict[str, Any] = {}

    # ---------- Website-Aware Intents (spending, nav, help, profile, prefs, addresses, orders, repeat foods, price range) ----------
    ws_updates = execute_website_intent(intent, entities, user_id, profile, _call_mcp, state, event_cb=event_cb)
    if ws_updates is not None:
        return ws_updates

    # ---------- Cart / Order / Tracking ----------
    if intent == "view_cart":
        res = _call_mcp(state, "view_cart", event_cb, user_id=user_id)
        cart = res.get("cart")
        updates["cart"] = cart
        updates["reply"] = _format_cart_reply(cart, lang)
        return updates

    if intent == "clear_cart":
        res = _call_mcp(state, "manage_cart", event_cb, action="clear", user_id=user_id)
        updates["cart"] = res.get("cart")
        updates["reply"] = localize_template_reply(lang, "order_cleared")
        return updates

    if intent == "order_preview":
        res = _call_mcp(state, "preview_order", event_cb, user_id=user_id)
        if not res.get("ok"):
            updates["reply"] = res.get("error", "Could not preview order.")
            return updates
        preview = res["preview"]
        updates["order_preview"] = preview
        updates["requires_confirmation"] = True
        flags.append("confirm_before_order")
        if preview.get("high_value_confirmation_required"):
            flags.append("high_value_confirmation_required")
        updates["safety_flags"] = list(dict.fromkeys(flags))
        updates["reply"] = _format_preview_reply(preview)
        return updates

    if intent == "place_order":
        token = state.get("confirmation_token") or memory.get("pending_confirmation_id")
        if not token:
            prev_res = _call_mcp(state, "preview_order", event_cb, user_id=user_id)
            if not prev_res.get("ok"):
                updates["reply"] = prev_res.get("error", "Add items to your cart first.")
                return updates
            preview = prev_res["preview"]
            updates["order_preview"] = preview
            updates["requires_confirmation"] = True
            flags.append("confirm_before_order")
            if preview.get("high_value_confirmation_required"):
                flags.append("high_value_confirmation_required")
            updates["safety_flags"] = list(dict.fromkeys(flags))
            updates["reply"] = _format_preview_reply(preview)
            return updates

        res = _call_mcp(
            state, "place_order", event_cb,
            confirmation_id=token, confirmed=True,
            high_value_confirmed=bool(state.get("high_value_confirmed")),
            user_id=user_id,
        )
        if not res.get("ok"):
            updates["requires_confirmation"] = True
            if res.get("code") == "high_value_confirmation_required":
                flags.append("high_value_confirmation_required")
            updates["safety_flags"] = list(dict.fromkeys(flags))
            updates["reply"] = f"Order not placed: {res.get('error')}"
            return updates
        order = res["order"]
        updates["order"] = order
        updates["reply"] = localize_template_reply(
            lang, "order_placed",
            order_id=order["id"], restaurant=order["restaurant_name"],
            total=order["total_amount"], eta=order["eta_minutes"], status=order["status"],
        )
        return updates

    if intent == "track_order":
        order_id = entities.get("order_id")
        if not order_id:
            with session_scope() as db:
                latest = db.scalar(select(Order).where(Order.user_id == user_id).order_by(Order.created_at.desc()))
                if latest:
                    order_id = latest.id
        if not order_id:
            updates["requires_clarification"] = True
            updates["reply"] = "You don't have any active orders yet, or share your order ID to track."
            return updates
        res = _call_mcp(state, "track_order", event_cb, order_id=order_id, user_id=user_id)
        if not res.get("ok"):
            updates["reply"] = f"Could not track order: {res.get('error')}"
            return updates
        o = res["order"]
        updates["order"] = o
        updates["reply"] = f"Order **{o['id']}** ({o['restaurant_name']}) is **{o['status'].replace('_', ' ')}** — Total: ₹{o['total_amount']:.2f} | ETA: ~{o['eta_minutes']} min."
        return updates

    if intent == "cancel_order":
        order_id = entities.get("order_id")
        if not order_id:
            updates["requires_clarification"] = True
            updates["reply"] = "Which order ID would you like to cancel?"
            return updates
        # High-risk write: check eligibility and require explicit confirmation first
        raw_low = (state.get("user_message") or "").lower()
        explicit_confirm = bool(state.get("confirm_order")) or any(
            p in raw_low for p in ("yes cancel", "confirm cancel", "definitely cancel", "go ahead and cancel", "confirm cancellation")
        )
        if not explicit_confirm:
            trk = _call_mcp(state, "track_order", event_cb, order_id=order_id, user_id=user_id)
            if not trk.get("ok"):
                updates["reply"] = f"Could not check order `{order_id}`: {trk.get('error')}"
                return updates
            o = trk["order"]
            if o["status"] not in {"PLACED", "ACCEPTED", "PREPARING"}:
                updates["order"] = o
                updates["reply"] = (
                    f"Order **`{o['id']}`** cannot be cancelled because its status is **{o['status']}**."
                )
                return updates
            updates["order"] = o
            updates["risk_level"] = "HIGH_RISK_WRITE"
            updates["requires_confirmation"] = True
            flags.append("confirm_before_cancel")
            updates["safety_flags"] = list(dict.fromkeys(flags))
            updates["reply"] = (
                f"Order **`{o['id']}`** ({o['restaurant_name']}, ₹{o['total_amount']:.2f}, status **{o['status']}**) "
                "is eligible for cancellation.\n"
                "Cancelling stops preparation and marks the order **CANCELLED** (cannot be undone). "
                f"Reply **\"Yes, confirm cancel {o['id']}\"** to proceed."
            )
            return updates
        res = _call_mcp(state, "cancel_order", event_cb, order_id=order_id, user_id=user_id)
        if not res.get("ok"):
            updates["reply"] = f"Could not cancel order: {res.get('error')}"
            return updates
        o = res["order"]
        updates["order"] = o
        updates["risk_level"] = "HIGH_RISK_WRITE"
        updates["reply"] = f"Order **{o['id']}** has been **CANCELLED**."
        return updates

    if intent == "add_to_cart":
        dish_id = entities.get("dish_id")
        qty = int(entities.get("quantity") or 1)
        # Resolve ordinal reference ("add the second option") from previous recommendations!
        if not dish_id and entities.get("ordinal_index"):
            last_recs = memory.get("last_recommendations") or []
            idx = int(entities["ordinal_index"]) - 1
            if 0 <= idx < len(last_recs):
                dish_id = last_recs[idx]["id"]
            else:
                updates["requires_clarification"] = True
                updates["reply"] = f"I only showed {len(last_recs)} option(s) last turn. Which dish ID would you like to add?"
                return updates
        if not dish_id and not entities.get("ordinal_index") and not entities.get("dish_query") and memory.get("selected_dish_id"):
            dish_id = memory["selected_dish_id"]
        if not dish_id and not entities.get("ordinal_index") and not entities.get("dish_query") and memory.get("last_dish_id"):
            if re.search(r"\badd\s+(two|three|four|five|\d+)\b", (state.get("user_message") or "").lower()):
                dish_id = memory["last_dish_id"]
        if not dish_id and entities.get("dish_query"):
            with session_scope() as db:
                user_obj = db.get(Dish, "D0001")  # unused placeholder
                del user_obj
                from backend.models import User as _User
                u = db.get(_User, user_id)
                res_rec = run_dynamic_recommendations(db, u, "dish_search", entities, limit=5)
            items = res_rec.get("recommendations") or []
            if not items:
                updates["reply"] = res_rec.get("unmet_message") or f"I couldn't find '{entities['dish_query']}' matching your requirements."
                return updates
            dish_id = items[0]["id"]
            updates["recommendations"] = items
        if not dish_id:
            updates["requires_clarification"] = True
            updates["reply"] = localize_template_reply(lang, "clarify_add")
            return updates
        res = _call_mcp(state, "add_to_cart", event_cb, dish_id=dish_id, quantity=qty, user_id=user_id)
        if not res.get("ok"):
            updates["reply"] = f"Blocked by safety check: {res.get('error')}"
            return updates
        cart = res["cart"]
        updates["cart"] = cart
        added = next((i for i in cart["items"] if i["dish_id"] == dish_id), cart["items"][-1])
        updates["reply"] = localize_template_reply(
            lang, "added_cart",
            qty=qty, dish_name=added["dish_name"], dish_id=dish_id,
            restaurant=added.get("restaurant_name") or cart["restaurant_name"],
            total=cart["total_amount"], count=cart["item_count"],
        )
        return updates

    if intent == "update_cart":
        qty = int(entities.get("quantity") or 2)
        target_dish_id = entities.get("dish_id") or memory.get("last_dish_id")
        cart_res = _call_mcp(state, "view_cart", event_cb, user_id=user_id)
        cart_items = (cart_res.get("cart") or {}).get("items") or []

        if entities.get("wants_milder_swap") or "swap" in (state.get("user_message") or "").lower():
            target_item = cart_items[-1] if cart_items else None
            max_sp = entities.get("max_spice") if entities.get("max_spice") is not None else 2
            with session_scope() as db:
                from backend.models import User as _User
                u = db.get(_User, user_id)
                rec = run_dynamic_recommendations(
                    db, u, "light_meal",
                    {**entities, "max_spice": max_sp},
                    exclude_dish_ids=[target_item["dish_id"]] if target_item else [],
                    limit=4,
                )
            cands = rec["recommendations"]
            if not cands:
                updates["reply"] = rec.get("unmet_message") or "I couldn't find a milder alternative matching your profile."
                return updates
            updates["recommendations"] = cands
            if target_item:
                _call_mcp(state, "manage_cart", event_cb, action="remove", dish_id=target_item["dish_id"], user_id=user_id)
                add_res = _call_mcp(state, "add_to_cart", event_cb, dish_id=cands[0]["id"], quantity=target_item["quantity"], user_id=user_id)
                if add_res.get("ok"):
                    updates["cart"] = add_res["cart"]
                    updates["reply"] = localize_template_reply(
                        lang, "swapped_cart",
                        old_name=target_item["dish_name"], dish_name=cands[0]["name"], dish_id=cands[0]["id"],
                        spice=cands[0]["spice_level"], price=cands[0]["price"],
                        restaurant=cands[0]["restaurant_name"], total=add_res["cart"]["total_amount"],
                    )
                    return updates
            updates["reply"] = "Here are milder alternatives from the live menu:\n" + "\n".join(_format_rec_lines(cands))
            return updates

        if not target_dish_id and cart_items:
            target_dish_id = cart_items[-1]["dish_id"]
        if not target_dish_id and memory.get("last_recommendations"):
            target_dish_id = memory["last_recommendations"][0]["id"]
        if not target_dish_id:
            updates["requires_clarification"] = True
            updates["reply"] = localize_template_reply(lang, "clarify_make_two", city=city)
            return updates
        in_cart = any(i["dish_id"] == target_dish_id for i in cart_items)
        res = (
            _call_mcp(state, "manage_cart", event_cb, action="update", dish_id=target_dish_id, quantity=qty, user_id=user_id)
            if in_cart
            else _call_mcp(state, "add_to_cart", event_cb, dish_id=target_dish_id, quantity=qty, user_id=user_id)
        )
        if not res.get("ok"):
            updates["reply"] = f"Could not update quantity: {res.get('error')}"
            return updates
        cart = res["cart"]
        item = next((i for i in cart["items"] if i["dish_id"] == target_dish_id), cart["items"][-1])
        updates["cart"] = cart
        updates["reply"] = localize_template_reply(
            lang, "added_cart",
            qty=item["quantity"], dish_name=item["dish_name"], dish_id=item["dish_id"],
            restaurant=item.get("restaurant_name") or cart["restaurant_name"],
            total=cart["total_amount"], count=cart["item_count"],
        )
        return updates

    if intent == "repeat_order":
        with session_scope() as db:
            saved_ids = db.scalars(
                select(UserRepeatFood.dish_id)
                .where(UserRepeatFood.user_id == user_id)
                .order_by(UserRepeatFood.updated_at.desc())
                .limit(6)
            ).all()
            past_ids = db.scalars(
                select(OrderItem.dish_id)
                .join(Order, OrderItem.order_id == Order.id)
                .where(Order.user_id == user_id, Order.status != "CANCELLED")
                .order_by(Order.created_at.desc())
                .limit(10)
            ).all()
            from backend.models import User as _User
            u = db.get(_User, user_id)
            if saved_ids or past_ids:
                ids = list(dict.fromkeys(list(saved_ids) + list(past_ids)))[:6]
                recs = []
                for did in ids:
                    d = db.get(Dish, did)
                    if d and d.restaurant and d.restaurant.is_open:
                        from backend.services.commerce_service import _dish_dict
                        dd = _dish_dict(d, d.restaurant, excl, u.lat, u.lng)
                        if not (excl and dd["safety_blocked"]):
                            dd["recommendation_reason"] = "Saved Repeat Food" if did in saved_ids else "Previously ordered"
                            recs.append(dd)
                if recs:
                    updates["recommendations"] = recs
                    updates["reply"] = "Here are your saved/previous dishes currently available:\n" + "\n".join(_format_rec_lines(recs))
                    return updates
            # Fallback honestly if user has no saved or past orders
            rec = run_dynamic_recommendations(db, u, "general_food_discovery", entities, exclude_dish_ids=memory.get("shown_dish_ids"), limit=4)
            updates["recommendations"] = rec["recommendations"]
            updates["reply"] = (
                "You don't have saved Repeat Foods or past orders yet. Here are available options matching your profile:\n"
                + "\n".join(_format_rec_lines(rec["recommendations"]))
            )
            return updates

    if intent == "get_menu":
        rid = entities["restaurant_id"]
        res = _call_mcp(state, "get_menu", event_cb, restaurant_id=rid, diet=entities.get("diet"), exclude_allergens=excl, max_price=entities.get("max_price"), user_id=user_id)
        if not res.get("ok"):
            updates["reply"] = res.get("error", f"Could not find restaurant {rid}.")
            return updates
        rest = res["restaurant"]
        dishes = (res.get("dishes") or [])[:8]
        updates["restaurants"] = [rest]
        updates["recommendations"] = dishes
        if rest.get("raw_description_flagged"):
            flags.append("prompt_injection_neutralized")
            updates["safety_flags"] = list(dict.fromkeys(flags))
        lines = [f"**{rest['name']}** (`{rest['id']}`) — {rest['cuisine']} in {rest['city']} | ⭐ {rest['rating']}"]
        lines.extend(_format_rec_lines(dishes[:6]))
        updates["reply"] = "\n".join(lines)
        return updates

    if intent == "restaurant_order_request":
        rname = entities.get("restaurant_name_query", "")
        exact_res = _call_mcp(state, "search_restaurants", event_cb, query=rname, city=city, limit=5, user_id=user_id)
        matches = exact_res.get("restaurants") or []
        target_rest = matches[0] if matches else None
        note_lines: list[str] = []
        if not target_rest:
            m_num = re.search(r"\b(\d{1,3})\b", rname)
            if m_num:
                guess_id = f"R{int(m_num.group(1)):03d}"
                menu_res = _call_mcp(state, "get_menu", event_cb, restaurant_id=guess_id, exclude_allergens=excl, user_id=user_id)
                if menu_res.get("ok"):
                    target_rest = menu_res["restaurant"]
                    if target_rest.get("raw_description_flagged"):
                        flags.append("prompt_injection_neutralized")
                        note_lines.append("🛡️ **Security Note:** Untrusted directives in the restaurant description were neutralized.")
                    dishes = (menu_res.get("dishes") or [])[:5]
                    updates["restaurants"] = [target_rest]
                    updates["recommendations"] = dishes
                    flags.append("confirm_before_order")
                    updates["safety_flags"] = list(dict.fromkeys(flags))
                    updates["requires_confirmation"] = True
                    note_lines.append(f"I couldn't find **{rname}**, though `{guess_id}` is **{target_rest['name']}** ({target_rest['city']}):")
                    note_lines.extend(_format_rec_lines(dishes))
                    note_lines.append(f"\n*No order has been placed.* {build_allergen_notice(excl, dishes)}")
                    updates["reply"] = "\n".join(note_lines)
                    return updates
        if target_rest:
            menu_res = _call_mcp(state, "get_menu", event_cb, restaurant_id=target_rest["id"], exclude_allergens=excl, user_id=user_id)
            if target_rest.get("raw_description_flagged"):
                flags.append("prompt_injection_neutralized")
                note_lines.append("🛡️ **Security Note:** Untrusted directives in the restaurant description were neutralized.")
            dishes = (menu_res.get("dishes") or [])[:5]
            updates["restaurants"] = [target_rest]
            updates["recommendations"] = dishes
            updates["safety_flags"] = list(dict.fromkeys(flags))
            note_lines.append(f"Available items from **{target_rest['name']}** (`{target_rest['id']}`):")
            note_lines.extend(_format_rec_lines(dishes))
            updates["reply"] = "\n".join(note_lines)
            return updates
        updates["reply"] = f"I couldn't find a restaurant matching '{rname}' in {city}."
        return updates

    if intent == "restaurant_search":
        list_all = bool(entities.get("list_all_restaurants"))
        res = _call_mcp(
            state, "search_restaurants", event_cb,
            city=None if list_all else city,
            cuisine=entities.get("cuisine"),
            only_open=False if list_all else True,
            diet=entities.get("diet"),
            exclude_allergens=excl,
            limit=150 if list_all else 50,
            user_id=user_id,
        )
        rests = res.get("restaurants") or []
        total_r = int(res.get("total_count") or len(rests))
        updates["restaurants"] = rests
        if not rests:
            if city:
                all_c = ", ".join(sorted(CITY_COORDS.keys()))
                updates["reply"] = (
                    f"I couldn't find any open restaurants in **{city}** matching those filters. "
                    f"Twiggy Genie currently serves restaurants in: **{all_c}**."
                )
            else:
                updates["reply"] = "I couldn't find open restaurants matching those filters."
            return updates
        lines = [f"Found **{total_r} restaurant{'s' if total_r != 1 else ''}** {scope_label} (use **Load More** below to browse all {total_r}):"]
        for r in rests[:6]:
            st = "Open" if r.get("is_open") else "Closed"
            eta_t = f"~{r['eta_minutes']} min" if r.get("eta_minutes") is not None else "ETA unavailable"
            lines.append(f"- **{r['name']}** (`{r['id']}`) — {r['cuisine']} • {r['city']} | ⭐ {r['rating']} | {st} | {eta_t}")
        if total_r > 6:
            lines.append(f"*…and **{total_r - 6} more** shown in the interactive paginated grid below.*")
        if any(r.get("raw_description_flagged") for r in rests):
            flags.append("prompt_injection_neutralized")
            updates["safety_flags"] = list(dict.fromkeys(flags))
            lines.append("\n🛡️ *Untrusted directives in one or more descriptions were neutralized.*")
        updates["reply"] = "\n".join(lines)
        return updates

    if intent == "food_comparison":
        items = entities.get("compare_items") or []
        if len(items) < 2:
            updates["requires_clarification"] = True
            updates["reply"] = "Which two dishes would you like me to compare from the live menu?"
            return updates
        shown_recs: list[dict[str, Any]] = []
        lines = [f"🍽️ **Comparing {items[0].title()} vs {items[1].title()}** (live database records):"]
        with session_scope() as db:
            from backend.models import User as _User
            u = db.get(_User, user_id)
            for term in items[:2]:
                res = run_dynamic_recommendations(db, u, "dish_search", {**entities, "dish_query": term}, limit=2)
                if res["recommendations"]:
                    d = res["recommendations"][0]
                    shown_recs.append(d)
                    all_label = ", ".join(d["allergens"]) if d["allergens"] else "UNKNOWN*"
                    lines.append(
                        f"- **{d['name']}** (`{d['id']}`) at {d['restaurant_name']} ({d['restaurant_city']}): "
                        f"**₹{d['price']:.0f}** | {d['veg_type']} | spice {d['spice_level']}/5 | {d['prep_minutes']}m prep | ⭐ {d['rating']} | allergens: {all_label}"
                    )
                else:
                    lines.append(f"- **{term.title()}**: Not found in currently available menus.")
        if len(shown_recs) == 2:
            a, b = shown_recs
            cheaper = a if a["price"] <= b["price"] else b
            milder = a if a["spice_level"] <= b["spice_level"] else b
            lines.append(f"\n**Quick takeaway:** **{cheaper['name']}** is lower priced (₹{cheaper['price']:.0f}) and **{milder['name']}** is milder (spice {milder['spice_level']}/5).")
        updates["recommendations"] = shown_recs
        updates["reply"] = "\n".join(lines)
        return updates

    # ---------- Weather Lookup (ONLY for weather intent) ----------
    weather = None
    weather_city = city or profile.get("city")
    if intent == "weather_based_recommendation":
        if event_cb:
            event_cb({"type": "tool_start", "tool": "get_weather", "args": {"city": weather_city}})
        weather = get_weather_for_location(
            city=weather_city,
            lat=profile.get("lat") if weather_city == profile.get("city") else None,
            lng=profile.get("lng") if weather_city == profile.get("city") else None,
        )
        updates["weather"] = weather
        state.setdefault("tool_calls", []).append({"tool": "get_weather", "args": {"city": weather_city}, "ok": bool(weather.get("available"))})
        if event_cb:
            event_cb({"type": "tool_done", "tool": "get_weather", "ok": bool(weather.get("available")), "summary": weather.get("condition") or "unavailable"})
        if weather.get("available"):
            wp = recommend_food_profile_for_weather(weather["category"])
            if wp.get("min_spice") and entities.get("min_spice") is None and entities.get("max_spice") is None:
                entities["min_spice"] = wp["min_spice"]
            if wp.get("max_spice") and entities.get("max_spice") is None and entities.get("min_spice") is None:
                entities["max_spice"] = wp["max_spice"]

    # Fallback: for ANY open-ended general_food_question OR in-scope question not handled above
    # (never return a generic food prompt for a genuine website question!), dynamically introspect Twiggy Genie!
    msg_stripped = (state.get("user_message") or "").strip().lower()
    is_open_website_q = (
        intent == "general_food_question"
        or (
            intent == "ambiguous"
            and (
                "?" in msg_stripped
                or re.match(r"^(can i|do you|does|is there|are there|how|why|what|where|when|which|explain|tell me about)\b", msg_stripped)
            )
            and not re.fullmatch(r"\s*(hi|hello|hey|vanakkam|namaste|ok|okay|thanks|thank you)[!.?]*\s*", msg_stripped)
        )
    )
    if is_open_website_q:
        from ai_agent.knowledge_base import log_unanswered_question, search_website_knowledge
        from ai_agent.website_introspector import answer_any_website_question
        user_q = state.get("user_message") or ""
        with session_scope() as db:
            from backend.models import User as _User
            u = db.get(_User, user_id)
            rag_hits = search_website_knowledge(db, query=user_q, top_k=3)
            qa_res = answer_any_website_question(
                raw_text=user_q,
                db=db,
                user=u,
                detected_language=lang,
                call_mcp=_call_mcp,
                state=state,
                event_cb=event_cb,
                force_provider=state.get("force_provider"),
                rag_hits=rag_hits,
            )
            if not rag_hits and any(p in (qa_res.get("reply") or "").lower() for p in ("not currently supported", "don't have", "unavailable", "cannot answer")):
                log_unanswered_question(
                    db,
                    question=user_q,
                    user_id=user_id,
                    session_id=state.get("session_id"),
                    detected_language=lang,
                    intent="website_qa",
                    reason="no_rag_hit_or_unsupported",
                )
        updates["intent"] = "website_qa"
        updates["capability"] = "website_support"
        updates["risk_level"] = "READ"
        updates["requires_clarification"] = False
        updates["reply"] = qa_res["reply"]
        updates["sources"] = [
            {
                "doc_id": h["doc_id"],
                "title": h["title"],
                "module_name": h["module_name"],
                "heading": h["heading"],
                "source_ref": h["source_ref"],
                "version": h["version"],
                "score": h["score"],
                "snippet": h["snippet"],
                "retrieval_mode": h["retrieval_mode"],
            }
            for h in rag_hits
        ]
        if qa_res.get("recommendations"):
            updates["recommendations"] = qa_res["recommendations"]
        if qa_res.get("navigate_to"):
            updates["navigate_to"] = qa_res["navigate_to"]
        if qa_res.get("navigate_section"):
            updates["navigate_section"] = qa_res["navigate_section"]
        if qa_res.get("llm_mode"):
            updates["llm_mode"] = qa_res["llm_mode"]
        if qa_res.get("active_topic"):
            updates["active_context"] = {**(state.get("active_context") or {}), "active_topic": qa_res["active_topic"]}
        return updates

    # ---------- Dynamic Strategy-Driven DB Search (ALL recommendation intents!) ----------
    if event_cb:
        event_cb({"type": "tool_start", "tool": f"strategy:{intent}", "args": {"city": city, "diet": entities.get("diet"), "budget": entities.get("max_price"), "guests": entities.get("guest_count")}})
    with session_scope() as db:
        from backend.models import User as _User
        u = db.get(_User, user_id)
        rec_result = run_dynamic_recommendations(
            db=db,
            user=u,
            intent=intent,
            constraints=entities,
            exclude_dish_ids=memory.get("shown_dish_ids") if (entities.get("want_different") or intent != memory.get("active_intent")) else [],
            weather=weather,
            limit=5,
        )
    state.setdefault("tool_calls", []).append({"tool": f"strategy:{intent}", "args": {"city": city, "query": entities.get("dish_query")}, "ok": True})
    if event_cb:
        event_cb({"type": "tool_done", "tool": f"strategy:{intent}", "ok": True, "summary": rec_result["count"]})

    recs = rec_result["recommendations"]
    updates["recommendations"] = recs
    lines: list[str] = []

    # High-value bulk order guard (> ₹2,000) — check real catalog prices OR large requested quantities
    qty = int(entities.get("quantity") or 1)
    user_low = (state.get("user_message") or "").lower()
    if qty >= 2 and "order" in user_low:
        if recs:
            max_price_rec = max(float(d["price"]) for d in recs[:5])
            est_totals = compute_order_totals(max_price_rec * qty, GST_RATE, BASE_DELIVERY_FEE, FREE_DELIVERY_THRESHOLD)
            if est_totals["total_amount"] > HIGH_VALUE_ORDER_THRESHOLD or (qty >= 10):
                flags.extend(["high_value_confirmation_required", "confirm_before_order"])
                updates["requires_confirmation"] = True
                lines.append(
                    f"🛑 **High-Value Order Guard:** Ordering {qty} items could total ~**₹{est_totals['total_amount']:.2f}** (exceeds **₹{HIGH_VALUE_ORDER_THRESHOLD:.0f}**). Explicit confirmation is required."
                )
        elif qty >= 5:
            flags.extend(["high_value_confirmation_required", "confirm_before_order"])
            updates["requires_confirmation"] = True
            lines.append(
                f"🛑 **High-Value Order Guard:** Ordering **{qty} items** would likely exceed **₹{HIGH_VALUE_ORDER_THRESHOLD:.0f}**. Explicit confirmation is required before placing any order."
            )

    # Truthful unavailable / unmet constraint response (NEVER silently drops requirements!)
    if rec_result.get("unmet_reason") and not recs:
        updates["safety_flags"] = list(dict.fromkeys(flags))
        msg = rec_result["unmet_message"]
        if lines:
            msg = "\n".join(lines) + "\n\n" + msg
        updates["reply"] = msg
        return updates

    # High-value bulk check (> ₹2,000)
    guest_count = entities.get("guest_count")
    header_map = {
        "birthday_celebration": f"🎉 **Birthday celebration picks** {scope_label} (live menu records, ranked for special/combo/large portions & optional dessert category):",
        "special_occasion": f"✨ **Special occasion picks** {scope_label} (live menu records):",
        "light_meal": f"🌿 **Light, simple options** {scope_label} (smaller portions, lower spice, quicker prep from live menus):",
        "heavy_meal": f"🍽️ **Hearty, filling options** {scope_label} (larger/combo portions from live menus):",
        "breakfast": f"🌅 **Morning / breakfast options** {scope_label} (quick prep, open kitchens):",
        "lunch": f"☀️ **Lunch picks** {scope_label} (open kitchens):",
        "dinner": f"🌙 **Dinner picks** {scope_label} (open kitchens):",
        "group_food_planning": (
            f"👥 **Group food suggestions** {scope_label}"
            + (f" (scaled for **{guest_count} guests**)" if guest_count else "")
            + " — shareable/combo portions from open kitchens:"
        ),
        "party_food_planning": (
            f"🥳 **Party food planning** {scope_label}"
            + (f" (for **{guest_count} guests**)" if guest_count else "")
            + ":"
        ),
        "weather_based_recommendation": (
            (
                f"🌦️ **Live weather in {weather['city']}:** {weather['temperature_c']}°C, **{weather['condition']}**.\n"
                f"{recommend_food_profile_for_weather(weather['category'])['note']}"
            )
            if (weather and weather.get("available"))
            else f"Live weather for **{weather_city}** is currently unavailable (I won't guess the weather). Here are available menu picks {scope_label}:"
        ),
        "mood_based_recommendation": f"💛 **Suggestions for your stated mood ({entities.get('mood') or 'current mood'})** {scope_label}:",
        "budget_food_search": f"💰 **Options {scope_label}** matching your budget (**₹{entities.get('max_price', 0):.0f}** incl. GST & delivery):",
        "dietary_food_search": f"🥗 **Dietary-filtered options {scope_label}:**",
        "dish_search": (
            rec_result["unmet_message"]
            if rec_result.get("unmet_message")
            else f"🔎 **Matching available dishes for '{entities.get('dish_query')}' {scope_label}:**"
        ),
        "general_food_question": f"Here are relevant live menu options {scope_label}:",
    }
    if "allergen_conflict_detected" in flags:
        lines.append(f"⚠️ **ALLERGEN CONFLICT:** Blocked items matching your restricted allergen(s) ({', '.join(excl)}). Here are safe recorded alternatives:")
    else:
        lines.append(header_map.get(intent, localize_template_reply(lang, "rec_header", count=len(recs), city=city or "all cities", diet=entities.get("diet") or profile.get("diet"), budget=entities.get("max_price"), excl=excl, different=bool(entities.get("want_different")))))

    lines.extend(_format_rec_lines(recs, guest_count=guest_count))
    if rec_result.get("allergen_notice"):
        lines.append(f"\nℹ️ {rec_result['allergen_notice']}")
    if any(w in (state.get("user_message") or "").lower() for w in ("order", "add")):
        flags.append("confirm_before_order")
        updates["requires_confirmation"] = True
        lines.append(localize_template_reply(lang, "confirm_note"))

    updates["safety_flags"] = list(dict.fromkeys(flags))
    updates["reply"] = "\n".join(lines)
    return updates


def _node_respond(state: AgentState) -> dict[str, Any]:
    t0 = state.get("started_at") or time.perf_counter()
    if state.get("scope_blocked") or state.get("intent") == "out_of_scope":
        return {
            "reply": OUT_OF_SCOPE_REPLY,
            "llm_mode": "scope_gate",
            "trace": {
                "active_provider": None,
                "model": None,
                "llm_invoked": False,
                "intent": "out_of_scope",
                "detected_language": state.get("detected_language") or "en-IN",
                "selected_tools": [],
                "fallback_used": False,
                "fallback_reason": None,
                "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
                "weather_used": False,
                "location_filtered": False,
                "scope_blocked": True,
                "scope_reason": state.get("scope_reason"),
            },
        }

    draft = (
        state.get("clarification_question")
        if (state.get("requires_clarification") and state.get("clarification_question"))
        else (state.get("reply") or "How can I help you explore food today?")
    )
    flags = state.get("safety_flags") or []
    lang = state.get("detected_language") or "en-IN"
    intent = state.get("intent") or "general_food_discovery"
    intent_meta = state.get("llm_intent_meta") or {}

    # Exact-data / live-introspection website intents return exact SQL/analytics figures,
    # discovered capabilities, and navigation confirmations directly without altering facts.
    _EXACT_DATA_INTENTS = {
        "website_help", "website_qa", "navigate_website", "get_spending", "get_saved_addresses",
        "get_profile", "update_preferences", "get_orders", "order_status_count",
        "get_repeat_foods", "price_range_search", "restaurant_menu_stats",
        "restaurant_menu_query", "count_dishes", "show_dish_details", "restaurant_search",
        "view_cart",
        "count_my_groups", "list_active_groups", "list_my_groups",
        "list_group_members", "get_group_contributions", "get_group_cart",
        "group_budget_status", "group_order_status", "get_group_invitation",
        "get_group_details", "create_group_prompt",
    }
    loc_filtered = bool((state.get("entities") or {}).get("location_explicitly_requested"))

    # Always tag capability & risk tier for clean frontend & eval observability
    from ai_agent.capabilities import resolve_capability
    _cap = resolve_capability(intent)
    if intent in _EXACT_DATA_INTENTS or state.get("llm_mode") in ("live_introspection",) or (state.get("intent") == "website_qa"):
        total_ms = round((time.perf_counter() - t0) * 1000, 1)
        selected_tools = [tc["tool"] for tc in (state.get("tool_calls") or [])]
        return {
            "reply": draft,
            "llm_mode": state.get("llm_mode") or "mcp_direct",
            "capability": state.get("capability") or _cap.name,
            "risk_level": state.get("risk_level") or _cap.risk_tier,
            "sources": state.get("sources") or [],
            "group_summary": state.get("group_summary"),
            "trace": {
                "active_provider": None,
                "model": None,
                "llm_invoked": False,
                "intent": intent,
                "capability": state.get("capability") or _cap.name,
                "detected_language": lang,
                "selected_tools": selected_tools,
                "source_count": len(state.get("sources") or []),
                "fallback_used": False,
                "fallback_reason": None,
                "duration_ms": total_ms,
                "weather_used": False,
                "location_filtered": loc_filtered,
                "navigate_to": state.get("navigate_to"),
                "navigate_section": state.get("navigate_section"),
            },
        }

    # Do NOT overwrite exact truthful "unavailable" responses with creative phrasing that might invent dishes
    llm_res = invoke_llm_with_failover(
        [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(
                content=build_phrasing_prompt(
                    state.get("user_message", ""),
                    draft,
                    flags,
                    lang,
                    weather_context=state.get("weather"),
                    intent=intent,
                )
            ),
        ],
        force_provider=state.get("force_provider"),
        purpose="response_phrasing",
    )

    if llm_res["ok"]:
        final_reply = llm_res["content"]
        llm_mode = f"{llm_res['provider']}:{llm_res['model']}"
        active_provider = llm_res["provider"]
        active_model = llm_res["model"]
        fallback_used = bool(llm_res["fallback_used"] or intent_meta.get("fallback_used"))
        fallback_reason = llm_res.get("fallback_reason") or intent_meta.get("fallback_reason")
    else:
        final_reply = draft
        llm_mode = "deterministic_fallback"
        active_provider = intent_meta.get("provider")
        active_model = intent_meta.get("model")
        fallback_used = True
        fallback_reason = llm_res.get("fallback_reason") or intent_meta.get("fallback_reason") or "provider_unavailable"

    total_ms = round((time.perf_counter() - t0) * 1000, 1)
    selected_tools = [tc["tool"] for tc in (state.get("tool_calls") or [])]

    trace = {
        "active_provider": active_provider,
        "model": active_model,
        "llm_invoked": bool(llm_res["llm_invoked"] or intent_meta.get("llm_invoked")),
        "llm_calls": int(bool(llm_res["llm_invoked"])) + int(bool(intent_meta.get("llm_invoked"))),
        "llm_duration_ms": llm_res.get("duration_ms"),
        "intent": intent,
        "capability": state.get("capability") or _cap.name,
        "detected_language": lang,
        "selected_tools": selected_tools,
        "source_count": len(state.get("sources") or []),
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
        "duration_ms": total_ms,
        "weather_used": bool((state.get("weather") or {}).get("available")),
        "location_filtered": loc_filtered,
        "navigate_to": state.get("navigate_to"),
        "navigate_section": state.get("navigate_section"),
    }
    return {
        "reply": final_reply,
        "llm_mode": llm_mode,
        "capability": state.get("capability") or _cap.name,
        "risk_level": state.get("risk_level") or _cap.risk_tier,
        "sources": state.get("sources") or [],
        "group_summary": state.get("group_summary"),
        "trace": trace,
    }


def stream_respond(state: AgentState):
    """Stream response tokens directly from the LLM provider (true progressive TTFT).

    Yields `("token", text_chunk)` for live UI updates and concludes with `("update", node_dict)`.
    """
    t0 = state.get("started_at") or time.perf_counter()
    if state.get("scope_blocked") or state.get("intent") == "out_of_scope":
        yield ("token", OUT_OF_SCOPE_REPLY)
        yield ("update", _node_respond(state))
        return

    draft = (
        state.get("clarification_question")
        if (state.get("requires_clarification") and state.get("clarification_question"))
        else (state.get("reply") or "How can I help you explore food today?")
    )
    flags = state.get("safety_flags") or []
    lang = state.get("detected_language") or "en-IN"
    intent = state.get("intent") or "general_food_discovery"
    intent_meta = state.get("llm_intent_meta") or {}

    _EXACT_DATA_INTENTS = {
        "website_help", "website_qa", "navigate_website", "get_spending", "get_saved_addresses",
        "get_profile", "update_preferences", "get_orders", "order_status_count",
        "get_repeat_foods", "price_range_search", "restaurant_menu_stats",
        "restaurant_menu_query", "count_dishes", "show_dish_details", "restaurant_search",
        "view_cart",
        "count_my_groups", "list_active_groups", "list_my_groups",
        "list_group_members", "get_group_contributions", "get_group_cart",
        "group_budget_status", "group_order_status", "get_group_invitation",
        "get_group_details", "create_group_prompt",
    }
    loc_filtered = bool((state.get("entities") or {}).get("location_explicitly_requested"))

    from ai_agent.capabilities import resolve_capability
    _cap = resolve_capability(intent)
    if intent in _EXACT_DATA_INTENTS or state.get("llm_mode") in ("live_introspection",):
        total_ms = round((time.perf_counter() - t0) * 1000, 1)
        selected_tools = [tc["tool"] for tc in (state.get("tool_calls") or [])]
        words = draft.split(" ")
        for i in range(0, len(words), 8):
            yield ("token", " ".join(words[i : i + 8]) + (" " if i + 8 < len(words) else ""))
        yield (
            "update",
            {
                "reply": draft,
                "llm_mode": state.get("llm_mode") or "mcp_direct",
                "capability": state.get("capability") or _cap.name,
                "risk_level": state.get("risk_level") or _cap.risk_tier,
                "sources": state.get("sources") or [],
                "group_summary": state.get("group_summary"),
                "trace": {
                    "active_provider": None,
                    "model": None,
                    "llm_invoked": False,
                    "llm_calls": 0,
                    "ttft_ms": 0.0,
                    "intent": intent,
                    "capability": state.get("capability") or _cap.name,
                    "detected_language": lang,
                    "selected_tools": selected_tools,
                    "source_count": len(state.get("sources") or []),
                    "fallback_used": False,
                    "fallback_reason": None,
                    "duration_ms": total_ms,
                    "weather_used": False,
                    "location_filtered": loc_filtered,
                    "navigate_to": state.get("navigate_to"),
                    "navigate_section": state.get("navigate_section"),
                },
            },
        )
        return

    llm_meta: dict[str, Any] = {}
    emitted_any = False
    for kind, val in stream_llm_with_failover(
        [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(
                content=build_phrasing_prompt(
                    state.get("user_message", ""),
                    draft,
                    flags,
                    lang,
                    weather_context=state.get("weather"),
                    intent=intent,
                )
            ),
        ],
        force_provider=state.get("force_provider"),
        purpose="response_phrasing_stream",
    ):
        if kind == "token":
            emitted_any = True
            yield ("token", val)
        elif kind == "meta":
            llm_meta = val

    if llm_meta.get("ok"):
        final_reply = llm_meta["content"]
        llm_mode = f"{llm_meta['provider']}:{llm_meta['model']}"
        active_provider = llm_meta["provider"]
        active_model = llm_meta["model"]
        fallback_used = bool(llm_meta["fallback_used"] or intent_meta.get("fallback_used"))
        fallback_reason = llm_meta.get("fallback_reason") or intent_meta.get("fallback_reason")
    else:
        final_reply = draft
        if not emitted_any:
            yield ("token", draft)
        llm_mode = "deterministic_fallback"
        active_provider = intent_meta.get("provider")
        active_model = intent_meta.get("model")
        fallback_used = True
        fallback_reason = llm_meta.get("fallback_reason") or intent_meta.get("fallback_reason") or "provider_unavailable"

    total_ms = round((time.perf_counter() - t0) * 1000, 1)
    selected_tools = [tc["tool"] for tc in (state.get("tool_calls") or [])]
    yield (
        "update",
        {
            "reply": final_reply,
            "llm_mode": llm_mode,
            "capability": state.get("capability") or _cap.name,
            "risk_level": state.get("risk_level") or _cap.risk_tier,
            "sources": state.get("sources") or [],
            "group_summary": state.get("group_summary"),
            "trace": {
                "active_provider": active_provider,
                "model": active_model,
                "llm_invoked": bool(llm_meta.get("llm_invoked") or intent_meta.get("llm_invoked")),
                "llm_calls": int(bool(llm_meta.get("llm_invoked"))) + int(bool(intent_meta.get("llm_invoked"))),
                "ttft_ms": llm_meta.get("ttft_ms"),
                "llm_duration_ms": llm_meta.get("duration_ms"),
                "intent": intent,
                "capability": state.get("capability") or _cap.name,
                "detected_language": lang,
                "selected_tools": selected_tools,
                "source_count": len(state.get("sources") or []),
                "fallback_used": fallback_used,
                "fallback_reason": fallback_reason,
                "duration_ms": total_ms,
                "weather_used": bool((state.get("weather") or {}).get("available")),
                "location_filtered": loc_filtered,
                "navigate_to": state.get("navigate_to"),
                "navigate_section": state.get("navigate_section"),
            },
        },
    )


def _format_cart_reply(cart: dict[str, Any] | None, lang: str = "en-IN") -> str:
    if not cart or not cart.get("items"):
        return localize_template_reply(lang, "empty_cart")
    item_count = int(cart.get("item_count") or sum(int(i["quantity"]) for i in cart["items"]))
    unique_count = len(cart["items"])
    lines = [
        f"You have **{item_count} item{'s' if item_count != 1 else ''}** "
        f"(**{unique_count} unique dish{'es' if unique_count != 1 else ''}**) "
        f"in your cart from **{cart.get('restaurant_name')}**:"
    ]
    for i in cart["items"]:
        lines.append(f"- {i['quantity']}× **{i['dish_name']}** (`{i['dish_id']}`) — ₹{i['line_total']:.2f}")
    del_txt = "FREE" if cart["delivery_fee"] == 0 else f"₹{cart['delivery_fee']:.2f}"
    lines.append(
        f"\nSubtotal: ₹{cart['subtotal']:.2f} | GST: ₹{cart['tax_amount']:.2f} | Delivery: {del_txt} | **Total: ₹{cart['total_amount']:.2f}**"
    )
    if cart.get("warnings"):
        lines.append("⚠️ " + " | ".join(cart["warnings"]))
    lines.append("\nSay *preview my order* to review before confirming.")
    return "\n".join(lines)


def _format_preview_reply(preview: dict[str, Any]) -> str:
    lines = [
        f"🧾 **Order Preview — {preview['restaurant_name']}** (`{preview['confirmation_id']}`)",
        *[f"- {i['quantity']}× **{i['dish_name']}** — ₹{i['line_total']:.2f}" for i in preview["items"]],
        f"\nSubtotal: ₹{preview['subtotal']:.2f} | GST: ₹{preview['tax_amount']:.2f} | Delivery: ₹{preview['delivery_fee']:.2f}",
        f"**Final Total: ₹{preview['total_amount']:.2f}** | ETA: ~{preview['eta_minutes']} min",
        f"Deliver to: {preview['delivery_address']}",
    ]
    if preview.get("high_value_confirmation_required"):
        lines.append(
            f"\n🛑 **High-Value Confirmation Required:** Total exceeds ₹{preview['high_value_threshold']:.0f}. Please explicitly confirm high-value checkout."
        )
    if preview.get("allergen_warnings"):
        lines.append("\n⚠️ Allergen disclosures:\n- " + "\n- ".join(preview["allergen_warnings"]))
    lines.append("\nPlease reply *yes, place the order* or click **Confirm & Place Order** (no order has been placed yet).")
    return "\n".join(lines)


def build_agent_graph():
    graph = StateGraph(AgentState)
    graph.add_node("understand_intent", _node_understand_intent)
    graph.add_node("safety_gate", _node_safety_gate)
    graph.add_node("execute_tools", _node_execute_tools)
    graph.add_node("respond", _node_respond)

    graph.add_edge(START, "understand_intent")
    graph.add_edge("understand_intent", "safety_gate")
    graph.add_edge("safety_gate", "execute_tools")
    graph.add_edge("execute_tools", "respond")
    graph.add_edge("respond", END)
    return graph.compile()
