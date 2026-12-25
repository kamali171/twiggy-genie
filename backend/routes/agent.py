"""Conversational AI agent routes with real SSE streaming tool-call traces."""

from __future__ import annotations

import json
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_agent.agent import agent_instance
from backend.database import get_db
from backend.models import ConversationTurn, User
from backend.schemas import ChatRequest, ChatResponse
from backend.services.auth_service import get_current_user

router = APIRouter(prefix="/api/agent", tags=["AI Agent"])


@router.post("/chat", response_model=ChatResponse)
def chat_with_genie(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return agent_instance.chat(
            db=db,
            user=current_user,
            message=payload.message,
            session_id=payload.session_id,
            language=payload.language,
            confirm_order=payload.confirm_order,
            high_value_confirmed=payload.high_value_confirmed,
            confirmation_token=payload.confirmation_token,
            override_profile=payload.override_profile,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"AI agent error: {exc}") from exc


@router.post("/chat/stream")
def stream_chat_with_genie(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Stream real tool-execution events (`status`, `tool_start`, `tool_done`, `token`, `final`) over SSE."""

    def event_stream():
        try:
            for ev in agent_instance.stream_chat(
                db=db,
                user=current_user,
                message=payload.message,
                session_id=payload.session_id,
                language=payload.language,
                confirm_order=payload.confirm_order,
                high_value_confirmed=payload.high_value_confirmed,
                confirmation_token=payload.confirmation_token,
                override_profile=payload.override_profile,
            ):
                yield f"data: {json.dumps(ev, default=str)}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'detail': str(exc)})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/history/{session_id}")
def get_chat_history(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(ConversationTurn)
        .where(ConversationTurn.session_id == session_id, ConversationTurn.user_id == current_user.id)
        .order_by(ConversationTurn.created_at.asc())
    ).all()
    return {
        "session_id": session_id,
        "messages": [
            {"role": r.role, "content": r.content, "created_at": r.created_at}
            for r in rows
        ],
    }


@router.delete("/history/{session_id}")
def clear_chat_history(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    agent_instance.clear_session(db, current_user.id, session_id)
    return {"ok": True, "session_id": session_id}
