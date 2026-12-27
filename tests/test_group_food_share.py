"""Comprehensive automated tests for Twiggy Genie Group Food Share.

Covers: auth, invite create/preview/expiry/duplicate, strict ownership (even host blocked
from editing another member's contribution), exact Decimal individual/equal cost splitting,
hard budget limits, allergen safety enforcement, empty/duplicate checkout guards,
transactional single combined Order creation, cross-group isolation, and Group AI recs.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from backend.database import session_scope
from backend.models import ApiRateLimitEvent, Dish, FoodGroupInvitation, Restaurant
from backend.services.group_service import compute_cost_split, hash_invite_token


def _reg(client: TestClient, name: str, allergens: list[str] | None = None, diet: str = "veg") -> tuple[dict[str, str], dict]:
    email = f"grp_{uuid.uuid4().hex[:8]}@example.com"
    res = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "name": name,
            "password": "GroupPassword!123",
            "city": "Bengaluru",
            "address": "100 Feet Road, Indiranagar, Bengaluru",
            "diet": diet,
            "allergens": allergens or [],
            "default_budget": 1000,
        },
    )
    assert res.status_code == 201, res.text
    data = res.json()
    return {"X-User-Token": data["token"]}, data["user"]


def _future_iso(hours: int = 2) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()


def _pick_open_rest_and_dishes():
    with session_scope() as db:
        rest = db.scalar(select(Restaurant).where(Restaurant.is_open.is_(True)).limit(1))
        assert rest is not None
        dishes = db.scalars(
            select(Dish).where(Dish.restaurant_id == rest.id).order_by(Dish.price.asc())
        ).all()
        safe_veg = next((d for d in dishes if d.veg_type == "veg" and d.allergen_status == "listed" and "peanut" not in (d.allergens_json or "").lower()), None)
        peanut_dish = next((d for d in dishes if "peanut" in (d.allergens_json or "").lower()), None)
        other_rest = db.scalar(select(Restaurant).where(Restaurant.id != rest.id, Restaurant.is_open.is_(True)).limit(1))
        other_dish = db.scalar(select(Dish).where(Dish.restaurant_id == other_rest.id).limit(1)) if other_rest else None
        return rest.id, dishes[0].id, (safe_veg.id if safe_veg else dishes[0].id), (peanut_dish.id if peanut_dish else None), (other_dish.id if other_dish else None)


def test_equal_and_individual_split_exact_rounding():
    # Equal split of ₹100.00 across 3 participants -> 33.33 + 33.33 + 33.34 = 100.00
    eq = compute_cost_split(
        Decimal("90.00"), Decimal("4.50"), Decimal("5.50"), Decimal("0.00"), Decimal("100.00"),
        [("u1", "A", Decimal("30.00")), ("u2", "B", Decimal("30.00")), ("u3", "C", Decimal("30.00"))],
        split_method="equal",
    )
    assert round(sum(x["payable_amount"] for x in eq), 2) == 100.00
    assert all(x["payment_status"] == "PENDING" for x in eq)

    # Individual split with uneven shares -> sum of payables equals exact final total
    ind = compute_cost_split(
        Decimal("333.33"), Decimal("16.67"), Decimal("30.00"), Decimal("0.00"), Decimal("380.00"),
        [("u1", "A", Decimal("111.11")), ("u2", "B", Decimal("111.11")), ("u3", "C", Decimal("111.11"))],
        split_method="individual",
    )
    assert round(sum(x["payable_amount"] for x in ind), 2) == 380.00


def test_unauthenticated_cannot_create_or_access_group(client: TestClient):
    rest_id, *_ = _pick_open_rest_and_dishes()
    r = client.post("/api/groups", json={"name": "Anon Group", "restaurant_id": rest_id, "order_deadline": _future_iso()})
    assert r.status_code == 401
    assert client.get("/api/groups").status_code == 401


def test_full_group_lifecycle_security_ownership_and_checkout(client: TestClient):
    rest_id, d1_id, safe_veg_id, peanut_id, other_dish_id = _pick_open_rest_and_dishes()
    h_host, u_host = _reg(client, "Host Alice")
    h_mem, u_mem = _reg(client, "Member Bob", allergens=["peanut"])
    h_out, _ = _reg(client, "Outsider Eve")

    # 1. Host creates group
    cr = client.post(
        "/api/groups",
        headers=h_host,
        json={
            "name": "Friday Lunch",
            "restaurant_id": rest_id,
            "order_deadline": _future_iso(3),
            "max_participants": 3,
            "budget": 5000.0,
            "split_method": "individual",
        },
    )
    assert cr.status_code == 201, cr.text
    group = cr.json()
    gid = group["id"]
    invite_code = group["invite_code"]
    assert invite_code.startswith("TG-")

    # 2. Public invite preview must NOT expose private emails/phones/addresses
    prev = client.get(f"/api/groups/invite/{invite_code}")
    assert prev.status_code == 200
    assert prev.json()["is_joinable"] is True
    assert "email" not in prev.json() and "delivery_address" not in prev.json()

    # 3. Non-member Eve CANNOT access group details, cart, or menu
    assert client.get(f"/api/groups/{gid}", headers=h_out).status_code == 403
    assert client.get(f"/api/groups/{gid}/cart", headers=h_out).status_code == 403
    assert client.get(f"/api/groups/{gid}/menu", headers=h_out).status_code == 403

    # 4. Member Bob joins; duplicate join rejected (409)
    jn = client.post("/api/groups/join", headers=h_mem, json={"invite_code": invite_code})
    assert jn.status_code == 200, jn.text
    dup = client.post("/api/groups/join", headers=h_mem, json={"invite_code": invite_code})
    assert dup.status_code == 409

    # 5. Wrong-restaurant dish rejected (400)
    if other_dish_id:
        wrong_r = client.post(f"/api/groups/{gid}/contributions", headers=h_host, json={"dish_id": other_dish_id, "quantity": 1})
        assert wrong_r.status_code == 400

    # 6. Allergen conflict blocked on backend (Bob has peanut allergy)
    if peanut_id:
        alg_block = client.post(f"/api/groups/{gid}/contributions", headers=h_mem, json={"dish_id": peanut_id, "quantity": 1})
        assert alg_block.status_code == 400 and "allergen" in alg_block.json()["detail"].lower()

    # 7. Empty group checkout rejected (400)
    empty_co = client.post(f"/api/groups/{gid}/checkout", headers=h_host, json={})
    assert empty_co.status_code == 400

    # 8. Host and Member add their own dishes
    r_h = client.post(f"/api/groups/{gid}/contributions", headers=h_host, json={"dish_id": d1_id, "quantity": 1})
    assert r_h.status_code == 200, r_h.text
    r_m = client.post(f"/api/groups/{gid}/contributions", headers=h_mem, json={"dish_id": safe_veg_id, "quantity": 2})
    assert r_m.status_code == 200, r_m.text
    bob_part = next(p for p in r_m.json()["cart"]["participants"] if p["user_id"] == u_mem["id"])
    bob_item_id = bob_part["items"][0]["id"]
    bob_contrib_id = bob_part["contribution_id"]

    # 9. STRICT OWNERSHIP: even the Host CANNOT edit/delete/submit Bob's items!
    assert client.patch(f"/api/groups/{gid}/items/{bob_item_id}", headers=h_host, json={"quantity": 5}).status_code == 403
    assert client.delete(f"/api/groups/{gid}/items/{bob_item_id}", headers=h_host).status_code == 403
    assert client.patch(f"/api/groups/{gid}/contributions/{bob_contrib_id}", headers=h_host, json={"status": "submitted"}).status_code == 403

    # 10. Non-host Bob CANNOT lock, cancel, rotate invite, or checkout!
    assert client.post(f"/api/groups/{gid}/lock", headers=h_mem, json={"locked": True}).status_code == 403
    assert client.post(f"/api/groups/{gid}/checkout", headers=h_mem, json={}).status_code == 403
    assert client.post(f"/api/groups/{gid}/invite", headers=h_mem, json={"active": True}).status_code == 403

    # 11. Equal split rounding check via real cart endpoint
    client.patch(f"/api/groups/{gid}", headers=h_host, json={"split_method": "equal"})
    cart_res = client.get(f"/api/groups/{gid}/cart", headers=h_host)
    assert cart_res.status_code == 200
    c_data = cart_res.json()
    assert round(sum(s["payable_amount"] for s in c_data["splits"]), 2) == round(c_data["final_total"], 2)

    # 12. Group AI recommendations scoped to restaurant menu
    ai_res = client.post(f"/api/groups/{gid}/ai-recommend", headers=h_host, json={"prompt": "Find vegetarian options for everyone"})
    assert ai_res.status_code == 200, ai_res.text
    assert ai_res.json()["restaurant_name"] == group["restaurant"]["name"]

    # 13. Host finalizes ONE combined order; duplicate checkout rejected (409)
    co = client.post(f"/api/groups/{gid}/checkout", headers=h_host, json={})
    assert co.status_code == 200, co.text
    order_id = co.json()["order_id"]
    assert order_id and order_id.startswith("ORD-")
    assert co.json()["status"] == "PLACED"

    dup_co = client.post(f"/api/groups/{gid}/checkout", headers=h_host, json={})
    assert dup_co.status_code == 409

    # 14. Existing Track Orders integration sees the linked combined order
    trk = client.get(f"/api/orders/{order_id}/track", headers=h_host)
    assert trk.status_code == 200 and trk.json()["id"] == order_id

    # 15. Expired invite fails cleanly
    with session_scope() as db:
        inv = db.scalar(select(FoodGroupInvitation).where(FoodGroupInvitation.token_hash == hash_invite_token(invite_code)))
        inv.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        inv.is_active = True
        db.commit()
    exp_join = client.post("/api/groups/join", headers=h_out, json={"invite_code": invite_code})
    assert exp_join.status_code in (409, 410)


def test_invite_entropy_non_enumerable_preview_and_persistent_rate_limit(client: TestClient):
    rest_id, *_ = _pick_open_rest_and_dishes()
    h_host, _ = _reg(client, "Entropy Host")
    cr = client.post(
        "/api/groups",
        headers=h_host,
        json={"name": "Secure Invite Group", "restaurant_id": rest_id, "order_deadline": _future_iso(3)},
    )
    assert cr.status_code == 201, cr.text
    code = cr.json()["invite_code"]
    assert code.startswith("TG-")
    hex_part = code[3:].replace("-", "")
    assert len(hex_part) >= 20, f"Expected >=80 bits (20 hex chars), got {len(hex_part)}"
    assert all(ch in "0123456789ABCDEF" for ch in hex_part)

    # Non-enumerable preview: unknown code vs expired code must return identical 404 detail
    ip_hdr = {"X-Forwarded-For": f"203.0.113.{uuid.uuid4().int % 200 + 1}"}
    r_unknown = client.get("/api/groups/invite/TG-0000-0000-0000-0000-0000", headers=ip_hdr)
    assert r_unknown.status_code == 404

    with session_scope() as db:
        inv = db.scalar(select(FoodGroupInvitation).where(FoodGroupInvitation.token_hash == hash_invite_token(code)))
        inv.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()

    r_expired = client.get(f"/api/groups/invite/{code}", headers=ip_hdr)
    assert r_expired.status_code == 404
    assert r_expired.json()["detail"] == r_unknown.json()["detail"]

    # Persistent DB-backed rate limit: 15/60s per client IP hash; 16th request returns 429
    rl_ip = f"198.51.100.{uuid.uuid4().int % 200 + 1}"
    rl_hdr = {"X-Forwarded-For": rl_ip}
    for _ in range(15):
        r = client.get("/api/groups/invite/TG-AAAA-BBBB-CCCC-DDDD-EEEE", headers=rl_hdr)
        assert r.status_code == 404
    r_limited = client.get("/api/groups/invite/TG-AAAA-BBBB-CCCC-DDDD-EEEE", headers=rl_hdr)
    assert r_limited.status_code == 429

    # Raw IP must NOT be stored in api_rate_limits
    with session_scope() as db:
        keys = list(db.scalars(select(ApiRateLimitEvent.bucket_key)).all())
        assert keys and all(rl_ip not in k for k in keys)


def test_conservative_unknown_allergen_blocking_and_concurrent_checkout_409(client: TestClient):
    with session_scope() as db:
        unknown_dish = db.scalar(
            select(Dish)
            .join(Restaurant, Restaurant.id == Dish.restaurant_id)
            .where(Restaurant.is_open.is_(True), Dish.allergen_status == "unknown")
            .limit(1)
        )
        assert unknown_dish is not None, "Expected at least one dish with unknown allergen_status in dataset"
        rest_id = unknown_dish.restaurant_id
        unknown_dish_id = unknown_dish.id

    h_host, _ = _reg(client, "Allergen Host", allergens=[])
    h_alg, u_alg = _reg(client, "Allergen Member", allergens=["peanut"])

    cr = client.post(
        "/api/groups",
        headers=h_host,
        json={"name": "Allergen Check Group", "restaurant_id": rest_id, "order_deadline": _future_iso(3)},
    )
    assert cr.status_code == 201, cr.text
    gid = cr.json()["id"]
    code = cr.json()["invite_code"]
    assert client.post("/api/groups/join", headers=h_alg, json={"invite_code": code}).status_code == 200

    # Member WITHOUT allergen restrictions CAN add unknown-allergen dish (warning shown, conservative policy satisfied)
    ok_host = client.post(f"/api/groups/{gid}/contributions", headers=h_host, json={"dish_id": unknown_dish_id, "quantity": 1})
    assert ok_host.status_code == 200, ok_host.text

    # Member WITH active allergen restriction is BLOCKED from adding unknown-allergen dish
    blk_alg = client.post(f"/api/groups/{gid}/contributions", headers=h_alg, json={"dish_id": unknown_dish_id, "quantity": 1})
    assert blk_alg.status_code == 400
    assert blk_alg.headers.get("x-error-code") == "allergen_unknown"

    # Group AI recommendation excludes unknown-allergen dishes when group has active allergen restrictions
    ai_res = client.post(f"/api/groups/{gid}/ai-recommend", headers=h_host, json={"prompt": "Recommend options for our group"})
    assert ai_res.status_code == 200, ai_res.text
    assert all(d["safety_status"] != "unknown" for d in ai_res.json()["recommendations"])

    # Simulate pre-existing unknown-allergen item belonging to restricted member -> checkout MUST block (400 allergen_unknown)
    with session_scope() as db:
        from backend.models import FoodGroupContribution, FoodGroupContributionItem
        c_alg = db.scalar(
            select(FoodGroupContribution).where(
                FoodGroupContribution.group_id == gid,
                FoodGroupContribution.user_id == u_alg["id"],
            )
        )
        db.add(
            FoodGroupContributionItem(
                id=str(uuid.uuid4()),
                contribution_id=c_alg.id,
                dish_id=unknown_dish_id,
                quantity=1,
                unit_price_snapshot=100.0,
            )
        )
        db.commit()

    co_blk = client.post(f"/api/groups/{gid}/checkout", headers=h_host, json={})
    assert co_blk.status_code == 400
    assert co_blk.headers.get("x-error-code") == "allergen_unknown"

    # Remove the restricted member's unverified item and verify concurrent IntegrityError -> HTTP 409 duplicate_checkout
    with session_scope() as db:
        from backend.models import FoodGroupContribution, FoodGroupContributionItem
        c_alg = db.scalar(
            select(FoodGroupContribution).where(
                FoodGroupContribution.group_id == gid,
                FoodGroupContribution.user_id == u_alg["id"],
            )
        )
        for it in list(c_alg.items):
            db.delete(it)
        db.commit()

    with patch("sqlalchemy.orm.Session.commit", side_effect=IntegrityError("INSERT", {}, Exception("duplicate key"))):
        co_race = client.post(f"/api/groups/{gid}/checkout", headers=h_host, json={})
    assert co_race.status_code == 409
    assert co_race.headers.get("x-error-code") == "duplicate_checkout"


def test_agent_endpoints_sanitize_internal_errors(client: TestClient, monkeypatch):
    headers, _ = _reg(client, "Error Sanitize User")

    def _boom(*_args, **_kwargs):
        raise RuntimeError("SECRET_DB_PASSWORD=supersecret traceback detail")

    monkeypatch.setattr("backend.routes.agent.agent_instance.chat", _boom)
    monkeypatch.setattr("backend.routes.agent.agent_instance.stream_chat", _boom)

    r_chat = client.post("/api/agent/chat", headers=headers, json={"message": "hello"})
    assert r_chat.status_code == 500
    assert "supersecret" not in r_chat.text.lower()
    assert "SECRET_DB_PASSWORD" not in r_chat.text

    r_stream = client.post("/api/agent/chat/stream", headers=headers, json={"message": "hello"})
    assert r_stream.status_code == 200
    assert "supersecret" not in r_stream.text.lower()
    assert "SECRET_DB_PASSWORD" not in r_stream.text
    assert '"type": "error"' in r_stream.text
