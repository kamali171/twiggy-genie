"""High-level conversational agent facade with rich SQLite multi-turn memory & SSE streaming."""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Generator

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ai_agent.graph import (
    _node_execute_tools,
    _node_safety_gate,
    _node_understand_intent,
    build_agent_graph,
    stream_respond,
)
from backend.models import Conversation, ConversationTurn, MessageFeedback, User
from backend.services.auth_service import user_to_profile_dict


def _generate_conversation_title(first_message: str) -> str:
    """Create a concise, meaningful conversation title from the first user message."""
    clean = " ".join((first_message or "").strip().split())
    clean = re.sub(r"[?!.]+$", "", clean).strip()
    if not clean:
        return "Food Chat"
    # Strip common conversational lead-ins for crisper titles
    clean = re.sub(
        r"^(hi|hello|hey|please|can you|could you|i want|i need|suggest me|suggest|give me|find me|find|show me|tell me)\s+",
        "",
        clean,
        flags=re.IGNORECASE,
    ).strip()
    if not clean:
        clean = " ".join((first_message or "").strip().split())
    if len(clean) > 58:
        clean = clean[:55].rstrip(" ,;:-") + "…"
    return clean[0].upper() + clean[1:]


class TwiggyGenieAgent:
    """Runs the LangGraph conversational workflow with persisted per-user multi-turn context."""

    def __init__(self) -> None:
        self._graph = build_agent_graph()

    def _load_context(self, db: Session, session_id: str, user_id: str, limit: int = 12) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        rows = db.scalars(
            select(ConversationTurn)
            .where(ConversationTurn.session_id == session_id, ConversationTurn.user_id == user_id)
            .order_by(ConversationTurn.created_at.desc(), ConversationTurn.role.asc(), ConversationTurn.id.desc())
            .limit(limit)
        ).all()
        ordered = list(reversed(rows))
        history = [{"role": r.role, "content": r.content} for r in ordered]

        memory: dict[str, Any] = {
            "last_recommendations": [],
            "shown_dish_ids": [],
            "last_dish_id": None,
            "last_language": None,
            "pending_confirmation_id": None,
            "active_intent": None,
            "active_topic": None,
            "active_order_status": None,
            "active_restaurant_id": None,
            "active_restaurant_name": None,
            "active_group_id": None,
            "active_group_name": None,
            "last_group_names": [],
            "last_group_ids": [],
            "active_diet": None,
            "active_cuisine": None,
            "active_dish_query": None,
            "active_exclude_allergens": None,
            "selected_dish_id": None,
            "occasion": None,
            "meal_type": None,
            "budget": None,
            "guest_count": None,
            "portion_preference": None,
            "min_spice": None,
            "max_spice": None,
            "location": None,
        }
        shown: list[str] = []
        for r in ordered:
            if r.role != "assistant":
                continue
            try:
                meta = json.loads(r.metadata_json or "{}")
            except Exception:
                meta = {}
            if meta.get("detected_language"):
                memory["last_language"] = meta["detected_language"]
            recs = meta.get("recommendations") or []
            if recs:
                memory["last_recommendations"] = recs
                for d in recs:
                    did = d.get("id")
                    if did and did not in shown:
                        shown.append(did)
                memory["last_dish_id"] = recs[0].get("id")
            if meta.get("last_dish_id"):
                memory["last_dish_id"] = meta["last_dish_id"]
            if meta.get("pending_confirmation_id"):
                memory["pending_confirmation_id"] = meta["pending_confirmation_id"]
            if meta.get("order_placed"):
                memory["pending_confirmation_id"] = None
            ctx = meta.get("active_context") or {}
            for k in (
                "active_intent", "active_topic", "active_order_status", "active_restaurant_id", "active_restaurant_name",
                "active_group_id", "active_group_name", "last_group_names", "last_group_ids", "active_diet",
                "active_cuisine", "active_dish_query", "active_exclude_allergens", "selected_dish_id",
                "occasion", "meal_type", "budget", "min_price", "guest_count",
                "portion_preference", "min_spice", "max_spice", "location",
            ):
                if ctx.get(k) is not None:
                    memory[k] = ctx[k]
        memory["shown_dish_ids"] = shown[-40:]
        return history, memory

    def _persist_turn(
        self,
        db: Session,
        sid: str,
        user_id: str,
        message: str,
        result: dict[str, Any],
        client_message_id: str | None = None,
    ) -> str:
        conv = db.get(Conversation, sid)
        if conv is not None and conv.user_id != user_id:
            raise PermissionError("Conversation belongs to a different user.")
        if conv is None:
            foreign_turn = db.scalar(
                select(ConversationTurn.id)
                .where(ConversationTurn.session_id == sid, ConversationTurn.user_id != user_id)
                .limit(1)
            )
            if foreign_turn is not None:
                raise PermissionError("Conversation belongs to a different user.")

        # Idempotency guard: prevent duplicate turns when the client retries the same message.
        cmid = (client_message_id or "").strip() or None
        if cmid:
            recent_user_turns = db.scalars(
                select(ConversationTurn)
                .where(
                    ConversationTurn.session_id == sid,
                    ConversationTurn.user_id == user_id,
                    ConversationTurn.role == "user",
                )
                .order_by(ConversationTurn.created_at.desc(), ConversationTurn.id.desc())
                .limit(20)
            ).all()
            for existing in recent_user_turns:
                try:
                    emeta = json.loads(existing.metadata_json or "{}")
                except Exception:
                    emeta = {}
                if emeta.get("client_message_id") == cmid:
                    paired_asst = db.scalar(
                        select(ConversationTurn.id)
                        .where(
                            ConversationTurn.session_id == sid,
                            ConversationTurn.user_id == user_id,
                            ConversationTurn.role == "assistant",
                            ConversationTurn.created_at >= existing.created_at,
                        )
                        .order_by(ConversationTurn.created_at.asc(), ConversationTurn.id.asc())
                        .limit(1)
                    )
                    return paired_asst or existing.id

        compact_recs = [
            {
                "id": d["id"],
                "name": d["name"],
                "restaurant_name": d.get("restaurant_name"),
                "price": d.get("price"),
            }
            for d in (result.get("recommendations") or [])[:6]
        ]
        last_dish_id = None
        cart_items = (result.get("cart") or {}).get("items") or []
        if cart_items:
            last_dish_id = cart_items[-1]["dish_id"]
        elif compact_recs:
            last_dish_id = compact_recs[0]["id"]

        preview = result.get("order_preview")
        pending_cid = preview.get("confirmation_id") if preview else None
        assistant_msg_id = str(uuid.uuid4())
        user_now = datetime.now(timezone.utc)
        assistant_now = user_now + timedelta(microseconds=1000)

        if conv is None:
            conv = Conversation(
                id=sid,
                user_id=user_id,
                title=_generate_conversation_title(message),
                created_at=user_now,
                updated_at=assistant_now,
                last_message_at=assistant_now,
            )
            db.add(conv)
        else:
            if not conv.title or conv.title == "New Chat":
                conv.title = _generate_conversation_title(message)
            conv.updated_at = assistant_now
            conv.last_message_at = assistant_now

        user_meta: dict[str, Any] = {"detected_language": result.get("detected_language")}
        if cmid:
            user_meta["client_message_id"] = cmid

        db.add_all([
            ConversationTurn(
                id=str(uuid.uuid4()),
                session_id=sid,
                user_id=user_id,
                role="user",
                content=message,
                metadata_json=json.dumps(user_meta),
                created_at=user_now,
            ),
            ConversationTurn(
                id=assistant_msg_id,
                session_id=sid,
                user_id=user_id,
                role="assistant",
                content=result.get("reply", ""),
                metadata_json=json.dumps(
                    {
                        "intent": result.get("intent"),
                        "detected_language": result.get("detected_language"),
                        "llm_mode": result.get("llm_mode"),
                        "safety_flags": result.get("safety_flags", []),
                        "tool_calls": result.get("tool_calls", []),
                        "recommendations": result.get("recommendations") or [],
                        "restaurants": result.get("restaurants") or [],
                        "compact_recommendations": compact_recs,
                        "last_dish_id": last_dish_id,
                        "pending_confirmation_id": pending_cid,
                        "order_placed": bool(result.get("order")),
                        "active_context": result.get("active_context") or {},
                        "trace": result.get("trace") or {},
                        "navigate_to": result.get("navigate_to"),
                        "navigate_section": result.get("navigate_section"),
                        "capability": result.get("capability"),
                        "risk_level": result.get("risk_level"),
                        "sources": result.get("sources") or [],
                        "group_summary": result.get("group_summary"),
                    },
                    default=str,
                ),
                created_at=assistant_now,
            ),
        ])
        db.commit()
        return assistant_msg_id

    def _format_response(self, sid: str, result: dict[str, Any], message_id: str | None = None) -> dict[str, Any]:
        return {
            "session_id": sid,
            "message_id": message_id,
            "reply": result.get("reply", ""),
            "intent": result.get("intent", "unknown"),
            "detected_language": result.get("detected_language", "en-IN"),
            "entities": result.get("entities", {}),
            "tool_calls": result.get("tool_calls", []),
            "recommendations": result.get("recommendations", []),
            "restaurants": result.get("restaurants", []),
            "cart": result.get("cart"),
            "order_preview": result.get("order_preview"),
            "order": result.get("order"),
            "weather": result.get("weather"),
            "safety_flags": result.get("safety_flags", []),
            "requires_confirmation": bool(result.get("requires_confirmation")),
            "requires_clarification": bool(result.get("requires_clarification")),
            "llm_mode": result.get("llm_mode", "deterministic_fallback"),
            "trace": result.get("trace"),
            "navigate_to": result.get("navigate_to"),
            "navigate_section": result.get("navigate_section"),
            "capability": result.get("capability"),
            "risk_level": result.get("risk_level"),
            "sources": result.get("sources") or [],
            "group_summary": result.get("group_summary"),
            "active_context": result.get("active_context") or {},
        }

    def chat(
        self,
        db: Session,
        user: User,
        message: str,
        session_id: str | None = None,
        language: str = "auto",
        confirm_order: bool = False,
        high_value_confirmed: bool = False,
        confirmation_token: str | None = None,
        override_profile: dict[str, Any] | None = None,
        force_provider: str | None = None,
        client_message_id: str | None = None,
    ) -> dict[str, Any]:
        sid = session_id or f"sess_{uuid.uuid4().hex[:12]}"
        profile = user_to_profile_dict(user)
        if override_profile:
            profile.update({k: v for k, v in override_profile.items() if v is not None})

        history, memory = self._load_context(db, sid, user.id)
        initial_state = {
            "session_id": sid,
            "user_id": user.id,
            "user_message": message,
            "language": language or "auto",
            "user_profile": profile,
            "history": history,
            "memory": memory,
            "confirm_order": confirm_order,
            "high_value_confirmed": high_value_confirmed,
            "confirmation_token": confirmation_token,
            "force_provider": force_provider,
            "started_at": time.perf_counter(),
        }
        result = self._graph.invoke(initial_state)
        msg_id = self._persist_turn(db, sid, user.id, message, result, client_message_id=client_message_id)
        return self._format_response(sid, result, message_id=msg_id)

    def stream_chat(
        self,
        db: Session,
        user: User,
        message: str,
        session_id: str | None = None,
        language: str = "auto",
        confirm_order: bool = False,
        high_value_confirmed: bool = False,
        confirmation_token: str | None = None,
        override_profile: dict[str, Any] | None = None,
        force_provider: str | None = None,
        client_message_id: str | None = None,
    ) -> Generator[dict[str, Any], None, None]:
        sid = session_id or f"sess_{uuid.uuid4().hex[:12]}"
        profile = user_to_profile_dict(user)
        if override_profile:
            profile.update({k: v for k, v in override_profile.items() if v is not None})

        t_start = time.perf_counter()
        t0 = t_start
        history, memory = self._load_context(db, sid, user.id)
        context_load_ms = round((time.perf_counter() - t0) * 1000, 1)
        state: dict[str, Any] = {
            "session_id": sid,
            "user_id": user.id,
            "user_message": message,
            "language": language or "auto",
            "user_profile": profile,
            "history": history,
            "memory": memory,
            "confirm_order": confirm_order,
            "high_value_confirmed": high_value_confirmed,
            "confirmation_token": confirmation_token,
            "force_provider": force_provider,
            "started_at": t_start,
        }

        t0 = time.perf_counter()
        u1 = _node_understand_intent(state)
        intent_ms = round((time.perf_counter() - t0) * 1000, 1)
        state.update(u1)
        from ai_agent.capabilities import resolve_capability
        cap = resolve_capability(state.get("intent"))
        state["capability"] = cap.name
        state["risk_level"] = cap.risk_tier
        yield {
            "type": "status",
            "stage": "intent",
            "session_id": sid,
            "intent": state["intent"],
            "capability": cap.name,
            "capability_label": cap.label,
            "status_message": cap.status_message,
            "detected_language": state["detected_language"],
        }

        t0 = time.perf_counter()
        u2 = _node_safety_gate(state)
        safety_ms = round((time.perf_counter() - t0) * 1000, 1)
        state.update(u2)
        yield {"type": "status", "stage": "safety", "safety_flags": state.get("safety_flags", [])}

        t0 = time.perf_counter()
        tool_events: list[dict[str, Any]] = []
        import re as _re
        _will_rag = (
            (cap.name == "website_support" or state.get("intent") in {"website_qa", "website_help"})
            or (state.get("intent") == "ambiguous" and bool(_re.search(r"[\u0900-\u0dff?]", message or "")))
        )
        if _will_rag and state.get("intent") != "out_of_scope":
            yield {"type": "status", "stage": "knowledge_retrieval", "status_message": "Searching Twiggy Genie knowledge base…"}
        u3 = _node_execute_tools(state, event_cb=tool_events.append)
        tools_ms = round((time.perf_counter() - t0) * 1000, 1)
        state.update(u3)
        for ev in tool_events:
            yield ev

        # True progressive LLM token streaming (real TTFT instead of buffering the full reply)
        t0 = time.perf_counter()
        first_token_ms: float | None = None
        for kind, val in stream_respond(state):
            if kind == "token":
                if first_token_ms is None:
                    first_token_ms = round((time.perf_counter() - t_start) * 1000, 1)
                yield {"type": "token", "text": val}
            elif kind == "update":
                state.update(val)
        respond_ms = round((time.perf_counter() - t0) * 1000, 1)

        t0 = time.perf_counter()
        msg_id = self._persist_turn(db, sid, user.id, message, state, client_message_id=client_message_id)
        persist_ms = round((time.perf_counter() - t0) * 1000, 1)

        trace = dict(state.get("trace") or {})
        trace["timings_ms"] = {
            "context_load": context_load_ms,
            "intent": intent_ms,
            "safety": safety_ms,
            "tools": tools_ms,
            "respond": respond_ms,
            "persist": persist_ms,
            "ttft": first_token_ms,
            "total": round((time.perf_counter() - t_start) * 1000, 1),
        }
        state["trace"] = trace
        payload = self._format_response(sid, state, message_id=msg_id)
        yield {"type": "final", "data": payload}

    def clear_session(self, db: Session, user_id: str, session_id: str) -> None:
        db.execute(
            delete(MessageFeedback).where(
                MessageFeedback.session_id == session_id,
                MessageFeedback.user_id == user_id,
            )
        )
        db.execute(
            delete(ConversationTurn).where(
                ConversationTurn.session_id == session_id,
                ConversationTurn.user_id == user_id,
            )
        )
        db.execute(
            delete(Conversation).where(
                Conversation.id == session_id,
                Conversation.user_id == user_id,
            )
        )
        db.commit()


agent_instance = TwiggyGenieAgent()
