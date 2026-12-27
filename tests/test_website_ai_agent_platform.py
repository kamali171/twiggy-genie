"""Comprehensive tests for the Twiggy Genie Intelligent Website AI Agent platform.

Covers Phases 1–14:
- Phase 1: Complete Website Knowledge Registry (`MODULE_CATALOG` 9 required fields)
- Phase 2: Hybrid RAG with Neon PostgreSQL pgvector (seed, chunk, version, retrieve, unanswered log)
- Phase 4: Specialized 5-capability router
- Phase 5: Centralized Typed Tool Registry (auth, risk tier, confirmation enforcement, timeout)
- Phase 6–7: Action safety (cancel confirmation), strict admin 403 isolation
- Phase 8: Ordinal group memory ("Show my active groups." -> "How many people joined the first one?")
- Phase 9–10: Source citations & progressive streaming status events
- Phase 11–12: Admin Knowledge CRUD + AI Evaluation suite metrics
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from ai_agent.agent import agent_instance
from ai_agent.capabilities import CAPABILITY_PROFILES, resolve_capability
from ai_agent.evaluator import run_ai_evaluation
from ai_agent.knowledge_base import (
    get_knowledge_status,
    log_unanswered_question,
    search_website_knowledge,
    seed_and_reindex_knowledge,
    upsert_knowledge_document,
)
from ai_agent.tool_registry import TYPED_TOOLS, execute_typed_tool, list_public_tool_catalog
from ai_agent.website_registry import MODULE_CATALOG
from backend.database import session_scope
from backend.models import Dish, Order, Restaurant
from backend.services import auth_service, commerce_service, group_service


def _mk_user(db, label: str, email: str | None = None):
    em = email or f"plat-{label}-{uuid.uuid4().hex[:8]}@test.local"
    return auth_service.register_user(
        db=db,
        name=f"Plat {label.title()}",
        email=em,
        password="TestPassword!123",
        city="Bengaluru",
        diet="veg",
        default_budget=600.0,
    )


def test_phase1_module_catalog_complete_metadata():
    required_keys = {
        "module_name", "purpose", "available_features", "access_path",
        "required_auth", "available_operations", "api_endpoints",
        "common_questions", "known_limitations",
    }
    assert len(MODULE_CATALOG) >= 9
    for mod_key, mod in MODULE_CATALOG.items():
        missing = required_keys - set(mod.keys())
        assert not missing, f"Module {mod_key} missing keys: {missing}"


def test_phase4_5_capabilities_and_typed_tool_registry():
    assert set(CAPABILITY_PROFILES.keys()) == {
        "website_support", "restaurant_food", "group_food_share", "cart_order", "user_analytics"
    }
    assert resolve_capability("count_my_groups").name == "group_food_share"
    assert resolve_capability("website_help").name == "website_support"
    assert resolve_capability("view_cart").name == "cart_order"
    assert resolve_capability("get_spending").name == "user_analytics"
    assert resolve_capability("price_range_search").name == "restaurant_food"

    catalog = list_public_tool_catalog()
    assert len(catalog) >= 25
    # Unauthenticated call MUST fail with 401
    unauth = execute_typed_tool("get_cart", authenticated_user_id=None)
    assert unauth["ok"] is False and unauth.get("status_code") == 401
    # High-risk write MUST require explicit confirmation
    hi_risk = execute_typed_tool("cancel_order", authenticated_user_id="u_test", confirmed=False, order_id="ORD-1")
    assert hi_risk["ok"] is False and hi_risk.get("requires_confirmation") is True
    assert TYPED_TOOLS["place_order"].risk_level == "HIGH_RISK_WRITE"
    assert TYPED_TOOLS["add_to_cart"].risk_level == "LOW_RISK_WRITE"
    assert TYPED_TOOLS["search_dishes"].risk_level == "READ"


def test_phase2_rag_pgvector_versioning_and_citations():
    with session_scope() as db:
        idx = seed_and_reindex_knowledge(db, force_update=False, updated_by="test_suite")
        assert idx["total_documents"] >= 11
        assert idx["total_chunks"] >= 20
        status = get_knowledge_status(db)
        if db.bind and db.bind.dialect.name == "postgresql":
            assert status["pgvector_active"] is True, "Expected pgvector active on Neon PostgreSQL!"

        hits_grp = search_website_knowledge(db, "How does Group Food Share invite code hashing work?", top_k=3)
        assert len(hits_grp) >= 1
        assert hits_grp[0]["module_name"] == "group_food_share"

        hits_ta = search_website_knowledge(db, "en group la yaru irukanga", top_k=3)
        assert any(h["module_name"] == "group_food_share" for h in hits_ta)

        # Versioning test
        slug = f"test-policy-{uuid.uuid4().hex[:6]}"
        d1 = upsert_knowledge_document(
            db, slug=slug, category="faqs", module_name="overview",
            title="Test Policy", content="## Rule\nTemporary test policy version one.", updated_by="admin@test.local",
        )
        assert d1["version"] == 1
        d2 = upsert_knowledge_document(
            db, doc_id=d1["id"], slug=slug, category="faqs", module_name="overview",
            title="Test Policy", content="## Rule\nTemporary test policy version two updated.", updated_by="admin@test.local",
        )
        assert d2["version"] == 2

        log_unanswered_question(db, "Do you offer helicopter delivery?", intent="website_qa", reason="unsupported")


def test_phase6_8_9_10_ordinal_memory_cancel_confirm_and_sources():
    with session_scope() as db:
        host, _ = _mk_user(db, "ord")
        rest = db.query(Restaurant).filter(Restaurant.is_open.is_(True)).order_by(Restaurant.id.asc()).first()
        dish = db.query(Dish).filter(Dish.restaurant_id == rest.id, Dish.veg_type == "veg").first()
        g1 = group_service.create_group(db, host, "Alpha Group", rest.id, datetime.now(timezone.utc) + timedelta(hours=3))
        group_service.create_group(db, host, "Beta Group", rest.id, datetime.now(timezone.utc) + timedelta(hours=4))

        sid = f"ord_{uuid.uuid4().hex[:8]}"
        r1 = agent_instance.chat(db, host, "Show my active groups.", session_id=sid, force_provider="none")
        assert r1["intent"] == "list_active_groups"
        assert r1["group_summary"] is not None
        assert r1["capability"] == "group_food_share"

        # Ordinal follow-up: "How many people joined the first one?"
        r2 = agent_instance.chat(db, host, "How many people joined the first one?", session_id=sid, force_provider="none")
        assert r2["intent"] == "list_group_members"
        assert "1 member" in r2["reply"]
        assert g1["name"] in r2["reply"] or "Beta Group" in r2["reply"]

        # RAG source citations on help question
        r_help = agent_instance.chat(db, host, "How do I change my password?", session_id=f"h_{uuid.uuid4().hex[:6]}", force_provider="none")
        assert r_help["capability"] == "website_support"
        assert len(r_help["sources"]) >= 1

        # Cancel order MUST require explicit confirmation first
        commerce_service.manage_cart(db, host, action="add", dish_id=dish.id, quantity=1)
        prev = commerce_service.preview_order(db, host)
        ord_res = commerce_service.place_order(db, host, confirmed=True, confirmation_token=prev["confirmation_id"], high_value_confirmed=True)
        oid = ord_res["id"]

        r_cancel_req = agent_instance.chat(db, host, f"Cancel order {oid}", session_id=f"c_{uuid.uuid4().hex[:6]}", force_provider="none")
        assert r_cancel_req["requires_confirmation"] is True
        assert r_cancel_req["risk_level"] == "HIGH_RISK_WRITE"
        assert "confirm cancel" in r_cancel_req["reply"].lower()
        # Verify order is STILL NOT cancelled!
        db.expire_all()
        assert db.get(Order, oid).status != "CANCELLED"

        # Explicit confirmation executes cancellation
        r_cancel_ok = agent_instance.chat(db, host, f"Yes, confirm cancel {oid}", session_id=f"c2_{uuid.uuid4().hex[:6]}", force_provider="none")
        assert "CANCELLED" in r_cancel_ok["reply"]

        # Streaming status events check
        events = list(agent_instance.stream_chat(db, host, "How do I change my password?", session_id=f"st_{uuid.uuid4().hex[:6]}", force_provider="none"))
        stages = [e.get("stage") for e in events if e.get("type") == "status"]
        assert "intent" in stages
        assert "knowledge_retrieval" in stages
        assert events[-1]["type"] == "final"
        assert len(events[-1]["data"]["sources"]) >= 1


def test_phase11_admin_security_and_capabilities_endpoint(client: TestClient):
    with session_scope() as db:
        _, user_tok = _mk_user(db, "normal")
        admin_email = f"admin-{uuid.uuid4().hex[:6]}@test.local"
        _, admin_tok = _mk_user(db, "admin", email=admin_email)

    old_admins = os.environ.get("ADMIN_EMAILS")
    os.environ["ADMIN_EMAILS"] = admin_email
    try:
        # Public capabilities endpoint works
        cap_res = client.get("/api/agent/capabilities")
        assert cap_res.status_code == 200
        assert len(cap_res.json()["capabilities"]) == 5
        assert len(cap_res.json()["tools"]) >= 25

        # Ordinary user MUST receive 403 on admin endpoints!
        assert client.get("/api/admin/ai/knowledge/status", headers={"X-User-Token": user_tok}).status_code == 403
        assert client.post("/api/admin/ai/knowledge/reindex", headers={"X-User-Token": user_tok}).status_code == 403
        assert client.post("/api/admin/ai/eval/run", headers={"X-User-Token": user_tok}).status_code == 403

        # Admin succeeds
        st_res = client.get("/api/admin/ai/knowledge/status", headers={"X-User-Token": admin_tok})
        assert st_res.status_code == 200
        assert st_res.json()["total_documents"] >= 11

        test_rag = client.post(
            "/api/admin/ai/knowledge/test",
            headers={"X-User-Token": admin_tok},
            json={"query": "GST delivery fee threshold"},
        )
        assert test_rag.status_code == 200
        assert test_rag.json()["count"] >= 1
    finally:
        if old_admins is None:
            os.environ.pop("ADMIN_EMAILS", None)
        else:
            os.environ["ADMIN_EMAILS"] = old_admins


def test_phase12_ai_evaluation_suite_metrics():
    with session_scope() as db:
        report = run_ai_evaluation(db, run_by="pytest", persist=True, force_provider="none")
        assert report["total_cases"] >= 15
        assert report["intent_accuracy"] >= 85.0, report
        assert report["tool_accuracy"] >= 85.0, report
        assert report["retrieval_relevance"] >= 90.0, report
        assert report["hallucination_rate"] == 0.0, report
