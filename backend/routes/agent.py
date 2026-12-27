"""Conversational AI agent routes with real SSE streaming, voice transcription, and feedback."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ai_agent.agent import _generate_conversation_title, agent_instance
from backend.database import get_db
from backend.models import Conversation, ConversationTurn, MessageFeedback, User
from backend.schemas import ChatRequest, ChatResponse, MessageFeedbackRequest
from backend.services.auth_service import get_current_user
from backend.services.transcription_service import (
    get_transcription_capabilities,
    transcribe_audio,
)
from backend.services.weather_service import get_weather_for_location

router = APIRouter(prefix="/api/agent", tags=["AI Agent"])
logger = logging.getLogger("twiggy_genie.agent_api")
_SAFE_AGENT_ERROR = "AI Genie encountered an unexpected error. Please try again."


@router.get("/voice/capabilities")
def voice_capabilities(current_user: User = Depends(get_current_user)):
    """Return active speech recognition provider details and language coverage."""
    del current_user
    return get_transcription_capabilities()


@router.get("/capabilities")
def agent_capabilities():
    """Expose public structured metadata for capabilities, typed tools, and Website Knowledge Registry."""
    from ai_agent.capabilities import CAPABILITY_PROFILES
    from ai_agent.tool_registry import list_public_tool_catalog
    from ai_agent.website_registry import get_full_module_catalog

    return {
        "capabilities": [
            {"name": c.name, "label": c.label, "risk_tier": c.risk_tier}
            for c in CAPABILITY_PROFILES.values()
        ],
        "tools": list_public_tool_catalog(),
        "website_registry": get_full_module_catalog(),
    }


@router.post("/transcribe")
async def transcribe_voice(
    audio: UploadFile = File(...),
    language_hint: str | None = Form(default=None),
    current_user: User = Depends(get_current_user),
):
    """Transcribe uploaded audio using the configured multilingual STT provider (Groq Whisper)."""
    del current_user  # Authenticated route
    max_bytes = 15 * 1024 * 1024  # 15 MB safety limit
    raw = await audio.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise HTTPException(status_code=413, detail="Audio recording exceeds 15 MB limit.")
    result = transcribe_audio(
        audio_bytes=raw,
        filename=audio.filename or "recording.webm",
        content_type=audio.content_type or "audio/webm",
        language_hint=language_hint or None,
    )
    return result


@router.get("/weather")
def current_weather(
    city: str | None = None,
    current_user: User = Depends(get_current_user),
):
    """Fetch real current weather for the user's city via Open-Meteo."""
    target_city = city or current_user.city
    lat = current_user.lat if not city or city == current_user.city else None
    lng = current_user.lng if not city or city == current_user.city else None
    return get_weather_for_location(city=target_city, lat=lat, lng=lng)


@router.post("/feedback")
def save_message_feedback(
    payload: MessageFeedbackRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Save or clear a thumbs up / thumbs down reaction on a Genie message."""
    existing = db.scalar(
        select(MessageFeedback).where(
            MessageFeedback.user_id == current_user.id,
            MessageFeedback.session_id == payload.session_id,
            MessageFeedback.message_id == payload.message_id,
        )
    )
    if payload.reaction == "none":
        if existing:
            db.execute(
                delete(MessageFeedback).where(MessageFeedback.id == existing.id)
            )
            db.commit()
        return {"ok": True, "message_id": payload.message_id, "reaction": None}

    if existing:
        existing.reaction = payload.reaction
        if payload.message_preview:
            existing.message_preview = payload.message_preview[:240]
        db.commit()
        return {"ok": True, "message_id": payload.message_id, "reaction": existing.reaction}

    fb = MessageFeedback(
        id=str(uuid.uuid4()),
        user_id=current_user.id,
        session_id=payload.session_id,
        message_id=payload.message_id,
        reaction=payload.reaction,
        message_preview=(payload.message_preview or "")[:240],
    )
    db.add(fb)
    db.commit()
    return {"ok": True, "message_id": payload.message_id, "reaction": fb.reaction}


@router.get("/feedback/{session_id}")
def list_message_feedback(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(MessageFeedback).where(
            MessageFeedback.user_id == current_user.id,
            MessageFeedback.session_id == session_id,
        )
    ).all()
    return {
        "session_id": session_id,
        "reactions": {r.message_id: r.reaction for r in rows},
    }


def _assert_session_owner(db: Session, user_id: str, session_id: str | None) -> None:
    """Prevent reading or writing turns inside another user's conversation ID."""
    if not session_id:
        return
    conv = db.get(Conversation, session_id)
    if conv is not None and conv.user_id != user_id:
        raise HTTPException(status_code=403, detail="Access denied: conversation belongs to another account.")
    other_turn = db.scalar(
        select(ConversationTurn.id)
        .where(ConversationTurn.session_id == session_id, ConversationTurn.user_id != user_id)
        .limit(1)
    )
    if other_turn is not None:
        raise HTTPException(status_code=403, detail="Access denied: conversation belongs to another account.")


@router.post("/chat", response_model=ChatResponse)
def chat_with_genie(
    payload: ChatRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _assert_session_owner(db, current_user.id, payload.session_id)
    try:
        res = agent_instance.chat(
            db=db,
            user=current_user,
            message=payload.message,
            session_id=payload.session_id,
            language=payload.language,
            confirm_order=payload.confirm_order,
            high_value_confirmed=payload.high_value_confirmed,
            confirmation_token=payload.confirmation_token,
            override_profile=payload.override_profile,
            client_message_id=payload.client_message_id,
        )
        tr = res.get("trace") or {}
        if tr.get("duration_ms") is not None:
            response.headers["X-AI-Total-Ms"] = str(tr["duration_ms"])
        response.headers["X-AI-Provider"] = str(tr.get("active_provider") or res.get("llm_mode") or "none")
        response.headers["X-AI-LLM-Calls"] = str(tr.get("llm_calls", 0))
        return res
    except Exception as exc:
        logger.exception(
            "agent_chat_failed session_id=%s error_type=%s",
            payload.session_id,
            type(exc).__name__,
        )
        raise HTTPException(status_code=500, detail=_SAFE_AGENT_ERROR) from exc


@router.post("/chat/stream")
def stream_chat_with_genie(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Stream real tool-execution events (`status`, `tool_start`, `tool_done`, `token`, `final`) over SSE."""
    _assert_session_owner(db, current_user.id, payload.session_id)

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
                client_message_id=payload.client_message_id,
            ):
                yield f"data: {json.dumps(ev, default=str)}\n\n"
        except Exception as exc:
            logger.exception(
                "agent_stream_failed session_id=%s error_type=%s",
                payload.session_id,
                type(exc).__name__,
            )
            yield f"data: {json.dumps({'type': 'error', 'detail': _SAFE_AGENT_ERROR})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


def _to_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _conversation_group(dt: datetime, tz_offset_minutes: int = 330) -> str:
    local_tz = timezone(timedelta(minutes=int(tz_offset_minutes)))
    today = datetime.now(local_tz).date()
    d = _to_utc(dt).astimezone(local_tz).date()
    diff = (today - d).days
    if diff <= 0:
        return "Today"
    if diff == 1:
        return "Yesterday"
    if diff <= 7:
        return "Previous 7 Days"
    return "Older"


def _sync_missing_conversations(db: Session, user_id: str) -> None:
    """Backfill Conversation rows for any pre-existing ConversationTurn sessions owned by this user."""
    existing_ids = set(
        db.scalars(select(Conversation.id).where(Conversation.user_id == user_id)).all()
    )
    turns = db.scalars(
        select(ConversationTurn)
        .where(ConversationTurn.user_id == user_id)
        .order_by(ConversationTurn.created_at.asc())
    ).all()
    by_sid: dict[str, list[ConversationTurn]] = {}
    for t in turns:
        if t.session_id not in existing_ids:
            by_sid.setdefault(t.session_id, []).append(t)
    if not by_sid:
        return
    for sid, rows in by_sid.items():
        first_user = next((r.content for r in rows if r.role == "user" and r.content), rows[0].content)
        created_at = _to_utc(rows[0].created_at)
        last_at = _to_utc(rows[-1].created_at)
        db.add(
            Conversation(
                id=sid,
                user_id=user_id,
                title=_generate_conversation_title(first_user),
                created_at=created_at,
                updated_at=last_at,
                last_message_at=last_at,
            )
        )
    db.commit()


@router.get("/conversations/latest")
def get_latest_previous_conversation(
    exclude_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return ONLY the single most recently active conversation (excluding active session)."""
    _sync_missing_conversations(db, current_user.id)
    stmt = select(Conversation).where(Conversation.user_id == current_user.id)
    if exclude_id:
        stmt = stmt.where(Conversation.id != exclude_id.strip())
    stmt = stmt.order_by(Conversation.last_message_at.desc(), Conversation.updated_at.desc()).limit(10)

    candidates = db.scalars(stmt).all()
    chosen = None
    msg_count = 0
    last_turn = None
    for c in candidates:
        cnt = db.scalar(
            select(func.count(ConversationTurn.id)).where(
                ConversationTurn.user_id == current_user.id,
                ConversationTurn.session_id == c.id,
            )
        ) or 0
        if cnt > 0:
            chosen = c
            msg_count = int(cnt)
            last_turn = db.scalar(
                select(ConversationTurn)
                .where(
                    ConversationTurn.user_id == current_user.id,
                    ConversationTurn.session_id == c.id,
                )
                .order_by(ConversationTurn.created_at.desc(), ConversationTurn.id.desc())
                .limit(1)
            )
            break

    if chosen is None:
        return {"conversation": None}

    preview_raw = (last_turn.content if last_turn else "") or ""
    preview_clean = " ".join(preview_raw.replace("**", "").replace("`", "").split())
    if len(preview_clean) > 120:
        preview_clean = preview_clean[:117].rstrip() + "…"

    return {
        "conversation": {
            "id": chosen.id,
            "title": chosen.title or "Food Chat",
            "last_message_preview": preview_clean,
            "last_message_role": last_turn.role if last_turn else None,
            "message_count": msg_count,
            "last_message_at": _to_utc(chosen.last_message_at).isoformat(),
            "updated_at": _to_utc(chosen.updated_at).isoformat(),
        }
    }


@router.get("/conversations")
def list_conversations(
    limit: int = Query(default=1, ge=1, le=50),
    exclude_id: str | None = Query(default=None),
    tz_offset_minutes: int = Query(default=330, ge=-720, le=840),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List authenticated customer's recent conversations newest-first (bounded limit)."""
    _sync_missing_conversations(db, current_user.id)
    stmt = select(Conversation).where(Conversation.user_id == current_user.id)
    if exclude_id:
        stmt = stmt.where(Conversation.id != exclude_id.strip())
    convs = db.scalars(
        stmt.order_by(Conversation.last_message_at.desc(), Conversation.updated_at.desc()).limit(limit)
    ).all()

    items = []
    for c in convs:
        cnt = db.scalar(
            select(func.count(ConversationTurn.id)).where(
                ConversationTurn.user_id == current_user.id,
                ConversationTurn.session_id == c.id,
            )
        ) or 0
        last_turn = db.scalar(
            select(ConversationTurn)
            .where(
                ConversationTurn.user_id == current_user.id,
                ConversationTurn.session_id == c.id,
            )
            .order_by(ConversationTurn.created_at.desc(), ConversationTurn.role.asc(), ConversationTurn.id.desc())
            .limit(1)
        )
        preview_raw = (last_turn.content if last_turn else "") or ""
        preview_clean = " ".join(preview_raw.replace("**", "").replace("`", "").split())
        if len(preview_clean) > 120:
            preview_clean = preview_clean[:117].rstrip() + "…"
        last_at = _to_utc(c.last_message_at)
        items.append({
            "id": c.id,
            "title": c.title or "Food Chat",
            "last_message_preview": preview_clean,
            "message_count": int(cnt),
            "group": _conversation_group(last_at, tz_offset_minutes),
            "created_at": _to_utc(c.created_at).isoformat(),
            "updated_at": _to_utc(c.updated_at).isoformat(),
            "last_message_at": last_at.isoformat(),
        })
    return {"conversations": items}


@router.post("/conversations", status_code=201)
def create_conversation(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a fresh isolated conversation ID for New Chat."""
    now = datetime.now(timezone.utc)
    cid = f"sess_{uuid.uuid4().hex[:12]}"
    conv = Conversation(
        id=cid,
        user_id=current_user.id,
        title="New Chat",
        created_at=now,
        updated_at=now,
        last_message_at=now,
    )
    db.add(conv)
    db.commit()
    return {
        "id": conv.id,
        "title": conv.title,
        "message_count": 0,
        "created_at": now.isoformat(),
        "last_message_at": now.isoformat(),
    }


@router.get("/conversations/{conversation_id}")
def get_conversation_detail(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Restore a single conversation's complete ordered messages, metadata, and feedback reactions."""
    _sync_missing_conversations(db, current_user.id)
    conv = db.get(Conversation, conversation_id)
    if not conv or conv.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    rows = db.scalars(
        select(ConversationTurn)
        .where(
            ConversationTurn.session_id == conversation_id,
            ConversationTurn.user_id == current_user.id,
        )
        .order_by(ConversationTurn.created_at.asc(), ConversationTurn.role.desc(), ConversationTurn.id.asc())
    ).all()

    fb_rows = db.scalars(
        select(MessageFeedback).where(
            MessageFeedback.user_id == current_user.id,
            MessageFeedback.session_id == conversation_id,
        )
    ).all()

    messages = []
    for r in rows:
        try:
            meta = json.loads(r.metadata_json or "{}")
        except Exception:
            meta = {}
        recs = meta.get("recommendations") or []
        messages.append({
            "id": r.id,
            "role": r.role,
            "text": r.content,
            "created_at": _to_utc(r.created_at).isoformat(),
            "intent": meta.get("intent"),
            "detectedLanguage": meta.get("detected_language"),
            "navigateTo": meta.get("navigate_to"),
            "navigateSection": meta.get("navigate_section"),
            "recommendations": recs if (recs and "image_url" in recs[0]) else [],
            "restaurants": meta.get("restaurants") or [],
            "safetyFlags": meta.get("safety_flags") or [],
            "toolCalls": meta.get("tool_calls") or [],
            "trace": meta.get("trace") or None,
            "llmMode": meta.get("llm_mode"),
            "capability": meta.get("capability"),
            "riskLevel": meta.get("risk_level"),
            "sources": meta.get("sources") or [],
            "groupSummary": meta.get("group_summary"),
            "activeContext": meta.get("active_context") or {},
        })

    return {
        "id": conv.id,
        "title": conv.title,
        "created_at": _to_utc(conv.created_at).isoformat(),
        "last_message_at": _to_utc(conv.last_message_at).isoformat(),
        "messages": messages,
        "reactions": {fb.message_id: fb.reaction for fb in fb_rows},
    }


@router.delete("/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete ONLY the specified conversation and its messages/reactions (owner-verified)."""
    conv = db.get(Conversation, conversation_id)
    if not conv or conv.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    agent_instance.clear_session(db, current_user.id, conversation_id)
    return {"ok": True, "deleted_id": conversation_id}


@router.get("/history/{session_id}")
def get_chat_history(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(ConversationTurn)
        .where(ConversationTurn.session_id == session_id, ConversationTurn.user_id == current_user.id)
        .order_by(ConversationTurn.created_at.asc(), ConversationTurn.role.desc(), ConversationTurn.id.asc())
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
