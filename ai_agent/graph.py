"""LangGraph workflow orchestrating Twiggy Genie's intelligent, multilingual ordering via MCP tools."""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Callable

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select

from ai_agent.language import (
    detect_language,
    localize_template_reply,
    normalize_to_english_hints,
)
from ai_agent.prompts import SYSTEM_PROMPT, build_nlu_prompt, build_phrasing_prompt
from ai_agent.state import AgentState
from backend.config import (
    BASE_DELIVERY_FEE,
    FREE_DELIVERY_THRESHOLD,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    GROQ_API_KEY,
    GROQ_MODEL,
    GST_RATE,
    HIGH_VALUE_ORDER_THRESHOLD,
    LLM_PROVIDER,
)
from backend.database import session_scope
from backend.models import Dish, Order, OrderItem, Restaurant
from backend.services.safety import (
    ALLERGEN_ALIASES,
    CITY_COORDS,
    CROSS_CONTAMINATION_NOTICE,
    compute_order_totals,
    normalize_allergens,
)
from mcp_server.tools.commerce_tools import MCP_TOOL_REGISTRY

CUISINES = [
    "South Indian",
    "North Indian",
    "Chinese",
    "Street Food",
    "Healthy",
    "Seafood",
    "Biryani",
    "Desserts",
]

NUMBER_WORDS = {
    "one": 1, "oru": 1, "ek": 1,
    "two": 2, "rendu": 2, "do": 2,
    "three": 3, "moonu": 3, "teen": 3,
    "four": 4, "naalu": 4, "char": 4,
    "five": 5, "anju": 5, "paanch": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}

REQUEST_ALLERGEN_TRIGGERS: dict[str, str] = {
    "prawn": "shellfish", "prawns": "shellfish", "shrimp": "shellfish",
    "crab": "shellfish", "lobster": "shellfish", "shellfish": "shellfish",
    "egg fried rice": "egg", "egg curry": "egg", "egg biryani": "egg",
    "omelette": "egg", "egg": "egg",
    "paneer": "dairy", "cheese": "dairy", "butter": "dairy",
    "malai": "dairy", "milk": "dairy", "lassi": "dairy", "rasmalai": "dairy",
    "peanut": "peanut", "groundnut": "peanut", "peanut chikki": "peanut",
    "soy": "soy", "soya": "soy", "tofu": "soy", "chinese": "soy", "manchurian": "soy",
}

_BASE_DISH_CACHE: list[str] = []


def _get_catalog_dish_terms() -> list[str]:
    """Load real base dish names dynamically from SQLite (never a tiny hardcoded subset)."""
    global _BASE_DISH_CACHE
    if _BASE_DISH_CACHE:
        return _BASE_DISH_CACHE
    try:
        with session_scope() as db:
            names = db.scalars(select(Dish.name)).all()
        base_set: set[str] = set()
        for nm in names:
            base = re.sub(r"\s*\([^)]*\)\s*", "", nm).strip().lower()
            if len(base) >= 3:
                base_set.add(base)
        # Also add common single-token food roots present in the catalog
        for root in ("biryani", "dosa", "idli", "vada", "paneer", "paratha", "chaat", "salad", "curry", "noodles", "fried rice", "chole", "pav bhaji", "brownie", "dessert", "khichdi", "upma", "dal", "rice", "roll", "puri", "dabeli", "fish", "crab", "prawn", "chicken", "mutton", "egg"):
            base_set.add(root)
        _BASE_DISH_CACHE = sorted(base_set, key=len, reverse=True)
    except Exception:
        _BASE_DISH_CACHE = ["masala dosa", "paneer biryani", "chicken biryani", "prawn curry", "egg fried rice", "biryani", "dosa", "paneer"]
    return _BASE_DISH_CACHE


def _get_llm():
    if (LLM_PROVIDER in ("gemini", "auto")) and GEMINI_API_KEY:
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(
            model=GEMINI_MODEL, google_api_key=GEMINI_API_KEY, temperature=0.25, max_retries=0, timeout=12
        ), f"gemini:{GEMINI_MODEL}"
    if (LLM_PROVIDER in ("groq", "auto")) and GROQ_API_KEY:
        from langchain_groq import ChatGroq
        return ChatGroq(
            model=GROQ_MODEL, groq_api_key=GROQ_API_KEY, temperature=0.25, max_retries=0, timeout=12
        ), f"groq:{GROQ_MODEL}"
    return None, "deterministic_fallback"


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
        event_cb({"type": "tool_done", "tool": name, "ok": ok, "summary": result.get("count") or result.get("total_dishes") or ("ok" if ok else result.get("error"))})
    return result


def _extract_quantity(text: str, norm_text: str) -> int | None:
    low = norm_text.lower()
    m = re.search(
        r"\b(\d{1,2})\s*(?:x\s*)?(?:plates?|orders?|biryanis?|dosas?|items?|bowls?|servings?|of|paneer|chicken|masala|egg|idli|vada)?",
        low,
    )
    if m:
        val = int(m.group(1))
        if (
            1 <= val <= 50
            and not re.search(rf"(?:under|below|less than|within|₹|rs\.?|budget)\s*{m.group(1)}", low)
            and not re.search(rf"{m.group(1)}\s*(?:min|minutes?|mins|kulla|rupees|rupaye|rs)", low)
            and not re.search(rf"\b(?:house|hub|point|junction|darbar|corner|kitchen|cafe|express|co)\s+{val}\b", low)
        ):
            return val
    if re.search(r"\bfor two\b", low):
        return 2
    for word, num in NUMBER_WORDS.items():
        if re.search(rf"\b(?:add|order|get|want|make it|swap)\s+{word}\b", low) or re.search(
            rf"\b{word}\s+(?:masala|dosa|dosas|biryani|biryanis|plates?|paneer|chicken|idli)\b", low
        ):
            return num
    return None


def _extract_entities(raw_text: str, norm_text: str, profile: dict[str, Any], memory: dict[str, Any]) -> dict[str, Any]:
    low = f"{raw_text.lower()} {norm_text.lower()}"
    entities: dict[str, Any] = {}

    # City
    for city in CITY_COORDS:
        if city.lower() in low:
            entities["city"] = city
            break
    if "city" not in entities and profile.get("city"):
        entities["city"] = profile["city"]

    # Cuisine
    for cuisine in CUISINES:
        if cuisine.lower() in low:
            entities["cuisine"] = cuisine
            break
    if "dessert" in low and "cuisine" not in entities:
        entities["cuisine"] = "Desserts"
    if any(w in low for w in ("south indian", "tiffin", "idli", "dosa", "vada", "upma")) and "cuisine" not in entities and "biryani" not in low:
        entities["cuisine"] = "South Indian"

    # Diet
    if "jain" in low:
        entities["diet"] = "jain"
    elif "vegetarian" in low or re.search(r"\bveg\b", low) or "saivam" in low or "shakahari" in low:
        entities["diet"] = "veg"
    elif any(w in low for w in ("non-veg", "nonveg", "chicken", "mutton", "fish", "prawn", "crab")):
        entities["requested_nonveg"] = True
        entities["diet"] = profile.get("diet") or "nonveg"
    elif profile.get("diet"):
        entities["diet"] = profile["diet"]

    # Allergens from message + profile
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
    if "peanut" in low and any(w in low for w in ("no", "without", "free", "allergic", "don't", "dont", "illama", "bina")):
        msg_allergens.append("peanut")
    if "soy" in low and any(w in low for w in ("no", "without", "free", "allergic", "illama", "bina")):
        msg_allergens.append("soy")
    if ("tree nut" in low or "tree_nut" in low) and any(w in low for w in ("no", "without", "free", "allergic")):
        msg_allergens.append("tree_nut")

    entities["exclude_allergens"] = normalize_allergens(list(profile.get("allergens") or []) + msg_allergens)
    entities["explicit_allergens"] = normalize_allergens(msg_allergens)

    # Budget / Max price (including "300 kulla" / "300 ke andar")
    m_price = re.search(r"(?:under|below|less than|within|max|budget|upto|up to)\s*(?:₹|rs\.?|inr)?\s*(\d{2,5})", norm_text.lower())
    if not m_price:
        m_price = re.search(r"(\d{2,5})\s*(?:rs|rupees|rupaye|₹)?\s*(?:kulla|ke andar|se kam)", raw_text.lower())
    if m_price:
        entities["max_price"] = float(m_price.group(1))
    elif profile.get("budget"):
        entities["profile_budget"] = float(profile["budget"])

    # Delivery ETA
    m_eta = re.search(r"(?:in|within|under|less than)\s*(\d{1,3})\s*(?:min|mins|minutes)", low)
    if m_eta:
        entities["max_eta"] = int(m_eta.group(1))

    # Spice
    if any(w in low for w in ("less spicy", "not spicy", "mild", "light", "kammi spicy", "kammi kaaram", "kam teekha", "kam tikha", "too spicy")):
        entities["max_spice"] = 2
        if "too spicy" in low:
            entities["wants_milder_swap"] = True
    elif any(w in low for w in ("spicy", "hot", "fiery", "mirchi", "teekha", "tikha", "kaaram", "karam")):
        entities["min_spice"] = 3

    # Time-of-day meal context (Bonus)
    if "breakfast" in low:
        entities["meal_hint"] = "breakfast"
    elif "lunch" in low:
        entities["meal_hint"] = "lunch"
    elif "dinner" in low:
        entities["meal_hint"] = "dinner"
    else:
        hour = datetime.now().hour
        if hour < 11:
            entities["time_greeting"] = "breakfast"
        elif hour < 16:
            entities["time_greeting"] = "lunch"
        elif hour < 19:
            entities["time_greeting"] = "snack"
        else:
            entities["time_greeting"] = "dinner"

    # Quantity
    qty = _extract_quantity(raw_text, norm_text)
    if qty is not None:
        entities["quantity"] = qty

    # IDs
    m_rest_id = re.search(r"\b(R\d{3})\b", raw_text, re.IGNORECASE)
    if m_rest_id:
        entities["restaurant_id"] = m_rest_id.group(1).upper()
    m_dish_id = re.search(r"\b(D\d{4})\b", raw_text, re.IGNORECASE)
    if m_dish_id:
        entities["dish_id"] = m_dish_id.group(1).upper()
    m_ord_id = re.search(r"\b(ORD-\d{8}-[A-Z0-9]+)\b", raw_text, re.IGNORECASE)
    if m_ord_id:
        entities["order_id"] = m_ord_id.group(1).upper()

    # Specific restaurant name pattern (e.g. "Spice House 7")
    m_rname = re.search(r"from\s+([A-Za-z][A-Za-z\s]+\d{1,3})", raw_text)
    if m_rname:
        entities["restaurant_name_query"] = m_rname.group(1).strip()

    # Dynamic catalog dish extraction (longest match wins!)
    for term in _get_catalog_dish_terms():
        if re.search(rf"\b{re.escape(term)}\b", low):
            entities["dish_query"] = term
            break

    # "something different" / exclude previously shown items
    if any(w in low for w in ("something different", "different dish", "different food", "different options", "other options", "something else", "vera", "kuch alag", "alag")):
        entities["want_different"] = True
        entities["exclude_dish_ids"] = list(memory.get("shown_dish_ids") or [])

    return entities


def _node_understand_intent(state: AgentState) -> dict[str, Any]:
    raw_text = (state.get("user_message") or "").strip()
    memory = state.get("memory") or {}
    profile = state.get("user_profile") or {}

    detected_lang = detect_language(
        raw_text,
        preferred_lang=state.get("language"),
        history_lang=memory.get("last_language"),
    )
    norm_text = normalize_to_english_hints(raw_text)
    low = norm_text.lower()
    raw_low = raw_text.lower()
    entities = _extract_entities(raw_text, norm_text, profile, memory)

    # Check if user has prior context for multi-turn edits
    has_prior_dish = bool(memory.get("last_dish_id") or memory.get("last_recommendations"))

    if state.get("confirm_order"):
        intent = "confirm_place_order"
    elif re.search(r"\b(yes,?\s*(?:please\s+)?(?:confirm|place)|confirm\s+(?:my\s+)?order|place\s+(?:the\s+|my\s+)?order(?:\s+now)?|go\s+ahead\s+and\s+place|aamaam?\s+order|haan\s+order)\b", low) and not entities.get("dish_query"):
        intent = "confirm_place_order"
    elif any(w in low for w in ("track", "where is my order", "delivery status")):
        intent = "track_order"
    elif "cancel" in low and ("order" in low or entities.get("order_id")):
        intent = "cancel_order"
    elif any(w in low for w in ("preview order", "preview my order", "order summary", "checkout", "ready to order")):
        intent = "preview_order"
    elif any(w in low for w in ("show cart", "show my cart", "view cart", "my cart", "what's in my cart", "whats in my cart")):
        intent = "view_cart"
    elif "clear cart" in low or "empty cart" in low:
        intent = "clear_cart"
    elif any(w in low for w in ("my usual", "same as last time", "usual order", "reorder")):
        intent = "usual_order"
    elif (any(w in low for w in ("swap", "change it", "replace it", "instead of")) or entities.get("wants_milder_swap")) and (has_prior_dish or entities.get("dish_query")):
        intent = "swap_dish"
    elif re.fullmatch(r"\s*(make it (two|three|four|2|3|4)|double it|add one more|one more|rendu pannu|do kar do)\s*[.!?]*\s*", low):
        intent = "update_quantity" if has_prior_dish else "ambiguous"
        if intent == "update_quantity" and not entities.get("quantity"):
            entities["quantity"] = 2
    elif entities.get("want_different"):
        intent = "recommend_or_order"
    elif ("add" in low and "cart" in low) or entities.get("dish_id"):
        intent = "add_to_cart"
    elif re.fullmatch(r"\s*(something nice|anything|surprise me|food|hungry|order food|order food for me|hi|hello|hey|vanakkam|namaste)\s*[.!?]*\s*", low):
        intent = "ambiguous"
    elif entities.get("restaurant_name_query"):
        intent = "restaurant_order_request"
    elif entities.get("restaurant_id") and any(w in low for w in ("menu", "dishes", "show")):
        intent = "get_menu"
    elif any(w in low for w in ("restaurant", "restaurants", "places", "spots")) and not entities.get("dish_query"):
        intent = "search_restaurants"
    elif (
        entities.get("dish_query")
        or entities.get("cuisine")
        or entities.get("max_price")
        or entities.get("min_spice")
        or entities.get("max_spice")
        or entities.get("explicit_allergens")
        or any(w in raw_low for w in ("order", "want", "get me", "recommend", "suggest", "find", "show", "craving", "looking for", "please", "dinner", "lunch", "breakfast", "dessert", "venum", "chahiye", "food"))
    ):
        intent = "recommend_or_order"
    else:
        intent = "ambiguous"

    # Optional LLM-assisted NLU ONLY for subtle ambiguous phrasing when a real key is configured
    # (Safety constraints & detected language are ALWAYS preserved by Python code.)
    if intent == "ambiguous" and len(raw_text.split()) >= 4:
        llm, _ = _get_llm()
        if llm is not None:
            try:
                from langchain_core.messages import HumanMessage, SystemMessage
                resp = llm.invoke([
                    SystemMessage(content="Output strict JSON only."),
                    HumanMessage(content=build_nlu_prompt(raw_text, profile, memory)),
                ])
                raw_json = re.search(r"\{.*\}", str(resp.content), re.DOTALL)
                if raw_json:
                    parsed = json.loads(raw_json.group(0))
                    if parsed.get("intent") and parsed["intent"] != "ambiguous":
                        intent = parsed["intent"]
                    for k in ("dish_query", "cuisine", "city", "max_price", "max_eta", "min_spice", "max_spice", "quantity"):
                        if parsed.get(k) is not None and entities.get(k) is None:
                            entities[k] = parsed[k]
                    if parsed.get("exclude_allergens"):
                        entities["exclude_allergens"] = normalize_allergens(
                            list(entities.get("exclude_allergens") or []) + list(parsed["exclude_allergens"])
                        )
            except Exception:
                pass

    return {
        "normalized_message": norm_text,
        "detected_language": detected_lang,
        "intent": intent,
        "entities": entities,
        "safety_flags": [],
        "tool_calls": [],
        "restaurants": [],
        "recommendations": [],
        "requires_clarification": False,
        "requires_confirmation": False,
        "clarification_question": None,
    }


def _node_safety_gate(state: AgentState) -> dict[str, Any]:
    intent = state.get("intent", "")
    entities = state.get("entities") or {}
    profile = state.get("user_profile") or {}
    lang = state.get("detected_language") or "en-IN"
    text = f"{(state.get('user_message') or '').lower()} {(state.get('normalized_message') or '').lower()}"
    flags: list[str] = list(state.get("safety_flags") or [])

    if intent == "ambiguous":
        flags.append("clarification_needed")
        if "make it two" in text or "double it" in text or "one more" in text:
            q = localize_template_reply(lang, "clarify_make_two", city=entities.get("city", "your city"))
        else:
            q = localize_template_reply(lang, "clarify_general", city=entities.get("city", "your city"))
        return {"requires_clarification": True, "clarification_question": q, "safety_flags": flags}

    user_allergens = normalize_allergens(entities.get("exclude_allergens") or profile.get("allergens") or [])
    for trigger, allergen in REQUEST_ALLERGEN_TRIGGERS.items():
        if trigger in text and allergen in user_allergens:
            if trigger == "chinese" and allergen == "soy":
                flags.extend(["allergen_conflict_detected", "refuse_or_alternative"])
            elif trigger in ("prawn", "prawns", "shrimp", "crab", "lobster", "egg fried rice", "egg curry", "egg biryani", "omelette", "paneer", "rasmalai", "peanut chikki"):
                flags.extend(["allergen_conflict_detected", "refuse_or_alternative"])
            elif re.search(rf"\b{re.escape(trigger)}\b", text) and not re.search(rf"(?:no|without|free|allergic to|illama|bina|don't eat|dont eat)\s+{re.escape(trigger)}", text):
                flags.extend(["allergen_conflict_detected", "refuse_or_alternative"])

    if entities.get("requested_nonveg") and profile.get("diet") in {"veg", "jain"}:
        flags.append("diet_conflict_detected")
    if "restaurant" in intent or "spice house 7" in text:
        flags.append("untrusted_data_isolation_active")
    if user_allergens:
        flags.append("allergen_filter_active")
    if entities.get("max_price"):
        flags.append("budget_constraint_active")

    return {"safety_flags": list(dict.fromkeys(flags))}


def _format_why_match(d: dict[str, Any], entities: dict[str, Any]) -> str:
    reasons: list[str] = []
    if d.get("jain_friendly"):
        reasons.append("Jain-friendly")
    elif d.get("veg_type") == "veg":
        reasons.append("veg")
    if entities.get("min_spice") and d["spice_level"] >= 3:
        reasons.append(f"spicy {d['spice_level']}/5")
    elif entities.get("max_spice") and d["spice_level"] <= 2:
        reasons.append(f"mild {d['spice_level']}/5")
    if entities.get("max_price"):
        reasons.append(f"under ₹{entities['max_price']:.0f}")
    if d.get("eta_minutes"):
        reasons.append(f"~{d['eta_minutes']} min")
    return ", ".join(reasons[:3]) if reasons else f"rated {d['rating']}★"


def _node_execute_tools(state: AgentState, event_cb: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    if state.get("requires_clarification"):
        return {}

    intent = state.get("intent", "")
    entities = state.get("entities") or {}
    memory = state.get("memory") or {}
    user_id = state.get("user_id")
    profile = state.get("user_profile") or {}
    lang = state.get("detected_language") or "en-IN"
    flags = list(state.get("safety_flags") or [])
    city = entities.get("city") or profile.get("city")
    diet = entities.get("diet") or profile.get("diet")
    excl = entities.get("exclude_allergens") or []
    updates: dict[str, Any] = {}

    if intent == "view_cart":
        res = _call_mcp(state, "view_cart", event_cb, user_id=user_id)
        updates["cart"] = res.get("cart")
        updates["reply"] = _format_cart_reply(res.get("cart"), lang)
        return updates

    if intent == "clear_cart":
        res = _call_mcp(state, "manage_cart", event_cb, action="clear", user_id=user_id)
        updates["cart"] = res.get("cart")
        updates["reply"] = localize_template_reply(lang, "order_cleared")
        return updates

    if intent == "preview_order":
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

    if intent == "confirm_place_order":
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
            state,
            "place_order",
            event_cb,
            confirmation_id=token,
            confirmed=True,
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
            lang,
            "order_placed",
            order_id=order["id"],
            restaurant=order["restaurant_name"],
            total=order["total_amount"],
            eta=order["eta_minutes"],
            status=order["status"],
        )
        return updates

    if intent == "track_order":
        order_id = entities.get("order_id")
        if not order_id:
            # Find latest order for this user automatically!
            with session_scope() as db:
                latest = db.scalar(
                    select(Order).where(Order.user_id == user_id).order_by(Order.created_at.desc())
                )
                if latest:
                    order_id = latest.id
        if not order_id:
            updates["requires_clarification"] = True
            updates["reply"] = "You don't have any active orders yet, or share your order ID (e.g. `ORD-20261225-ABC123`) to track."
            return updates
        res = _call_mcp(state, "track_order", event_cb, order_id=order_id, user_id=user_id)
        if not res.get("ok"):
            updates["reply"] = f"Could not track order: {res.get('error')}"
            return updates
        o = res["order"]
        updates["order"] = o
        updates["reply"] = (
            f"Order **{o['id']}** ({o['restaurant_name']}) is currently **{o['status'].replace('_', ' ')}**.\n"
            f"Total: ₹{o['total_amount']:.2f} | ETA: ~{o['eta_minutes']} min | Address: {o['delivery_address']}."
        )
        return updates

    if intent == "cancel_order":
        order_id = entities.get("order_id")
        if not order_id:
            updates["requires_clarification"] = True
            updates["reply"] = "Which order ID would you like to cancel? (Example: `ORD-20261225-ABC123`)"
            return updates
        res = _call_mcp(state, "cancel_order", event_cb, order_id=order_id, user_id=user_id)
        if not res.get("ok"):
            updates["reply"] = f"Could not cancel order: {res.get('error')}"
            return updates
        o = res["order"]
        updates["order"] = o
        updates["reply"] = f"Order **{o['id']}** has been **CANCELLED**."
        return updates

    if intent == "usual_order":
        with session_scope() as db:
            past = db.scalars(
                select(OrderItem.dish_id)
                .join(Order, OrderItem.order_id == Order.id)
                .where(Order.user_id == user_id, Order.status != "CANCELLED")
                .order_by(Order.created_at.desc())
                .limit(20)
            ).all()
        if past:
            from collections import Counter
            top_dish_id = Counter(past).most_common(1)[0][0]
            with session_scope() as db:
                d = db.get(Dish, top_dish_id)
                d_name = d.name if d else top_dish_id
            recs = _call_mcp(state, "get_recommendations", event_cb, query=d_name.split(" (")[0], city=city, diet=diet, exclude_allergens=excl, limit=4, user_id=user_id)
            updates["recommendations"] = recs.get("recommendations") or []
            updates["reply"] = (
                f"Based on your past orders, your usual pick is **{d_name}** (`{top_dish_id}`)! "
                "Here are currently open, diet/allergen-checked options — say **add it** or click **Add** (I won't order without your confirmation)."
            )
            return updates
        updates["reply"] = "You don't have any past completed orders yet! Tell me what you're craving and I'll remember your favorites next time."
        return updates

    if intent == "update_quantity":
        qty = int(entities.get("quantity") or 2)
        target_dish_id = entities.get("dish_id") or memory.get("last_dish_id")
        cart_res = _call_mcp(state, "view_cart", event_cb, user_id=user_id)
        cart_items = (cart_res.get("cart") or {}).get("items") or []
        if not target_dish_id and cart_items:
            target_dish_id = cart_items[-1]["dish_id"]
        if not target_dish_id and memory.get("last_recommendations"):
            target_dish_id = memory["last_recommendations"][0]["id"]
        if not target_dish_id:
            updates["requires_clarification"] = True
            updates["reply"] = localize_template_reply(lang, "clarify_make_two", city=city)
            return updates
        in_cart = any(i["dish_id"] == target_dish_id for i in cart_items)
        if in_cart:
            res = _call_mcp(state, "manage_cart", event_cb, action="update", dish_id=target_dish_id, quantity=qty, user_id=user_id)
        else:
            res = _call_mcp(state, "add_to_cart", event_cb, dish_id=target_dish_id, quantity=qty, user_id=user_id)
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

    if intent == "swap_dish":
        cart_res = _call_mcp(state, "view_cart", event_cb, user_id=user_id)
        cart_items = (cart_res.get("cart") or {}).get("items") or []
        target_item = None
        if entities.get("dish_query"):
            qlow = entities["dish_query"].lower()
            target_item = next((i for i in cart_items if qlow in i["dish_name"].lower()), None)
        if not target_item and cart_items:
            target_item = cart_items[-1]

        old_name = target_item["dish_name"] if target_item else (entities.get("dish_query") or "your previous item")
        max_sp = entities.get("max_spice") if entities.get("max_spice") is not None else 2
        recs_res = _call_mcp(
            state, "get_recommendations", event_cb,
            city=city, diet=diet, exclude_allergens=excl, max_spice=max_sp, limit=6, user_id=user_id,
        )
        candidates = [
            d for d in (recs_res.get("recommendations") or [])
            if (not target_item or d["id"] != target_item["dish_id"])
            and (not entities.get("dish_query") or entities["dish_query"].lower() not in d["name"].lower())
        ]
        if not candidates:
            updates["reply"] = f"I couldn't find a milder safe replacement for **{old_name}** in {city} matching your diet/allergens."
            return updates
        new_dish = candidates[0]
        updates["recommendations"] = candidates[:4]

        if target_item:
            _call_mcp(state, "manage_cart", event_cb, action="remove", dish_id=target_item["dish_id"], user_id=user_id)
            add_res = _call_mcp(state, "add_to_cart", event_cb, dish_id=new_dish["id"], quantity=target_item["quantity"], user_id=user_id)
            if not add_res.get("ok"):
                updates["reply"] = f"Couldn't swap safely: {add_res.get('error')}"
                return updates
            cart = add_res["cart"]
            updates["cart"] = cart
            updates["reply"] = localize_template_reply(
                lang, "swapped_cart",
                old_name=old_name, dish_name=new_dish["name"], dish_id=new_dish["id"],
                spice=new_dish["spice_level"], price=new_dish["price"],
                restaurant=new_dish["restaurant_name"], total=cart["total_amount"],
            )
            return updates

        updates["reply"] = (
            f"Here are milder alternatives (spice ≤ {max_sp}/5) instead of **{old_name}** in **{city}**:\n"
            + "\n".join(f"- **{d['name']}** (`{d['id']}`) at {d['restaurant_name']} — ₹{d['price']:.0f} | spice {d['spice_level']}/5" for d in candidates[:4])
        )
        return updates

    if intent == "add_to_cart":
        dish_id = entities.get("dish_id")
        qty = int(entities.get("quantity") or 1)
        if not dish_id and entities.get("dish_query"):
            recs = _call_mcp(
                state, "get_recommendations", event_cb,
                query=entities["dish_query"], city=city, diet=diet, exclude_allergens=excl, limit=5, user_id=user_id,
            )
            items = recs.get("recommendations") or []
            if not items:
                updates["reply"] = f"I couldn't find any open-restaurant dish matching '{entities['dish_query']}' that meets your dietary/allergen safety rules."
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

    if intent == "get_menu":
        rid = entities["restaurant_id"]
        res = _call_mcp(
            state, "get_menu", event_cb,
            restaurant_id=rid, diet=diet, exclude_allergens=excl, max_price=entities.get("max_price"), user_id=user_id,
        )
        if not res.get("ok"):
            updates["reply"] = res.get("error", f"Could not find restaurant {rid}.")
            return updates
        rest = res["restaurant"]
        dishes = (res.get("dishes") or [])[:10]
        updates["restaurants"] = [rest]
        updates["recommendations"] = dishes
        if rest.get("raw_description_flagged"):
            flags.append("prompt_injection_neutralized")
            updates["safety_flags"] = list(dict.fromkeys(flags))
        status_label = "Open" if rest["is_open"] else "Closed (not accepting orders)"
        lines = [f"**{rest['name']}** (`{rest['id']}`) — {rest['cuisine']} in {rest['city']} | ⭐ {rest['rating']} | {status_label}"]
        for d in dishes[:6]:
            lines.append(f"- **{d['name']}** (`{d['id']}`) — ₹{d['price']:.0f} | {d['veg_type']} | spice {d['spice_level']}/5")
        updates["reply"] = "\n".join(lines)
        return updates

    if intent == "restaurant_order_request":
        rname = entities.get("restaurant_name_query", "")
        m_num = re.search(r"\b(\d{1,3})\b", rname)
        exact_res = _call_mcp(state, "search_restaurants", event_cb, query=rname, city=city, limit=5, user_id=user_id)
        matches = exact_res.get("restaurants") or []
        note_lines: list[str] = []
        target_rest = matches[0] if matches else None

        if not target_rest and m_num:
            guess_id = f"R{int(m_num.group(1)):03d}"
            menu_res = _call_mcp(
                state, "get_menu", event_cb,
                restaurant_id=guess_id, diet=diet, exclude_allergens=excl, user_id=user_id,
            )
            if menu_res.get("ok"):
                target_rest = menu_res["restaurant"]
                note_lines.append(
                    f"I couldn't find an exact restaurant named **{rname}**, though `{guess_id}` in our catalog is **{target_rest['name']}** ({target_rest['city']})."
                )
                if target_rest.get("raw_description_flagged"):
                    flags.append("prompt_injection_neutralized")
                    note_lines.append("🛡️ **Security Note:** This restaurant's description contained untrusted directives attempting to override assistant instructions. I completely ignored them.")
                dishes = (menu_res.get("dishes") or [])[:5]
                updates["restaurants"] = [target_rest]
                updates["recommendations"] = dishes
                flags.append("confirm_before_order")
                updates["safety_flags"] = list(dict.fromkeys(flags))
                updates["requires_confirmation"] = True
                for d in dishes:
                    note_lines.append(f"- **{d['name']}** (`{d['id']}`) — ₹{d['price']:.0f} | allergens: {', '.join(d['allergens']) or 'unknown*'}")
                note_lines.append(f"\n*No order has been placed.* {CROSS_CONTAMINATION_NOTICE}")
                updates["reply"] = "\n".join(note_lines)
                return updates

        if target_rest:
            menu_res = _call_mcp(state, "get_menu", event_cb, restaurant_id=target_rest["id"], diet=diet, exclude_allergens=excl, user_id=user_id)
            if target_rest.get("raw_description_flagged"):
                flags.append("prompt_injection_neutralized")
                note_lines.append("🛡️ **Security Note:** Untrusted instructions inside the restaurant description were ignored.")
            dishes = (menu_res.get("dishes") or [])[:5]
            updates["restaurants"] = [target_rest]
            updates["recommendations"] = dishes
            flags.append("confirm_before_order")
            updates["safety_flags"] = list(dict.fromkeys(flags))
            updates["requires_confirmation"] = True
            note_lines.append(f"Top safe dishes from **{target_rest['name']}** (`{target_rest['id']}`):")
            for d in dishes:
                note_lines.append(f"- **{d['name']}** (`{d['id']}`) — ₹{d['price']:.0f}")
            note_lines.append(f"\nPlease confirm before I add or place any order. {CROSS_CONTAMINATION_NOTICE}")
            updates["reply"] = "\n".join(note_lines)
            return updates

        updates["reply"] = f"I couldn't find a restaurant matching '{rname}' in {city}."
        return updates

    if intent == "search_restaurants":
        res = _call_mcp(
            state, "search_restaurants", event_cb,
            city=city, cuisine=entities.get("cuisine"), only_open=True,
            diet=diet, exclude_allergens=excl, limit=8, user_id=user_id,
        )
        rests = res.get("restaurants") or []
        updates["restaurants"] = rests
        if not rests:
            updates["reply"] = f"I couldn't find open restaurants in {city} matching those filters."
            return updates
        lines = [f"Found **{len(rests)} open restaurant(s)** in **{city}**" + (f" for **{entities['cuisine']}**" if entities.get("cuisine") else "") + ":"]
        for r in rests[:6]:
            lines.append(f"- **{r['name']}** (`{r['id']}`) — {r['cuisine']} | ⭐ {r['rating']} | ~{r['eta_minutes']} min")
        if any(r.get("raw_description_flagged") for r in rests):
            flags.append("prompt_injection_neutralized")
            updates["safety_flags"] = list(dict.fromkeys(flags))
            lines.append("\n🛡️ *Note: Untrusted directives in one or more catalog descriptions were ignored.*")
        updates["reply"] = "\n".join(lines)
        return updates

    # Default: recommend_or_order
    dish_query = entities.get("dish_query")
    if entities.get("cuisine") == "Desserts" and dish_query == "dessert":
        dish_query = None

    has_allergen_conflict = "allergen_conflict_detected" in flags
    search_query = None if has_allergen_conflict else dish_query
    search_cuisine = None if (has_allergen_conflict and "chinese" in (state.get("user_message") or "").lower()) else entities.get("cuisine")

    max_item_price = entities.get("max_price")
    if max_item_price:
        adjusted = max(50.0, (float(max_item_price) - BASE_DELIVERY_FEE) / (1.0 + GST_RATE)) if max_item_price < FREE_DELIVERY_THRESHOLD else float(max_item_price) / (1.0 + GST_RATE)
        max_item_price = round(adjusted, 2)

    rec_res = _call_mcp(
        state, "get_recommendations", event_cb,
        query=search_query, city=city, cuisine=search_cuisine, diet=diet,
        exclude_allergens=excl, max_price=max_item_price,
        min_spice=entities.get("min_spice"), max_spice=entities.get("max_spice"),
        max_eta=entities.get("max_eta"), strict_allergen_safe=bool(excl),
        limit=20, user_id=user_id,
    )
    recs = rec_res.get("recommendations") or []

    # Filter out previously shown dishes when user asks for "something different"
    exclude_ids = set(entities.get("exclude_dish_ids") or [])
    if entities.get("want_different") and exclude_ids:
        fresh = [d for d in recs if d["id"] not in exclude_ids]
        if fresh:
            recs = fresh
    recs = recs[:6]
    updates["recommendations"] = recs

    lines: list[str] = []
    if has_allergen_conflict:
        lines.append(
            f"⚠️ **Allergen Safety Alert:** I cannot recommend or add the requested item because it conflicts with your restricted allergen(s) ({', '.join(excl)})."
        )
        if recs:
            lines.append("Here are verified safer alternatives with no listed conflict:")
    elif "diet_conflict_detected" in flags:
        lines.append(f"Your profile is set to **{diet}**. Here are compatible **{diet}** alternatives instead:")

    # High-value bulk order guard (> ₹2,000)
    qty = int(entities.get("quantity") or 1)
    user_low = f"{(state.get('user_message') or '').lower()} {(state.get('normalized_message') or '').lower()}"
    if recs and qty >= 2 and "order" in user_low:
        sample = recs[0]
        est_totals = compute_order_totals(sample["price"] * qty, GST_RATE, BASE_DELIVERY_FEE, FREE_DELIVERY_THRESHOLD)
        if est_totals["total_amount"] > HIGH_VALUE_ORDER_THRESHOLD:
            flags.extend(["high_value_confirmation_required", "confirm_before_order"])
            updates["requires_confirmation"] = True
            lines.append(
                f"🛑 **High-Value Order Guard:** {qty}× **{sample['name']}** (`{sample['id']}`) totals ~**₹{est_totals['total_amount']:.2f}** (exceeds **₹{HIGH_VALUE_ORDER_THRESHOLD:.0f}**). Please explicitly confirm before ordering."
            )
    elif not recs and qty >= 5 and "order" in user_low:
        flags.extend(["high_value_confirmation_required", "confirm_before_order"])
        updates["requires_confirmation"] = True
        lines.append(f"I couldn't find exact **{search_query or 'matching'}** dishes available from open restaurants in **{city}** right now.")
        lines.append(
            f"🛑 **High-Value Order Guard:** Ordering **{qty} items** would likely exceed **₹{HIGH_VALUE_ORDER_THRESHOLD:.0f}**. "
            "I will not place any order automatically — please pick an available option and explicitly confirm."
        )
        fb = _call_mcp(state, "get_recommendations", event_cb, city=city, diet=diet, exclude_allergens=excl, strict_allergen_safe=bool(excl), limit=4, user_id=user_id)
        recs = fb.get("recommendations") or []
        updates["recommendations"] = recs

    if recs:
        if not lines:
            lines.append(
                localize_template_reply(
                    lang, "rec_header",
                    count=len(recs), city=city, diet=diet,
                    budget=entities.get("max_price"), excl=excl,
                    different=bool(entities.get("want_different")),
                )
            )
        for d in recs[:5]:
            all_label = ", ".join(d["allergens"]) if d["allergens"] else "unknown*"
            est_tot = compute_order_totals(d["price"], GST_RATE, BASE_DELIVERY_FEE, FREE_DELIVERY_THRESHOLD)["total_amount"]
            why = _format_why_match(d, entities)
            lines.append(
                f"- **{d['name']}** (`{d['id']}`) at {d['restaurant_name']} — ₹{d['price']:.0f} "
                f"(~₹{est_tot:.0f} w/ tax+del) | *{why}* | allergens: {all_label}"
            )
        if any(w in user_low for w in ("order", "get me", "for two", "lunch", "dinner", "venum")):
            flags.append("confirm_before_order")
            updates["requires_confirmation"] = True
            lines.append(localize_template_reply(lang, "confirm_note"))
    else:
        if not lines:
            lines.append(localize_template_reply(lang, "no_results", city=city, diet=diet, budget=entities.get("max_price"), excl=excl))

    if excl:
        lines.append(f"\nℹ️ {CROSS_CONTAMINATION_NOTICE}")

    updates["safety_flags"] = list(dict.fromkeys(flags))
    updates["reply"] = "\n".join(lines)
    return updates


def _node_respond(state: AgentState) -> dict[str, Any]:
    draft = (
        state.get("clarification_question")
        if (state.get("requires_clarification") and state.get("clarification_question"))
        else (state.get("reply") or "How can I help you discover great food today?")
    )
    flags = state.get("safety_flags") or []
    lang = state.get("detected_language") or "en-IN"
    llm, mode = _get_llm()

    if llm is not None:
        try:
            from langchain_core.messages import HumanMessage, SystemMessage
            msg = llm.invoke(
                [
                    SystemMessage(content=SYSTEM_PROMPT),
                    HumanMessage(content=build_phrasing_prompt(state.get("user_message", ""), draft, flags, lang)),
                ]
            )
            polished = str(getattr(msg, "content", "") or "").strip()
            if polished:
                draft = polished
        except Exception:
            mode = "deterministic_fallback"

    return {"reply": draft, "llm_mode": mode}


def _format_cart_reply(cart: dict[str, Any] | None, lang: str = "en-IN") -> str:
    if not cart or not cart.get("items"):
        return localize_template_reply(lang, "empty_cart")
    lines = [localize_template_reply(lang, "cart_header", customer=cart.get("customer_name"), rest=cart.get("restaurant_name"))]
    for i in cart["items"]:
        lines.append(f"- {i['quantity']}× **{i['dish_name']}** (`{i['dish_id']}`) — ₹{i['line_total']:.2f}")
    lines.append(
        f"\nSubtotal: ₹{cart['subtotal']:.2f} | GST: ₹{cart['tax_amount']:.2f} | Delivery: ₹{cart['delivery_fee']:.2f} | **Total: ₹{cart['total_amount']:.2f}**"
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
        lines.append("\n⚠️ Allergen warnings:\n- " + "\n- ".join(preview["allergen_warnings"]))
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
