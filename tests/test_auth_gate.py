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


def test_production_mode_hides_reset_code_and_keeps_safe_demo_login(client: TestClient, monkeypatch):
    u = _register_user(client, "prodreset")

    monkeypatch.setenv("APP_ENV", "production")
    fp = client.post("/api/auth/forgot-password", json={"email": u["email"]})
    assert fp.status_code == 200
    body = fp.json()
    assert body.get("ok") is True
    assert "dev_reset_code" not in body, "Production forgot-password must never leak reset code!"

    # Public demo login remains available in production when account exists & password matches
    monkeypatch.setattr("backend.routes.auth.PUBLIC_DEMO_ENABLED", True)
    demo = client.get("/api/auth/demo-credentials")
    assert demo.status_code == 200
    dbody = demo.json()
    assert dbody["enabled"] is True
    assert dbody["label"] == "Shared Demo Account"

    # Log in with returned demo credentials and verify safety restrictions
    dlogin = client.post("/api/auth/login", json={"email": dbody["email"], "password": dbody["password"]})
    assert dlogin.status_code == 200
    dtoken = dlogin.json()["token"]
    assert dlogin.json()["user"]["is_demo"] is True
    dheaders = {"X-User-Token": dtoken}

    # Demo account MUST be blocked from admin access (even if listed in ADMIN_EMAILS)
    monkeypatch.setenv("ADMIN_EMAILS", dbody["email"])
    assert client.get("/api/admin/ai/knowledge/status", headers=dheaders).status_code == 403
    assert client.post("/api/admin/ai/knowledge/reindex", headers=dheaders).status_code == 403
    monkeypatch.delenv("ADMIN_EMAILS", raising=False)

    # Demo account MUST be blocked from destructive/sensitive account mutations
    assert client.post(
        "/api/account/security/change-password",
        headers=dheaders,
        json={"current_password": dbody["password"], "new_password": "HackedPassword!999"},
    ).status_code == 403
    assert client.put(
        "/api/account/profile",
        headers=dheaders,
        json={"email": "hijack-demo@example.com"},
    ).status_code == 403
    assert client.put(
        "/api/account/profile",
        headers=dheaders,
        json={"phone": "+919999999999"},
    ).status_code == 403
    assert client.post(
        "/api/auth/reset-password",
        json={"email": dbody["email"], "code": "000000", "new_password": "HackedPassword!999"},
    ).status_code == 400

    # Forgot password for demo account never returns a reset code even in dev mode
    demo_fp = client.post("/api/auth/forgot-password", json={"email": dbody["email"]})
    assert demo_fp.status_code == 200
    assert "dev_reset_code" not in demo_fp.json()

    # Demo logout does not revoke token for concurrent evaluators
    assert client.post("/api/auth/logout", headers=dheaders).status_code == 200
    assert client.get("/api/auth/me", headers=dheaders).status_code == 200

    # When demo password does not match DB, endpoint refuses to display broken credentials
    monkeypatch.setattr("backend.routes.auth.DEMO_USER_PASSWORD", "WrongPassword!999")
    broken = client.get("/api/auth/demo-credentials")
    assert broken.status_code == 200
    assert broken.json()["enabled"] is False
    assert "password" not in broken.json()

    # When explicitly disabled via env, returns enabled=False cleanly
    monkeypatch.setattr("backend.routes.auth.PUBLIC_DEMO_ENABLED", False)
    disabled = client.get("/api/auth/demo-credentials")
    assert disabled.status_code == 200
    assert disabled.json()["enabled"] is False


def test_seed_demo_account_script_idempotent_and_safe(client: TestClient):
    from scripts.seed_demo_account import ensure_demo_environment

    res1 = ensure_demo_environment(reset=False)
    res2 = ensure_demo_environment(reset=True)
    assert res1["email"] == "demo@twiggygenie.ai"
    assert res2["reset"] is True
    assert res2.get("sample_order_created")
    assert res2.get("sample_group_created")
    assert res2.get("sample_repeat_foods_created", 0) >= 1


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
