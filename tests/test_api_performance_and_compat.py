"""Regression tests for restaurant API, login, dishes, cart, response schemas, and query count."""

from __future__ import annotations

import uuid
from fastapi.testclient import TestClient
from sqlalchemy import event

from backend.database import engine


def _register_user(client: TestClient, allergens: list[str] | None = None) -> dict[str, str]:
    res = client.post(
        "/api/auth/register",
        json={
            "email": f"perf_{uuid.uuid4().hex[:8]}@example.com",
            "name": "Perf Tester",
            "password": "PerfPassword!123",
            "city": "Bengaluru",
            "address": "MG Road, Bengaluru",
            "diet": "veg",
            "allergens": allergens or [],
            "default_budget": 600.0,
        },
    )
    assert res.status_code == 201, res.text
    return {"X-User-Token": res.json()["token"]}


def test_restaurants_list_avoids_n_plus_one_queries(client: TestClient):
    headers = _register_user(client, allergens=["peanut", "dairy"])
    queries: list[str] = []

    def _count_query(_conn, _cursor, statement, _params, _ctx, _many):
        queries.append(statement)

    event.listen(engine, "before_cursor_execute", _count_query)
    try:
        res = client.get("/api/restaurants", params={"limit": 120}, headers=headers)
    finally:
        event.remove(engine, "before_cursor_execute", _count_query)

    assert res.status_code == 200, res.text
    data = res.json()
    assert len(data) == 120
    assert "X-Process-Time-Ms" in res.headers
    first = data[0]
    for key in ("id", "name", "city", "cuisine", "is_open", "rating", "dish_count", "allergen_conflict_count"):
        assert key in first, f"Missing expected key: {key}"
    # Must stay O(1) queries (auth + restaurants + dish_counts + batch dish scan = 4), never 120-240+!
    assert len(queries) <= 6, f"Expected <=6 SQL queries for 120 restaurants with allergens, got {len(queries)}"


def test_restaurant_filters_and_details(client: TestClient):
    headers = _register_user(client, allergens=["peanut"])

    r_open = client.get("/api/restaurants", params={"only_open": True, "limit": 20}, headers=headers)
    assert r_open.status_code == 200
    assert all(r["is_open"] is True for r in r_open.json())

    r_city = client.get("/api/restaurants", params={"city": "Bengaluru", "min_rating": 4.0, "limit": 30}, headers=headers)
    assert r_city.status_code == 200
    assert all(r["city"] == "Bengaluru" and r["rating"] >= 4.0 for r in r_city.json())

    r_diet = client.get("/api/restaurants", params={"diet": "veg", "max_price": 400, "limit": 15}, headers=headers)
    assert r_diet.status_code == 200
    assert len(r_diet.json()) >= 1

    r_det = client.get("/api/restaurants/R001", headers=headers)
    assert r_det.status_code == 200 and r_det.json()["id"] == "R001"


def test_dishes_login_me_and_cart_contracts(client: TestClient):
    email = f"contract_{uuid.uuid4().hex[:8]}@example.com"
    pw = "ContractPass!123"
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "name": "Contract User", "password": pw, "city": "Bengaluru", "diet": "veg"},
    )
    assert reg.status_code == 201

    login = client.post("/api/auth/login", json={"email": email, "password": pw})
    assert login.status_code == 200
    token = login.json()["token"]
    headers = {"X-User-Token": token}

    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200 and me.json()["email"] == email

    dishes = client.get("/api/dishes", params={"diet": "veg", "only_open": True, "limit": 6}, headers=headers)
    assert dishes.status_code == 200
    d_list = dishes.json()
    assert 1 <= len(d_list) <= 6
    assert all(d["veg_type"] == "veg" for d in d_list)

    cart = client.get("/api/cart", headers=headers)
    assert cart.status_code == 200
    assert {"cart_id", "items", "item_count", "subtotal", "tax_amount", "delivery_fee", "total_amount"} <= set(cart.json().keys())

    stats = client.get("/api/dataset/stats")
    assert stats.status_code == 200 and stats.json()["db_counts"]["restaurants"] == 120

    allergens = client.get("/api/account/allergens")
    assert allergens.status_code == 200 and allergens.json()["total_allergens"] > 0
