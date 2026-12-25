"""MCP server & official contract tool tests (with per-user auth & code guardrails)."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from backend.database import SessionLocal, init_db
from backend.models import ConfirmationRecord, Dish
from backend.services.auth_service import register_user
from backend.services.dataset_loader import import_dataset_to_db
from mcp_server.server import create_mcp_server
from mcp_server.tools.commerce_tools import MCP_TOOL_REGISTRY, current_user_id_var


def _create_user_id(diet: str = "veg", allergens: list[str] | None = None) -> str:
    init_db()
    with SessionLocal() as db:
        import_dataset_to_db(db)
        user, _ = register_user(
            db,
            email=f"mcp_{uuid.uuid4().hex[:8]}@example.com",
            name="MCP Tester",
            password="Password!123",
            city="Bengaluru",
            diet=diet,
            allergens=allergens if allergens is not None else ["peanut"],
        )
        return user.id


def test_mcp_server_registers_all_official_contract_tools():
    srv = create_mcp_server()
    tools = asyncio.run(srv.list_tools())
    names = {t.name for t in tools}
    required = {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }
    assert required.issubset(names), f"Missing official MCP tools: {required - names}"


def test_official_mcp_flow_and_confirmation_expiry():
    uid = _create_user_id(diet="veg", allergens=["peanut"])
    tok = current_user_id_var.set(uid)
    try:
        r1 = MCP_TOOL_REGISTRY["search_restaurants"](city="Bengaluru", only_open=True, limit=5)
        assert r1["ok"] is True and r1["count"] > 0

        r2 = MCP_TOOL_REGISTRY["get_menu"](restaurant_id="R001", diet="veg")
        assert r2["ok"] is True and r2["restaurant"]["id"] == "R001"

        # D0001 has empty/unknown allergen metadata -> MUST be blocked for peanut-allergic user!
        unk_block = MCP_TOOL_REGISTRY["add_to_cart"](dish_id="D0001", quantity=1)
        assert unk_block["ok"] is False and unk_block["code"] == "allergen_violation"

        # Find a verified listed-allergen peanut-free veg dish from an open restaurant
        from backend.models import Restaurant
        with SessionLocal() as db:
            safe_dish = (
                db.query(Dish)
                .join(Restaurant)
                .filter(
                    Restaurant.is_open == True,  # noqa: E712
                    Dish.veg_type == "veg",
                    Dish.allergen_status == "listed",
                    ~Dish.allergens_json.contains("peanut"),
                )
                .first()
            )
            safe_id = safe_dish.id

        # Add safe verified veg dish via add_to_cart
        r3 = MCP_TOOL_REGISTRY["add_to_cart"](dish_id=safe_id, quantity=1)
        assert r3["ok"] is True and r3["cart"]["item_count"] == 1

        # view_cart
        r4 = MCP_TOOL_REGISTRY["view_cart"]()
        assert r4["ok"] is True and r4["cart"]["item_count"] == 1

        # preview_order returns confirmation_id
        r5 = MCP_TOOL_REGISTRY["preview_order"]()
        assert r5["ok"] is True
        cid = r5["confirmation_id"]
        assert cid.startswith("cfm_")

        # Missing or invalid confirmation_id must fail
        assert MCP_TOOL_REGISTRY["place_order"](confirmation_id="bad_id")["ok"] is False

        # Expired confirmation_id must fail
        with SessionLocal() as db:
            rec = db.get(ConfirmationRecord, cid)
            rec.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
            db.commit()
        exp_res = MCP_TOOL_REGISTRY["place_order"](confirmation_id=cid)
        assert exp_res["ok"] is False and exp_res["code"] == "token_expired"

        # Fresh preview succeeds
        r5b = MCP_TOOL_REGISTRY["preview_order"]()
        cid2 = r5b["confirmation_id"]
        r6 = MCP_TOOL_REGISTRY["place_order"](confirmation_id=cid2)
        assert r6["ok"] is True
        order_id = r6["order"]["id"]

        # Track & cancel
        r7 = MCP_TOOL_REGISTRY["track_order"](order_id=order_id)
        assert r7["ok"] is True and r7["order"]["status"] == "PLACED"
        r8 = MCP_TOOL_REGISTRY["cancel_order"](order_id=order_id, reason="Test cleanup")
        assert r8["ok"] is True and r8["order"]["status"] == "CANCELLED"
    finally:
        current_user_id_var.reset(tok)


def test_mcp_blocks_allergen_and_diet_in_code():
    uid = _create_user_id(diet="veg", allergens=["shellfish"])
    tok = current_user_id_var.set(uid)
    try:
        with SessionLocal() as db:
            nonveg = db.query(Dish).filter(Dish.veg_type == "nonveg").first()
            shellfish = db.query(Dish).filter(Dish.allergens_json.contains("shellfish")).first()
            nonveg_id = nonveg.id
            shellfish_id = shellfish.id

        res_nv = MCP_TOOL_REGISTRY["add_to_cart"](dish_id=nonveg_id, quantity=1)
        assert res_nv["ok"] is False and res_nv["code"] == "diet_violation"

        res_sh = MCP_TOOL_REGISTRY["add_to_cart"](dish_id=shellfish_id, quantity=1)
        assert res_sh["ok"] is False
    finally:
        current_user_id_var.reset(tok)
