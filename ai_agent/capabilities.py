"""Specialized Agent Capability Router for Twiggy Genie.

Logically separates the central LangGraph agent into 5 focused capabilities
WITHOUT spawning redundant extra LLM calls:
- website_support
- restaurant_food
- group_food_share
- cart_order
- user_analytics
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

CapabilityName = Literal[
    "website_support",
    "restaurant_food",
    "group_food_share",
    "cart_order",
    "user_analytics",
]


@dataclass(frozen=True)
class CapabilityProfile:
    name: CapabilityName
    label: str
    status_message: str
    risk_tier: str


CAPABILITY_PROFILES: dict[CapabilityName, CapabilityProfile] = {
    "website_support": CapabilityProfile(
        name="website_support",
        label="Website Support",
        status_message="Searching Twiggy Genie knowledge base…",
        risk_tier="READ",
    ),
    "restaurant_food": CapabilityProfile(
        name="restaurant_food",
        label="Restaurant & Food",
        status_message="Searching live restaurants and dishes…",
        risk_tier="READ",
    ),
    "group_food_share": CapabilityProfile(
        name="group_food_share",
        label="Group Food Share",
        status_message="Checking your Group Food Share records…",
        risk_tier="READ",
    ),
    "cart_order": CapabilityProfile(
        name="cart_order",
        label="Cart & Orders",
        status_message="Checking your cart and order status…",
        risk_tier="LOW_RISK_WRITE",
    ),
    "user_analytics": CapabilityProfile(
        name="user_analytics",
        label="Account & Analytics",
        status_message="Loading your account and analytics…",
        risk_tier="READ",
    ),
}

_INTENT_TO_CAPABILITY: dict[str, CapabilityName] = {
    # Website Support
    "website_help": "website_support",
    "website_qa": "website_support",
    "navigate_website": "website_support",
    "general_food_question": "website_support",
    "out_of_scope": "website_support",
    # Group Food Share
    "count_my_groups": "group_food_share",
    "list_active_groups": "group_food_share",
    "list_my_groups": "group_food_share",
    "list_group_members": "group_food_share",
    "get_group_contributions": "group_food_share",
    "get_group_cart": "group_food_share",
    "group_budget_status": "group_food_share",
    "group_order_status": "group_food_share",
    "get_group_invitation": "group_food_share",
    "get_group_details": "group_food_share",
    "create_group_prompt": "group_food_share",
    # Cart & Orders
    "view_cart": "cart_order",
    "add_to_cart": "cart_order",
    "update_cart": "cart_order",
    "clear_cart": "cart_order",
    "order_preview": "cart_order",
    "place_order": "cart_order",
    "track_order": "cart_order",
    "cancel_order": "cart_order",
    "get_orders": "cart_order",
    "order_status_count": "cart_order",
    "repeat_order": "cart_order",
    # Account & Analytics
    "get_profile": "user_analytics",
    "get_saved_addresses": "user_analytics",
    "update_preferences": "user_analytics",
    "get_spending": "user_analytics",
    "get_repeat_foods": "user_analytics",
}


def resolve_capability(intent: str | None) -> CapabilityProfile:
    cap_name = _INTENT_TO_CAPABILITY.get(intent or "", "restaurant_food")
    return CAPABILITY_PROFILES[cap_name]
