"""Strict Twiggy Genie website-only scope gate.

Runs in Python BEFORE any MCP tool selection or Gemini/Groq call so neither
the LLM nor fallback handlers can answer out-of-scope general-purpose questions.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select

from backend.database import session_scope
from backend.models import Dish, Restaurant

OUT_OF_SCOPE_REPLY = (
    "I'm Twiggy Genie, your food ordering assistant. I can help you with the "
    "Twiggy Genie website, including its features, restaurants, food discovery, "
    "ordering, delivery tracking, cart, preferences and account."
)

# Hard out-of-scope patterns — ALWAYS blocked even if words like "restaurant" or "today" appear
_OUT_OF_SCOPE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("other_platform", re.compile(
        r"\b(zomato|swiggy|uber\s*eats|ubereats|doordash|door\s*dash|grubhub|foodpanda|"
        r"deliveroo|dunzo|blinkit|zepto|instamart|magicpin|eatsure|ondc|another platform|"
        r"other platform|other app|other food app|other delivery app|external website)\b",
        re.IGNORECASE,
    )),
    ("sports", re.compile(
        r"\b(cricket|ipl|match score|live score|football|soccer|fifa|world cup|"
        r"tennis|nba|basketball|hockey|badminton|olympics|wicket|batting|bowling|"
        r"run rate|who won the match|test match|t20|odi)\b",
        re.IGNORECASE,
    )),
    ("politics", re.compile(
        r"\b(prime minister|president of|chief minister|election|parliament|senator|"
        r"politician|political|government policy|bjp|congress party|modi|biden|trump|"
        r"rahul gandhi|who is the pm|who is the cm|minister of)\b",
        re.IGNORECASE,
    )),
    ("programming", re.compile(
        r"\b(teach me python|learn python|python code|python script|python tutorial|"
        r"python program|javascript|typescript|java tutorial|c\+\+|html tutorial|"
        r"css tutorial|react tutorial|how to code|programming|coding tutorial|"
        r"algorithm|leetcode|debug my code|write a function|write code|docker|"
        r"kubernetes|machine learning|neural network|sql tutorial|coding)\b",
        re.IGNORECASE,
    )),
    ("news_and_facts", re.compile(
        r"\b(world news|breaking news|today'?s news|latest news|global news|headlines|"
        r"stock market|share price|sensex|nifty|bitcoin|cryptocurrency|crypto|"
        r"capital of|who invented|speed of light|population of|history of|"
        r"quantum physics|black hole|solar system|distance to mars|tell me about mars|"
        r"solve this equation|math problem|differentiate|integrate|physics problem)\b",
        re.IGNORECASE,
    )),
    ("creative_entertainment", re.compile(
        r"\b(write a story|write me a story|general story|short story|bedtime story|"
        r"write a poem|write me a poem|tell me a joke|tell a joke|riddle|"
        r"movie recommendation|movie review|song lyrics|essay on|essay about|"
        r"horoscope|astrology|who won the oscar|celebrity gossip)\b",
        re.IGNORECASE,
    )),
    ("external_search", re.compile(
        r"\b(search google|google search|search the internet|search the web|search online|"
        r"wikipedia|youtube video|check reddit|browse the web)\b",
        re.IGNORECASE,
    )),
)

# Clear in-scope Twiggy Genie keywords
_IN_SCOPE_KEYWORDS = (
    # Brand & pages
    "twiggy", "genie", "home", "discover", "for you", "repeat food", "repeat foods",
    "group food share", "food share", "group order", "group orders", "food group",
    "food groups", "group", "groups", "shared cart", "invite", "invitation", "qr code",
    "cost split", "split", "participant", "participants", "member", "members", "host",
    "who joined", "joined", "deadline", "ethana", "yaru", "irukanga", "iruku", "enga", "naan",
    "panna", "pannu", "suggest pannu", "repeat list", "saved food", "saved dish", "saved dishes", "favourite", "favorite",
    "favourites", "favorites", "cart", "checkout", "order", "orders", "ordered",
    "track", "tracking", "delivery", "deliver", "eta", "cancel", "reorder", "usual",
    "profile", "account", "my account", "preference", "preferences", "spending",
    "spent", "spend", "expense", "refund", "refunds", "gst", "tax", "taxes",
    "invoice", "report", "excel", "pdf", "password", "security", "verify",
    "verification", "mobile number", "email", "address", "addresses", "location",
    "near me", "nearby", "where am i", "who am i", "open now", "opening hours",
    "website", "page", "feature", "features", "navigate", "filter", "filters", "help",
    "this page", "this website", "this app", "delayed", "delay", "late", "table booking",
    "book a table", "dine-in", "crypto", "drone", "loyalty", "reward points", "gift card",
    "split bill", "subscription", "dark mode", "membership", "default budget", "most dishes",
    "largest menu", "biggest menu", "overall", "capabilities", "work", "works", "happen", "happens",
    "total", "higher", "calculated", "calculate", "error", "401", "409", "session", "expired",
    "unauthorized", "duplicate", "log in", "login", "sign up", "signup", "add one more",
    "customer id", "registered email", "no allergens", "with images", "images", "account information",
    # Catalog & food ordering concepts
    "restaurant", "restaurants", "menu", "menus", "dish", "dishes", "food", "foods",
    "meal", "meals", "eat", "eating", "hungry", "full", "diet", "dietary", "veg",
    "vegetarian", "non-veg", "nonveg", "non veg", "jain", "vegan", "eggetarian",
    "allergen", "allergens", "allergy", "allergic", "peanut", "tree nut", "dairy",
    "gluten", "soy", "egg", "shellfish", "spice", "spicy", "mild", "hot", "prep",
    "preparation", "serving", "portion", "combo", "budget", "price", "prices",
    "rupee", "rupees", "rupaye", "inr", "₹", "rs.", "cheapest", "expensive",
    "affordable", "under", "below", "above", "over", "between", "exact", "rating",
    "rated", "available", "unavailable", "availability", "cuisine", "calories",
    "ingredients", "ingredient", "compare", "breakfast", "lunch", "dinner", "brunch",
    "snack", "snacks", "morning", "afternoon", "evening", "night", "sweet", "sweets",
    "dessert", "desserts", "mithai", "birthday", "party", "celebrat", "occasion",
    "friends", "guests", "hosting", "mood", "tired", "exhausted", "stressed",
    "comfort", "happy", "bored", "rain", "raining", "rainy", "monsoon", "weather",
    "chilly", "humid", "different", "surprise", "suggest", "recommend",
    "recommendation", "recommendations", "find", "show", "add", "remove", "update",
    "clear", "empty", "swap", "change", "preview", "confirm", "place", "accepted",
    "placed", "preparing", "delivered", "cancelled", "failed", "status", "how many",
    "salem", "bengaluru", "bangalore", "mumbai", "delhi", "hyderabad", "chennai", "pune",
    # Common external food terms (to give honest "not in catalogue" response!)
    "sushi", "pizza", "burger", "pasta", "ramen", "taco", "tacos", "burrito",
    "lasagna", "momo", "momos", "sandwich", "falafel", "hummus", "kebab", "steak",
    "waffle", "pancake", "donut", "croissant", "macaron", "cheesecake", "shawarma",
    "kimchi", "pho", "pad thai", "dimsum", "dumpling",
    # Multilingual transliterated food / ordering words
    "venum", "venam", "beku", "chahiye", "kulla", "thaazhe", "kadime", "olage",
    "biriyani", "biryani", "dosai", "dosa", "saapadu", "khana", "bhojanam", "mazhai",
    "mazha", "barish", "baarish", "mausam", "vanakkam", "namaste", "evalo", "ethra",
    "eshtu", "kitna", "voudrais", "vorrei", "je voudrais", "paneer", "parotta", "idli",
    "vada", "sambar", "chutney", "chapati", "roti", "naan", "paratha", "gulab",
    "jamun", "halwa", "brownie", "payasam", "kheer", "lassi", "chai", "coffee",
    "chicken", "mutton", "fish", "prawn", "prawns", "crab", "rice", "curry", "dal",
    "salad", "soup", "noodles", "fried", "chilli", "tikka", "masala", "butter",
    "manchurian", "gravy", "korma", "pulao", "chole", "rajma", "chaat", "pakora",
    "bhel", "puri", "uttapam", "pongal", "upma", "kothu", "thali", "tandoori",
)

_GREETING_RE = re.compile(
    r"^\s*(hi|hello|hey|good morning|good afternoon|good evening|namaste|vanakkam|"
    r"help|what can you do|who are you|thanks|thank you|ok|okay)\s*[!.?]*\s*$",
    re.IGNORECASE,
)

_ENTITY_ID_RE = re.compile(r"\b(R\d{3}|D\d{4}|ORD-\d{8}-[A-Z0-9]+)\b", re.IGNORECASE)

_NON_LATIN_SCRIPT_RE = re.compile(r"[\u0900-\u0DFF]")  # Devanagari, Bengali, Gujarati, Punjabi, Tamil, Telugu, Kannada, Malayalam

# Cached DB names for dynamic restaurant/dish recognition
_DB_REST_NAMES: list[tuple[str, str, str]] = []  # (id, name_lower, city)
_DB_DISH_WORDS: set[str] = set()


def _load_catalog_names() -> tuple[list[tuple[str, str, str]], set[str]]:
    global _DB_REST_NAMES, _DB_DISH_WORDS
    if _DB_REST_NAMES and _DB_DISH_WORDS:
        return _DB_REST_NAMES, _DB_DISH_WORDS
    with session_scope() as db:
        rests = db.execute(select(Restaurant.id, Restaurant.name, Restaurant.city)).all()
        _DB_REST_NAMES = [(r[0], (r[1] or "").strip().lower(), r[2] or "") for r in rests if r[1]]
        names = db.scalars(select(Dish.name)).all()
        words: set[str] = set()
        for nm in names:
            base = re.sub(r"\s*\([^)]*\)\s*", "", nm or "").strip().lower()
            if len(base) >= 3:
                words.add(base)
        _DB_DISH_WORDS = words
    return _DB_REST_NAMES, _DB_DISH_WORDS


def is_in_website_scope(
    raw_text: str,
    memory: dict[str, Any] | None = None,
    profile: dict[str, Any] | None = None,
) -> tuple[bool, str]:
    """Check whether a message is strictly inside Twiggy Genie website scope.

    Returns `(in_scope, reason)`.
    """
    text = (raw_text or "").strip()
    if not text:
        return True, "empty"
    low = text.lower()

    # 1. Hard OUT-OF-SCOPE checks (cannot be bypassed by mentioning "food" or "restaurant")
    # Exception: asking whether Twiggy Genie itself supports a payment/feature (e.g. "pay with cryptocurrency")
    is_payment_feature_q = bool(re.search(r"\b(pay with|support|accept)\b.{0,20}\b(crypto|cryptocurrency|bitcoin)\b|\b(crypto|cryptocurrency|bitcoin)\s+payment\b", low))
    for category, pat in _OUT_OF_SCOPE_PATTERNS:
        if category == "news_and_facts" and is_payment_feature_q:
            continue
        if pat.search(low):
            return False, category

    # 2. Explicit "weather in <city>" WITHOUT any food context is general weather, NOT food discovery
    if re.search(r"\bweather\s+(?:in|at|for)\s+[a-z]+", low) and not re.search(
        r"\b(food|eat|eating|dish|dishes|meal|meals|suggest|recommend|craving|order|breakfast|lunch|dinner|snack|spicy|warm)\b",
        low,
    ):
        return False, "general_weather"

    # 3. Greetings & capability questions
    if _GREETING_RE.match(text):
        return True, "greeting"

    # 4. Explicit Twiggy Genie IDs (R001, D0001, ORD-...)
    if _ENTITY_ID_RE.search(text):
        return True, "entity_id"

    # 5. Non-Latin Indian scripts (Tamil, Malayalam, Hindi, Kannada, Telugu, etc.)
    if _NON_LATIN_SCRIPT_RE.search(text):
        return True, "indian_script_food_query"

    # 6. Clear in-scope keywords
    for kw in _IN_SCOPE_KEYWORDS:
        if len(kw) <= 3:
            if re.search(rf"\b{re.escape(kw)}\b", low):
                return True, f"keyword:{kw}"
        elif kw in low:
            return True, f"keyword:{kw}"

    # 7. Dynamic database restaurant name or dish name match
    rests, dish_names = _load_catalog_names()
    for _, rname_low, _ in rests:
        # Match full restaurant name or prefix without number (e.g. "coastal point")
        base_r = re.sub(r"\s+\d+$", "", rname_low).strip()
        if rname_low in low or (len(base_r) >= 5 and base_r in low):
            return True, "catalog_restaurant"
    for dn in dish_names:
        if dn in low:
            return True, "catalog_dish"

    # 8. Contextual / ambiguous food-ordering clarification phrases
    if re.fullmatch(
        r"\s*(something nice|something good|make it (two|three|four|2|3|4)|double it|"
        r"add one more|one more|rendu pannu|do kar do)\s*[!.?]*\s*",
        low,
    ):
        return True, "clarification_followup"

    # 9. Contextual follow-up inside an active Twiggy Genie conversation
    if memory and (
        memory.get("active_restaurant_id")
        or memory.get("active_group_id")
        or memory.get("last_group_names")
        or memory.get("active_intent")
        or memory.get("last_recommendations")
        or memory.get("pending_confirmation_id")
    ):
        if re.fullmatch(
            r"\s*(yes|no|yeah|nope|sure|go ahead|there|here|only veg|only vegetarian|veg only|"
            r"non-?veg only|make it (two|three|four|2|3|4)|double it|one more|first|second|third|"
            r"1st|2nd|3rd|option \d+|under \d+|below \d+|more|less|next|something else|something nice|"
            r"show more|how many\??|how much\??|total\??|how many members(?: are there)?\??|"
            r"who joined\??|which restaurant(?: did we select)?\??|what is (?:our|the) total\??)\s*[!.?]*\s*",
            low,
        ):
            return True, "contextual_followup"

    # 9. Standalone price/number refinement like "₹300" or "under 250"
    if re.fullmatch(r"\s*(?:₹|rs\.?|inr)?\s*\d{2,5}\s*[?.!]*\s*", low):
        return True, "numeric_followup"

    # Default strict boundary: anything not clearly related to Twiggy Genie is declined!
    return False, "outside_website_scope"
