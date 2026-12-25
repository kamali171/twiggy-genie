"""LangGraph conversation state definition for Twiggy Genie."""

from __future__ import annotations

from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    session_id: str
    user_id: str
    user_message: str
    normalized_message: str
    language: str
    detected_language: str
    user_profile: dict[str, Any]
    history: list[dict[str, Any]]
    memory: dict[str, Any]  # last_recommendations, last_dish_id, shown_dish_ids, last_language, pending_confirmation_id
    confirm_order: bool
    high_value_confirmed: bool
    confirmation_token: str | None

    # Extracted understanding
    intent: str
    entities: dict[str, Any]
    requires_clarification: bool
    requires_confirmation: bool
    safety_flags: list[str]
    clarification_question: str | None

    # Tool outputs (strictly from real MCP tools)
    tool_calls: list[dict[str, Any]]
    restaurants: list[dict[str, Any]]
    recommendations: list[dict[str, Any]]
    cart: dict[str, Any] | None
    order_preview: dict[str, Any] | None
    order: dict[str, Any] | None

    # Final output
    reply: str
    llm_mode: str
