"""High-level conversational agent facade with SQLite multi-turn memory & real SSE streaming."""

from __future__ import annotations

import json
import uuid
from typing import Any, Generator

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ai_agent.graph import (
    _node_execute_tools,
    _node_respond,
    _node_safety_gate,
    _node_understand_intent,
    build_agent_graph,
)
from backend.models import ConversationTurn, User
from backend.services.auth_service import user_to_profile_dict


class TwiggyGenieAgent:
    """Runs the LangGraph conversational workflow with persisted per-user multi-turn memory."""

    def __init__(self) -> None:
        self._graph = build_agent_graph()

    def _load_context(self, db: Session, session_id: str, user_id: str, limit: int = 16) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        rows = db.scalars(
            select(ConversationTurn)
            .where(ConversationTurn.session_id == session_id, ConversationTurn.user_id == user_id)
            .order_by(ConversationTurn.created_at.desc())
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
        memory["shown_dish_ids"] = shown[-30:]
        return history, memory

    def _persist_turn(self, db: Session, sid: str, user_id: str, message: str, result: dict[str, Any]) -> None:
        compact_recs = [
            {"id": d["id"], "name": d["name"], "restaurant_name": d.get("restaurant_name"), "price": d.get("price")}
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

        db.add(
            ConversationTurn(
                id=str(uuid.uuid4()),
                session_id=sid,
                user_id=user_id,
                role="user",
                content=message,
                metadata_json="{}",
            )
        )
        db.add(
            ConversationTurn(
                id=str(uuid.uuid4()),
                session_id=sid,
                user_id=user_id,
                role="assistant",
                content=result.get("reply", ""),
                metadata_json=json.dumps(
                    {
                        "intent": result.get("intent"),
                        "detected_language": result.get("detected_language"),
                        "safety_flags": result.get("safety_flags", []),
                        "tool_calls": result.get("tool_calls", []),
                        "recommendations": compact_recs,
                        "last_dish_id": last_dish_id,
                        "pending_confirmation_id": pending_cid,
                        "order_placed": bool(result.get("order")),
                    }
                ),
            )
        )
        db.commit()

    def _format_response(self, sid: str, result: dict[str, Any]) -> dict[str, Any]:
        return {
            "session_id": sid,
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
            "safety_flags": result.get("safety_flags", []),
            "requires_confirmation": bool(result.get("requires_confirmation")),
            "requires_clarification": bool(result.get("requires_clarification")),
            "llm_mode": result.get("llm_mode", "deterministic_fallback"),
        }

    def chat(
        self,
        db: Session,
        user: User,
        message: str,
        session_id: str | None = None,
        language: str = "en-IN",
        confirm_order: bool = False,
        high_value_confirmed: bool = False,
        confirmation_token: str | None = None,
        override_profile: dict[str, Any] | None = None,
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
            "language": language or "en-IN",
            "user_profile": profile,
            "history": history,
            "memory": memory,
            "confirm_order": confirm_order,
            "high_value_confirmed": high_value_confirmed,
            "confirmation_token": confirmation_token,
        }
        result = self._graph.invoke(initial_state)
        self._persist_turn(db, sid, user.id, message, result)
        return self._format_response(sid, result)

    def stream_chat(
        self,
        db: Session,
        user: User,
        message: str,
        session_id: str | None = None,
        language: str = "en-IN",
        confirm_order: bool = False,
        high_value_confirmed: bool = False,
        confirmation_token: str | None = None,
        override_profile: dict[str, Any] | None = None,
    ) -> Generator[dict[str, Any], None, None]:
        """Yield genuine real-time SSE trace events as each LangGraph node and MCP tool executes."""
        sid = session_id or f"sess_{uuid.uuid4().hex[:12]}"
        profile = user_to_profile_dict(user)
        if override_profile:
            profile.update({k: v for k, v in override_profile.items() if v is not None})

        history, memory = self._load_context(db, sid, user.id)
        state: dict[str, Any] = {
            "session_id": sid,
            "user_id": user.id,
            "user_message": message,
            "language": language or "en-IN",
            "user_profile": profile,
            "history": history,
            "memory": memory,
            "confirm_order": confirm_order,
            "high_value_confirmed": high_value_confirmed,
            "confirmation_token": confirmation_token,
        }

        u1 = _node_understand_intent(state)
        state.update(u1)
        yield {"type": "status", "stage": "intent", "intent": state["intent"], "detected_language": state["detected_language"]}

        u2 = _node_safety_gate(state)
        state.update(u2)
        yield {"type": "status", "stage": "safety", "safety_flags": state.get("safety_flags", [])}

        tool_events: list[dict[str, Any]] = []
        u3 = _node_execute_tools(state, event_cb=tool_events.append)
        state.update(u3)
        for ev in tool_events:
            yield ev

        u4 = _node_respond(state)
        state.update(u4)

        self._persist_turn(db, sid, user.id, message, state)
        payload = self._format_response(sid, state)

        # Stream reply in clean word chunks for smooth real-time UX
        words = payload["reply"].split(" ")
        chunk_size = 5
        for i in range(0, len(words), chunk_size):
            piece = " ".join(words[i : i + chunk_size]) + (" " if i + chunk_size < len(words) else "")
            yield {"type": "token", "text": piece}

        yield {"type": "final", "data": payload}

    def clear_session(self, db: Session, user_id: str, session_id: str) -> None:
        db.execute(
            delete(ConversationTurn).where(
                ConversationTurn.session_id == session_id,
                ConversationTurn.user_id == user_id,
            )
        )
        db.commit()


agent_instance = TwiggyGenieAgent()
