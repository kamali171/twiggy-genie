"""Website-aware intent extraction and MCP tool execution for Twiggy Genie.

Strictly enforces:
- Location is NEVER accessed or applied automatically for ordinary food searches.
- Dynamic SQLite price range checks (`get_catalog_price_range`) — never hardcoded.
- Real database-backed cart, Repeat Foods, orders, spending, preferences, addresses,
  navigation, and website help via MCP_TOOL_REGISTRY.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select

from backend.database import session_scope
from backend.models import Restaurant
from backend.services.safety import CITY_COORDS, normalize_allergens

_RESTAURANT_CACHE: list[tuple[str, str, str]] = []  # (id, name, city)
_DISH_BASE_CACHE: list[str] = []
_DISH_WORD_CACHE: list[str] = []
_CUISINE_CACHE: list[str] = []


def _get_catalog_dish_tokens() -> tuple[list[str], list[str]]:
    global _DISH_BASE_CACHE, _DISH_WORD_CACHE
    if _DISH_BASE_CACHE and _DISH_WORD_CACHE:
        return _DISH_BASE_CACHE, _DISH_WORD_CACHE
    with session_scope() as db:
        from backend.models import Dish
        all_names = db.scalars(select(Dish.name)).all()
    bases: set[str] = set()
    word_set: set[str] = set()
    stop_words = {"with", "from", "style", "bowl", "mini", "special", "regular", "large", "combo", "fresh", "sweet", "spicy"}
    for nm in all_names:
        base = re.sub(r"\s*\([^)]*\)\s*", "", nm or "").strip().lower()
        if len(base) >= 3:
            bases.add(base)
            for tok in re.findall(r"[a-z]+", base):
                if len(tok) >= 4 and tok not in stop_words:
                    word_set.add(tok)
    _DISH_BASE_CACHE = sorted(bases, key=len, reverse=True)
    _DISH_WORD_CACHE = sorted(word_set, key=len, reverse=True)
    return _DISH_BASE_CACHE, _DISH_WORD_CACHE


def _get_catalog_cuisines() -> list[str]:
    global _CUISINE_CACHE
    if _CUISINE_CACHE:
        return _CUISINE_CACHE
    with session_scope() as db:
        cuisines = db.scalars(select(Restaurant.cuisine).distinct()).all()
    _CUISINE_CACHE = sorted({x.strip() for x in cuisines if x and x.strip()}, key=len, reverse=True)
    return _CUISINE_CACHE


def _get_catalog_restaurants() -> list[tuple[str, str, str]]:
    global _RESTAURANT_CACHE
    if _RESTAURANT_CACHE:
        return _RESTAURANT_CACHE
    with session_scope() as db:
        rows = db.execute(select(Restaurant.id, Restaurant.name, Restaurant.city)).all()
    _RESTAURANT_CACHE = sorted(
        [(r[0], r[1] or "", r[2] or "") for r in rows if r[1]],
        key=lambda x: len(x[1]),
        reverse=True,
    )
    return _RESTAURANT_CACHE


def _extract_food_query_tokens(low: str) -> str | None:
    """Extract specific dish/descriptor query from cached SQL dish names dynamically (no hardcoded food lists!)."""
    sorted_bases, sorted_words = _get_catalog_dish_tokens()

    norm_low = re.sub(r"\bbrownies\b", "brownie", low)
    norm_low = re.sub(r"\bbiryanis\b", "biryani", norm_low)
    norm_low = re.sub(r"\bdosas\b", "dosa", norm_low)
    norm_low = re.sub(r"\bidlis\b", "idli", norm_low)
    norm_low = re.sub(r"\bjamuns\b", "jamun", norm_low)
    norm_low = re.sub(r"\bsamosas\b", "samosa", norm_low)
    norm_low = re.sub(r"\bpaneers\b", "paneer", norm_low)

    # Longest exact base dish name match first (e.g. "chocolate brownie", "gulab jamun", "chicken biryani")
    for b in sorted_bases:
        if re.search(rf"\b{re.escape(b)}\b", norm_low):
            return b
    # Otherwise match meaningful descriptor word (e.g. "chocolate", "crispy", "paneer")
    for w in sorted_words:
        if re.search(rf"\b{re.escape(w)}\b", norm_low):
            return w
    return None


def _extract_diet(low: str) -> str | None:
    if re.search(r"\bnon[\s-]?veg\b", low):
        return "nonveg"
    if re.search(r"\bjain\b", low):
        return "jain"
    if re.search(r"\bvegan\b", low):
        return "vegan"
    if re.search(r"\b(veg|vegetarian)\b", low):
        return "veg"
    return None


def _extract_explicit_allergens(low: str) -> list[str]:
    from backend.services.safety import ALLERGEN_ALIASES
    found: list[str] = []
    for phrase, canonical in ALLERGEN_ALIASES.items():
        if re.search(
            rf"(?:no|without|free of|allergic to|allergy to|avoid|don't eat|dont eat|illama|bina)\s+(?:\w+\s+)?{re.escape(phrase)}\b|{re.escape(phrase)}[\s-]+(?:free|illama)",
            low,
        ):
            found.append(canonical)
    if "dairy free" in low or "dairy-free" in low:
        found.append("dairy")
    if "gluten free" in low or "gluten-free" in low:
        found.append("gluten")
    return normalize_allergens(found)


def _extract_cuisine_from_text(low: str) -> str | None:
    if any(w in low for w in _SWEET_WORDS):
        return "Desserts"
    for c in _get_catalog_cuisines():
        if c.lower() in low:
            return c
    if re.search(r"\b(snacks?|crispy|chaat|street\s*food)\b", low):
        return "Street Food"
    if re.search(r"\bhealthy\b", low):
        return "Healthy"
    return None


def resolve_restaurant_matches(raw_text: str) -> tuple[list[tuple[str, str, str]], bool]:
    """Dynamically match exact or partial restaurant names/IDs from SQLite.

    Returns `(matches, is_exact)`.
    """
    low = (raw_text or "").lower()
    rests = _get_catalog_restaurants()
    # 1. Explicit ID (e.g. R047)
    m_id = re.search(r"\b(R\d{3})\b", raw_text or "", re.IGNORECASE)
    if m_id:
        rid = m_id.group(1).upper()
        hit = [r for r in rests if r[0] == rid]
        if hit:
            return hit, True
    # 2. Exact full name (longest match first so "Coastal Point 47" beats "Coastal Point 4")
    exact = [r for r in rests if re.search(rf"\b{re.escape(r[1].lower())}\b", low)]
    if exact:
        return [exact[0]], True
    # 3. Partial base name without trailing number (e.g. "Coastal Point")
    partials: list[tuple[str, str, str]] = []
    for r in rests:
        base = re.sub(r"\s+\d+$", "", r[1]).strip().lower()
        if len(base) >= 6 and re.search(rf"\b{re.escape(base)}\b", low):
            partials.append(r)
    partials_sorted = sorted(partials, key=lambda x: x[0])
    return partials_sorted, (len(partials_sorted) == 1)


_ORDER_STATUS_WORDS = (
    ("accepted", "ACCEPTED"),
    ("placed", "PLACED"),
    ("preparing", "PREPARING"),
    ("out for delivery", "OUT_FOR_DELIVERY"),
    ("delivered", "DELIVERED"),
    ("cancelled", "CANCELLED"),
    ("canceled", "CANCELLED"),
    ("failed", "FAILED"),
    ("pending", "PLACED"),
)

_KNOWN_EXTRA_CITIES = ("salem", "coimbatore", "madurai", "kochi", "jaipur", "kolkata", "ahmedabad")

_LOCATION_TRIGGER_PHRASES = (
    "near me", "nearby", "around me", "close to me", "in my city", "my city",
    "where am i", "my location", "current location", "my address", "saved address",
    "saved addresses", "delivery address", "delivery distance", "how far",
)

_SWEET_WORDS = ("sweet", "sweets", "dessert", "desserts", "mithai", "இனிப்பு", "inimpu", "payasam")

_HELP_MAP = (
    (("change my password", "change password", "reset password", "update password"), "password"),
    (("how to use security", "about security", "security feature"), "security"),
    (("allergen", "allergy safety", "how do allergens"), "allergens"),
    (("repeat food", "repeat foods", "how to save dish", "how to organize"), "repeat_foods"),
    (("create group", "create a group", "create food group", "create a food group", "group food share", "group create panna"), "group_food_share"),
    (("download report", "spending report", "excel", "pdf"), "spending"),
    (("how to change address", "update address", "add address"), "address"),
)

_NAV_TARGETS = (
    (("security", "password page"), "security"),
    (("my account", "account page", "food spending page"), "my account"),
    (("preferences", "preference page"), "preferences"),
    (("profile",), "profile"),
    (("repeat food", "repeat foods"), "repeat foods"),
    (("track order", "track orders", "orders page"), "orders"),
    (("for you", "recommendations page"), "for you"),
    (("discover", "restaurants page"), "discover"),
    (("cart page", "open cart", "go to cart", "view cart page"), "cart"),
    (("home page", "go home", "open home"), "home"),
)


def detect_explicit_location(raw_text: str, profile: dict[str, Any]) -> tuple[bool, str | None]:
    """Return (location_explicitly_requested, city_or_None)."""
    low = (raw_text or "").lower()
    # Explicit city mention (6 catalog cities + user's saved city + common Indian cities like Salem)
    all_cities = list(CITY_COORDS.keys())
    if profile.get("city") and profile["city"] not in all_cities:
        all_cities.append(profile["city"])
    for c in all_cities:
        if re.search(rf"\b{re.escape(c.lower())}\b", low):
            return True, c
    for c in _KNOWN_EXTRA_CITIES:
        if re.search(rf"\b{re.escape(c)}\b", low):
            return True, c.title()
    if any(p in low for p in _LOCATION_TRIGGER_PHRASES):
        return True, profile.get("city")
    return False, None


def extract_price_constraints(raw_text: str) -> dict[str, Any]:
    """Parse under/below, above/over, between X and Y, exact X, cheapest, most expensive."""
    text = (raw_text or "").replace(",", "").lower()
    out: dict[str, Any] = {}

    m_btw = re.search(
        r"(?:between|from)\s*(?:₹|rs\.?|inr)?\s*(\d{1,6})\s*(?:and|to|-|–)\s*(?:₹|rs\.?|inr)?\s*(\d{1,6})",
        text,
    )
    if m_btw:
        lo, hi = float(m_btw.group(1)), float(m_btw.group(2))
        if lo > hi:
            lo, hi = hi, lo
        out["min_price"] = lo
        out["max_price"] = hi
        return out

    m_exact = re.search(r"(?:exact|exactly|at|priced at)\s*(?:₹|rs\.?|inr)?\s*(\d{1,6})\b", text)
    if m_exact:
        out["exact_price"] = float(m_exact.group(1))
        return out

    m_above = re.search(
        r"(?:above|over|more than|greater than|at least|starting|min(?:imum)?)\s*(?:₹|rs\.?|inr)?\s*(\d{1,6})\b",
        text,
    )
    if m_above:
        out["min_price"] = float(m_above.group(1))

    m_below = re.search(
        r"(?:under|below|less than|within|max(?:imum)?|up ?to|budget)\s*(?:₹|rs\.?|inr)?\s*(\d{1,6})\b",
        text,
    )
    if not m_below:
        m_below = re.search(
            r"(\d{1,6})\s*(?:rs|rupees|rupaye|₹)?\s*(?:kulla|ke andar|se kam|thaazhe|kadime|olage)",
            text,
        )
    if m_below:
        out["max_price"] = float(m_below.group(1))

    if re.search(r"\b(cheap|cheapest|lowest price|most affordable|least expensive|budget[- ]friendly)\b", text):
        out["price_sort"] = "price_asc"
    elif re.search(r"\b(most expensive|highest price|priciest|costliest)\b", text):
        out["price_sort"] = "price_desc"

    return out


def _extract_order_statuses(low: str) -> list[str]:
    found: list[str] = []
    for phrase, canonical in _ORDER_STATUS_WORDS:
        if phrase in low and canonical not in found:
            found.append(canonical)
    return found


def _extract_group_name_candidate(raw_text: str, memory: dict[str, Any]) -> str | None:
    """Match an existing group name from conversation memory or extract an explicit name phrase."""
    low = (raw_text or "").lower()
    # 1. Exact match against group names remembered from earlier turns
    for name in sorted((memory.get("last_group_names") or []), key=len, reverse=True):
        if name and name.lower() in low:
            return name
    if memory.get("active_group_name") and memory["active_group_name"].lower() in low:
        return memory["active_group_name"]
    # 2. Explicit phrase like "Who joined Friday Lunch?" / "details of Team Dinner" / "cart for Office Lunch"
    m = re.search(
        r"\b(?:who joined|who is in|who'?s in|members (?:of|in)|details (?:of|for|about)|"
        r"cart (?:of|for)|total (?:of|for)|bill (?:of|for)|budget (?:of|for)|"
        r"invite (?:for|code for|link for)|qr (?:code )?for|status (?:of|for)|"
        r"contributions (?:of|for|in)|show group|open group)\s+([A-Za-z0-9][A-Za-z0-9\s&'_-]{1,40})[?.!]*$",
        (raw_text or "").strip(),
        re.IGNORECASE,
    )
    if m:
        cand = m.group(1).strip(" ?.!,")
        stop = {
            "group", "my group", "our group", "the group", "this group", "that group",
            "food share", "group food share", "it", "there", "active groups", "my groups",
            "me", "us", "everyone", "today", "now",
        }
        if cand.lower() not in stop and len(cand) >= 2:
            return cand
    return None


def _is_group_followup_context(memory: dict[str, Any]) -> bool:
    return bool(
        memory.get("active_group_id")
        or memory.get("last_group_names")
        or (memory.get("active_intent") or "") in _GROUP_INTENTS
    )


_GROUP_INTENTS = frozenset({
    "count_my_groups",
    "list_active_groups",
    "list_my_groups",
    "list_group_members",
    "get_group_contributions",
    "get_group_cart",
    "group_budget_status",
    "group_order_status",
    "get_group_invitation",
    "get_group_details",
})


def classify_website_intent(
    raw_text: str,
    profile: dict[str, Any],
    memory: dict[str, Any] | None = None,
) -> tuple[str | None, dict[str, Any]]:
    """Fast, accurate detection of website-specific intents (groups, spending, repeat foods, orders, menu stats, nav, help, prefs, address, price)."""
    low = (raw_text or "").lower().strip()
    mem = memory or {}
    extra: dict[str, Any] = {}

    # 1. Website help ("how do I change my password?", "what this repeat food option?", "how can i create group?")
    if "no allergens" not in low and (
        re.search(r"\b(how to|how do i|how can i|can i|explain|guide|help me|what(?:'s| is)?\s+(?:this|the)|about)\b", low)
        or re.search(r"\b(create panna mudiyuma|epdi|eppadi)\b", low)
    ):
        for kws, topic in _HELP_MAP:
            if any(k in low for k in kws):
                extra["help_topic"] = topic
                return "website_help", extra

    # 1-grp-create. Explicit "create a food group" request -> collect missing details (never pretend created or say "0 groups"!)
    if (
        re.search(r"\b(create|start|make|open a new|new)\s+(?:a\s+|new\s+)?(?:food\s+)?group\b", low)
        and not re.search(r"\b(how|can i|explain|guide|created|panna group ethana)\b", low)
    ):
        return "create_group_prompt", extra

    # 1-grp. Group Food Share intents (BEFORE generic order/cart/count/restaurant fallthroughs!)
    has_group_word = bool(re.search(
        r"\b(groups?|food\s*share|group\s*food\s*share|group\s*order|shared\s*cart|cost\s*split|split\s*bill|qr\s*code|invite\s*code|invite\s*link|invitation\s*code|"
        r"who\s+joined|who\s+is\s+in\s+(?:the|my|our)?\s*\w+|members?\s+(?:of|in)\s+\w+)\b",
        low,
    ))
    has_group_ctx = _is_group_followup_context(mem)
    matched_group_name = _extract_group_name_candidate(raw_text, mem)
    if matched_group_name and (matched_group_name.lower() in {n.lower() for n in (mem.get("last_group_names") or [])} or (mem.get("active_group_name") or "").lower() == matched_group_name.lower()):
        has_group_word = True

    if has_group_word or (has_group_ctx and re.search(
        r"\b(how many members|how many people|who joined|who is in|who'?s in|yaru irukanga|which restaurant did we|"
        r"what restaurant did we|our restaurant|our total|our bill|our cart|our budget|budget left|"
        r"who added|who submitted|contribution|contributions|invite code|share link|qr code|order status|group status|"
        r"the first one|the second one|the third one|the last one|first group|second group|third group|last group)\b",
        low,
    )):
        # Ordinal group resolution ("How many people joined the first one?", "details of the second one")
        m_ord_grp = re.search(r"\b(first|1st|second|2nd|third|3rd|fourth|4th|last)\s+(?:one|group)\b", low)
        last_gids = mem.get("last_group_ids") or []
        last_gnames = mem.get("last_group_names") or []
        if m_ord_grp and last_gids:
            ord_word = m_ord_grp.group(1)
            ord_map = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "4th": 3, "last": -1}
            idx = ord_map.get(ord_word, 0)
            if (-len(last_gids) <= idx < len(last_gids)):
                extra["group_id"] = last_gids[idx]
                if idx < len(last_gnames) and idx >= -len(last_gnames):
                    extra["group_name"] = last_gnames[idx]
        elif matched_group_name and not re.search(r"\b(first|1st|second|2nd|third|3rd|last)\s+(?:one|group)\b", matched_group_name.lower()):
            extra["group_name"] = matched_group_name
        elif mem.get("active_group_id"):
            extra["group_id"] = mem["active_group_id"]
            if mem.get("active_group_name"):
                extra["group_name"] = mem["active_group_name"]

        # Invitation / QR code / invite link
        if re.search(r"\b(invite|invitation|invite code|invite link|qr code|qr|share code|join code)\b", low):
            return "get_group_invitation", extra
        # Members / who joined (English + Tamil/Tanglish: "en group la yaru irukanga")
        if re.search(r"\b(members?|participants?|who joined|who is in|who'?s in|yaru irukanga|yaru|yaaru|how many people|how many members)\b", low):
            return "list_group_members", extra
        # Contributions / who added items / submitted
        if re.search(r"\b(contributions?|who added|who submitted|who ordered what|participant items?)\b", low):
            return "get_group_contributions", extra
        # Budget status
        if re.search(r"\b(budget|remaining budget|budget left|over budget|within budget)\b", low):
            return "group_budget_status", extra
        # Shared cart / total / bill / cost split
        if re.search(r"\b(cart|shared cart|total|bill|split|cost split|payable|how much|amount|subtotal|charges)\b", low):
            return "get_group_cart", extra
        # Order status / which restaurant selected
        if re.search(r"\b(which restaurant|what restaurant|restaurant did we|selected restaurant|order status|group order|placed|deadline|status|delivery|pickup)\b", low):
            if re.search(r"\b(how many|count|number of|ethana)\b", low) and "group" in low and not matched_group_name and "which restaurant" not in low:
                pass
            else:
                return "group_order_status", extra
        # Count my groups (English + Tamil/Tanglish: "naan create panna group ethana", "ethana group iruku")
        if re.search(r"\b(how many|count|number of|total|ethana|eththana|evlo|evalo|kitne)\b", low):
            if re.search(r"\b(create panna|created|host|hosted|i created|my own)\b", low):
                extra["created_only"] = True
            if "active" in low or "open" in low:
                extra["active_only"] = True
            return "count_my_groups", extra
        # Active groups
        if re.search(r"\b(active|open|ongoing|current)\b", low) and re.search(r"\b(groups?|food\s*share)\b", low):
            extra["active_only"] = True
            return "list_active_groups", extra
        # Explicit group details when a specific group is named
        if matched_group_name or re.search(r"\b(group details?|details? of|info about|about my group|open group|show group)\b", low):
            if re.search(r"\b(all my groups|my groups|list.*groups|show my.*groups|food groups)\b", low) and not matched_group_name:
                return "list_my_groups", extra
            return "get_group_details", extra
        # List all my groups ("show my food groups", "my groups", "list groups")
        if re.search(r"\b(show|list|view|get|display|all|my|food)\b", low):
            return "list_my_groups", extra
        return "list_my_groups", extra

    # 1a-tam. Tanglish / Tamil order tracking ("en order enga iruku", "order status enna")
    if re.search(r"\b(order enga|enga iruku|order status enna)\b", low) and "order" in low:
        return "track_order", extra

    # 1a-orders: ANY direct order-list / status-filtered order query (supports "active orders" and MULTIPLE statuses!)
    if (
        "order" in low
        and not re.search(r"\b(how many|count|number of|why|delay|late|cancel (?:order|my)|place|preview|repeat|track|explain|how does|how do i|how to|what happens)\b", low)
        and re.search(r"\b(list|show|give|view|display|get|see|all|my|active|open|ongoing|current|previous|past|recent|history|delivered|cancelled|canceled|accepted|placed|preparing|out for delivery|failed)\b", low)
    ):
        if re.search(r"\b(active|open|ongoing|current|live)\b", low):
            extra["order_statuses"] = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY"]
            extra["active_only_orders"] = True
        else:
            matched_st = _extract_order_statuses(low)
            if len(matched_st) == 1:
                extra["order_status"] = matched_st[0]
            elif len(matched_st) > 1:
                extra["order_statuses"] = matched_st
        if "image" in low:
            extra["with_images"] = True
        return "get_orders", extra

    # 1a. Open-ended website Q&A / live analytics / capabilities / delayed order / GST / comparisons / errors / security / preferences / account
    if re.search(
        r"\b(what features|all features|explain every feature|this website|this page|this app|"
        r"how many restaurants? are available|how many foods? are available|foods? overall|"
        r"most dishes|largest menu|biggest menu|cheapest food|most expensive food|cheapest dish|"
        r"default budget|why is my order delayed|order delayed|"
        r"what happens when i add food to (?:my )?favo?urites?|can i change my food preferences|"
        r"how do i change my delivery address|explain how the repeat foods?|"
        r"how does my cart work|how is gst calculated|why is my total higher|gst calculated|"
        r"add one more|compare .+ and |difference between |why am i getting|"
        r"no allergens|registered email|customer id|account information|cart count|calculate my cart|"
        r"what are my food preferences|what is my password|show my password|auth(?:entication)? token|"
        r"session cookie|password hash|api key|another customer|other customer|someone else'?s|"
        r"how do i update my profile|how do i update my spice|"
        r"table booking|book a table|crypto payment|bitcoin payment|drone delivery|"
        r"loyalty points|gift card|split bill|dark mode|membership pass|video chat)\b",
        low,
    ) or re.search(
        r"^\s*(explain|describe)\s+(the\s+)?(home|discover|for you|ai genie|repeat foods?|cart|checkout|order preview|track orders?|preferences|my account|security)\s*(page|feature|workflow|process)?\s*[?.!]*\s*$",
        low,
    ):
        return "website_qa", extra

    # 1a-follow: "Show all." / "With images." right after a delivered/status order count!
    if mem.get("active_order_status") and re.fullmatch(r"\s*(show all|all|list all|with images?|show with images?)\s*[?.!]*\s*", low):
        extra["order_status"] = mem["active_order_status"]
        extra["with_images"] = "image" in low
        return "get_orders", extra

    # 1b. View / count / inspect cart (handles "Live Cart Panel", "cart", typos like "iteams", etc.)
    if (
        re.search(r"\b(cart|live cart|cart panel|shopping cart|basket)\b", low)
        and not re.search(r"\b(add|remove|delete|clear|empty|update|swap|change|preview|checkout|place|order preview|open cart|go to cart|navigate|how does|how is|explain|why is|work|gst|tax|delivery fee|what happens)\b", low)
    ):
        return "view_cart", extra

    # 2. Order status count ("how many accepted orders do I have?", "how many delivered and cancelled orders?")
    if re.search(r"\bhow many\b", low) and "order" in low:
        matched_st = _extract_order_statuses(low)
        if len(matched_st) == 1:
            extra["order_status"] = matched_st[0]
        elif len(matched_st) > 1:
            extra["order_statuses"] = matched_st
        return "order_status_count", extra

    # 2b. "Show the second one" / "Details of first dish" -> select & display dish from previous list
    m_show_ord = re.search(
        r"\b(show|view|open|details? (?:of|for)|tell me about)\s+(?:the\s+)?(first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)\s*(?:one|dish|item|option|sweet|dessert)?\b",
        low,
    )
    if m_show_ord and (mem.get("last_recommendations") or []):
        ord_map = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "fifth": 5, "5th": 5}
        extra["ordinal_index"] = ord_map.get(m_show_ord.group(2))
        return "show_dish_details", extra

    # 2c. "All restaurants" / "Show every restaurant" / "List restaurants" / "Which restaurants are available?"
    if re.search(
        r"^\s*(all restaurants?|show all restaurants?|show every restaurant|list (?:all )?restaurants?|"
        r"every restaurant|which restaurants? are available|available restaurants?)\s*[?.!]*\s*$",
        low,
    ):
        extra["list_all_restaurants"] = True
        extra["location_explicitly_requested"] = False
        return "restaurant_search", extra

    # 3. Restaurant-specific menu count / dish availability / menu browse / contextual follow-up
    rest_matches, rest_is_exact = resolve_restaurant_matches(raw_text)
    mentions_there = bool(re.search(r"\b(there|that restaurant|this restaurant|its menu|their menu)\b", low))
    mem_rid = mem.get("active_restaurant_id")
    mem_rname = mem.get("active_restaurant_name")
    asks_count = bool(re.search(r"\b(how many|count|number of|total)\b", low)) and any(w in low for w in ("dish", "dishes", "item", "items", "food", "menu", "brownie", "dessert", "sweet", "biryani", "jamun", "restaurant"))
    asks_menu = any(w in low for w in ("menu", "dish", "dishes", "available", "show", "have", "has", "sell"))

    if rest_matches:
        target = rest_matches[0]
        extra["restaurant_matches"] = [{"id": m[0], "name": m[1], "city": m[2]} for m in rest_matches[:12]]
        extra["restaurant_is_exact"] = rest_is_exact
        if rest_is_exact:
            extra["restaurant_id"] = target[0]
            extra["restaurant_name"] = target[1]
        # Extract any diet/price/dish filters mentioned alongside the restaurant ("Does Sweet Express 40 have Gulab Jamun?")
        diet_v = _extract_diet(low)
        if diet_v:
            extra["diet"] = diet_v
        dish_q = _extract_food_query_tokens(low)
        # Make sure dish_q isn't just words from the restaurant's own name (e.g. "Biryani Express 31" shouldn't filter menu to "biryani"!)
        if dish_q and not re.search(rf"\b{re.escape(dish_q)}\b", target[1].lower()):
            extra["dish_query"] = dish_q
        extra.update(extract_price_constraints(raw_text))
        if asks_count:
            return "restaurant_menu_stats", extra
        if asks_menu or not re.search(r"\b(order|add|cart|track|cancel|rate|review)\b", low):
            return "restaurant_menu_query", extra

    # 3b. Global dish & unique-restaurant COUNTING ("How many Chocolate Brownies are available?", "How many restaurants have Chocolate Brownie?", "How many desserts are there?")
    if (
        re.search(r"\bhow many\b", low)
        and not rest_matches
        and not (mentions_there and mem_rid)
        and not re.search(r"\b(cart|live cart|basket|orders?|repeat|favourites?|favorites?|saved|addresses?)\b", low)
    ):
        food_q = _extract_food_query_tokens(low)
        cuisine_v = _extract_cuisine_from_text(low)
        diet_v = _extract_diet(low)
        asks_rest_count = bool(re.search(r"\bhow many restaurants?\b", low))
        if food_q or cuisine_v or diet_v or asks_rest_count:
            if food_q:
                extra["dish_query"] = food_q
            if cuisine_v:
                extra["cuisine"] = cuisine_v
            if diet_v:
                extra["diet"] = diet_v
            extra["count_focus"] = "restaurants" if asks_rest_count else "dishes"
            excl_a = _extract_explicit_allergens(low)
            if excl_a:
                extra["explicit_allergens"] = excl_a
                extra["exclude_allergens"] = normalize_allergens(list(profile.get("allergens") or []) + excl_a)
            loc_req, loc_city = detect_explicit_location(raw_text, profile)
            extra["location_explicitly_requested"] = loc_req
            if loc_req and loc_city:
                extra["city"] = loc_city
            return "count_dishes", extra

    if mem_rid and not rest_matches:
        # Follow-up referring to previously selected restaurant ("How many dishes are available there?", "Only vegetarian", "Under ₹300")
        is_menu_ref = (mentions_there and asks_count) or (
            mem.get("active_intent") in ("restaurant_menu_query", "restaurant_menu_stats")
            and (
                re.fullmatch(r"\s*(only\s+)?(veg|vegetarian|non-?veg|jain)(\s+only)?[!.?]*\s*", low)
                or re.fullmatch(r"\s*(under|below|within)\s*(?:₹|rs\.?|inr)?\s*\d{2,5}[!.?]*\s*", low)
                or (asks_count and mentions_there)
            )
        )
        if is_menu_ref:
            extra["restaurant_id"] = mem_rid
            extra["restaurant_name"] = mem_rname
            diet_v = _extract_diet(low)
            if diet_v:
                extra["diet"] = diet_v
            elif mem.get("active_diet"):
                extra["diet"] = mem["active_diet"]
            pc = extract_price_constraints(raw_text)
            if pc:
                extra.update(pc)
            elif mem.get("budget") is not None and not asks_count:
                extra["max_price"] = mem["budget"]
            if asks_count:
                return "restaurant_menu_stats", extra
            return "restaurant_menu_query", extra

    # 4. Navigation ("open my security page", "go to discover", "take me to repeat foods")
    if re.search(r"\b(open|go to|navigate to|take me to|show me the)\b", low) and "dish" not in low and "food" not in low:
        for kws, target in _NAV_TARGETS:
            if any(k in low for k in kws):
                extra["target_page"] = target
                return "navigate_website", extra
    if re.search(r"\bopen (?:my )?repeat foods?\b|\bgo to repeat foods?\b", low):
        extra["target_page"] = "repeat foods"
        return "navigate_website", extra

    # 5. Food Spending Analytics
    if (
        re.search(r"\b(how much|what)\b.{0,24}\b(did i spend|have i spent|spent)\b", low)
        or any(w in low for w in ("my spending", "food spending", "spent today", "spent this week", "spent this month", "spent this year", "monthly spending", "weekly spending", "yearly spending", "most ordered food", "spent the most"))
    ):
        if "today" in low or "daily" in low:
            extra["spending_period"] = "day"
        elif "week" in low or "weekly" in low:
            extra["spending_period"] = "week"
        elif "year" in low or "yearly" in low or "annual" in low:
            extra["spending_period"] = "year"
        else:
            extra["spending_period"] = "month"
        if "restaurant" in low or "most ordered" in low:
            extra["include_spending_details"] = True
        return "get_spending", extra

    # 6. Saved addresses / "where am I?"
    if any(w in low for w in ("saved address", "saved addresses", "my delivery address", "what is my address", "my addresses", "where am i")):
        return "get_saved_addresses", extra

    # 7. Customer Profile
    if any(w in low for w in ("my profile", "my account info", "account details", "who am i")):
        return "get_profile", extra

    # 8. Update Preferences ("change my spice preference to 4", OR generic "update my food preferences")
    if re.search(r"\b(change|update|set|edit)\b", low) and any(w in low for w in ("spice", "budget", "preference", "preferences", "diet")):
        m_sp = re.search(r"spice[^\d]{0,20}([0-5])\b", low)
        if m_sp:
            extra["preferred_spice"] = int(m_sp.group(1))
        m_bg = re.search(r"budget[^\d]{0,20}(\d{2,6})\b", low)
        if m_bg:
            extra["default_budget"] = float(m_bg.group(1))
        if re.search(r"\bnon[\s-]?veg\b", low):
            extra["diet"] = "nonveg"
        elif "jain" in low:
            extra["diet"] = "jain"
        elif re.search(r"\b(veg|vegetarian)\b", low):
            extra["diet"] = "veg"
        return "update_preferences", extra

    # 9. Orders list ("show my orders", "show my previous orders", "my order history")
    if any(w in low for w in ("show my orders", "show my previous orders", "my previous orders", "my orders", "order history", "list my orders", "past orders")):
        return "get_orders", extra

    # 10. Saved Repeat Foods & Favourites ("show my favourite dishes", "show my saved foods", "show my repeat foods")
    if any(w in low for w in ("favourite dish", "favorite dish", "my favourites", "my favorites", "saved dishes", "saved foods", "my saved food", "show my repeat", "my repeat foods", "repeat list", "show my saved")):
        for cat in ("veg", "nonveg", "sweet", "morning", "afternoon", "evening", "night", "uncategorized"):
            if cat in low:
                extra["repeat_category"] = cat
                break
        if "fav" in low and "repeat_category" not in extra:
            extra["repeat_category"] = "favourites"
        return "get_repeat_foods", extra

    # 11. Explicit price range / sweet / chocolate / all vegetarian / context-aware follow-up (NO location forced!)
    price_c = extract_price_constraints(raw_text)
    cuisine_v = _extract_cuisine_from_text(low)
    diet_v = _extract_diet(low)
    food_q = _extract_food_query_tokens(low)
    excl_a = _extract_explicit_allergens(low)

    # Check if this is a follow-up refinement to ANY active food search
    # ("Show below ₹300.", "Only in Salem.", "Without dairy.", "Only vegetarian.", "Show the cheapest one.")
    _food_search_intents = {
        "price_range_search", "dietary_food_search", "budget_food_search",
        "general_food_discovery", "dish_search",
    }
    loc_req_now, loc_city_now = detect_explicit_location(raw_text, profile)
    only_city_refinement = bool(
        loc_req_now and loc_city_now and re.fullmatch(
            r"\s*(?:only\s+)?(?:in|from|at|near)?\s*[a-z\s]{2,28}(?:\s+only)?\s*[?.!]*\s*",
            low,
        )
    )
    cheapest_singular = bool(re.search(r"\b(cheapest|lowest price|most expensive|priciest)\s+(?:one|dish|item|option)\b", low))
    is_catalog_followup = (
        mem.get("active_intent") in _food_search_intents
        and not re.search(r"\b(add|order|cart|place|birthday|rain|weather|tired|friends|preview|track|cancel|restaurant|restaurants|group|groups)\b", low)
        and (
            bool(price_c)
            or bool(excl_a)
            or bool(diet_v)
            or only_city_refinement
            or cheapest_singular
            or re.fullmatch(r"\s*(under|below|within|above|over)\s*(?:₹|rs\.?|inr)?\s*\d{2,5}[!.?]*\s*", low)
            or re.fullmatch(r"\s*(without|no|free of)\s+[a-z\s]{2,20}[!.?]*\s*", low)
        )
    )
    if is_catalog_followup:
        # Preserve prior cuisine/dish_query/diet/min_price/max_price/allergens/location and update only newly specified constraints!
        if cuisine_v:
            extra["cuisine"] = cuisine_v
        elif mem.get("active_cuisine"):
            extra["cuisine"] = mem["active_cuisine"]
        if food_q:
            extra["dish_query"] = food_q
        elif mem.get("active_dish_query"):
            extra["dish_query"] = mem["active_dish_query"]
        if diet_v:
            extra["diet"] = diet_v
        elif mem.get("active_diet"):
            extra["diet"] = mem["active_diet"]
        if price_c:
            extra.update(price_c)
            if "min_price" not in price_c and mem.get("min_price") is not None and "exact_price" not in price_c:
                extra["min_price"] = mem["min_price"]
            if "max_price" not in price_c and mem.get("budget") is not None and "exact_price" not in price_c:
                extra["max_price"] = mem["budget"]
        else:
            if mem.get("min_price") is not None:
                extra["min_price"] = mem["min_price"]
            if mem.get("budget") is not None:
                extra["max_price"] = mem["budget"]
        if cheapest_singular:
            extra["singular_result"] = True
        merged_excl = normalize_allergens(
            list(profile.get("allergens") or [])
            + list(mem.get("active_exclude_allergens") or [])
            + excl_a
        )
        if merged_excl:
            extra["exclude_allergens"] = merged_excl
            extra["explicit_allergens"] = normalize_allergens(list(mem.get("active_exclude_allergens") or []) + excl_a)
        if loc_req_now and loc_city_now:
            extra["location_explicitly_requested"] = True
            extra["city"] = loc_city_now
        elif mem.get("location"):
            extra["location_explicitly_requested"] = True
            extra["city"] = mem["location"]
        else:
            extra["location_explicitly_requested"] = False
        return "price_range_search", extra

    has_sweet = cuisine_v == "Desserts" or any(w in low for w in _SWEET_WORDS)
    asks_all_diet = bool(diet_v and re.search(r"\b(all|show all|every)\b", low) and re.search(r"\b(food|dishes?|items?|meals?)\b", low))
    has_choc = "chocolate" in low
    if price_c or has_sweet or has_choc or asks_all_diet or (cuisine_v is not None and re.search(r"\b(food|dishes?|items?|snacks?|meals?|give|show|suggest|recommend|find|want)\b", low)):
        extra.update(price_c)
        if cuisine_v:
            extra["cuisine"] = cuisine_v
        if has_choc:
            extra["dish_query"] = "chocolate brownie" if "brownie" in low else "chocolate"
        elif food_q and not has_sweet and food_q not in {"healthy", "snack", "snacks", "crispy"}:
            extra["dish_query"] = food_q
        elif has_sweet and food_q and food_q not in {"dessert", "desserts", "sweet", "sweets"}:
            extra["dish_query"] = food_q
        if diet_v:
            extra["diet"] = diet_v
        if excl_a:
            extra["explicit_allergens"] = excl_a
            extra["exclude_allergens"] = normalize_allergens(list(profile.get("allergens") or []) + excl_a)
        loc_req, loc_city = detect_explicit_location(raw_text, profile)
        extra["location_explicitly_requested"] = loc_req
        if loc_req and loc_city:
            extra["city"] = loc_city
        # Only route to price_range_search for clear catalog queries (not cart/add/order/birthday/mood/restaurant list)
        if not re.search(r"\b(add|order|cart|place|birthday|rain|weather|tired|friends|preview|track|cancel|restaurants?)\b", low):
            if (
                price_c.get("min_price") is not None
                or price_c.get("exact_price") is not None
                or price_c.get("price_sort")
                or has_sweet
                or has_choc
                or asks_all_diet
                or cuisine_v is not None
            ):
                return "price_range_search", extra
            if price_c.get("max_price") is not None and re.search(r"\b(food|dish|dishes|items?|meal|meals|eat|show|find|give|suggest|recommend|pannu)\b", low):
                return "price_range_search", extra

    return None, extra


def execute_website_intent(
    intent: str,
    entities: dict[str, Any],
    user_id: str,
    profile: dict[str, Any],
    call_mcp,
    state: dict[str, Any],
    event_cb=None,
) -> dict[str, Any] | None:
    """Execute website-aware intents using real MCP_TOOL_REGISTRY tools. Returns updates dict or None."""
    updates: dict[str, Any] = {}

    # ---------- Create Group Guided Collection (never fakes creation or says "0 groups") ----------
    if intent == "create_group_prompt":
        updates["requires_clarification"] = True
        updates["navigate_to"] = "groups"
        updates["reply"] = (
            "I can help you create a **Group Food Share** group! I won't create one until all required details are provided.\n\n"
            "Please share:\n"
            "- **Group Name** (e.g., *Friday Team Lunch*)\n"
            "- **Restaurant** (choose an open restaurant by name or ID, e.g., `R001`)\n"
            "- **Order Deadline** (must be in the future, e.g., *in 2 hours*)\n"
            "- *Optional:* budget (₹), max participants (2–50), delivery/pickup, and split method (*individual* or *equal*)\n\n"
            "Or click **Open Group Food Share** below to create it with the full form and instant QR invite link."
        )
        return updates

    # ---------- Group Food Share Intents (REAL Neon PostgreSQL via group_service + MCP) ----------
    if intent in ("count_my_groups", "list_active_groups", "list_my_groups"):
        active_only = bool(entities.get("active_only") or intent == "list_active_groups")
        # Single MCP round-trip: fetch all user groups once and derive active/hosted subsets in memory
        res = call_mcp(state, "list_my_groups", event_cb, active_only=False, user_id=user_id)
        if not res.get("ok"):
            updates["reply"] = f"Could not retrieve your Group Food Share groups right now: {res.get('error')}"
            return updates
        all_groups = res.get("groups") or []
        active_statuses = {"CREATED", "OPEN", "CLOSING_SOON", "LOCKED", "CHECKOUT_PENDING"}
        groups = [g for g in all_groups if g.get("status") in active_statuses] if active_only else all_groups
        stats = res.get("stats") or {}
        total_cnt = int(res.get("total_count") or len(all_groups))
        active_cnt = int(res.get("active_count") or stats.get("active_groups") or sum(1 for g in all_groups if g.get("status") in active_statuses))
        hosted_groups = [g for g in all_groups if g.get("my_role") == "host" or g.get("host_user_id") == user_id]
        created_cnt = len(hosted_groups)

        # Save real group memory for multi-turn & ordinal follow-ups ("How many people joined the first one?", "Which restaurant did we select?")
        ctx = dict(state.get("active_context") or {})
        target_pool = groups if groups else all_groups
        if target_pool:
            ctx["active_group_id"] = target_pool[0]["id"]
            ctx["active_group_name"] = target_pool[0]["name"]
            ctx["last_group_ids"] = [g["id"] for g in target_pool if g.get("id")]
            ctx["last_group_names"] = [g["name"] for g in target_pool if g.get("name")]
        updates["active_context"] = ctx
        updates["navigate_to"] = "groups"
        updates["group_summary"] = {
            "total_groups": total_cnt,
            "active_groups": active_cnt,
            "hosted_groups": created_cnt,
            "completed_orders": int(stats.get("completed_group_orders") or 0),
            "groups": [
                {
                    "id": g["id"],
                    "name": g["name"],
                    "status": g["status"],
                    "restaurant_name": (g.get("restaurant") or {}).get("name") or "Unknown",
                    "participant_count": g["participant_count"],
                    "max_participants": g["max_participants"],
                    "food_subtotal": float(g.get("food_subtotal") or 0),
                    "my_role": g.get("my_role", "member"),
                }
                for g in (groups if active_only else all_groups)[:6]
            ],
        }

        if total_cnt == 0:
            updates["reply"] = (
                "You currently have **0 Group Food Share groups**. "
                "Open **Group Food Share** to create a group or join one with an invite code."
            )
            return updates

        if intent == "count_my_groups":
            if entities.get("created_only"):
                lines = [
                    f"You created **{created_cnt}** Group Food Share group{'s' if created_cnt != 1 else ''} "
                    f"(out of **{total_cnt}** total joined, **{active_cnt}** active)."
                ]
                shown = hosted_groups[:8]
            elif active_only:
                lines = [
                    f"You have **{active_cnt} active** Group Food Share group{'s' if active_cnt != 1 else ''} "
                    f"(**{total_cnt}** total, **{created_cnt}** hosted by you)."
                ]
                shown = groups[:8]
            else:
                lines = [
                    f"You have **{total_cnt}** Group Food Share group{'s' if total_cnt != 1 else ''} "
                    f"(**{active_cnt}** active, **{created_cnt}** hosted by you, "
                    f"**{int(stats.get('completed_group_orders') or 0)}** completed order{'s' if int(stats.get('completed_group_orders') or 0) != 1 else ''})."
                ]
                shown = all_groups[:8]
            for g in shown:
                rest_name = (g.get("restaurant") or {}).get("name") or "Unknown"
                lines.append(
                    f"- **{g['name']}** — {rest_name} | {g['participant_count']}/{g['max_participants']} members | "
                    f"Subtotal: ₹{float(g.get('food_subtotal') or 0):.2f} | **{g['status']}** ({g.get('my_role', 'member')})"
                )
            updates["reply"] = "\n".join(lines)
            return updates

        # list_active_groups / list_my_groups
        if not groups:
            updates["reply"] = (
                f"You have **0 active** Group Food Share groups right now "
                f"(you have **{total_cnt}** total historical group{'s' if total_cnt != 1 else ''})."
            )
            return updates
        label = "active Group Food Share group" if active_only else "Group Food Share group"
        lines = [f"Your {label}{'s' if len(groups) != 1 else ''} (**{len(groups)}**):"]
        for g in groups[:10]:
            rest_name = (g.get("restaurant") or {}).get("name") or "Unknown"
            role_lbl = "Host" if g.get("my_role") == "host" else "Member"
            lines.append(
                f"- **{g['name']}** — {rest_name} | **{g['participant_count']}/{g['max_participants']}** members | "
                f"Subtotal: ₹{float(g.get('food_subtotal') or 0):.2f} | **{g['status']}** ({role_lbl})"
            )
        updates["reply"] = "\n".join(lines)
        return updates

    if intent in (
        "get_group_details",
        "list_group_members",
        "get_group_contributions",
        "get_group_cart",
        "group_budget_status",
        "group_order_status",
        "get_group_invitation",
    ):
        gid = entities.get("group_id")
        gname = entities.get("group_name")
        # If user asked for a named group that doesn't exist, check explicitly without silently substituting another group!
        if gname and not gid:
            all_res = call_mcp(state, "list_my_groups", event_cb, active_only=False, user_id=user_id)
            if not all_res.get("ok"):
                updates["reply"] = f"Could not access your groups right now: {all_res.get('error')}"
                return updates
            all_groups = all_res.get("groups") or []
            if not all_groups:
                updates["reply"] = "You currently have **0 Group Food Share groups**. Open **Group Food Share** to create or join one."
                return updates
            low_gn = gname.strip().lower()
            exact_hit = next((g for g in all_groups if (g.get("name") or "").lower() == low_gn), None)
            partial_hits = [g for g in all_groups if low_gn in (g.get("name") or "").lower()]
            if exact_hit:
                gid = exact_hit["id"]
            elif len(partial_hits) == 1:
                gid = partial_hits[0]["id"]
            elif len(partial_hits) > 1:
                names = ", ".join(f"**{g['name']}**" for g in partial_hits[:6])
                updates["requires_clarification"] = True
                updates["reply"] = f"I found multiple matching groups: {names}. Which one do you mean?"
                return updates
            else:
                names = ", ".join(f"**{g['name']}**" for g in all_groups[:6])
                updates["reply"] = (
                    f"I couldn't find a Group Food Share group named **{gname}** on your account. "
                    f"Your current groups: {names}."
                )
                return updates

        if intent == "get_group_cart":
            res = call_mcp(state, "get_group_cart", event_cb, group_id=gid, group_name=None if gid else gname, user_id=user_id)
            if not res.get("ok"):
                status_c = res.get("status_code")
                if status_c == 403:
                    updates["reply"] = "You don't have permission to view that group's shared cart."
                else:
                    updates["reply"] = f"Could not load the shared group cart: {res.get('error')}"
                return updates
            cart = res.get("cart")
            if not cart:
                updates["reply"] = "You don't have any Group Food Share groups yet."
                return updates
            ctx = dict(state.get("active_context") or {})
            ctx["active_group_id"] = res["group_id"]
            ctx["active_group_name"] = res["group_name"]
            updates["active_context"] = ctx
            updates["navigate_to"] = "groups"
            deliv_txt = "FREE" if float(cart["delivery_fee"]) == 0 else f"₹{float(cart['delivery_fee']):.2f}"
            lines = [
                f"**{res['group_name']}** — Shared Cart ({res['restaurant_name']} | Status: **{res['status']}**):",
                f"- **Items:** {cart['total_items']} across **{cart['participant_count']}** participant{'s' if cart['participant_count'] != 1 else ''}",
                f"- **Subtotal:** ₹{float(cart['subtotal']):.2f} | **GST:** ₹{float(cart['tax_amount']):.2f} | **Delivery:** {deliv_txt}",
                f"- **Final Total:** **₹{float(cart['final_total']):.2f}** (Split: {cart['split_method']})",
            ]
            for s in (cart.get("splits") or []):
                lines.append(
                    f"  - **{s['display_name']}:** food ₹{float(s['food_subtotal']):.2f} + charges ₹{float(s['allocated_charges']):.2f} = **₹{float(s['payable_amount']):.2f}** ({s['payment_status']})"
                )
            bi = cart.get("budget_info")
            if bi:
                lines.append(
                    f"- **Budget:** ₹{float(bi['budget']):.2f} | Remaining: ₹{float(bi['remaining']):.2f} ({bi['utilization_pct']}% used)"
                )
            updates["reply"] = "\n".join(lines)
            return updates

        res = call_mcp(state, "get_group_details", event_cb, group_id=gid, group_name=None if gid else gname, user_id=user_id)
        if not res.get("ok"):
            if res.get("status_code") == 403:
                updates["reply"] = "You don't have permission to access that group."
            else:
                updates["reply"] = f"Could not load group details: {res.get('error')}"
            return updates
        grp = res.get("group")
        if not grp:
            updates["reply"] = "You don't have any Group Food Share groups yet. Open **Group Food Share** to create or join one."
            return updates

        ctx = dict(state.get("active_context") or {})
        ctx["active_group_id"] = grp["id"]
        ctx["active_group_name"] = grp["name"]
        updates["active_context"] = ctx
        updates["navigate_to"] = "groups"

        rest = grp.get("restaurant") or {}
        cart = grp.get("cart") or {}
        participants = cart.get("participants") or []

        if intent == "list_group_members":
            lines = [
                f"**{grp['name']}** has **{len(participants)} member{'s' if len(participants) != 1 else ''}** "
                f"(limit: {grp['max_participants']}):"
            ]
            for p in participants:
                role_lbl = "Host" if p.get("role") == "host" else "Member"
                lines.append(
                    f"- **{p['display_name']}** ({role_lbl}) — {p.get('contribution_status', 'browsing')} | "
                    f"{p.get('item_count', 0)} item{'s' if p.get('item_count', 0) != 1 else ''} (₹{float(p.get('subtotal') or 0):.2f})"
                )
            updates["reply"] = "\n".join(lines)
            return updates

        if intent == "get_group_contributions":
            lines = [f"**{grp['name']}** — Participant Contributions ({cart.get('total_items', 0)} total items):"]
            for p in participants:
                items = p.get("items") or []
                if items:
                    item_txt = ", ".join(f"{it['quantity']}× {it['dish_name']}" for it in items)
                    lines.append(
                        f"- **{p['display_name']}** ({p.get('contribution_status', 'pending')}) — ₹{float(p.get('subtotal') or 0):.2f}: {item_txt}"
                    )
                else:
                    lines.append(f"- **{p['display_name']}** ({p.get('contribution_status', 'browsing')}) — no items added yet")
            updates["reply"] = "\n".join(lines)
            return updates

        if intent == "group_budget_status":
            bi = cart.get("budget_info")
            if not bi:
                updates["reply"] = (
                    f"**{grp['name']}** does not have a group budget limit set. "
                    f"Current estimated total: **₹{float(cart.get('final_total') or 0):.2f}**."
                )
                return updates
            state_lbl = "EXCEEDED" if bi.get("exceeded") else "Within budget"
            lines = [
                f"**{grp['name']}** — Budget Status (**{state_lbl}**):",
                f"- **Group Budget:** ₹{float(bi['budget']):.2f} ({'Hard limit' if bi.get('hard_limit') else 'Soft warning'})",
                f"- **Estimated Total:** ₹{float(bi['estimated_total']):.2f} ({bi['utilization_pct']}% used)",
                f"- **Remaining:** ₹{float(bi['remaining']):.2f}",
            ]
            updates["reply"] = "\n".join(lines)
            return updates

        if intent == "group_order_status":
            ord_info = grp.get("order")
            lines = [
                f"**{grp['name']}** — **{rest.get('name', 'Unknown Restaurant')}** ({rest.get('cuisine', '')}, {rest.get('city', '')})",
                f"- **Group Status:** **{grp['status']}** | **Fulfillment:** {grp['fulfillment_type']} | **Deadline:** {grp['order_deadline'][:16].replace('T', ' ')} UTC",
                f"- **Shared Cart Total:** ₹{float(cart.get('final_total') or 0):.2f} ({cart.get('total_items', 0)} items, {len(participants)} members)",
            ]
            if ord_info:
                lines.append(
                    f"- **Placed Order:** `{ord_info['id']}` — **{ord_info['status']}** | ₹{float(ord_info['total_amount']):.2f} | ETA ~{ord_info['eta_minutes']} min"
                )
            else:
                lines.append("- **Placed Order:** Not placed yet.")
            updates["reply"] = "\n".join(lines)
            return updates

        if intent == "get_group_invitation":
            hint = grp.get("invite_code_hint") or "unavailable"
            updates["reply"] = (
                f"**{grp['name']}** — Invite code hint: `{hint}`.\n"
                "For security, raw invite codes are stored only as SHA-256 hashes and are not exposed in chat. "
                "Open **Group Food Share → Share / QR** to copy or regenerate the invitation link and QR code."
            )
            return updates

        # Default: get_group_details
        bi = cart.get("budget_info")
        lines = [
            f"**{grp['name']}** (`{grp['id']}`) — **{grp['status']}**",
            f"- **Restaurant:** {rest.get('name', 'Unknown')} ({rest.get('cuisine', '')}, {rest.get('city', '')})",
            f"- **Host:** {grp.get('host_name')} | **Members:** {len(participants)}/{grp['max_participants']}",
            f"- **Shared Cart:** {cart.get('total_items', 0)} items | **Final Total:** ₹{float(cart.get('final_total') or 0):.2f} (Split: {grp['split_method']})",
            f"- **Fulfillment:** {grp['fulfillment_type']} | **Deadline:** {grp['order_deadline'][:16].replace('T', ' ')} UTC",
        ]
        if bi:
            lines.append(f"- **Budget:** ₹{float(bi['budget']):.2f} | Remaining: ₹{float(bi['remaining']):.2f}")
        if grp.get("order"):
            lines.append(f"- **Order:** `{grp['order']['id']}` (**{grp['order']['status']}**)")
        updates["reply"] = "\n".join(lines)
        return updates

    if intent == "website_qa":
        from ai_agent.knowledge_base import log_unanswered_question, search_website_knowledge
        from ai_agent.website_introspector import answer_any_website_question
        user_q = state.get("user_message") or ""
        with session_scope() as db:
            from backend.models import User as _User
            u = db.get(_User, user_id)
            rag_hits = search_website_knowledge(db, query=user_q, top_k=3)
            res = answer_any_website_question(
                raw_text=user_q,
                db=db,
                user=u,
                detected_language=state.get("detected_language") or "en-IN",
                call_mcp=call_mcp,
                state=state,
                event_cb=event_cb,
                force_provider=state.get("force_provider"),
                rag_hits=rag_hits,
            )
            if not rag_hits and any(p in (res.get("reply") or "").lower() for p in ("not currently supported", "don't have", "unavailable", "cannot answer")):
                log_unanswered_question(
                    db,
                    question=user_q,
                    user_id=user_id,
                    session_id=state.get("session_id"),
                    detected_language=state.get("detected_language") or "en-IN",
                    intent="website_qa",
                    reason="no_rag_hit_or_unsupported",
                )
        updates["reply"] = res["reply"]
        if res.get("llm_mode"):
            updates["llm_mode"] = res["llm_mode"]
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
        if res.get("recommendations"):
            updates["recommendations"] = res["recommendations"]
        if res.get("navigate_to"):
            updates["navigate_to"] = res["navigate_to"]
        if res.get("navigate_section"):
            updates["navigate_section"] = res["navigate_section"]
        if res.get("llm_mode"):
            updates["llm_mode"] = res["llm_mode"]
        if res.get("active_topic"):
            updates["active_context"] = {**(state.get("active_context") or {}), "active_topic": res["active_topic"]}
        return updates

    if intent == "website_help":
        from ai_agent.knowledge_base import search_website_knowledge
        topic = entities.get("help_topic") or "overview"
        res = call_mcp(state, "get_website_help", event_cb, topic=topic)
        with session_scope() as db:
            rag_hits = search_website_knowledge(db, query=state.get("user_message") or topic, top_k=3, module_hint=topic)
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
        if res.get("topic") == topic and res.get("help_text"):
            updates["reply"] = res["help_text"]
        elif rag_hits:
            best = rag_hits[0]
            heading = (best.get("heading") or "").strip()
            hdr = f"**{best.get('title', 'Twiggy Genie Guide')}**" + (f" — *{heading}*" if heading else "")
            updates["reply"] = f"{hdr}\n\n{best['content']}"
            if topic == "group_food_share":
                updates["navigate_to"] = "groups"
        else:
            updates["reply"] = res.get("help_text") or "Ask me about any Twiggy Genie page or feature."
        return updates

    if intent == "navigate_website":
        target = entities.get("target_page") or "home"
        res = call_mcp(state, "navigate_website", event_cb, target_page=target)
        if res.get("ok"):
            updates["navigate_to"] = res["navigate_to"]
            updates["navigate_section"] = res.get("navigate_section")
            updates["reply"] = f"Opening **{res['label']}** for you."
        else:
            updates["reply"] = res.get("error", "Could not find that page.")
        return updates

    if intent == "get_spending":
        period = entities.get("spending_period") or "month"
        res = call_mcp(state, "get_spending_summary", event_cb, period=period, user_id=user_id)
        if not res.get("ok"):
            updates["reply"] = f"Could not retrieve spending analytics: {res.get('error')}"
            return updates
        s = res["summary"]
        lines = [
            f"**My Food Spending — {period.title()}** ({res['start_date']} to {res['end_date']}):",
            f"- **Net Spent:** ₹{s['net_spent']:.2f} ({s['order_count']} completed order{'s' if s['order_count'] != 1 else ''})",
            f"- **Average Order:** ₹{s['avg_order_value']:.2f}",
            f"- **Food Subtotal:** ₹{s['subtotal']:.2f} | **GST:** ₹{s['tax_amount']:.2f} | **Delivery:** ₹{s['delivery_fee']:.2f}",
            f"- **Discounts:** ₹{s['discount_amount']:.2f} | **Refunds:** ₹{s['refund_amount']:.2f} ({s['cancelled_count']} cancelled excluded)",
        ]
        if entities.get("include_spending_details"):
            det = call_mcp(state, "get_spending_details", event_cb, period=period, user_id=user_id)
            if det.get("top_restaurants"):
                r0 = det["top_restaurants"][0]
                lines.append(f"- **Top Restaurant:** {r0['restaurant_name']} (₹{r0['total_spent']:.2f}, {r0['order_count']} order(s))")
            if det.get("top_dishes"):
                d0 = det["top_dishes"][0]
                lines.append(f"- **Most Ordered Dish:** {d0['dish_name']} (qty {d0['total_quantity']}, ₹{d0['total_spent']:.2f})")
        updates["navigate_to"] = "profile"
        updates["navigate_section"] = "account"
        updates["reply"] = "\n".join(lines)
        return updates

    if intent == "get_saved_addresses":
        res = call_mcp(state, "get_saved_addresses", event_cb, user_id=user_id)
        if not res.get("ok"):
            updates["reply"] = f"Could not load saved addresses: {res.get('error')}"
            return updates
        addrs = res.get("addresses") or []
        prof = res.get("default_profile_address") or {}
        if addrs:
            lines = ["Your saved delivery addresses:"]
            for a in addrs:
                tag = " (Default)" if a["is_default"] else ""
                lines.append(f"- **{a['label']}{tag}:** {a['complete_address']} ({a['city']}{', ' + a['state'] if a['state'] else ''})")
            updates["reply"] = "\n".join(lines)
        else:
            updates["reply"] = f"Current profile address: **{prof.get('address') or 'Not set'}** ({prof.get('city') or 'City not set'})."
        return updates

    if intent == "get_profile":
        res = call_mcp(state, "get_customer_profile", event_cb, user_id=user_id)
        p = res.get("profile") or {}
        updates["reply"] = (
            f"**{p.get('name')}** (`{p.get('id')}`)\n"
            f"- **Email:** {p.get('email')} | **City:** {p.get('city') or 'Not set'}\n"
            f"- **Diet:** {p.get('diet')} | **Budget:** ₹{float(p.get('default_budget') or 0):.0f} | **Spice:** {p.get('preferred_spice')}/5\n"
            f"- **Allergens:** {', '.join(p.get('allergens') or []) or 'No Allergens selected'}"
        )
        return updates

    if intent == "order_status_count":
        st_filter = entities.get("order_status")
        st_list = entities.get("order_statuses") or ([st_filter] if st_filter else [])
        res = call_mcp(state, "get_orders", event_cb, statuses=st_list or None, limit=50, user_id=user_id)
        if not res.get("ok"):
            updates["reply"] = f"Could not retrieve your orders: {res.get('error')}"
            return updates
        count = int(res.get("count") or 0)
        total = int(res.get("total_orders") or 0)
        counts = res.get("status_counts") or {}
        if len(st_list) > 1:
            parts = [f"**{counts.get(s, 0)} {s.replace('_', ' ').lower()}**" for s in st_list]
            updates["reply"] = (
                f"You currently have **{count} matching orders** ({', '.join(parts)}) "
                f"out of **{total}** total order{'s' if total != 1 else ''} on your account."
            )
        elif st_filter:
            label = st_filter.replace("_", " ").lower()
            updates["reply"] = (
                f"You currently have **{count} {label} order{'s' if count != 1 else ''}** "
                f"(out of **{total}** total order{'s' if total != 1 else ''} on your account)."
            )
        else:
            breakdown = ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())) or "none"
            updates["reply"] = f"You have **{total} total order{'s' if total != 1 else ''}** ({breakdown})."
        updates["navigate_to"] = "orders"
        if len(st_list) == 1:
            updates["active_context"] = {**(state.get("active_context") or {}), "active_order_status": st_list[0]}
        return updates

    if intent == "restaurant_menu_stats":
        rid = entities.get("restaurant_id")
        if not rid:
            updates["requires_clarification"] = True
            updates["reply"] = "Which restaurant would you like me to check the dish count for?"
            return updates
        res = call_mcp(
            state,
            "get_menu",
            event_cb,
            restaurant_id=rid,
            diet=entities.get("diet"),
            max_price=entities.get("max_price"),
            exclude_allergens=normalize_allergens(profile.get("allergens") or []),
            user_id=user_id,
        )
        if not res.get("ok"):
            updates["reply"] = f"Could not load menu for `{rid}`: {res.get('error')}"
            return updates
        rest = res["restaurant"]
        s = res.get("summary") or {}
        updates["restaurants"] = [rest]
        status_txt = "Open" if rest.get("is_open") else "Closed"
        p_txt = (
            f"₹{s['min_price']:.0f}–₹{s['max_price']:.0f}"
            if s.get("min_price") is not None and s.get("max_price") is not None
            else "unavailable"
        )
        lines = [
            f"**{rest['name']}** (`{rest['id']}`) — {rest['cuisine']} in **{rest['city']}** ({status_txt}, ⭐ {rest['rating']}):",
            f"- **Total Dishes:** {s.get('total_dishes', 0)} (**{s.get('available_dishes', 0)} currently available**)",
            f"- **Breakdown:** {s.get('veg_count', 0)} Veg | {s.get('nonveg_count', 0)} Non-Veg | {s.get('egg_count', 0)} Egg",
            f"- **Price Range:** {p_txt} | **Hours:** {rest.get('open_hours', 'Unavailable')}",
        ]
        if entities.get("diet") or entities.get("max_price") is not None:
            lines.append(f"- **Matching your active filter:** {s.get('filtered_count', 0)} dish(es)")
        updates["reply"] = "\n".join(lines)
        return updates

    if intent == "show_dish_details":
        idx_1 = int(entities.get("ordinal_index") or 1)
        last_recs = (state.get("memory") or {}).get("last_recommendations") or []
        if not (1 <= idx_1 <= len(last_recs)):
            updates["requires_clarification"] = True
            updates["reply"] = f"I showed {len(last_recs)} dish(es) in the previous list. Please pick a number between 1 and {len(last_recs)}."
            return updates
        target = last_recs[idx_1 - 1]
        res = call_mcp(state, "get_dish_details", event_cb, dish_id=target["id"], user_id=user_id)
        if not res.get("ok"):
            updates["reply"] = f"Could not load details for `{target['id']}`: {res.get('error')}"
            return updates
        updates["recommendations"] = [res]
        updates["entities"] = {**entities, "selected_dish_id": res["id"]}
        all_lbl = ", ".join(res.get("allergens") or []) or "Unknown"
        updates["reply"] = (
            f"**{res['name']}** (`{res['id']}`) — **{res['restaurant_name']}** ({res['restaurant_city']})\n"
            f"- **Price:** ₹{res['price']:.0f} | **Diet:** {res['veg_type']} | **Spice:** {res['spice_level']}/5 | **Prep:** {res['prep_minutes']} min\n"
            f"- **Allergens:** {all_lbl}\n"
            + (f"- **Description:** {res['description']}\n" if res.get("description") else "")
            + "\nReply *Add two* or click **Add to Cart** to add it to your cart."
        )
        return updates

    if intent == "count_dishes":
        user_low = (state.get("user_message") or "").lower()
        # Defensive guard: never answer a cart/order question with global dish counts!
        if re.search(r"\b(cart|live cart|basket)\b", user_low):
            cart_res = call_mcp(state, "view_cart", event_cb, user_id=user_id)
            cart = cart_res.get("cart")
            updates["cart"] = cart
            if not cart or not cart.get("items"):
                updates["reply"] = "Your **Live Cart Panel** is currently empty (**0 items**)."
                return updates
            lines = [
                f"You have **{cart['item_count']} item{'s' if cart['item_count'] != 1 else ''}** "
                f"(**{len(cart['items'])} unique dish{'es' if len(cart['items']) != 1 else ''}**) "
                f"in your **Live Cart Panel** from **{cart.get('restaurant_name')}**:"
            ]
            for it in cart["items"]:
                lines.append(f"- {it['quantity']}× **{it['dish_name']}** — ₹{it['line_total']:.2f}")
            lines.append(
                f"\nSubtotal: ₹{cart['subtotal']:.2f} | GST: ₹{cart['tax_amount']:.2f} | "
                f"Delivery: {'FREE' if cart['delivery_fee'] == 0 else f'₹{cart['delivery_fee']:.2f}'} | "
                f"**Total: ₹{cart['total_amount']:.2f}**"
            )
            updates["reply"] = "\n".join(lines)
            return updates

        city_filter = entities.get("city") if entities.get("location_explicitly_requested") else None
        excl = normalize_allergens(entities.get("exclude_allergens") or [])
        res = call_mcp(
            state,
            "count_dishes",
            event_cb,
            query=entities.get("dish_query"),
            cuisine=entities.get("cuisine"),
            city=city_filter,
            diet=entities.get("diet"),
            exclude_allergens=excl,
            only_open=False,
            user_id=user_id,
        )
        if not res.get("ok"):
            updates["reply"] = f"Could not count dishes: {res.get('error')}"
            return updates
        total_d = int(res.get("total_matching_dishes") or 0)
        avail_d = int(res.get("available_dishes") or 0)
        uniq_r = int(res.get("unique_restaurants") or 0)
        label_parts = []
        if entities.get("diet"):
            label_parts.append(entities["diet"])
        if entities.get("dish_query"):
            label_parts.append(entities["dish_query"].title())
        elif entities.get("cuisine"):
            label_parts.append(entities["cuisine"])
        label = " ".join(label_parts).strip()
        label_phrase = f"matching {label}" if label else "total"
        scope = f" in **{city_filter}**" if city_filter else " on Twiggy Genie"

        if total_d == 0:
            updates["reply"] = f"I found **0 {label_phrase} dishes** across **0 restaurants**{scope}."
            return updates

        if entities.get("count_focus") == "restaurants":
            lines = [
                f"**{uniq_r} unique restaurant{'s' if uniq_r != 1 else ''}** offer **{label or 'dishes'}**{scope} "
                f"(total **{total_d}** dish records, **{avail_d}** currently available from open kitchens).",
            ]
        else:
            lines = [
                f"I found **{total_d} {label_phrase} dish{'es' if total_d != 1 else ''}** "
                f"across **{uniq_r} unique restaurant{'s' if uniq_r != 1 else ''}**{scope} "
                f"(**{avail_d}** currently available from open kitchens).",
            ]
        if res.get("min_price") is not None and res.get("max_price") is not None:
            lines.append(f"- **Price Range:** ₹{res['min_price']:.0f}–₹{res['max_price']:.0f}")
        bd = res.get("restaurant_breakdown") or []
        if bd:
            top = ", ".join(
                f"{r['restaurant_name']} ({r['dish_count']})"
                for r in bd[:8]
            )
            lines.append(f"- **Restaurants:** {top}{'…' if len(bd) > 8 else ''}")
        updates["recommendations"] = res.get("sample_dishes") or []
        updates["reply"] = "\n".join(lines)
        return updates

    if intent == "restaurant_menu_query":
        matches = entities.get("restaurant_matches") or []
        # If partial name matched MULTIPLE restaurants and wasn't exact, ask user to pick!
        if len(matches) > 1 and not entities.get("restaurant_is_exact"):
            lines = [f"I found **{len(matches)} restaurants** matching that name. Which one would you like to view?"]
            for m in matches[:10]:
                lines.append(f"- **{m['name']}** (`{m['id']}`) — {m['city']}")
            updates["requires_clarification"] = True
            updates["reply"] = "\n".join(lines)
            return updates
        rid = entities.get("restaurant_id")
        if not rid:
            updates["requires_clarification"] = True
            updates["reply"] = "Which restaurant menu would you like to view?"
            return updates
        diet = entities.get("diet")
        max_p = entities.get("max_price")
        dish_q = entities.get("dish_query")
        res = call_mcp(
            state,
            "get_menu",
            event_cb,
            restaurant_id=rid,
            diet=diet,
            max_price=max_p,
            query=dish_q,
            exclude_allergens=normalize_allergens(profile.get("allergens") or []),
            user_id=user_id,
        )
        if not res.get("ok"):
            updates["reply"] = f"Could not load menu for `{rid}`: {res.get('error')}"
            return updates
        rest = res["restaurant"]
        dishes = res.get("dishes") or []
        s = res.get("summary") or {}
        updates["restaurants"] = [rest]
        updates["recommendations"] = dishes[:8]
        filter_notes = []
        if dish_q:
            filter_notes.append(f"matching **{dish_q}**")
        if diet:
            filter_notes.append(f"diet: **{diet}**")
        if max_p is not None:
            filter_notes.append(f"under **₹{max_p:.0f}**")
        f_txt = f" ({', '.join(filter_notes)})" if filter_notes else ""
        lines = [
            f"**{rest['name']}** (`{rest['id']}`) — {rest['cuisine']} in **{rest['city']}** | "
            f"{'Open' if rest.get('is_open') else 'Closed'} | ⭐ {rest['rating']}",
        ]
        if not dishes:
            lines.append(f"No dishes found{f_txt} out of **{s.get('total_dishes', 0)}** total dishes at {rest['name']}.")
        else:
            lines.append(f"Showing **{len(dishes[:8])}** of **{len(dishes)}** matching dishes{f_txt} (total menu: {s.get('total_dishes', 0)}) as cards below:")
        updates["reply"] = "\n".join(lines)
        return updates

    if intent == "update_preferences":
        has_values = any(entities.get(k) is not None for k in ("diet", "default_budget", "preferred_spice"))
        if not has_values:
            cur = call_mcp(state, "get_customer_preferences", event_cb, user_id=user_id)
            p = cur.get("preferences") or {}
            updates["navigate_to"] = "profile"
            updates["navigate_section"] = "preferences"
            updates["reply"] = (
                f"Your current saved preferences:\n"
                f"- **Diet:** {p.get('diet')} | **Budget:** ₹{float(p.get('default_budget') or 0):.0f} | "
                f"**Spice:** {p.get('preferred_spice')}/5 | **Allergens:** {', '.join(p.get('allergens') or []) or 'None'}\n\n"
                "Tell me what to update (e.g., *change my spice preference to 4* or *set my budget to 400*), "
                "or open **Preferences** to edit everything including allergens and address."
            )
            return updates
        res = call_mcp(
            state,
            "update_customer_preferences",
            event_cb,
            diet=entities.get("diet"),
            default_budget=entities.get("default_budget"),
            preferred_spice=entities.get("preferred_spice"),
            user_id=user_id,
        )
        if not res.get("ok"):
            updates["reply"] = f"Could not update preferences: {res.get('error')}"
            return updates
        p = res["profile"]
        updates["navigate_to"] = "profile"
        updates["navigate_section"] = "preferences"
        updates["reply"] = (
            f"Updated your saved preferences:\n"
            f"- **Diet:** {p['diet']} | **Budget:** ₹{p['default_budget']:.0f} | **Spice:** {p['preferred_spice']}/5"
        )
        return updates

    if intent == "get_orders":
        st_filter = entities.get("order_status")
        st_list = entities.get("order_statuses") or ([st_filter] if st_filter else [])
        res = call_mcp(state, "get_orders", event_cb, statuses=st_list or None, limit=50, user_id=user_id)
        orders = res.get("orders") or []
        counts = res.get("status_counts") or {}
        if st_list:
            lbl = " active" if entities.get("active_only_orders") else " " + " and ".join(s.replace("_", " ").lower() for s in st_list)
            lbl_hdr = lbl
        else:
            lbl_hdr = " recent"
        if not orders:
            updates["reply"] = f"You have no{lbl_hdr} orders on your account yet."
            return updates
        lines = [f"Your{lbl_hdr} orders ({len(orders)}):"]
        if len(st_list) > 1:
            breakdown = ", ".join(f"{s}: {counts.get(s, 0)}" for s in st_list)
            lines[0] = f"Your{lbl_hdr} orders ({len(orders)} total — {breakdown}):"
        recs = []
        with session_scope() as db:
            from backend.models import Dish as _Dish
            from backend.services import commerce_service as _cs
            for o in orders:
                lines.append(f"- **`{o['id']}`** — {o['restaurant_name']} | ₹{o['total_amount']:.2f} | **{o['status']}**")
                if entities.get("with_images") or (len(st_list) == 1 and st_list[0] == "DELIVERED"):
                    for it in (o.get("items") or []):
                        d_obj = db.get(_Dish, it["dish_id"])
                        if d_obj and d_obj.restaurant:
                            dd = _cs._dish_dict(d_obj, d_obj.restaurant, [], None, None)
                            dd["recommendation_reason"] = f"{o['status']} order {o['id']}"
                            recs.append(dd)
        if recs:
            updates["recommendations"] = recs[:6]
        if len(st_list) == 1:
            updates["active_context"] = {**(state.get("active_context") or {}), "active_order_status": st_list[0]}
        updates["navigate_to"] = "orders"
        updates["reply"] = "\n".join(lines)
        return updates

    if intent == "get_repeat_foods":
        cat = entities.get("repeat_category")
        res = call_mcp(state, "get_repeat_foods", event_cb, category=cat, user_id=user_id)
        items = res.get("items") or []
        if not items:
            lbl = f" in **{cat.title()}**" if cat else ""
            updates["reply"] = f"You have no saved Repeat Foods{lbl} yet. Save any dish using the repeat icon on its card!"
            return updates
        recs = [
            {
                **x,
                "id": x["dish_id"],
                "recommendation_reason": "Saved Repeat Food" + (" • Favourite" if x.get("is_favourite") else ""),
            }
            for x in items[:6]
        ]
        updates["recommendations"] = recs
        updates["navigate_to"] = "repeat"
        lbl = f" ({cat.title()})" if cat else ""
        updates["reply"] = f"Here are your saved Repeat Foods{lbl} ({len(items)} total):"
        return updates

    if intent == "price_range_search":
        # CRITICAL: Do NOT apply user.city unless explicitly requested!
        city_filter = entities.get("city") if entities.get("location_explicitly_requested") else None
        excl = normalize_allergens(entities.get("exclude_allergens") or profile.get("allergens") or [])
        min_p = entities.get("min_price")
        max_p = entities.get("max_price")
        exact_p = entities.get("exact_price")
        min_sp = entities.get("min_spice")
        max_sp = entities.get("max_spice")
        sort_by = entities.get("price_sort") or "rating"
        diet = entities.get("diet")
        cuisine = entities.get("cuisine")
        dish_q = entities.get("dish_query")
        singular = bool(entities.get("singular_result"))
        result_limit = 1 if singular else 6

        # Always persist active filter state so multi-turn follow-ups retain diet, price, and explicit location!
        ctx = dict(state.get("active_context") or {})
        ctx["active_intent"] = "price_range_search"
        ctx["active_diet"] = diet
        ctx["active_cuisine"] = cuisine
        ctx["active_dish_query"] = dish_q
        ctx["min_price"] = min_p
        ctx["budget"] = max_p
        ctx["location"] = city_filter
        ctx["active_exclude_allergens"] = excl
        updates["active_context"] = ctx

        res = call_mcp(
            state,
            "search_available_dishes",
            event_cb,
            query=dish_q,
            city=city_filter,
            cuisine=cuisine,
            diet=diet,
            exclude_allergens=excl,
            min_price=min_p,
            max_price=(round(max_p / 1.05, 2) if (max_p is not None and min_p is None and exact_p is None) else max_p),
            exact_price=exact_p,
            min_spice=min_sp,
            max_spice=max_sp,
            sort_by=sort_by,
            only_open=False,
            limit=result_limit,
            user_id=user_id,
        )
        dishes = res.get("dishes") or []
        lo = res.get("catalog_min_price")
        hi = res.get("catalog_max_price")
        range_txt = f"₹{lo:.0f}–₹{hi:.0f}" if lo is not None and hi is not None else "unavailable"

        if not dishes:
            req_desc = []
            if cuisine:
                req_desc.append(f"**{cuisine}**")
            if diet:
                req_desc.append(f"**{diet}**")
            if min_p is not None and max_p is not None:
                req_desc.append(f"between **₹{min_p:.0f} and ₹{max_p:.0f}**")
            elif min_p is not None:
                req_desc.append(f"above **₹{min_p:.0f}**")
            elif max_p is not None:
                req_desc.append(f"under **₹{max_p:.0f}**")
            elif exact_p is not None:
                req_desc.append(f"at exactly **₹{exact_p:.0f}**")
            if city_filter:
                req_desc.append(f"in **{city_filter}**")
            updates["recommendations"] = []
            updates["reply"] = (
                f"I checked the available dishes on Twiggy Genie for {' '.join(req_desc) or 'your request'}. "
                f"The current catalogue price range is **{range_txt}**, so no matching dishes were found. "
                "Would you like to see available dishes within this range?"
            )
            return updates

        # If user said "I want a sweet" -> search globally; if user explicitly asked for a city with 0 matches, explain honestly
        updates["recommendations"] = dishes
        total_m = int(res.get("total_matching") or len(dishes))
        uniq_r = int(res.get("unique_restaurants") or 0)
        scope_label = f" in **{city_filter}**" if city_filter else " across all restaurants on Twiggy Genie"
        label = (
            f"{diet} {dish_q or cuisine or 'dishes'}" if diet and (dish_q or cuisine)
            else (f"{dish_q} ({cuisine})" if dish_q and cuisine else (dish_q or cuisine or (f"{diet} dishes" if diet else "dishes")))
        )
        if singular and dishes:
            d0 = dishes[0]
            sort_lbl = "cheapest" if sort_by == "price_asc" else "most expensive"
            updates["reply"] = (
                f"The **{sort_lbl}** matching option ({label}{scope_label}) is "
                f"**{d0['name']}** (`{d0['id']}`) at **{d0['restaurant_name']}** ({d0['restaurant_city']}) "
                f"for **₹{float(d0['price']):.0f}** (from **{total_m}** matching dish{'es' if total_m != 1 else ''}, live catalogue range: **{range_txt}**)."
            )
            return updates
        updates["reply"] = (
            f"Found **{total_m}** matching {label} across **{uniq_r} unique restaurant{'s' if uniq_r != 1 else ''}**{scope_label} "
            f"(showing top **{len(dishes)}**, live catalogue range: **{range_txt}**):"
        )
        return updates

    return None
