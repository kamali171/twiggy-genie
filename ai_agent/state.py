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
    memory: dict[str, Any]
    confirm_order: bool
    high_value_confirmed: bool
    confirmation_token: str | None
    force_provider: str | None

    # Extracted understanding & context
    intent: str
    entities: dict[str, Any]
    active_context: dict[str, Any]
    requires_clarification: bool
    requires_confirmation: bool
    safety_flags: list[str]
    clarification_question: str | None

    # Tool outputs (strictly verified against SQLite)
    tool_calls: list[dict[str, Any]]
    restaurants: list[dict[str, Any]]
    recommendations: list[dict[str, Any]]
    cart: dict[str, Any] | None
    order_preview: dict[str, Any] | None
    order: dict[str, Any] | None
    weather: dict[str, Any] | None

    # Execution trace & final output
    reply: str
    llm_mode: str
    trace: dict[str, Any]
    started_at: float
    llm_intent_meta: dict[str, Any]
    navigate_to: str | None
    navigate_section: str | None
    scope_blocked: bool
    scope_reason: str | None
    capability: str | None
    risk_level: str | None
    sources: list[dict[str, Any]]
    group_summary: dict[str, Any] | None
