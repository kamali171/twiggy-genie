"""FastAPI commerce backend REST API tests."""

from __future__ import annotations

import uuid
from fastapi.testclient import TestClient

from backend.main import app


def _register_unique_user(client: TestClient, diet: str = "veg", allergens: list[str] | None = None, budget: float = 1000.0):
    email = f"test_{uuid.uuid4().hex[:8]}@example.com"
    res = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "name": "Test Foodie",
            "password": "StrongPassword!123",
            "city": "Bengaluru",
            "address": "MG Road, Bengaluru",
            "diet": diet,
            "allergens": allergens or [],
            "default_budget": budget,
        },
    )
    assert res.status_code == 201, res.text
    data = res.json()
    return {"X-User-Token": data["token"]}, data["user"]


def test_health_and_dataset_stats():
    with TestClient(app) as client:
        h = client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["restaurants_loaded"] == 120
        assert h.json()["dishes_loaded"] == 3000

        st = client.get("/api/dataset/stats")
        assert st.status_code == 200
        assert st.json()["valid"] is True


def test_restaurant_search_and_menu_r001():
    with TestClient(app) as client:
        res = client.get("/api/restaurants", params={"city": "Bengaluru", "only_open": True})
        assert res.status_code == 200
        data = res.json()
        assert len(data) > 0
        assert all(r["is_open"] for r in data)
        assert all(r["city"] == "Bengaluru" for r in data)

        menu = client.get("/api/restaurants/R001/menu")
        assert menu.status_code == 200
        mdata = menu.json()
        assert mdata["restaurant"]["id"] == "R001"
        assert mdata["total_dishes"] == 25
        assert any(d["id"] == "D0001" for d in mdata["dishes"])


def test_cart_order_preview_place_track_cancel_flow():
    with TestClient(app) as client:
        headers, _ = _register_unique_user(client)

        # Add D0001 (from open restaurant R001)
        add = client.post("/api/cart", json={"action": "add", "dish_id": "D0001", "quantity": 2}, headers=headers)
        assert add.status_code == 200, add.text
        cart = add.json()
        assert cart["item_count"] == 2
        assert cart["restaurant_id"] == "R001"

        # Preview order
        prev = client.post("/api/orders/preview", json={}, headers=headers)
        assert prev.status_code == 200, prev.text
        pdata = prev.json()
        assert pdata["confirmation_token"].startswith("cfm_")
        assert pdata["total_amount"] > pdata["subtotal"]

        # Attempt placing without confirmation -> must fail!
        bad = client.post(
            "/api/orders",
            json={"confirmed": False, "confirmation_token": pdata["confirmation_token"]},
            headers=headers,
        )
        assert bad.status_code == 400

        # Place with explicit confirmation & idempotency key
        idem = f"idem-{uuid.uuid4().hex[:8]}"
        placed = client.post(
            "/api/orders",
            json={
                "confirmed": True,
                "confirmation_token": pdata["confirmation_token"],
                "idempotency_key": idem,
            },
            headers=headers,
        )
        assert placed.status_code == 201, placed.text
        order = placed.json()
        assert order["status"] == "PLACED"

        # Duplicate submission with same idempotency_key -> prevented!
        dup = client.post(
            "/api/orders",
            json={
                "confirmed": True,
                "confirmation_token": pdata["confirmation_token"],
                "idempotency_key": idem,
            },
            headers=headers,
        )
        assert dup.status_code == 201
        assert dup.json()["id"] == order["id"]
        assert dup.json()["duplicate_prevented"] is True

        # Track order
        tr = client.get(f"/api/orders/{order['id']}/track", headers=headers)
        assert tr.status_code == 200
        assert tr.json()["status"] == "PLACED"

        # Cancel order
        cn = client.post(f"/api/orders/{order['id']}/cancel", json={"reason": "Changed mind"}, headers=headers)
        assert cn.status_code == 200
        assert cn.json()["status"] == "CANCELLED"
