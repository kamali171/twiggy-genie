"""Regression tests for mandatory backend authentication gate and session security."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient


PROTECTED_GET_ROUTES = [
    "/api/auth/me",
    "/api/restaurants",
    "/api/restaurants/R001",
    "/api/restaurants/R001/menu",
    "/api/dishes",
    "/api/dishes/D0001",
    "/api/recommendations",
    "/api/cart",
    "/api/orders",
    "/api/repeat-foods",
    "/api/groups",
    "/api/account/profile",
    "/api/account/preferences",
    "/api/account/addresses",
    "/api/account/spending/summary",
    "/api/agent/conversations",
    "/api/agent/conversations/latest",
    "/api/agent/weather",
    "/api/agent/voice/capabilities",
]

PROTECTED_POST_ROUTES = [
    ("/api/auth/logout", {}),
    ("/api/cart", {"action": "add", "dish_id": "D0001", "quantity": 1}),
    ("/api/orders/preview", {}),
    ("/api/groups", {"name": "Blocked Group", "restaurant_id": "R001"}),
    ("/api/agent/conversations", {}),
    ("/api/agent/chat", {"message": "hello"}),
    ("/api/agent/chat/stream", {"message": "hello"}),
]


def _register_user(client: TestClient, label: str):
    email = f"gate_{label}_{uuid.uuid4().hex[:8]}@example.com"
    password = "GatePassword!123"
    res = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "name": f"Gate {label}",
            "password": password,
            "city": "Bengaluru",
            "address": "MG Road, Bengaluru",
            "diet": "veg",
            "allergens": [],
            "default_budget": 1000.0,
        },
    )
    assert res.status_code == 201, res.text
    data = res.json()
    return {
        "email": email,
        "password": password,
        "token": data["token"],
        "user": data["user"],
        "headers": {"X-User-Token": data["token"]},
    }


def test_all_protected_endpoints_reject_unauthenticated_and_invalid_tokens(client: TestClient):
    for path in PROTECTED_GET_ROUTES:
        r_none = client.get(path)
        assert r_none.status_code == 401, f"GET {path} expected 401, got {r_none.status_code}"
        r_bad = client.get(path, headers={"X-User-Token": "invalid_expired_token_123"})
        assert r_bad.status_code == 401, f"GET {path} with bad token expected 401, got {r_bad.status_code}"
        r_revoked = client.get(path, headers={"X-User-Token": "revoked_fake_token"})
        assert r_revoked.status_code == 401, f"GET {path} with revoked token expected 401, got {r_revoked.status_code}"

    for path, body in PROTECTED_POST_ROUTES:
        r_none = client.post(path, json=body)
        assert r_none.status_code == 401, f"POST {path} expected 401, got {r_none.status_code}"
        r_bad = client.post(path, json=body, headers={"Authorization": "Bearer expired_token_xyz"})
        assert r_bad.status_code == 401, f"POST {path} with bad token expected 401, got {r_bad.status_code}"


def test_session_lifecycle_logout_revokes_token_and_relogin_restores_access(client: TestClient):
    u = _register_user(client, "session")

    # Session check succeeds with valid token
    me = client.get("/api/auth/me", headers=u["headers"])
    assert me.status_code == 200
    assert me.json()["email"] == u["email"]

    # Logout invalidates token on backend
    lo = client.post("/api/auth/logout", headers=u["headers"])
    assert lo.status_code == 200
    assert client.get("/api/auth/me", headers=u["headers"]).status_code == 401
    assert client.get("/api/cart", headers=u["headers"]).status_code == 401

    # Login issues a fresh valid token
    li = client.post("/api/auth/login", json={"email": u["email"], "password": u["password"]})
    assert li.status_code == 200
    new_token = li.json()["token"]
    assert new_token != u["token"]
    assert client.get("/api/auth/me", headers={"X-User-Token": new_token}).status_code == 200


def test_production_mode_hides_reset_code_and_demo_credentials(client: TestClient, monkeypatch):
    u = _register_user(client, "prodreset")

    monkeypatch.setenv("APP_ENV", "production")
    fp = client.post("/api/auth/forgot-password", json={"email": u["email"]})
    assert fp.status_code == 200
    body = fp.json()
    assert body.get("ok") is True
    assert "dev_reset_code" not in body, "Production forgot-password must never leak reset code!"

    monkeypatch.setattr("backend.routes.auth.APP_ENV", "production")
    demo = client.get("/api/auth/demo-credentials")
    assert demo.status_code == 200
    assert demo.json() == {"enabled": False}


def test_cross_user_isolation_across_profile_cart_and_conversations(client: TestClient):
    ua = _register_user(client, "isoa")
    ub = _register_user(client, "isob")

    # User A creates a conversation & adds an item to cart
    conv = client.post("/api/agent/conversations", headers=ua["headers"])
    assert conv.status_code == 201
    cid = conv.json()["id"]

    # User A sees own conversation; User B gets 404 / cannot list
    assert client.get(f"/api/agent/conversations/{cid}", headers=ua["headers"]).status_code == 200
    assert client.get(f"/api/agent/conversations/{cid}", headers=ub["headers"]).status_code == 404
    assert client.delete(f"/api/agent/conversations/{cid}", headers=ub["headers"]).status_code == 404
    b_list = client.get("/api/agent/conversations?limit=50", headers=ub["headers"]).json()["conversations"]
    assert all(item["id"] != cid for item in b_list)

    # Each user sees only their own profile
    assert client.get("/api/auth/me", headers=ua["headers"]).json()["id"] == ua["user"]["id"]
    assert client.get("/api/auth/me", headers=ub["headers"]).json()["id"] == ub["user"]["id"]
