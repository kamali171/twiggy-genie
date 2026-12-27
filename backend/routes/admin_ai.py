"""Admin Knowledge Management & AI Quality Dashboard API (Phases 11 & 12).

Protected strictly by administrator identity:
- Authenticated user email in `ADMIN_EMAILS` env var (comma-separated), OR
- Matching `X-Admin-Key` header against `ADMIN_API_KEY` env var.
Ordinary authenticated users receive HTTP 403 and can NEVER mutate the knowledge base.
"""

from __future__ import annotations

import hmac
import json
import os
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai_agent.evaluator import run_ai_evaluation
from ai_agent.knowledge_base import (
    ensure_knowledge_seeded,
    get_knowledge_status,
    search_website_knowledge,
    seed_and_reindex_knowledge,
    upsert_knowledge_document,
)
from backend.database import get_db
from backend.models import AIEvalRun, AIUnansweredQuestion, KnowledgeChunk, KnowledgeDocument, User
from backend.services.auth_service import get_current_user, is_demo_account

router = APIRouter(prefix="/api/admin/ai", tags=["Admin AI & Knowledge"])


def _get_admin_emails() -> set[str]:
    raw = os.getenv("ADMIN_EMAILS", "")
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


def require_admin(
    current_user: User = Depends(get_current_user),
    x_admin_key: str | None = Header(default=None),
) -> User:
    if is_demo_account(current_user):
        raise HTTPException(
            status_code=403,
            detail="Administrator access is disabled for the shared demo account.",
        )
    configured_key = (os.getenv("ADMIN_API_KEY") or "").strip()
    if configured_key and x_admin_key and hmac.compare_digest(x_admin_key.strip(), configured_key):
        return current_user
    admin_emails = _get_admin_emails()
    if current_user.email and current_user.email.strip().lower() in admin_emails:
        return current_user
    raise HTTPException(
        status_code=403,
        detail="Administrator authorization required to manage AI knowledge or evaluations.",
    )


class KnowledgeDocIn(BaseModel):
    slug: str | None = Field(default=None, max_length=120)
    category: str = Field(default="feature_docs", min_length=2, max_length=60)
    module_name: str = Field(default="overview", min_length=2, max_length=80)
    title: str = Field(..., min_length=3, max_length=200)
    content: str = Field(..., min_length=10)
    source_ref: str = Field(default="Admin Knowledge Console", max_length=200)
    status: str = Field(default="published", pattern="^(published|draft)$")


class KnowledgeTestIn(BaseModel):
    query: str = Field(..., min_length=2, max_length=500)
    top_k: int = Field(default=4, ge=1, le=10)
    module_hint: str | None = None


@router.get("/knowledge/status")
def knowledge_status(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ensure_knowledge_seeded(db)
    return get_knowledge_status(db)


@router.get("/knowledge/documents")
def list_knowledge_documents(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ensure_knowledge_seeded(db)
    docs = db.scalars(select(KnowledgeDocument).order_by(KnowledgeDocument.module_name.asc(), KnowledgeDocument.title.asc())).all()
    counts = dict(
        db.execute(
            select(KnowledgeChunk.document_id, func.count(KnowledgeChunk.id)).group_by(KnowledgeChunk.document_id)
        ).all()
    )
    return {
        "count": len(docs),
        "documents": [
            {
                "id": d.id,
                "slug": d.slug,
                "category": d.category,
                "module_name": d.module_name,
                "title": d.title,
                "content": d.content,
                "source_ref": d.source_ref,
                "version": d.version,
                "status": d.status,
                "chunk_count": int(counts.get(d.id, 0)),
                "updated_by": d.updated_by,
                "updated_at": d.updated_at.isoformat() if d.updated_at else None,
            }
            for d in docs
        ],
    }


@router.post("/knowledge/documents", status_code=201)
def create_knowledge_document(
    payload: KnowledgeDocIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return upsert_knowledge_document(
        db,
        slug=payload.slug,
        category=payload.category,
        module_name=payload.module_name,
        title=payload.title,
        content=payload.content,
        source_ref=payload.source_ref,
        status=payload.status,
        updated_by=admin.email,
    )


@router.put("/knowledge/documents/{doc_id}")
def update_knowledge_document(
    doc_id: str,
    payload: KnowledgeDocIn,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if not db.get(KnowledgeDocument, doc_id):
        raise HTTPException(status_code=404, detail="Knowledge document not found.")
    return upsert_knowledge_document(
        db,
        doc_id=doc_id,
        slug=payload.slug,
        category=payload.category,
        module_name=payload.module_name,
        title=payload.title,
        content=payload.content,
        source_ref=payload.source_ref,
        status=payload.status,
        updated_by=admin.email,
    )


@router.post("/knowledge/reindex")
def reindex_knowledge(
    force_update: bool = Query(default=False),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return seed_and_reindex_knowledge(db, force_update=force_update, updated_by=admin.email)


@router.post("/knowledge/test")
def test_knowledge_retrieval(
    payload: KnowledgeTestIn,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    hits = search_website_knowledge(db, query=payload.query, top_k=payload.top_k, module_hint=payload.module_hint)
    return {"query": payload.query, "count": len(hits), "sources": hits}


@router.get("/unanswered")
def list_unanswered_questions(
    status: str = Query(default="open", pattern="^(open|resolved|all)$"),
    limit: int = Query(default=50, ge=1, le=200),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(AIUnansweredQuestion).order_by(AIUnansweredQuestion.created_at.desc()).limit(limit)
    if status != "all":
        stmt = stmt.where(AIUnansweredQuestion.status == status)
    rows = db.scalars(stmt).all()
    return {
        "count": len(rows),
        "questions": [
            {
                "id": q.id,
                "question": q.question,
                "detected_language": q.detected_language,
                "intent": q.intent,
                "reason": q.reason,
                "status": q.status,
                "created_at": q.created_at.isoformat() if q.created_at else None,
            }
            for q in rows
        ],
    }


@router.post("/unanswered/{question_id}/resolve")
def resolve_unanswered_question(
    question_id: str,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    row = db.get(AIUnansweredQuestion, question_id)
    if not row:
        raise HTTPException(status_code=404, detail="Unanswered question not found.")
    row.status = "resolved"
    db.commit()
    return {"ok": True, "id": row.id, "status": row.status}


@router.get("/eval/runs")
def list_eval_runs(
    limit: int = Query(default=15, ge=1, le=50),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rows = db.scalars(select(AIEvalRun).order_by(AIEvalRun.created_at.desc()).limit(limit)).all()
    return {
        "count": len(rows),
        "runs": [
            {
                "id": r.id,
                "run_by": r.run_by,
                "total_cases": r.total_cases,
                "passed_cases": r.passed_cases,
                "intent_accuracy": r.intent_accuracy,
                "retrieval_relevance": r.retrieval_relevance,
                "tool_accuracy": r.tool_accuracy,
                "answer_correctness": r.answer_correctness,
                "hallucination_rate": r.hallucination_rate,
                "avg_ttft_ms": r.avg_ttft_ms,
                "avg_total_ms": r.avg_total_ms,
                "avg_tool_ms": r.avg_tool_ms,
                "results": json.loads(r.results_json or "[]"),
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.post("/eval/run")
def trigger_eval_run(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return run_ai_evaluation(db, run_by=admin.email, persist=True, force_provider="none")
