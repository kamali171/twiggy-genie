"""Comprehensive tests for Twiggy Genie AI Intelligence & Group Food Share tool integration.

MUST run against an isolated/disposable Neon branch (never production).
Verifies:
- Group Food Share intents (0 groups, >=1 group, active, members, contributions, cart/split, budget, order status, invite security)
- Multi-turn group memory follow-ups ("Show my active groups." -> "How many members are there?" -> "Which restaurant did we select?")
- Tamil / Tanglish natural phrasing ("naan create panna group ethana", "en group la yaru irukanga", "under 200 la food suggest pannu", "en order enga iruku")
- Core food discovery, budget under ₹200, cart view, order tracking
- Unknown / ambiguous group names (no silent substitution)
- Unauthorized cross-user group access (strict 403 isolation)
- Tool failure resilience (never fabricates data)
- Strict out-of-scope gate preservation
- LLM fallback & SSE streaming correctness
- Capability registry & MCP tool registration
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from ai_agent.agent import agent_instance
from ai_agent.scope_gate import OUT_OF_SCOPE_REPLY, is_in_website_scope
from ai_agent.website_intents import classify_website_intent
from ai_agent.website_registry import FEATURE_REGISTRY
from backend.database import session_scope
from backend.models import Dish, Restaurant, User
from backend.services import auth_service, commerce_service, group_service
from mcp_server.tools import commerce_tools
from mcp_server.tools.commerce_tools import MCP_TOOL_REGISTRY


def _mk_user(db, label: str, allergens: list[str] | None = None) -> User:
    email = f"ai-nlu-{label}-{uuid.uuid4().hex[:8]}@test.local"
    u, _token = auth_service.register_user(
        db=db,
        name=f"Test {label.title()}",
        email=email,
        password="TestPassword!123",
        city="Bengaluru",
        diet="veg",
        default_budget=600.0,
        preferred_spice=3,
        allergens=allergens or [],
    )
    return u


def _pick_open_restaurant_and_dish(db, veg: bool = True):
    rest = db.query(Restaurant).filter(Restaurant.is_open == True).order_by(Restaurant.id.asc()).first()  # noqa: E712
    assert rest is not None
    q = db.query(Dish).filter(Dish.restaurant_id == rest.id)
    if veg:
        q = q.filter(Dish.veg_type == "veg")
    dish = q.order_by(Dish.price.asc()).first() or db.query(Dish).filter(Dish.restaurant_id == rest.id).first()
    assert dish is not None
    return rest, dish


def test_registry_and_mcp_tools_include_group_food_share():
    assert "group_food_share" in FEATURE_REGISTRY
    for tool_name in ("list_my_groups", "get_group_details", "get_group_cart"):
        assert tool_name in MCP_TOOL_REGISTRY


def test_scope_gate_allows_groups_and_tanglish_and_blocks_unrelated():
    for q in (
        "how many Group Food Share group i have",
        "how many group i have",
        "show my food groups",
        "naan create panna group ethana",
        "en group la yaru irukanga",
        "under 200 la food suggest pannu",
        "en order enga iruku",
        "Who joined Friday Lunch?",
        "What is our group total?",
    ):
        ok, reason = is_in_website_scope(q)
        assert ok, f"Expected in-scope for {q!r}, got blocked ({reason})"

    ok, reason = is_in_website_scope("Who won the cricket match today?")
    assert not ok, f"Expected out-of-scope, got allowed ({reason})"


def test_group_food_share_zero_groups_real_response():
    with session_scope() as db:
        u = _mk_user(db, "zero")
        res = agent_instance.chat(
            db, u, "how many Group Food Share group i have", session_id=f"s_{uuid.uuid4().hex[:10]}", force_provider="none"
        )
        assert res["intent"] == "count_my_groups"
        assert res["reply"] != OUT_OF_SCOPE_REPLY
        assert "0 Group Food Share groups" in res["reply"]
        assert "I'm Twiggy Genie" not in res["reply"]
        assert any(tc["tool"] == "list_my_groups" and tc["ok"] for tc in res["tool_calls"])


def test_group_food_share_full_flow_and_multiturn_memory():
    with session_scope() as db:
        host = _mk_user(db, "host")
        guest = _mk_user(db, "guest")
        rest, dish = _pick_open_restaurant_and_dish(db, veg=True)
        deadline = datetime.now(timezone.utc) + timedelta(hours=4)

        created = group_service.create_group(
            db=db,
            host=host,
            name="Friday Lunch",
            restaurant_id=rest.id,
            order_deadline=deadline,
            max_participants=8,
            budget=2000.0,
        )
        gid = created["id"]
        invite_code = created["invite_code"]
        group_service.join_group_by_code(db, guest, invite_code)
        group_service.add_contribution_item(db, gid, host, dish.id, 1)
        group_service.add_contribution_item(db, gid, guest, dish.id, 2)

        sid = f"sess_{uuid.uuid4().hex[:10]}"

        # 1. Exact count question that previously returned OUT_OF_SCOPE_REPLY
        r1 = agent_instance.chat(db, host, "how many Group Food Share group i have", session_id=sid, force_provider="none")
        assert r1["intent"] == "count_my_groups"
        assert r1["reply"] != OUT_OF_SCOPE_REPLY
        assert "I'm Twiggy Genie" not in r1["reply"]
        assert "**1** Group Food Share group" in r1["reply"]
        assert "Friday Lunch" in r1["reply"]
        assert rest.name in r1["reply"]

        # 2. Active groups -> sets active_group_id / active_group_name
        r2 = agent_instance.chat(db, host, "Show my active groups.", session_id=sid, force_provider="none")
        assert r2["intent"] == "list_active_groups"
        assert "Friday Lunch" in r2["reply"]
        assert "2/8" in r2["reply"]

        # 3. Multi-turn follow-up: "How many members are there?"
        r3 = agent_instance.chat(db, host, "How many members are there?", session_id=sid, force_provider="none")
        assert r3["intent"] == "list_group_members"
        assert "2 members" in r3["reply"]
        assert host.name in r3["reply"]
        assert guest.name in r3["reply"]

        # 4. Multi-turn follow-up: "Which restaurant did we select?"
        r4 = agent_instance.chat(db, host, "Which restaurant did we select?", session_id=sid, force_provider="none")
        assert r4["intent"] == "group_order_status"
        assert rest.name in r4["reply"]

        # 5. Explicit group name query: "Who joined Friday Lunch?"
        r5 = agent_instance.chat(db, host, "Who joined Friday Lunch?", session_id=f"s_{uuid.uuid4().hex[:10]}", force_provider="none")
        assert r5["intent"] == "list_group_members"
        assert "Friday Lunch" in r5["reply"]
        assert guest.name in r5["reply"]

        # 6. Group total & cost split
        r6 = agent_instance.chat(db, host, "What is our group total?", session_id=sid, force_provider="none")
        assert r6["intent"] == "get_group_cart"
        assert "Final Total" in r6["reply"]
        assert host.name in r6["reply"]
        assert guest.name in r6["reply"]

        # 7. Group budget status
        r7 = agent_instance.chat(db, host, "How much group budget is left?", session_id=sid, force_provider="none")
        assert r7["intent"] == "group_budget_status"
        assert "Budget Status" in r7["reply"]
        assert "Remaining" in r7["reply"]

        # 8. Group invitation security (NEVER exposes raw invite code!)
        r8 = agent_instance.chat(db, host, "Show my group invite code", session_id=sid, force_provider="none")
        assert r8["intent"] == "get_group_invitation"
        assert invite_code not in r8["reply"]
        assert "SHA-256" in r8["reply"]

        # 9. Tamil / Tanglish group queries
        r_ta_cnt = agent_instance.chat(db, host, "naan create panna group ethana", session_id=f"s_{uuid.uuid4().hex[:10]}", force_provider="none")
        assert r_ta_cnt["intent"] == "count_my_groups"
        assert "created **1**" in r_ta_cnt["reply"]

        r_ta_mem = agent_instance.chat(db, host, "en group la yaru irukanga", session_id=f"s_{uuid.uuid4().hex[:10]}", force_provider="none")
        assert r_ta_mem["intent"] == "list_group_members"
        assert guest.name in r_ta_mem["reply"]

        # 10. Unauthorized cross-user access MUST be blocked (403)
        outsider = _mk_user(db, "outsider")
        blocked_tool = commerce_tools.tool_get_group_details(group_id=gid, user_id=outsider.id)
        assert blocked_tool["ok"] is False
        assert blocked_tool.get("status_code") == 403

        # 11. Unknown group name MUST NOT silently substitute another group
        r_unk = agent_instance.chat(db, host, "Who joined NonExistent Pizza Party?", session_id=f"s_{uuid.uuid4().hex[:10]}", force_provider="none")
        assert "couldn't find" in r_unk["reply"].lower()
        assert "Friday Lunch" in r_unk["reply"]  # listed honestly as their actual group

        # 12. Tool failure handling MUST NOT fabricate counts/names
        with patch.dict(MCP_TOOL_REGISTRY, {"list_my_groups": lambda **kw: {"ok": False, "error": "DB timeout"}}):
            r_err = agent_instance.chat(db, host, "how many group i have", session_id=f"s_{uuid.uuid4().hex[:10]}", force_provider="none")
            assert "Could not retrieve" in r_err["reply"]
            assert "DB timeout" in r_err["reply"]


def test_food_budget_cart_tracking_and_tanglish_intents():
    with session_scope() as db:
        u = _mk_user(db, "shopper")
        rest, dish = _pick_open_restaurant_and_dish(db, veg=True)
        commerce_service.manage_cart(db, u, action="add", dish_id=dish.id, quantity=1)

        # Veg dishes
        r_veg = agent_instance.chat(db, u, "Find vegetarian dishes.", session_id=f"s_{uuid.uuid4().hex[:10]}", force_provider="none")
        assert r_veg["intent"] in ("dietary_food_search", "price_range_search", "general_food_discovery")
        assert len(r_veg["recommendations"]) >= 1
        assert all(d["veg_type"] == "veg" for d in r_veg["recommendations"])

        # Food under ₹200
        r_200 = agent_instance.chat(db, u, "Find food under ₹200.", session_id=f"s_{uuid.uuid4().hex[:10]}", force_provider="none")
        assert r_200["intent"] in ("price_range_search", "budget_food_search")
        assert r_200["reply"] != OUT_OF_SCOPE_REPLY

        # Tanglish budget search: "under 200 la food suggest pannu"
        r_ta_200 = agent_instance.chat(db, u, "under 200 la food suggest pannu", session_id=f"s_{uuid.uuid4().hex[:10]}", force_provider="none")
        assert r_ta_200["intent"] in ("price_range_search", "budget_food_search")
        assert r_ta_200["reply"] != OUT_OF_SCOPE_REPLY

        # View cart
        r_cart = agent_instance.chat(db, u, "Show my cart.", session_id=f"s_{uuid.uuid4().hex[:10]}", force_provider="none")
        assert r_cart["intent"] == "view_cart"
        assert dish.name in r_cart["reply"]

        # Place order so tracking works
        preview = commerce_service.preview_order(db, u)
        commerce_service.place_order(
            db, u, confirmed=True, confirmation_token=preview["confirmation_id"], high_value_confirmed=True
        )

        # Track last order (English + Tanglish)
        r_trk = agent_instance.chat(db, u, "Track my last order.", session_id=f"s_{uuid.uuid4().hex[:10]}", force_provider="none")
        assert r_trk["intent"] == "track_order"
        assert "ORD-" in r_trk["reply"]

        r_ta_trk = agent_instance.chat(db, u, "en order enga iruku", session_id=f"s_{uuid.uuid4().hex[:10]}", force_provider="none")
        assert r_ta_trk["intent"] == "track_order"
        assert "ORD-" in r_ta_trk["reply"]


def test_out_of_scope_still_blocked_without_llm_or_tools():
    with session_scope() as db:
        u = _mk_user(db, "oos")
        res = agent_instance.chat(db, u, "Who won the cricket match today?", session_id=f"s_{uuid.uuid4().hex[:10]}", force_provider="none")
        assert res["intent"] == "out_of_scope"
        assert res["reply"] == OUT_OF_SCOPE_REPLY
        assert res["tool_calls"] == []
        assert res["trace"]["llm_invoked"] is False


def test_sse_streaming_group_query_emits_tokens_and_timings():
    with session_scope() as db:
        u = _mk_user(db, "stream")
        rest, _ = _pick_open_restaurant_and_dish(db, veg=True)
        group_service.create_group(
            db=db,
            host=u,
            name="Stream Team",
            restaurant_id=rest.id,
            order_deadline=datetime.now(timezone.utc) + timedelta(hours=3),
        )
        events = list(
            agent_instance.stream_chat(
                db, u, "how many Group Food Share group i have", session_id=f"s_{uuid.uuid4().hex[:10]}", force_provider="none"
            )
        )
        types = [e["type"] for e in events]
        assert "status" in types
        assert "tool_start" in types
        assert "tool_done" in types
        assert "token" in types
        assert types[-1] == "final"
        final_data = events[-1]["data"]
        assert final_data["intent"] == "count_my_groups"
        assert "Stream Team" in final_data["reply"]
        assert "timings_ms" in final_data["trace"]
        assert final_data["trace"]["timings_ms"]["total"] >= 0
