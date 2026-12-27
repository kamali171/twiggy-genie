"""Regression tests for chat persistence, New Chat isolation, user scoping, and intent routing (Part C)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from ai_agent.agent import agent_instance
from backend.database import session_scope
from backend.models import Conversation, ConversationTurn

_MOCK_LLM_DISABLED = {
    "ok": False,
    "content": None,
    "provider": None,
    "model": None,
    "llm_invoked": False,
    "fallback_used": True,
    "fallback_reason": "disabled_for_deterministic_test",
    "attempts": [],
    "error": "disabled_for_deterministic_test",
}


def _mock_stream_disabled(*_args, **_kwargs):
    yield ("final", dict(_MOCK_LLM_DISABLED))


@pytest.fixture(autouse=True)
def _deterministic_llm(monkeypatch):
    monkeypatch.setattr("ai_agent.graph.invoke_llm_with_failover", lambda *_a, **_kw: dict(_MOCK_LLM_DISABLED))
    if hasattr(__import__("ai_agent.graph", fromlist=["stream_llm_with_failover"]), "stream_llm_with_failover"):
        monkeypatch.setattr("ai_agent.graph.stream_llm_with_failover", _mock_stream_disabled)


def _register(client: TestClient, label: str, diet: str = "veg", city: str = "Bengaluru"):
    email = f"persist_{label}_{uuid.uuid4().hex[:8]}@example.com"
    password = "PersistPassword!123"
    r = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "name": f"Persist {label}",
            "password": password,
            "city": city,
            "address": f"Main Rd, {city}",
            "diet": diet,
            "allergens": [],
            "default_budget": 1000.0,
        },
    )
    assert r.status_code == 201, r.text
    data = r.json()
    return {
        "email": email,
        "password": password,
        "user": data["user"],
        "token": data["token"],
        "headers": {"X-User-Token": data["token"]},
    }


def _parse_sse_events(body: str) -> list[dict]:
    events = []
    for block in body.split("\n\n"):
        line = block.strip()
        if line.startswith("data:"):
            events.append(json.loads(line[5:].strip()))
    return events


def test_refresh_preserves_messages_and_strict_order_including_tied_timestamps(client: TestClient):
    u = _register(client, "refresh")
    create = client.post("/api/agent/conversations", headers=u["headers"])
    assert create.status_code == 201
    sid = create.json()["id"]

    r1 = client.post("/api/agent/chat", headers=u["headers"], json={"session_id": sid, "message": "Show veg dishes under ₹300"})
    assert r1.status_code == 200
    r2 = client.post("/api/agent/chat", headers=u["headers"], json={"session_id": sid, "message": "how to create a group"})
    assert r2.status_code == 200

    # Simulate pre-existing legacy rows that share the exact same timestamp
    tied_ts = datetime(2026, 1, 15, 10, 0, 0, tzinfo=timezone.utc)
    with session_scope() as db:
        db.add(
            Conversation(
                id="sess_tied_legacy",
                user_id=u["user"]["id"],
                title="Legacy Tied",
                created_at=tied_ts,
                updated_at=tied_ts,
                last_message_at=tied_ts,
            )
        )
        # Deliberately give assistant UUID that sorts lexicographically BEFORE user UUID
        db.add_all([
            ConversationTurn(
                id="00000000-0000-0000-0000-000000000001",
                session_id="sess_tied_legacy",
                user_id=u["user"]["id"],
                role="assistant",
                content="Legacy assistant reply",
                metadata_json="{}",
                created_at=tied_ts,
            ),
            ConversationTurn(
                id="ffffffff-ffff-ffff-ffff-ffffffffffff",
                session_id="sess_tied_legacy",
                user_id=u["user"]["id"],
                role="user",
                content="Legacy user question",
                metadata_json="{}",
                created_at=tied_ts,
            ),
        ])
        db.commit()

    # Reload active conversation (browser refresh path)
    detail = client.get(f"/api/agent/conversations/{sid}", headers=u["headers"])
    assert detail.status_code == 200
    msgs = detail.json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
    assert msgs[0]["text"] == "Show veg dishes under ₹300"
    assert msgs[2]["text"] == "how to create a group"
    assert "llmMode" in msgs[1]
    assert "capability" in msgs[1]
    assert isinstance(msgs[3].get("sources"), list)
    assert len(msgs[3]["sources"]) >= 1

    # Reload legacy tied-timestamp conversation -> user MUST still precede assistant
    legacy = client.get("/api/agent/conversations/sess_tied_legacy", headers=u["headers"])
    assert legacy.status_code == 200
    lmsgs = legacy.json()["messages"]
    assert [m["role"] for m in lmsgs] == ["user", "assistant"]
    assert lmsgs[0]["text"] == "Legacy user question"
    assert lmsgs[1]["text"] == "Legacy assistant reply"


def test_logout_login_persists_history_and_new_chat_lifecycle(client: TestClient):
    u = _register(client, "lifecycle")
    c1 = client.post("/api/agent/conversations", headers=u["headers"]).json()
    sid1 = c1["id"]

    r1 = client.post("/api/agent/chat", headers=u["headers"], json={"session_id": sid1, "message": "what this repeat food option"})
    assert r1.status_code == 200

    # Logout and log back in -> fresh token
    lo = client.post("/api/auth/logout", headers=u["headers"])
    assert lo.status_code == 200
    li = client.post("/api/auth/login", json={"email": u["email"], "password": u["password"]})
    assert li.status_code == 200
    fresh_headers = {"X-User-Token": li.json()["token"]}

    listing = client.get("/api/agent/conversations?limit=20", headers=fresh_headers)
    assert listing.status_code == 200
    items = listing.json()["conversations"]
    assert any(item["id"] == sid1 and item["title"] != "New Chat" for item in items)

    # Scenario 3: open previous chat
    opened = client.get(f"/api/agent/conversations/{sid1}", headers=fresh_headers)
    assert opened.status_code == 200
    assert opened.json()["messages"][0]["text"] == "what this repeat food option"

    # Scenario 4: New Chat creates fresh empty conversation with unique ID
    c2 = client.post("/api/agent/conversations", headers=fresh_headers).json()
    sid2 = c2["id"]
    assert sid2 != sid1
    empty = client.get(f"/api/agent/conversations/{sid2}", headers=fresh_headers)
    assert empty.status_code == 200
    assert empty.json()["messages"] == []

    # Scenario 5: send message in New Chat -> belongs strictly to sid2
    r2 = client.post("/api/agent/chat", headers=fresh_headers, json={"session_id": sid2, "message": "show me cheap veg foods"})
    assert r2.status_code == 200
    assert r2.json()["session_id"] == sid2

    # Scenario 6: switch between two old chats -> no message mixing
    d1 = client.get(f"/api/agent/conversations/{sid1}", headers=fresh_headers).json()["messages"]
    d2 = client.get(f"/api/agent/conversations/{sid2}", headers=fresh_headers).json()["messages"]
    assert len(d1) == 2 and d1[0]["text"] == "what this repeat food option"
    assert len(d2) == 2 and d2[0]["text"] == "show me cheap veg foods"

    # Owner delete works; deleted chat returns 404
    deleted = client.delete(f"/api/agent/conversations/{sid1}", headers=fresh_headers)
    assert deleted.status_code == 200
    assert client.get(f"/api/agent/conversations/{sid1}", headers=fresh_headers).status_code == 404
    assert client.get(f"/api/agent/conversations/{sid2}", headers=fresh_headers).status_code == 200


def test_cross_user_isolation(client: TestClient):
    ua = _register(client, "usera")
    ub = _register(client, "userb")
    sid_a = client.post("/api/agent/conversations", headers=ua["headers"]).json()["id"]
    r = client.post("/api/agent/chat", headers=ua["headers"], json={"session_id": sid_a, "message": "how to create a group"})
    assert r.status_code == 200

    # User B cannot list, read, delete, chat, or stream into User A's conversation
    list_b = client.get("/api/agent/conversations?limit=50", headers=ub["headers"]).json()["conversations"]
    assert all(c["id"] != sid_a for c in list_b)
    assert client.get(f"/api/agent/conversations/{sid_a}", headers=ub["headers"]).status_code == 404
    assert client.delete(f"/api/agent/conversations/{sid_a}", headers=ub["headers"]).status_code == 404
    assert client.post("/api/agent/chat", headers=ub["headers"], json={"session_id": sid_a, "message": "hijack"}).status_code == 403
    assert client.post("/api/agent/chat/stream", headers=ub["headers"], json={"session_id": sid_a, "message": "hijack"}).status_code == 403

    # Direct Python call into agent_instance._persist_turn also enforces ownership
    with session_scope() as db:
        with pytest.raises(PermissionError):
            agent_instance._persist_turn(db, sid_a, ub["user"]["id"], "direct hijack", {"reply": "x"})


def test_new_chat_does_not_leak_old_filters(client: TestClient):
    u = _register(client, "noleak", diet="nonveg", city="Bengaluru")
    sid1 = client.post("/api/agent/conversations", headers=u["headers"]).json()["id"]
    r1 = client.post(
        "/api/agent/chat",
        headers=u["headers"],
        json={"session_id": sid1, "message": "show veg food under ₹300 in Salem"},
    )
    assert r1.status_code == 200

    # New Chat must start completely clean (no inherited veg / ₹300 / Salem filter)
    sid2 = client.post("/api/agent/conversations", headers=u["headers"]).json()["id"]
    r2 = client.post(
        "/api/agent/chat",
        headers=u["headers"],
        json={"session_id": sid2, "message": "how to create a group"},
    )
    assert r2.status_code == 200
    ctx2 = r2.json().get("active_context") or {}
    assert ctx2.get("budget") != 300
    assert (ctx2.get("location") or "").lower() != "salem"
    assert ctx2.get("active_diet") != "veg"


def test_streaming_session_id_and_client_message_id_dedup(client: TestClient):
    u = _register(client, "streamdedup")
    sid = client.post("/api/agent/conversations", headers=u["headers"]).json()["id"]
    cmid = f"cm_{uuid.uuid4().hex}"

    sr = client.post(
        "/api/agent/chat/stream",
        headers=u["headers"],
        json={"session_id": sid, "message": "what this repeat food option", "client_message_id": cmid},
    )
    assert sr.status_code == 200
    events = _parse_sse_events(sr.text)
    status_events = [e for e in events if e.get("type") == "status"]
    final_events = [e for e in events if e.get("type") == "final"]
    assert status_events and status_events[0].get("session_id") == sid
    assert len(final_events) == 1
    first_msg_id = final_events[0]["data"]["message_id"]

    # Retry with the exact same client_message_id -> zero duplicate turns created
    dup = client.post(
        "/api/agent/chat",
        headers=u["headers"],
        json={"session_id": sid, "message": "what this repeat food option", "client_message_id": cmid},
    )
    assert dup.status_code == 200
    assert dup.json()["message_id"] == first_msg_id

    msgs = client.get(f"/api/agent/conversations/{sid}", headers=u["headers"]).json()["messages"]
    assert len(msgs) == 2
    assert [m["role"] for m in msgs] == ["user", "assistant"]


def test_part_a_multilingual_override_price_and_group_intents(client: TestClient):
    u = _register(client, "intents", diet="nonveg", city="Bengaluru")

    # Scenario 10: Tamil & Tanglish routing
    r_tg = client.post("/api/agent/chat", headers=u["headers"], json={"message": "naan group create panna mudiyuma"})
    assert r_tg.status_code == 200
    assert r_tg.json()["intent"] == "website_help"
    assert "group food share" in r_tg.json()["reply"].lower()

    r_ta = client.post("/api/agent/chat", headers=u["headers"], json={"message": "குழு உணவு பகிர்வு எப்படி வேலை செய்யும்?"})
    assert r_ta.status_code == 200
    assert r_ta.json()["intent"] == "website_qa"
    assert len(r_ta.json().get("sources") or []) >= 1

    # Scenario 11: Explicit veg overrides saved nonveg preference
    r_veg = client.post("/api/agent/chat", headers=u["headers"], json={"message": "show me veg food"})
    assert r_veg.status_code == 200
    veg_recs = r_veg.json().get("recommendations") or []
    assert len(veg_recs) >= 1
    assert all(d["veg_type"] == "veg" for d in veg_recs)

    # Scenario 12: Price filters strictly enforced on returned dishes
    r_under = client.post("/api/agent/chat", headers=u["headers"], json={"message": "show food under ₹500"})
    assert r_under.status_code == 200
    under_recs = r_under.json().get("recommendations") or []
    assert len(under_recs) >= 1
    assert all(float(d["price"]) <= 500.0 for d in under_recs)

    r_btw = client.post("/api/agent/chat", headers=u["headers"], json={"message": "Show food between ₹100 and ₹300."})
    assert r_btw.status_code == 200
    btw_recs = r_btw.json().get("recommendations") or []
    assert len(btw_recs) >= 1
    assert all(100.0 <= float(d["price"]) <= 300.0 for d in btw_recs)

    # Scenario 13: Group instructions vs creation action vs listing existing groups
    r_how = client.post("/api/agent/chat", headers=u["headers"], json={"message": "how to create a group"})
    assert r_how.status_code == 200
    assert r_how.json()["intent"] == "website_help"

    r_create = client.post("/api/agent/chat", headers=u["headers"], json={"message": "create a group"})
    assert r_create.status_code == 200
    assert r_create.json()["intent"] == "create_group_prompt"

    r_list = client.post("/api/agent/chat", headers=u["headers"], json={"message": "show existing groups"})
    assert r_list.status_code == 200
    assert r_list.json()["intent"] == "list_my_groups"
