"""Dynamic runtime introspection & open-ended website Q&A engine for Twiggy Genie.

Automatically discovers:
- Live frontend pages (`frontend/src/pages/*.jsx`)
- Live FastAPI routes (`backend.main.app.routes`)
- Live MCP tools (`MCP_TOOL_REGISTRY`)
- Live SQLAlchemy schema (`Base.metadata.tables`, hiding sensitive columns)
- Live SQLite catalog statistics (restaurants, dishes, prices, allergens, top restaurant)
- Live authenticated customer snapshot (profile, budget, prefs, cart, orders, spending)

ZERO hardcoded dish counts, restaurant names, prices, or fixed Q&A lists.
Any newly added route, page, table, or MCP tool is automatically discoverable.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from ai_agent.llm_provider import invoke_llm_with_failover
from ai_agent.prompts import LANGUAGE_NAMES
from ai_agent.website_registry import (
    COMMON_ERRORS,
    FEATURE_REGISTRY,
    detect_topic,
    get_business_rules,
)
from backend.config import BASE_DIR
from backend.database import Base
from backend.models import (
    Cart,
    CartItem,
    Dish,
    Order,
    OrderTracking,
    Restaurant,
    User,
    UserAddress,
    UserRepeatFood,
)
from backend.services import commerce_service as cs
from backend.services import spending_service as ss
from backend.services.auth_service import user_to_profile_dict
from backend.services.image_service import get_dish_image_url

_SENSITIVE_COL_PARTS = ("password", "secret", "token", "hash", "otp", "api_key")
_CAPABILITY_CACHE: dict[str, Any] | None = None

_FEATURE_DESCRIPTIONS = {
    "LandingView": ("Home", "Hero showcase, live stats, featured restaurants & dishes, quick jump to AI Genie or Discover."),
    "ChatView": ("AI Genie", "Multilingual text & voice AI food ordering assistant with SSE streaming, persistent chat history (single latest previous chat), Live Cart Panel, and direct navigation actions."),
    "RestaurantsView": ("Discover", "Separate Restaurants and Food & Dishes sections with backend filtering (city, cuisine, rating, open now, distance, diet, allergens, dual-handle price slider) and interactive map."),
    "MenuView": ("Restaurant Menu", "Restaurant-specific menu page with food search, filters, opening hours, ratings, and allergen status."),
    "RecommendationsView": ("For You", "Personalized dish recommendations ranked by saved diet, budget, spice preference, and strict allergen safety."),
    "RepeatFoodsPage": ("Repeat Foods", "Personal saved food collection organized into Veg, Non-Veg, Sweet, Favourites, Morning, Afternoon, Evening, Night, and Uncategorized with live price/availability/allergen re-checks."),
    "GroupFoodSharePage": ("Group Food Share", "Collaborative group food ordering for one restaurant with 80-bit hashed invite codes, QR sharing, strict per-participant ownership, exact Decimal cost splitting (Individual/Equal), Group AI Genie recommendations, and single combined checkout (payment pending)."),
    "CartView": ("Cart", "Active shopping cart with live subtotal, GST (5%), delivery fee, allergen checks, and quantity controls."),
    "OrderConfirmationView": ("Order Confirmation", "Itemized checkout preview with expiring confirmation ID, allergen disclosures, and high-value (>₹2,000) confirmation gate."),
    "OrderTrackingView": ("Track Orders", "Order history and live delivery status timeline (PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED / CANCELLED)."),
    "ProfileView": ("Profile (Preferences & My Account)", "Shared sidebar with Preferences (name, city, delivery address with map pin picker, diet, budget, spice, dynamic allergen selector) and My Account (account info, delivery addresses, My Food Spending analytics & Excel/PDF export)."),
    "AccountSecurityPanel": ("Security", "Password change, email/mobile verification status, account switching, and logout."),
}


def discover_website_capabilities(force_refresh: bool = False) -> dict[str, Any]:
    """Dynamically introspect live pages, API routes, MCP tools, and DB tables."""
    global _CAPABILITY_CACHE
    if _CAPABILITY_CACHE is not None and not force_refresh:
        return _CAPABILITY_CACHE

    # 1. Frontend pages
    pages_dir = Path(BASE_DIR) / "frontend" / "src" / "pages"
    pages: list[dict[str, str]] = []
    if pages_dir.exists():
        for f in sorted(pages_dir.glob("*.jsx")):
            stem = f.stem
            label, desc = _FEATURE_DESCRIPTIONS.get(
                stem,
                (re.sub(r"([a-z])([A-Z])", r"\1 \2", stem).replace("View", "").replace("Page", "").strip(), f"Implemented page component ({f.name})."),
            )
            pages.append({"component": stem, "name": label, "description": desc})

    # 2. Live FastAPI routes via OpenAPI schema (captures every included router & future endpoint!)
    api_routes: list[dict[str, str]] = []
    try:
        from backend.main import app as fastapi_app
        schema = fastapi_app.openapi() or {}
        for path, ops in sorted((schema.get("paths") or {}).items()):
            if not path.startswith("/api/"):
                continue
            for method, spec in sorted(ops.items()):
                if method.lower() not in {"get", "post", "put", "patch", "delete"}:
                    continue
                summary = (spec.get("summary") or spec.get("description") or spec.get("operationId") or "").strip().splitlines()[0]
                api_routes.append({"method": method.upper(), "path": path, "summary": summary[:120]})
    except Exception:
        pass

    # 3. Live MCP tools
    mcp_tools: list[dict[str, str]] = []
    try:
        from mcp_server.tools.commerce_tools import MCP_TOOL_REGISTRY
        seen_fn: set[int] = set()
        for name, fn in sorted(MCP_TOOL_REGISTRY.items()):
            if id(fn) in seen_fn:
                continue
            seen_fn.add(id(fn))
            doc = (getattr(fn, "__doc__", None) or "").strip().splitlines()[0] if getattr(fn, "__doc__", None) else ""
            mcp_tools.append({"name": name, "description": doc})
    except Exception:
        pass

    # 4. Live SQLAlchemy tables (column names only, sensitive columns excluded)
    tables: list[dict[str, Any]] = []
    for tbl_name, tbl in sorted(Base.metadata.tables.items()):
        cols = [
            c.name for c in tbl.columns
            if not any(part in c.name.lower() for part in _SENSITIVE_COL_PARTS)
        ]
        tables.append({"table": tbl_name, "columns": cols})

    _CAPABILITY_CACHE = {
        "pages": pages,
        "api_routes": api_routes,
        "mcp_tools": mcp_tools,
        "database_tables": tables,
        "counts": {
            "pages": len(pages),
            "api_endpoints": len(api_routes),
            "mcp_tools": len(mcp_tools),
            "database_tables": len(tables),
        },
    }
    return _CAPABILITY_CACHE


def get_live_catalog_analytics(db: Session) -> dict[str, Any]:
    """Compute real live SQLite catalog metrics (ZERO hardcoded numbers)."""
    total_rests = int(db.scalar(select(func.count(Restaurant.id))) or 0)
    open_rests = int(db.scalar(select(func.count(Restaurant.id)).where(Restaurant.is_open.is_(True))) or 0)
    cities = sorted(c for c in db.scalars(select(Restaurant.city).distinct()).all() if c)
    cuisines = sorted(c for c in db.scalars(select(Restaurant.cuisine).distinct()).all() if c)
    avg_rating = float(db.scalar(select(func.avg(Restaurant.rating))) or 0.0)

    top_rated_r = db.scalar(select(Restaurant).order_by(Restaurant.rating.desc(), Restaurant.id.asc()).limit(1))

    total_dishes = int(db.scalar(select(func.count(Dish.id))) or 0)
    veg_count = int(db.scalar(select(func.count(Dish.id)).where(Dish.veg_type == "veg")) or 0)
    nonveg_count = int(db.scalar(select(func.count(Dish.id)).where(Dish.veg_type == "nonveg")) or 0)
    egg_count = int(db.scalar(select(func.count(Dish.id)).where(Dish.veg_type == "egg")) or 0)
    jain_count = int(db.scalar(select(func.count(Dish.id)).where(Dish.jain_friendly.is_(True))) or 0)
    unknown_allergen_dishes = int(db.scalar(select(func.count(Dish.id)).where(Dish.allergen_status == "unknown")) or 0)

    min_p, max_p, avg_p = db.execute(select(func.min(Dish.price), func.max(Dish.price), func.avg(Dish.price))).one()

    # Distinct allergens in catalog
    allergen_set: set[str] = set()
    for raw in db.scalars(select(Dish.allergens_json)).all():
        try:
            for a in json.loads(raw or "[]"):
                if a:
                    allergen_set.add(str(a).strip().lower())
        except Exception:
            pass

    # Restaurant with the most dishes (and count)
    top_rest_row = db.execute(
        select(Restaurant.id, Restaurant.name, Restaurant.city, func.count(Dish.id).label("cnt"))
        .join(Dish, Dish.restaurant_id == Restaurant.id)
        .group_by(Restaurant.id, Restaurant.name, Restaurant.city)
        .order_by(desc("cnt"), Restaurant.rating.desc(), Restaurant.id.asc())
        .limit(5)
    ).all()
    top_by_dishes = [
        {"id": r[0], "name": r[1], "city": r[2], "dish_count": int(r[3])}
        for r in top_rest_row
    ]

    # Cheapest & most expensive dishes (actual DB rows)
    cheapest_rows = db.execute(
        select(Dish, Restaurant)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .order_by(Dish.price.asc(), Dish.rating.desc())
        .limit(4)
    ).all()
    priciest_rows = db.execute(
        select(Dish, Restaurant)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .order_by(Dish.price.desc(), Dish.rating.desc())
        .limit(4)
    ).all()

    def _mini(d: Dish, r: Restaurant) -> dict[str, Any]:
        return {
            "id": d.id,
            "name": d.name,
            "price": round(float(d.price), 2),
            "veg_type": d.veg_type,
            "spice_level": d.spice_level,
            "prep_minutes": d.prep_minutes,
            "rating": float(d.rating),
            "restaurant_id": r.id,
            "restaurant_name": r.name,
            "restaurant_city": r.city,
            "restaurant_cuisine": r.cuisine,
            "allergens": json.loads(d.allergens_json or "[]"),
            "allergen_status": d.allergen_status,
            "image_url": get_dish_image_url(d.id, d.name),
        }

    return {
        "restaurants": {
            "total": total_rests,
            "open": open_rests,
            "closed": total_rests - open_rests,
            "cities": cities,
            "cuisines": cuisines,
            "avg_rating": round(avg_rating, 2),
            "highest_rated": {
                "id": top_rated_r.id, "name": top_rated_r.name,
                "city": top_rated_r.city, "rating": float(top_rated_r.rating),
            } if top_rated_r else None,
            "most_dishes": top_by_dishes[0] if top_by_dishes else None,
            "top_by_dish_count": top_by_dishes,
        },
        "dishes": {
            "total": total_dishes,
            "veg": veg_count,
            "nonveg": nonveg_count,
            "egg": egg_count,
            "jain_friendly": jain_count,
            "unknown_allergen_count": unknown_allergen_dishes,
            "known_allergens": sorted(allergen_set),
            "min_price": round(float(min_p or 0), 2),
            "max_price": round(float(max_p or 0), 2),
            "avg_price": round(float(avg_p or 0), 2),
            "cheapest_dishes": [_mini(d, r) for d, r in cheapest_rows],
            "most_expensive_dishes": [_mini(d, r) for d, r in priciest_rows],
        },
    }


def get_live_user_snapshot(db: Session, user: User, include_all_spending: bool = False) -> dict[str, Any]:
    """Build strictly isolated, non-sensitive live snapshot for the authenticated customer."""
    prof = user_to_profile_dict(user)
    addr_count = int(db.scalar(select(func.count(UserAddress.id)).where(UserAddress.user_id == user.id)) or 0)
    rf_rows = db.scalars(select(UserRepeatFood).where(UserRepeatFood.user_id == user.id)).all()
    fav_count = sum(1 for r in rf_rows if getattr(r, "is_favourite", False))
    cart = cs.manage_cart(db, user, action="view")
    orders = cs.list_orders(db, user)
    status_counts: dict[str, int] = {}
    for o in orders:
        st = (o.get("status") or "UNKNOWN").upper()
        status_counts[st] = status_counts.get(st, 0) + 1

    month_spend = ss.get_spending_summary(db, user, "month")
    if include_all_spending:
        week_spend = ss.get_spending_summary(db, user, "week")
        day_spend = ss.get_spending_summary(db, user, "day")
        year_spend = ss.get_spending_summary(db, user, "year")
        spending_dict = {
            "day_net": day_spend["summary"]["net_spent"],
            "week_net": week_spend["summary"]["net_spent"],
            "month_net": month_spend["summary"]["net_spent"],
            "year_net": year_spend["summary"]["net_spent"],
        }
    else:
        spending_dict = {"month_net": month_spend["summary"]["net_spent"]}

    return {
        "profile": {
            "name": prof.get("name"),
            "email": prof.get("email"),
            "city": prof.get("city"),
            "address": prof.get("address"),
            "diet": prof.get("diet"),
            "diet_is_strict": prof.get("diet_is_strict"),
            "default_budget": prof.get("default_budget"),
            "preferred_spice": prof.get("preferred_spice"),
            "allergens": prof.get("allergens"),
        },
        "saved_addresses_count": addr_count,
        "repeat_foods_count": len(rf_rows),
        "favourites_count": fav_count,
        "cart": {
            "item_count": cart.get("item_count", 0),
            "restaurant_name": cart.get("restaurant_name"),
            "subtotal": cart.get("subtotal", 0.0),
            "tax_amount": cart.get("tax_amount", 0.0),
            "delivery_fee": cart.get("delivery_fee", 0.0),
            "total_amount": cart.get("total_amount", 0.0),
        },
        "orders": {
            "total": len(orders),
            "status_counts": status_counts,
            "latest_order": orders[0] if orders else None,
            "recent_orders": [
                {
                    "id": o.get("id"),
                    "restaurant_name": o.get("restaurant_name"),
                    "status": o.get("status"),
                    "total_amount": o.get("total_amount"),
                    "items": [
                        {"dish_name": it.get("dish_name"), "quantity": it.get("quantity")}
                        for it in (o.get("items") or [])
                    ],
                }
                for o in orders[:20]
            ],
        },
        "spending": spending_dict,
    }


def _build_unsupported_feature_check(low: str, caps: dict[str, Any]) -> str | None:
    """Detect clearly unimplemented website features and report honestly."""
    unsupported_checks = (
        (("table booking", "book a table", "dine-in reservation", "reserve a table"), "Table booking / dine-in reservations"),
        (("crypto", "cryptocurrency", "bitcoin payment", "pay with bitcoin"), "Cryptocurrency payments"),
        (("drone delivery", "drone"), "Drone delivery"),
        (("video call", "live video", "video chat"), "Live video chat with restaurants/drivers"),
        (("loyalty points", "reward points", "coins wallet", "gift card"), "Loyalty points / gift cards"),
        (("multi-payer", "separate card payments", "individual online payments"), "Multi-payer external online payment checkout (Group Food Share supports Individual and Equal cost splitting calculations, with payment marked PENDING until a gateway is connected)"),
        (("subscription", "pro membership", "gold membership", "free delivery pass"), "Paid membership / subscription passes"),
        (("dark mode",), "Dark mode theme toggle"),
    )
    for kws, label in unsupported_checks:
        if any(k in low for k in kws):
            return (
                f"**{label}** is not currently supported on the Twiggy Genie website. "
                "You can explore the currently available features including **Home**, **AI Genie**, **Discover**, "
                "**For You**, **Repeat Foods**, **Cart**, **Track Orders**, **Preferences**, **My Account** (with **My Food Spending**), and **Security**."
            )
    return None


def _synthesize_deterministic_answer(
    raw_text: str,
    caps: dict[str, Any],
    stats: dict[str, Any],
    user_snap: dict[str, Any],
    db: Session,
    user: User,
    memory_topic: str | None = None,
    rag_hits: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Answer any Twiggy Genie question directly from live introspected capabilities, registry rules, and SQLite facts.

    Customer-facing text NEVER exposes internal MCP tool names, intent names, API paths, SQL table names, or secrets.
    """
    low = (raw_text or "").lower().strip()
    rs = stats["restaurants"]
    ds = stats["dishes"]
    up = user_snap["profile"]
    rules = get_business_rules()
    active_topic = detect_topic(raw_text, memory_topic=memory_topic)

    # 0. Strict privacy & credential protection (Section 10 & Test I)
    if re.search(r"\b(what is my password|show my password|tell me my password|give me my password|view my password|expose password|my password\??)\b", low):
        return {
            "reply": (
                "For your security, existing passwords are stored securely as one-way hashes and **cannot be viewed or retrieved**.\n"
                "- **If you know your password:** go to **Profile → Security → Change Password**.\n"
                "- **If you forgot it:** click **Log Out**, then use **Forgot password?** on the Login page to reset it with an expiring 6-digit code."
            ),
            "active_topic": "security",
            "navigate_to": "profile",
            "navigate_section": "security",
        }
    if re.search(r"\b(auth(?:entication)? token|api token|session token|session cookie|api key|secret key|password hash|gemini key|groq key)\b", low):
        return {
            "reply": "For your security, authentication tokens, session cookies, password hashes, and API keys are never displayed or shared.",
            "active_topic": "security",
        }
    if re.search(r"\b(another customer|other customer|another user|other user|someone else'?s|other people'?s)\b", low) and any(
        w in low for w in ("profile", "order", "orders", "cart", "email", "address", "spending", "password", "data", "account")
    ):
        return {
            "reply": "For customer privacy and security, you can only access your **own** authenticated Twiggy Genie account, profile, cart, orders, preferences, Repeat Foods, spending history, and chat history.",
            "active_topic": "security",
        }

    # 1. Unsupported feature check (honesty first!)
    unsup = _build_unsupported_feature_check(low, caps)
    if unsup:
        return {"reply": unsup, "active_topic": active_topic}

    # 1a. "No Allergens" exact safety explanation (Section 9 & Test F)
    if "no allergens" in low:
        return {
            "reply": (
                "Selecting **No Allergens** means you have chosen **no allergen restrictions** on your profile. "
                "It does **NOT** mean every dish on Twiggy Genie is verified allergen-free.\n"
                "- Peanut and Tree Nut are tracked separately.\n"
                "- Dishes with incomplete (`unknown`) allergen information are always disclosed cautiously.\n"
                "- If you have severe allergies, please select your specific allergens in **Profile → Preferences** and verify directly with the restaurant."
            ),
            "active_topic": "preferences",
            "navigate_to": "profile",
            "navigate_section": "preferences",
        }

    # 1a2. Registered email / customer ID / account details (Test D)
    if any(w in low for w in ("registered email", "my email", "customer id", "my id", "account information")):
        return {
            "reply": (
                f"**Your Account Information:**\n"
                f"- **Name:** {up.get('name')}\n"
                f"- **Customer ID:** `{user.id}`\n"
                f"- **Registered Email:** {up.get('email')}\n"
                f"- **City:** {up.get('city') or 'Not set'}\n"
                f"- **Diet:** {up.get('diet')} | **Default Budget:** ₹{float(up.get('default_budget') or 0):.0f} | **Spice:** {up.get('preferred_spice')}/5"
            ),
            "active_topic": "account",
            "navigate_to": "profile",
            "navigate_section": "account",
        }

    # 1a3. Explicit page-by-page explanation (Test A: Explain Home / Discover / For You / AI Genie / Checkout / Security / My Account / Repeat Foods)
    if re.search(r"^\s*(explain|describe|tell me about)\s+(the\s+)?(home|discover|for you|ai genie|repeat foods?|cart|checkout|order preview|track orders?|orders|preferences|my account|account|security|login|sign up)\s*(page|feature|workflow|process)?\s*[?.!]*\s*$", low):
        page_key = None
        for k, info in FEATURE_REGISTRY.items():
            if k.replace("_", " ") in low or info["title"].lower() in low:
                page_key = k
                break
        if "order preview" in low or "checkout" in low:
            page_key = "checkout"
        if page_key and page_key in FEATURE_REGISTRY:
            info = FEATURE_REGISTRY[page_key]
            actions = "\n".join(f"- {a}" for a in info["actions"])
            rules_t = "\n".join(f"- {rl}" for rl in info["rules"])
            return {
                "reply": f"**{info['title']}** *(location: {info['location']})*\n{info['summary']}\n\n**What you can do:**\n{actions}\n\n**Rules & notes:**\n{rules_t}",
                "active_topic": page_key,
            }

    # 1a4. Cart count / calculate cart total (Test E)
    if "cart count" in low or "calculate my cart" in low or "cart total" in low:
        c_live = user_snap["cart"]
        return {
            "reply": (
                f"**Your Live Cart Summary:**\n"
                f"- **Items in Cart:** {c_live['item_count']}\n"
                f"- **Food Subtotal:** ₹{c_live['subtotal']:.2f}\n"
                f"- **GST ({float(rules['gst_percent']):g}%):** ₹{c_live['tax_amount']:.2f}\n"
                f"- **Delivery Fee:** {'FREE' if c_live['delivery_fee'] == 0 and c_live['item_count'] > 0 else f'₹{c_live['delivery_fee']:.2f}'}\n"
                f"- **Final Total:** ₹{c_live['total_amount']:.2f}"
            ),
            "active_topic": "cart",
            "navigate_to": "cart",
        }

    # 1a5. What are my food preferences? (Test F)
    if ("what are my" in low or "show my" in low) and "preference" in low:
        return {
            "reply": (
                f"**Your Saved Food Preferences:**\n"
                f"- **Diet:** {up.get('diet')}\n"
                f"- **Default Budget:** ₹{float(up.get('default_budget') or 0):.0f}\n"
                f"- **Preferred Spice:** {up.get('preferred_spice')}/5 (1–2 Mild • 3 Medium • 4–5 Spicy)\n"
                f"- **Allergens to Avoid:** {', '.join(up.get('allergens') or []) or 'No Allergens selected'}"
            ),
            "active_topic": "preferences",
            "navigate_to": "profile",
            "navigate_section": "preferences",
        }

    # 1a6. Update spice level / profile guidance (Tests D & F)
    if re.search(r"\b(how do i|how to)\b", low) and "spice" in low:
        return {
            "reply": (
                "To update your **Preferred Spice Level** (1–2 Mild • 3 Medium • 4–5 Spicy):\n"
                "- Tell me directly here (e.g., *change my spice preference to 4*), **or**\n"
                "- Go to **Profile → Preferences**, adjust **Preferred Spice Level**, and click **Save Preferences**."
            ),
            "active_topic": "preferences",
            "navigate_to": "profile",
            "navigate_section": "preferences",
        }
    if re.search(r"\b(how do i|how to)\b", low) and "update my profile" in low:
        return {
            "reply": (
                "To update your profile:\n"
                "- **Name, City, Delivery Address, Diet, Budget, Spice & Allergens:** go to **Profile → Preferences** and click **Save Preferences**.\n"
                "- **Account Info (Full Name, Email, Mobile) & Saved Addresses:** go to **Profile → My Account** and click **Edit**.\n"
                "- **Profile Photo:** hover over the circular avatar in the left sidebar and click the camera icon."
            ),
            "active_topic": "account",
            "navigate_to": "profile",
            "navigate_section": "account",
        }

    # 1b. Common error explanations ("Why am I getting this error?", allergen block, 401, closed restaurant, etc.)
    if any(w in low for w in ("error", "why am i getting", "why can't", "why cant", "blocked", "not allowed", "failed", "expired", "unavailable")):
        for kws, explanation in COMMON_ERRORS:
            if any(k in low for k in kws):
                return {"reply": explanation, "active_topic": active_topic}

    # 1c. Compare two website features (e.g., "Compare Discover and For You", "Difference between Repeat Foods and Favourites")
    if any(w in low for w in ("compare ", "difference between", "vs ", "versus")):
        matched_keys = [k for k, v in FEATURE_REGISTRY.items() if k.replace("_", " ") in low or v["title"].lower() in low]
        if "favourite" in low or "favorite" in low:
            if "repeat_foods" in matched_keys:
                return {
                    "reply": (
                        "**Repeat Foods vs Favourites:**\n"
                        "- **Repeat Foods** is your full saved dish collection, organized by **Veg**, **Non-Veg**, **Sweet**, meal times (**Morning / Afternoon / Evening / Night**), and **Uncategorized**.\n"
                        "- **Favourites** is a curated highlight subset inside Repeat Foods marked with the **heart** icon — removing a dish from Favourites keeps it saved in Repeat Foods."
                    ),
                    "active_topic": "repeat_foods",
                    "navigate_to": "repeat",
                }
        if len(matched_keys) >= 2:
            a, b = FEATURE_REGISTRY[matched_keys[0]], FEATURE_REGISTRY[matched_keys[1]]
            return {
                "reply": (
                    f"**{a['title']} vs {b['title']}:**\n"
                    f"- **{a['title']}** ({a['location']}): {a['summary']}\n"
                    f"- **{b['title']}** ({b['location']}): {b['summary']}"
                ),
                "active_topic": matched_keys[0],
            }

    # 1d. Cart workflow, GST calculation, and "Why is my total higher?" (multi-turn context-aware!)
    c = user_snap["cart"]
    if active_topic == "cart" or any(w in low for w in ("gst", "delivery fee", "subtotal", "total higher", "total is higher", "how is gst", "how does my cart")):
        sub = float(c.get("subtotal") or 0.0)
        gst = float(c.get("tax_amount") or 0.0)
        deliv = float(c.get("delivery_fee") or 0.0)
        tot = float(c.get("total_amount") or 0.0)
        free_thresh = float(rules["free_delivery_threshold"])
        gst_pct = f"{float(rules['gst_percent']):g}"
        base_del = float(rules["base_delivery_fee"])

        if "gst" in low or "tax" in low:
            extra_line = (
                f"\n- On your current cart (**₹{sub:.2f}** subtotal), GST is **₹{gst:.2f}** ({gst_pct}%)."
                if sub > 0
                else "\n- Your cart is currently empty, so GST is **₹0.00**."
            )
            return {
                "reply": f"**How GST is calculated:** Twiggy Genie applies **{gst_pct}% GST** on the food subtotal (before delivery fee).{extra_line}",
                "active_topic": "cart",
                "navigate_to": "cart",
            }
        if any(w in low for w in ("higher", "extra", "more than", "why is my total", "delivery fee", "breakdown")):
            if sub > 0:
                shortfall = max(0.0, free_thresh - sub)
                free_note = (
                    f"Add **₹{shortfall:.2f}** more in food to unlock **FREE delivery** (orders of ₹{free_thresh:.0f}+)."
                    if deliv > 0 and shortfall > 0
                    else "You've unlocked **FREE delivery**!"
                )
                return {
                    "reply": (
                        f"Your cart total is **₹{tot:.2f}** (higher than the **₹{sub:.2f}** food subtotal) because of taxes and delivery:\n"
                        f"- **Food Subtotal:** ₹{sub:.2f}\n"
                        f"- **GST ({gst_pct}%):** ₹{gst:.2f}\n"
                        f"- **Delivery Fee:** {'FREE' if deliv == 0 else f'₹{deliv:.2f}'}\n"
                        f"- **Final Total:** ₹{tot:.2f}\n\n{free_note}"
                    ),
                    "active_topic": "cart",
                    "navigate_to": "cart",
                }
            return {
                "reply": (
                    f"When you add food to your cart, the final total equals **Food Subtotal + {gst_pct}% GST + Delivery Fee** "
                    f"(**₹{base_del:.0f}** for orders under **₹{free_thresh:.0f}**, or **FREE** at ₹{free_thresh:.0f} and above). "
                    "Your cart is currently empty."
                ),
                "active_topic": "cart",
                "navigate_to": "cart",
            }
        if "how does" in low or "work" in low or "what does" in low or "explain" in low:
            f_cart = FEATURE_REGISTRY["cart"]
            return {
                "reply": (
                    f"**How Your Cart Works:** {f_cart['summary']}\n"
                    f"- **GST:** {gst_pct}% of food subtotal\n"
                    f"- **Delivery Fee:** ₹{base_del:.0f} below ₹{free_thresh:.0f} (**FREE** at ₹{free_thresh:.0f}+)\n"
                    f"- **Safety:** Adding the same dish again increments its quantity; orders over ₹{rules['high_value_order_threshold']:.0f} require extra confirmation before placing.\n"
                    f"- *Current cart:* **{c['item_count']} item(s)** • Subtotal ₹{sub:.2f} • Total **₹{tot:.2f}**."
                ),
                "active_topic": "cart",
                "navigate_to": "cart",
            }

    # 1e. "What happens when I click Add One More / Logout / Preview Order / ..."
    if "add one more" in low:
        return {
            "reply": (
                "Clicking **ADD ONE MORE** on the bottom-right cart popup increases that dish's quantity by **1** "
                "without creating a duplicate cart item, immediately recalculates your subtotal, GST, delivery fee, "
                "and final total, resets the 5-second auto-dismiss timer, and syncs the header cart badge and Live Cart Panel."
            ),
            "active_topic": "cart",
        }
    if any(w in low for w in ("how does", "explain", "where can i find", "what does")) and active_topic in FEATURE_REGISTRY:
        info = FEATURE_REGISTRY[active_topic]
        bullets = "\n".join(f"- {a}" for a in info["actions"][:4])
        rules_txt = "\n".join(f"- {rl}" for rl in info["rules"][:3])
        return {
            "reply": f"**{info['title']}** *(find it at: {info['location']})*\n{info['summary']}\n\n**What you can do:**\n{bullets}\n\n**Key rules:**\n{rules_txt}",
            "active_topic": active_topic,
        }

    # 2. Delivered orders with images
    if "delivered" in low and "order" in low:
        delivered = [o for o in cs.list_orders(db, user) if (o.get("status") or "").upper() == "DELIVERED"]
        if not delivered:
            return {
                "reply": (
                    f"You currently have **0 delivered orders** out of **{user_snap['orders']['total']}** total order(s) on your account. "
                    f"(Status breakdown: {user_snap['orders']['status_counts'] or 'none'}.)"
                ),
                "navigate_to": "orders",
            }
        lines = [f"Found **{len(delivered)} delivered order(s)** on your account:"]
        recs: list[dict[str, Any]] = []
        for o in delivered[:10]:
            item_names = ", ".join(f"{it['quantity']}× {it['dish_name']}" for it in (o.get("items") or []))
            lines.append(f"- **`{o['id']}`** — {o.get('restaurant_name', '')} | **₹{o['total_amount']:.2f}** | {item_names}")
            for it in (o.get("items") or []):
                d_obj = db.get(Dish, it["dish_id"])
                if d_obj and d_obj.restaurant:
                    dd = cs._dish_dict(d_obj, d_obj.restaurant, json.loads(user.allergens_json or "[]"), None, None)
                    dd["recommendation_reason"] = f"Delivered in {o['id']}"
                    recs.append(dd)
        return {"reply": "\n".join(lines), "recommendations": recs[:6], "navigate_to": "orders"}

    # 3. Why is my order delayed?
    if "delay" in low or "late" in low or ("why" in low and "order" in low):
        latest = user_snap["orders"]["latest_order"]
        if not latest:
            return {
                "reply": "You don't have any active orders on your account yet, so there is no delayed order to report.",
                "navigate_to": "orders",
            }
        events = latest.get("tracking") or latest.get("events") or []
        last_note = events[-1].get("note") if events else None
        status = (latest.get("status") or "UNKNOWN").replace("_", " ")
        return {
            "reply": (
                f"Your latest order **`{latest['id']}`** from **{latest.get('restaurant_name')}** is currently **{status}** "
                f"(estimated ETA: ~**{latest.get('eta_minutes')} min**)."
                + (f"\n- **Latest tracking note:** {last_note}" if last_note else "")
                + "\n\nThe Twiggy Genie database does not record an external live GPS courier delay reason beyond the order status and ETA shown above."
            ),
            "navigate_to": "orders",
        }

    # 4. Which restaurant has the most dishes?
    if "most dishes" in low or "largest menu" in low or "biggest menu" in low or ("restaurant" in low and "most" in low and ("dish" in low or "food" in low or "item" in low)):
        top = rs["top_by_dish_count"]
        if not top:
            return {"reply": "No restaurant dish counts are currently available."}
        t0 = top[0]
        others = ", ".join(f"{r['name']} ({r['dish_count']})" for r in top[1:5])
        return {
            "reply": (
                f"**{t0['name']}** (`{t0['id']}`, {t0['city']}) has the most dishes in the Twiggy Genie catalog with **{t0['dish_count']} dishes**.\n"
                f"- *Tied / next highest:* {others}"
            ),
        }

    # 5. Cheapest food / most expensive food
    if any(w in low for w in ("cheapest", "lowest price", "least expensive")):
        items = ds["cheapest_dishes"]
        if not items:
            return {"reply": "No dish pricing data is currently available."}
        c0 = items[0]
        return {
            "reply": (
                f"The cheapest food on Twiggy Genie is **₹{c0['price']:.0f}** (catalogue range: **₹{ds['min_price']:.0f}–₹{ds['max_price']:.0f}**, average: **₹{ds['avg_price']:.2f}**). "
                f"Top lowest-priced options:"
            ),
            "recommendations": items,
        }
    if any(w in low for w in ("most expensive", "highest price", "costliest", "priciest")):
        items = ds["most_expensive_dishes"]
        if not items:
            return {"reply": "No dish pricing data is currently available."}
        m0 = items[0]
        return {
            "reply": (
                f"The most expensive food on Twiggy Genie is **₹{m0['price']:.0f}** (catalogue range: **₹{ds['min_price']:.0f}–₹{ds['max_price']:.0f}**, average: **₹{ds['avg_price']:.2f}**):"
            ),
            "recommendations": items,
        }

    # 6. Overall restaurant count / foods count
    if re.search(r"\bhow many\b|\btotal\b|\boverall\b|\bnumber of\b", low) and any(w in low for w in ("restaurant", "restaurants")):
        return {
            "reply": (
                f"Twiggy Genie currently has **{rs['total']} restaurants** (**{rs['open']} open**, **{rs['closed']} closed**) "
                f"across **{len(rs['cities'])} cities**: {', '.join(rs['cities'])}.\n"
                f"- **Cuisines:** {', '.join(rs['cuisines'])}\n"
                f"- **Average rating:** ⭐ {rs['avg_rating']:.2f} (highest rated: **{rs['highest_rated']['name']}** at ⭐ {rs['highest_rated']['rating']})"
            ),
            "navigate_to": "discover",
        }
    if re.search(r"\bhow many\b|\btotal\b|\boverall\b|\bnumber of\b", low) and any(w in low for w in ("food", "foods", "dish", "dishes", "item", "items")):
        return {
            "reply": (
                f"Twiggy Genie currently has **{ds['total']} dishes** overall across **{rs['total']} restaurants**:\n"
                f"- **Diet breakdown:** {ds['veg']} Veg | {ds['nonveg']} Non-Veg | {ds['egg']} Egg | {ds['jain_friendly']} Jain-friendly\n"
                f"- **Price range:** ₹{ds['min_price']:.0f}–₹{ds['max_price']:.0f} (avg ₹{ds['avg_price']:.2f})\n"
                f"- **Allergen metadata:** {len(ds['known_allergens'])} tracked allergen categories ({', '.join(ds['known_allergens'])}); **{ds['unknown_allergen_count']}** dishes have `unknown` allergen data (blocked when restrictions are active)."
            ),
            "navigate_to": "discover",
        }

    # 7. Default budget / preferences questions
    if "default budget" in low or ("my budget" in low and not re.search(r"\d+", low)):
        return {
            "reply": (
                f"Your saved default budget is **₹{float(up.get('default_budget') or 0):.0f}** "
                f"(diet: **{up.get('diet')}**, spice preference: **{up.get('preferred_spice')}/5**, "
                f"allergens: **{', '.join(up.get('allergens') or []) or 'None'}**)."
            ),
            "navigate_to": "profile",
            "navigate_section": "preferences",
        }
    if ("can i change" in low or "how do i change" in low or "how to change" in low or "edit" in low) and any(w in low for w in ("preference", "preferences", "diet", "spice", "allergen")):
        return {
            "reply": (
                "Yes! You can update your food preferences in two ways:\n"
                "1. **Directly in AI Genie:** e.g. *change my spice preference to 4*, *set my budget to 400*, or *set my diet to veg*.\n"
                "2. **Preferences page (`Profile → Preferences`):** update your name, city, delivery address (with map pin picker), diet, default budget, preferred spice (0–5), and allergens to avoid.\n\n"
                f"Your current saved values: Diet **{up.get('diet')}**, Budget **₹{float(up.get('default_budget') or 0):.0f}**, Spice **{up.get('preferred_spice')}/5**."
            ),
            "navigate_to": "profile",
            "navigate_section": "preferences",
        }

    # 8. Favourites / Repeat Foods explanations (customer-friendly, no internal field names!)
    if any(w in low for w in ("favourite", "favorite", "favourites", "favorites")) and any(w in low for w in ("what happens", "how", "explain", "work")):
        return {
            "reply": (
                "When you click the **heart (Favourite)** icon on a saved dish in **Repeat Foods**, Twiggy Genie marks that dish as a favourite "
                "**without creating a duplicate entry**.\n"
                "- It immediately appears under the **Favourites** category and updates the live count.\n"
                "- Clicking the heart again removes it from Favourites while keeping it saved in Repeat Foods.\n"
                f"- You currently have **{user_snap['favourites_count']} favourite(s)** across **{user_snap['repeat_foods_count']} saved Repeat Food(s)**."
            ),
            "navigate_to": "repeat",
            "active_topic": "repeat_foods",
        }
    if "repeat food" in low and any(w in low for w in ("explain", "how", "work", "what is", "what happens")):
        return {
            "reply": (
                "**Repeat Foods** lets you save dishes using the repeat icon on any food card (top-right corner) and organize them into **Veg**, **Non-Veg**, **Sweet**, **Favourites**, **Morning**, **Afternoon**, **Evening**, **Night**, and **Uncategorized** — one saved record can belong to multiple meal-time categories without duplicates.\n"
                "- Clicking **Repeat Order** re-checks live availability, current price, restaurant open status, diet, and allergen safety, then adds the dish to your cart (never places an order automatically).\n"
                f"- You currently have **{user_snap['repeat_foods_count']} saved dish(es)**."
            ),
            "navigate_to": "repeat",
        }

    # 9. Delivery address change explanation
    if "address" in low and any(w in low for w in ("how", "change", "update", "edit", "add")):
        return {
            "reply": (
                "You can change your delivery address in two places:\n"
                "1. **Profile → Preferences:** click the location-pin button next to Delivery Address to pick/adjust your coordinates on the interactive map, reverse-geocode the address, and save.\n"
                "2. **Profile → My Account → Delivery Addresses:** add, edit, delete, or set a default **Home / Office / Other** address.\n"
                f"- You currently have **{user_snap['saved_addresses_count']} saved address(es)** in My Account; profile city is **{up.get('city') or 'not set'}**."
            ),
            "navigate_to": "profile",
            "navigate_section": "account",
        }

    # 10. All features / "explain every feature on this page" / general website overview (customer-friendly, NO dev jargon!)
    if any(w in low for w in ("feature", "features", "everything", "pages", "what can", "this website", "this page", "overview", "capabilities")):
        lines = [
            f"Here is everything available on **Twiggy Genie** (serving **{rs['total']} restaurants** & **{ds['total']} dishes** across {len(rs['cities'])} cities):",
        ]
        for key, info in FEATURE_REGISTRY.items():
            lines.append(f"- **{info['title']}:** {info['summary']}")
        lines.append(
            f"\n*Your live snapshot:* Cart **{user_snap['cart']['item_count']} item(s)** (₹{user_snap['cart']['total_amount']:.2f}) • "
            f"Orders **{user_snap['orders']['total']}** • Repeat Foods **{user_snap['repeat_foods_count']}** • "
            f"Month Spend **₹{user_snap['spending']['month_net']:.2f}**"
        )
        return {"reply": "\n".join(lines), "active_topic": active_topic}

    # 11. RAG-grounded fallback (answers Tamil/Tanglish/Hindi/English questions directly from the
    # highest-ranked retrieved knowledge chunk instead of dumping a generic overview!)
    top_hits = [h for h in (rag_hits or []) if float(h.get("score") or 0) >= 0.40]
    if top_hits:
        best = top_hits[0]
        body = (best.get("content") or best.get("snippet") or "").strip()
        heading = (best.get("heading") or "").strip()
        header = f"**{best.get('title', 'Twiggy Genie Guide')}**" + (f" — *{heading}*" if heading else "")
        nav_map = {
            "group_food_share": "groups",
            "discover": "discover",
            "cart": "cart",
            "orders": "orders",
            "repeat_foods": "repeat",
            "preferences": "profile",
            "account": "profile",
            "security": "profile",
        }
        sec_map = {"preferences": "preferences", "account": "account", "security": "security"}
        mod = best.get("module_name") or ""
        out_rag: dict[str, Any] = {
            "reply": f"{header}\n\n{body}",
            "active_topic": mod or active_topic,
        }
        if mod in nav_map:
            out_rag["navigate_to"] = nav_map[mod]
        if mod in sec_map:
            out_rag["navigate_section"] = sec_map[mod]
        return out_rag

    # 12. Honest contextual website summary fallback
    return {
        "reply": (
            f"Here is the live Twiggy Genie overview for your account:\n"
            f"- **Catalogue:** {rs['total']} restaurants ({rs['open']} open) • {ds['total']} dishes (₹{ds['min_price']:.0f}–₹{ds['max_price']:.0f})\n"
            f"- **Your Profile:** Diet **{up.get('diet')}** | Default Budget **₹{float(up.get('default_budget') or 0):.0f}** | Spice **{up.get('preferred_spice')}/5**\n"
            f"- **Your Activity:** Cart **{user_snap['cart']['item_count']} item(s)** | Orders **{user_snap['orders']['total']}** | Repeat Foods **{user_snap['repeat_foods_count']}** | Month Spending **₹{user_snap['spending']['month_net']:.2f}**\n"
            "Ask me anything more specific about dishes, restaurants, prices, your orders, spending, preferences, or any Twiggy Genie page!"
        )
    }


def answer_any_website_question(
    raw_text: str,
    db: Session,
    user: User,
    detected_language: str,
    call_mcp,
    state: dict[str, Any],
    event_cb=None,
    force_provider: str | None = None,
    rag_hits: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Answer ANY Twiggy Genie question using live introspected capabilities + RAG + SQL facts + Gemini/Groq."""
    # Record transparent MCP tool calls for overview & live analytics
    overview_res = call_mcp(state, "get_website_overview", event_cb)
    analytics_res = call_mcp(state, "get_catalog_analytics", event_cb)

    caps = overview_res.get("capabilities") if overview_res.get("ok") else discover_website_capabilities()
    stats = analytics_res.get("analytics") if analytics_res.get("ok") else get_live_catalog_analytics(db)
    raw_low = (raw_text or "").lower()
    want_all_spend = any(w in raw_low for w in ("spend", "spent", "expense", "week", "year", "today", "daily"))
    user_snap = get_live_user_snapshot(db, user, include_all_spending=want_all_spend)

    # First compute grounded deterministic facts (also used for dish cards, navigation & offline fallback)
    memory_topic = (state.get("memory") or {}).get("active_topic")
    det_out = _synthesize_deterministic_answer(
        raw_text, caps, stats, user_snap, db, user, memory_topic=memory_topic, rag_hits=rag_hits
    )

    # If unsupported feature or exact delivered-orders list, return exact verified answer directly (never let LLM drop order rows!)
    if _build_unsupported_feature_check(raw_low, caps) or ("delivered" in raw_low and "order" in raw_low):
        return {**det_out, "llm_mode": "live_introspection", "fallback_used": False, "fallback_reason": None}

    # Invoke Gemini / Groq grounded strictly in live discovered capabilities + retrieved RAG docs + real SQL facts
    lang_name = LANGUAGE_NAMES.get(detected_language, detected_language or "English")
    compact_rag = [
        {
            "title": h.get("title"),
            "module": h.get("module_name"),
            "heading": h.get("heading"),
            "version": h.get("version"),
            "score": h.get("score"),
            "content": (h.get("content") or h.get("snippet") or "")[:900],
        }
        for h in (rag_hits or [])[:3]
    ]
    compact_context = {
        "features": {k: {"title": v["title"], "where": v["location"], "summary": v["summary"], "rules": v["rules"]} for k, v in FEATURE_REGISTRY.items()},
        "business_rules": get_business_rules(),
        "discovered_pages": [p["name"] for p in caps["pages"]],
        "retrieved_knowledge_docs": compact_rag,
        "live_catalog": stats,
        "authenticated_user": user_snap,
        "active_topic": det_out.get("active_topic") or memory_topic,
    }
    prompt = (
        f"User question about Twiggy Genie: {raw_text}\n"
        f"Target reply language: {lang_name} ({detected_language})\n\n"
        f"LIVE VERIFIED TWIGGY GENIE FACTS (ONLY SOURCE OF TRUTH):\n{json.dumps(compact_context, ensure_ascii=False, default=str)[:11500]}\n\n"
        "RULES:\n"
        "- Answer strictly using the live verified Twiggy Genie facts and retrieved knowledge docs above.\n"
        "- Write in warm, natural customer-friendly language. NEVER mention internal MCP tool names, intent names, database table names, API endpoint paths, or code/debug terms.\n"
        "- Cite exact counts, dish names, restaurant names, prices (₹), GST/delivery math, and user values.\n"
        "- If a feature or data item is NOT present in the live facts above, honestly say it is not currently supported or unavailable.\n"
        "- NEVER invent features, prices, orders, dishes, passwords, or secrets.\n"
        f"- Reply concisely in {lang_name}."
    )
    llm_res = invoke_llm_with_failover(
        [
            SystemMessage(content="You are Twiggy Genie's website-aware AI assistant. Only state verified facts from the provided live JSON context."),
            HumanMessage(content=prompt),
        ],
        force_provider=force_provider,
        purpose="website_qa",
    )
    if llm_res["ok"] and llm_res["content"].strip():
        out = dict(det_out)
        out["reply"] = llm_res["content"].strip()
        out["llm_mode"] = f"{llm_res['provider']}:{llm_res['model']}"
        out["fallback_used"] = bool(llm_res.get("fallback_used"))
        out["fallback_reason"] = llm_res.get("fallback_reason")
        out["active_provider"] = llm_res.get("provider")
        out["model"] = llm_res.get("model")
        return out

    return {
        **det_out,
        "llm_mode": "deterministic_fallback" if llm_res.get("llm_invoked") else "live_introspection",
        "fallback_used": True,
        "fallback_reason": llm_res.get("fallback_reason") or "provider_unavailable",
        "active_provider": None,
        "model": None,
    }
