"""Comprehensive end-to-end tests for Twiggy Genie's upgraded AI Agent (Categories A–R)."""

from __future__ import annotations

import uuid

from backend.database import session_scope
from backend.models import Dish, Order, Restaurant
from backend.services import auth_service, commerce_service
from ai_agent.agent import agent_instance
from ai_agent.website_introspector import _build_unsupported_feature_check, discover_website_capabilities


def _make_user(db, label: str, allergens: list[str] | None = None):
    return auth_service.register_user(
        db=db,
        name=f"Master {label}",
        email=f"master-{label.lower()}-{uuid.uuid4().hex[:8]}@test.local",
        password="TestPassword!123",
        city="Bengaluru",
        diet="veg",
        allergens=allergens or [],
        default_budget=1000.0,
    )


def test_natural_incomplete_and_multilingual_questions():
    with session_scope() as db:
        u, _ = _make_user(db, "nat")

        # "what this repeat food option" -> Repeat Foods help with RAG citations
        r_rep = agent_instance.chat(db, u, "what this repeat food option", session_id=f"s_{uuid.uuid4().hex[:6]}", force_provider="none")
        assert r_rep["intent"] == "website_help"
        assert r_rep["capability"] == "website_support"
        assert "repeat foods" in r_rep["reply"].lower()
        assert len(r_rep["sources"]) >= 1

        # "how can i create group" -> Group Food Share guide (not "0 groups")
        r_cg = agent_instance.chat(db, u, "how can i create group", session_id=f"s_{uuid.uuid4().hex[:6]}", force_provider="none")
        assert r_cg["intent"] == "website_help"
        assert r_cg["capability"] == "website_support"
        assert "group food share" in r_cg["reply"].lower()
        assert "0 group food share groups" not in r_cg["reply"].lower()
        assert len(r_cg["sources"]) >= 1

        # Tanglish: "naan group create panna mudiyuma"
        r_tg = agent_instance.chat(db, u, "naan group create panna mudiyuma", session_id=f"s_{uuid.uuid4().hex[:6]}", force_provider="none")
        assert r_tg["intent"] == "website_help"
        assert "group food share" in r_tg["reply"].lower()

        # Explicit "Create a food group." -> collects missing details, never fakes creation
        r_new = agent_instance.chat(db, u, "Create a food group.", session_id=f"s_{uuid.uuid4().hex[:6]}", force_provider="none")
        assert r_new["intent"] == "create_group_prompt"
        assert r_new["capability"] == "group_food_share"
        assert r_new["requires_clarification"] is True
        assert "group name" in r_new["reply"].lower()

        # Native Tamil website_qa -> returns grounded RAG chunk + sources
        r_ta = agent_instance.chat(db, u, "குழு உணவு பகிர்வு எப்படி வேலை செய்யும்?", session_id=f"s_{uuid.uuid4().hex[:6]}", force_provider="none")
        assert r_ta["intent"] == "website_qa"
        assert r_ta["capability"] == "website_support"
        assert len(r_ta["sources"]) >= 1
        assert "group food share" in r_ta["reply"].lower()

        # "why my cart empty"
        r_cart = agent_instance.chat(db, u, "why my cart empty", session_id=f"s_{uuid.uuid4().hex[:6]}", force_provider="none")
        assert r_cart["intent"] == "view_cart"
        assert r_cart["capability"] == "cart_order"
        assert "empty" in r_cart["reply"].lower()


def test_real_price_range_cheap_sort_and_active_orders_filter():
    with session_scope() as db:
        u, _ = _make_user(db, "price")

        # Between ₹100 and ₹300
        r_btw = agent_instance.chat(db, u, "Show food between ₹100 and ₹300.", session_id=f"s_{uuid.uuid4().hex[:6]}", force_provider="none")
        assert r_btw["intent"] == "price_range_search"
        assert r_btw["capability"] == "restaurant_food"
        assert len(r_btw["recommendations"]) >= 1
        assert all(100.0 <= float(d["price"]) <= 300.0 for d in r_btw["recommendations"])

        # Cheap veg foods -> sorted ascending by price, strictly veg
        r_cheap = agent_instance.chat(db, u, "show me cheap veg foods", session_id=f"s_{uuid.uuid4().hex[:6]}", force_provider="none")
        assert r_cheap["intent"] == "price_range_search"
        recs = r_cheap["recommendations"]
        assert len(recs) >= 2
        assert all(d["veg_type"] == "veg" for d in recs)
        prices = [float(d["price"]) for d in recs]
        assert prices == sorted(prices), f"Expected ascending prices, got {prices}"

        # Create 2 orders: 1 PLACED (active) and 1 DELIVERED (inactive)
        rest = db.query(Restaurant).filter(Restaurant.is_open.is_(True)).order_by(Restaurant.id.asc()).first()
        dish = db.query(Dish).filter(Dish.restaurant_id == rest.id, Dish.veg_type == "veg").first()
        commerce_service.manage_cart(db, u, action="add", dish_id=dish.id, quantity=1)
        prev1 = commerce_service.preview_order(db, u)
        o_active = commerce_service.place_order(db, u, confirmed=True, confirmation_token=prev1["confirmation_id"], high_value_confirmed=True)

        commerce_service.manage_cart(db, u, action="add", dish_id=dish.id, quantity=1)
        prev2 = commerce_service.preview_order(db, u)
        o_done = commerce_service.place_order(db, u, confirmed=True, confirmation_token=prev2["confirmation_id"], high_value_confirmed=True)
        db_done = db.get(Order, o_done["id"])
        db_done.status = "DELIVERED"
        db.commit()

        r_act = agent_instance.chat(db, u, "Show my active orders.", session_id=f"s_{uuid.uuid4().hex[:6]}", force_provider="none")
        assert r_act["intent"] == "get_orders"
        assert o_active["id"] in r_act["reply"]
        assert o_done["id"] not in r_act["reply"]


def test_four_turn_conversation_memory_and_session_isolation():
    with session_scope() as db:
        u, _ = _make_user(db, "mem")

        # Sequence A: veg -> below 300 -> Salem (0 matches honestly) -> cheapest one (still retains Salem!)
        sid_salem = f"mem_salem_{uuid.uuid4().hex[:6]}"
        t1 = agent_instance.chat(db, u, "Show vegetarian foods.", session_id=sid_salem, force_provider="none")
        assert t1["active_context"]["active_diet"] == "veg"
        assert t1["capability"] is not None

        t2 = agent_instance.chat(db, u, "Show below ₹300.", session_id=sid_salem, force_provider="none")
        assert t2["active_context"]["active_diet"] == "veg"
        assert t2["active_context"]["budget"] == 300.0
        assert all(d["veg_type"] == "veg" and float(d["price"]) * 1.05 <= 301.0 for d in t2["recommendations"])

        t3 = agent_instance.chat(db, u, "Only in Salem.", session_id=sid_salem, force_provider="none")
        assert t3["active_context"]["active_diet"] == "veg"
        assert t3["active_context"]["budget"] == 300.0
        assert t3["active_context"]["location"] == "Salem"
        assert t3["recommendations"] == []
        assert "salem" in t3["reply"].lower()

        t4 = agent_instance.chat(db, u, "Show the cheapest one.", session_id=sid_salem, force_provider="none")
        assert t4["active_context"]["active_diet"] == "veg"
        assert t4["active_context"]["budget"] == 300.0
        assert t4["active_context"]["location"] == "Salem"
        assert t4["recommendations"] == []

        # Sequence B (isolated session): Bengaluru -> cheapest one returns strictly 1 dish in Bengaluru
        sid_blr = f"mem_blr_{uuid.uuid4().hex[:6]}"
        agent_instance.chat(db, u, "Show vegetarian foods.", session_id=sid_blr, force_provider="none")
        agent_instance.chat(db, u, "Show below ₹300.", session_id=sid_blr, force_provider="none")
        agent_instance.chat(db, u, "Only in Bengaluru.", session_id=sid_blr, force_provider="none")
        tb4 = agent_instance.chat(db, u, "Show the cheapest one.", session_id=sid_blr, force_provider="none")
        assert len(tb4["recommendations"]) == 1
        d0 = tb4["recommendations"][0]
        assert d0["veg_type"] == "veg"
        assert d0["restaurant_city"] == "Bengaluru"
        assert float(d0["price"]) * 1.05 <= 301.0

        # Sequence C: fresh session must NOT leak Sequence B's location/budget context
        sid_fresh = f"mem_fresh_{uuid.uuid4().hex[:6]}"
        tf = agent_instance.chat(db, u, "Show food between ₹100 and ₹300.", session_id=sid_fresh, force_provider="none")
        assert tf["active_context"].get("location") is None


def test_split_bill_not_falsely_unsupported_and_llm_fallback_transparency():
    caps = discover_website_capabilities()
    # Group Food Share supports Individual and Equal cost splitting calculations!
    assert _build_unsupported_feature_check("how does split bill work?", caps) is None
    # Still honestly flags truly unsupported features
    assert _build_unsupported_feature_check("do you support drone delivery?", caps) is not None

    with session_scope() as db:
        u, _ = _make_user(db, "trans")
        # Streaming emits knowledge_retrieval for website_qa and exposes trace fields clearly
        events = list(
            agent_instance.stream_chat(
                db, u, "குழு உணவு பகிர்வு எப்படி வேலை செய்யும்?",
                session_id=f"st_{uuid.uuid4().hex[:6]}",
                force_provider="none",
            )
        )
        stages = [e.get("stage") for e in events if e.get("type") == "status"]
        assert "knowledge_retrieval" in stages
        final = events[-1]["data"]
        assert final["capability"] == "website_support"
        assert len(final["sources"]) >= 1
        assert final["trace"]["source_count"] >= 1
