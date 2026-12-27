"""Centralized Typed Website Tool Registry for Twiggy Genie.

Wraps existing MCP_TOOL_REGISTRY handlers and RAG knowledge tools with:
- Input/output metadata & domain classification
- Authentication & permission requirements
- Risk tier (`READ` | `LOW_RISK_WRITE` | `HIGH_RISK_WRITE`)
- Confirmation flag for high-risk writes (order placement, cancellation)
- Safe execution timeout & structured error handling
- ZERO duplicate business logic and ZERO raw SQL access
"""

from __future__ import annotations

import concurrent.futures
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from ai_agent.knowledge_base import search_website_knowledge
from ai_agent.website_registry import FEATURE_REGISTRY, MODULE_CATALOG, get_full_module_catalog
from backend.database import session_scope
from mcp_server.tools.commerce_tools import MCP_TOOL_REGISTRY

RiskLevel = Literal["READ", "LOW_RISK_WRITE", "HIGH_RISK_WRITE"]
DomainName = Literal["website", "restaurant", "group", "cart", "order", "account"]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    domain: DomainName
    description: str
    input_schema: dict[str, str]
    output_schema: dict[str, str]
    auth_required: bool = True
    permission: str = "authenticated_user"
    risk_level: RiskLevel = "READ"
    requires_confirmation: bool = False
    timeout_seconds: float = 10.0
    handler: Callable[..., dict[str, Any]] | None = field(default=None, repr=False)

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "domain": self.domain,
            "description": self.description,
            "input_schema": self.input_schema,
            "output_schema": self.output_schema,
            "auth_required": self.auth_required,
            "permission": self.permission,
            "risk_level": self.risk_level,
            "requires_confirmation": self.requires_confirmation,
            "timeout_seconds": self.timeout_seconds,
        }


# ---------- Website Knowledge Tool Handlers ----------


def _handle_get_website_features(module: str | None = None, **_kw: Any) -> dict[str, Any]:
    catalog = get_full_module_catalog()
    if module:
        mod = catalog["modules"].get(module.lower())
        if not mod:
            return {"ok": False, "error": f"Module '{module}' not found."}
        return {"ok": True, "module": mod, "business_rules": catalog["business_rules"]}
    return {"ok": True, **catalog}


def _handle_search_website_knowledge(
    query: str, top_k: int = 4, module_hint: str | None = None, **_kw: Any
) -> dict[str, Any]:
    with session_scope() as db:
        hits = search_website_knowledge(db, query=query, top_k=top_k, module_hint=module_hint)
    return {"ok": True, "count": len(hits), "sources": hits}


def _handle_explain_feature(feature: str, **_kw: Any) -> dict[str, Any]:
    key = (feature or "").strip().lower().replace(" ", "_")
    info = MODULE_CATALOG.get(key) or FEATURE_REGISTRY.get(key)
    if info:
        return {"ok": True, "feature": key, "details": info}
    with session_scope() as db:
        hits = search_website_knowledge(db, query=feature, top_k=3)
    return {"ok": bool(hits), "feature": key, "sources": hits, "error": None if hits else f"No verified docs for '{feature}'."}


def _handle_count_my_groups(active_only: bool = False, user_id: str | None = None, **_kw: Any) -> dict[str, Any]:
    res = MCP_TOOL_REGISTRY["list_my_groups"](active_only=active_only, user_id=user_id)
    if not res.get("ok"):
        return res
    return {
        "ok": True,
        "total_count": res.get("total_count", 0),
        "active_count": res.get("active_count", 0),
        "stats": res.get("stats", {}),
        "groups": res.get("groups", []),
    }


def _wrap_mcp(mcp_name: str) -> Callable[..., dict[str, Any]]:
    def _fn(**kwargs: Any) -> dict[str, Any]:
        return MCP_TOOL_REGISTRY[mcp_name](**kwargs)
    return _fn


# ---------- Centralized Typed Registry (26 Tools Across 6 Domains) ----------

TYPED_TOOLS: dict[str, ToolSpec] = {
    # Website tools
    "get_website_features": ToolSpec(
        name="get_website_features", domain="website",
        description="Return structured Twiggy Genie modules, operations, API endpoints, and business rules.",
        input_schema={"module": "optional string"}, output_schema={"modules": "dict", "business_rules": "dict"},
        auth_required=False, permission="public", handler=_handle_get_website_features,
    ),
    "search_website_knowledge": ToolSpec(
        name="search_website_knowledge", domain="website",
        description="Hybrid semantic RAG retrieval across versioned Twiggy Genie documentation (pgvector/cosine + lexical).",
        input_schema={"query": "string", "top_k": "int", "module_hint": "optional string"},
        output_schema={"count": "int", "sources": "list[KnowledgeHit]"},
        auth_required=False, permission="public", handler=_handle_search_website_knowledge,
    ),
    "explain_feature": ToolSpec(
        name="explain_feature", domain="website",
        description="Explain any Twiggy Genie feature, workflow, rule, or limitation using verified registry/RAG data.",
        input_schema={"feature": "string"}, output_schema={"details": "dict|null", "sources": "list"},
        auth_required=False, permission="public", handler=_handle_explain_feature,
    ),
    "get_navigation_help": ToolSpec(
        name="get_navigation_help", domain="website",
        description="Resolve a natural-language navigation request to a verified Twiggy Genie page target.",
        input_schema={"target_page": "string"}, output_schema={"navigate_to": "string", "label": "string"},
        auth_required=False, permission="public", handler=_wrap_mcp("navigate_website"),
    ),
    # Restaurant & Food tools
    "search_restaurants": ToolSpec(
        name="search_restaurants", domain="restaurant",
        description="Search live Twiggy Genie restaurants with optional city, cuisine, diet, allergen, and open-status filters.",
        input_schema={"city": "optional string", "cuisine": "optional string", "query": "optional string", "only_open": "bool"},
        output_schema={"restaurants": "list[RestaurantOut]", "total_count": "int"},
        handler=_wrap_mcp("search_restaurants"),
    ),
    "get_restaurant_details": ToolSpec(
        name="get_restaurant_details", domain="restaurant",
        description="Retrieve verified restaurant metadata, rating, open hours, and cross-contact disclosures.",
        input_schema={"restaurant_id": "string"}, output_schema={"restaurant": "RestaurantOut"},
        handler=_wrap_mcp("get_restaurant_details"),
    ),
    "get_restaurant_menu": ToolSpec(
        name="get_restaurant_menu", domain="restaurant",
        description="Retrieve menu dishes for a restaurant with live diet, price, and allergen filtering.",
        input_schema={"restaurant_id": "string", "diet": "optional string", "max_price": "optional float", "query": "optional string"},
        output_schema={"restaurant": "RestaurantOut", "dishes": "list[DishOut]", "summary": "dict"},
        handler=_wrap_mcp("get_menu"),
    ),
    "search_dishes": ToolSpec(
        name="search_dishes", domain="restaurant",
        description="Search all 3,000 live dishes with price, spice, cuisine, diet, and backend allergen safety filters.",
        input_schema={"query": "optional string", "diet": "optional string", "min_price": "optional float", "max_price": "optional float", "exclude_allergens": "list[str]"},
        output_schema={"dishes": "list[DishOut]", "total_matching": "int"},
        handler=_wrap_mcp("search_available_dishes"),
    ),
    "get_dish_details": ToolSpec(
        name="get_dish_details", domain="restaurant",
        description="Get full verified details, ingredients, allergens, and price for a specific dish ID.",
        input_schema={"dish_id": "string"}, output_schema={"dish": "DishOut"},
        handler=_wrap_mcp("get_dish_details"),
    ),
    # Group Food Share tools
    "count_my_groups": ToolSpec(
        name="count_my_groups", domain="group",
        description="Count authenticated user's Group Food Share groups (total, active, hosted, completed).",
        input_schema={"active_only": "bool"}, output_schema={"total_count": "int", "active_count": "int", "stats": "dict"},
        permission="group_member", handler=_handle_count_my_groups,
    ),
    "list_my_groups": ToolSpec(
        name="list_my_groups", domain="group",
        description="List authenticated user's Group Food Share groups with statuses, restaurants, and participant counts.",
        input_schema={"active_only": "bool"}, output_schema={"groups": "list[GroupSummary]", "stats": "dict"},
        permission="group_member", handler=_wrap_mcp("list_my_groups"),
    ),
    "get_group_details": ToolSpec(
        name="get_group_details", domain="group",
        description="Retrieve full details for an authorized Group Food Share group (enforces membership check).",
        input_schema={"group_id": "optional string", "group_name": "optional string"},
        output_schema={"group": "GroupDetail"},
        permission="group_member", handler=_wrap_mcp("get_group_details"),
    ),
    "list_group_members": ToolSpec(
        name="list_group_members", domain="group",
        description="List authorized participants and roles inside a Group Food Share group.",
        input_schema={"group_id": "optional string", "group_name": "optional string"},
        output_schema={"group": "GroupDetail"},
        permission="group_member", handler=_wrap_mcp("get_group_details"),
    ),
    "get_group_contributions": ToolSpec(
        name="get_group_contributions", domain="group",
        description="Retrieve participant dish contributions and readiness statuses for an authorized group.",
        input_schema={"group_id": "optional string", "group_name": "optional string"},
        output_schema={"group": "GroupDetail"},
        permission="group_member", handler=_wrap_mcp("get_group_details"),
    ),
    "get_group_cart": ToolSpec(
        name="get_group_cart", domain="group",
        description="Retrieve shared cart totals, GST, delivery fee, budget utilization, and exact Decimal cost splits.",
        input_schema={"group_id": "optional string", "group_name": "optional string"},
        output_schema={"cart": "GroupCartSplit", "budget": "float|null"},
        permission="group_member", handler=_wrap_mcp("get_group_cart"),
    ),
    # Cart tools
    "get_cart": ToolSpec(
        name="get_cart", domain="cart",
        description="Retrieve authenticated user's live shopping cart with GST, delivery fee, and allergen warnings.",
        input_schema={}, output_schema={"cart": "CartResponse"},
        handler=_wrap_mcp("view_cart"),
    ),
    "add_to_cart": ToolSpec(
        name="add_to_cart", domain="cart",
        description="Add a dish to the authenticated user's cart with strict backend diet, open-hours, and allergen checks.",
        input_schema={"dish_id": "string", "quantity": "int (1..50)"}, output_schema={"cart": "CartResponse"},
        risk_level="LOW_RISK_WRITE", handler=_wrap_mcp("add_to_cart"),
    ),
    "update_cart_item": ToolSpec(
        name="update_cart_item", domain="cart",
        description="Update quantity of an existing cart item with safety validation.",
        input_schema={"dish_id": "string", "quantity": "int"}, output_schema={"cart": "CartResponse"},
        risk_level="LOW_RISK_WRITE", handler=_wrap_mcp("manage_cart"),
    ),
    "remove_cart_item": ToolSpec(
        name="remove_cart_item", domain="cart",
        description="Remove a dish or clear the authenticated user's cart.",
        input_schema={"dish_id": "optional string", "action": "remove|clear"}, output_schema={"cart": "CartResponse"},
        risk_level="LOW_RISK_WRITE", handler=_wrap_mcp("manage_cart"),
    ),
    # Order tools
    "get_order_history": ToolSpec(
        name="get_order_history", domain="order",
        description="Retrieve authenticated user's order history with optional status filter.",
        input_schema={"statuses": "optional list[str]", "limit": "int"}, output_schema={"orders": "list[OrderResponse]"},
        permission="order_owner", handler=_wrap_mcp("get_orders"),
    ),
    "track_order": ToolSpec(
        name="track_order", domain="order",
        description="Retrieve real-time tracking timeline for an order owned by the authenticated user.",
        input_schema={"order_id": "string"}, output_schema={"order": "OrderResponse"},
        permission="order_owner", handler=_wrap_mcp("track_order"),
    ),
    "get_order_details": ToolSpec(
        name="get_order_details", domain="order",
        description="Retrieve full itemized details and status timeline for an authorized order.",
        input_schema={"order_id": "string"}, output_schema={"order": "OrderResponse"},
        permission="order_owner", handler=_wrap_mcp("track_order"),
    ),
    "preview_order": ToolSpec(
        name="preview_order", domain="order",
        description="Create an expiring itemized order preview with allergen and high-value checks before checkout.",
        input_schema={}, output_schema={"preview": "OrderPreviewResponse"},
        risk_level="READ", handler=_wrap_mcp("preview_order"),
    ),
    "place_order": ToolSpec(
        name="place_order", domain="order",
        description="Finalize a confirmed order preview. High-risk write requiring explicit confirmation.",
        input_schema={"confirmation_id": "string", "confirmed": "bool", "high_value_confirmed": "bool"},
        output_schema={"order": "OrderResponse"},
        risk_level="HIGH_RISK_WRITE", requires_confirmation=True, handler=_wrap_mcp("place_order"),
    ),
    "cancel_order": ToolSpec(
        name="cancel_order", domain="order",
        description="Cancel an eligible active order (PLACED/ACCEPTED/PREPARING). High-risk write requiring confirmation.",
        input_schema={"order_id": "string"}, output_schema={"order": "OrderResponse"},
        permission="order_owner", risk_level="HIGH_RISK_WRITE", requires_confirmation=True, handler=_wrap_mcp("cancel_order"),
    ),
    # Account & Analytics tools
    "get_my_profile": ToolSpec(
        name="get_my_profile", domain="account",
        description="Retrieve authenticated customer profile (never exposes password hash or tokens).",
        input_schema={}, output_schema={"profile": "UserProfile"},
        handler=_wrap_mcp("get_customer_profile"),
    ),
    "get_my_preferences": ToolSpec(
        name="get_my_preferences", domain="account",
        description="Retrieve saved diet, budget, spice preference, and allergen restrictions.",
        input_schema={}, output_schema={"preferences": "dict"},
        handler=_wrap_mcp("get_customer_preferences"),
    ),
    "get_repeat_foods": ToolSpec(
        name="get_repeat_foods", domain="account",
        description="Retrieve saved Repeat Foods and Favourites optionally filtered by category.",
        input_schema={"category": "optional string"}, output_schema={"items": "list"},
        handler=_wrap_mcp("get_repeat_foods"),
    ),
    "get_spending_summary": ToolSpec(
        name="get_spending_summary", domain="account",
        description="Retrieve real completed-order food spending analytics by period (day/week/month/year).",
        input_schema={"period": "day|week|month|year"}, output_schema={"summary": "dict"},
        handler=_wrap_mcp("get_spending_summary"),
    ),
}


def execute_typed_tool(
    name: str,
    *,
    authenticated_user_id: str | None,
    confirmed: bool = False,
    **kwargs: Any,
) -> dict[str, Any]:
    """Execute a registered tool with auth, risk-tier confirmation, and timeout enforcement."""
    spec = TYPED_TOOLS.get(name)
    if spec is None or spec.handler is None:
        return {"ok": False, "error": f"Unknown tool '{name}'."}
    if spec.auth_required and not authenticated_user_id:
        return {"ok": False, "error": "Authentication required for this operation.", "status_code": 401}
    if spec.requires_confirmation and not confirmed:
        return {
            "ok": False,
            "requires_confirmation": True,
            "risk_level": spec.risk_level,
            "error": f"Explicit user confirmation is required before executing '{spec.name}'.",
        }

    # Always enforce backend authenticated identity — NEVER trust caller-supplied user_id!
    call_kwargs = {k: v for k, v in kwargs.items() if k != "user_id"}
    if spec.auth_required:
        call_kwargs["user_id"] = authenticated_user_id

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
            fut = ex.submit(spec.handler, **call_kwargs)
            return fut.result(timeout=spec.timeout_seconds)
    except concurrent.futures.TimeoutError:
        return {"ok": False, "error": f"Tool '{spec.name}' timed out after {spec.timeout_seconds:.0f}s."}
    except Exception as exc:
        return {"ok": False, "error": f"Tool '{spec.name}' failed: {type(exc).__name__}"}


def list_public_tool_catalog() -> list[dict[str, Any]]:
    return [spec.to_public_dict() for spec in sorted(TYPED_TOOLS.values(), key=lambda t: (t.domain, t.name))]
