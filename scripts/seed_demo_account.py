"""Idempotently seed or safely reset ONLY the shared public demo account and its sample data.

Usage (against your intended DATABASE_URL — NEVER commit credentials):
    python scripts/seed_demo_account.py          # Ensures demo account & sample data exist
    python scripts/seed_demo_account.py --reset  # Resets ONLY demo-owned records and re-seeds

Safety guarantees:
- Strictly refuses to run if DEMO_USER_EMAIL is listed in ADMIN_EMAILS.
- Never deletes, modifies, or resets restaurants, dishes, knowledge docs, or any real customer.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy import delete, select  # noqa: E402

from backend.config import (  # noqa: E402
    DEMO_USER_CITY,
    DEMO_USER_EMAIL,
    DEMO_USER_NAME,
    DEMO_USER_PASSWORD,
)
from backend.database import session_scope  # noqa: E402
from backend.models import (  # noqa: E402
    Cart,
    CartItem,
    Conversation,
    ConversationTurn,
    Dish,
    FoodGroup,
    FoodGroupContribution,
    FoodGroupMember,
    MessageFeedback,
    Order,
    OrderItem,
    OrderTracking,
    Restaurant,
    User,
    UserRepeatFood,
)
from backend.services.auth_service import generate_token, hash_password, verify_password  # noqa: E402
from backend.services.group_service import create_group  # noqa: E402
from backend.services.safety import CITY_COORDS  # noqa: E402


def _ensure_not_admin(demo_email: str) -> None:
    admin_emails = {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}
    if demo_email in admin_emails:
        raise RuntimeError(
            f"Refusing to seed/reset demo account '{demo_email}': it is listed in ADMIN_EMAILS."
        )


def ensure_demo_environment(reset: bool = False) -> dict:
    demo_email = (DEMO_USER_EMAIL or "").strip().lower()
    if not demo_email or not DEMO_USER_PASSWORD:
        raise RuntimeError("DEMO_USER_EMAIL and DEMO_USER_PASSWORD must be configured.")
    _ensure_not_admin(demo_email)

    summary: dict[str, object] = {"email": demo_email, "reset": reset}
    now = datetime.now(timezone.utc)

    with session_scope() as db:
        user = db.scalar(select(User).where(User.email == demo_email))
        lat, lng = CITY_COORDS.get(DEMO_USER_CITY, CITY_COORDS["Bengaluru"])
        if user is None:
            user = User(
                id="user-demo-001",
                email=demo_email,
                name=DEMO_USER_NAME,
                password_hash=hash_password(DEMO_USER_PASSWORD),
                api_token=generate_token(),
                city=DEMO_USER_CITY,
                address="100 Feet Road, Indiranagar, Bengaluru",
                lat=lat,
                lng=lng,
                diet="veg",
                allergens_json=json.dumps([]),
                default_budget=500.0,
                preferred_spice=3,
            )
            db.add(user)
            db.flush()
            summary["user_created"] = True
        else:
            if not verify_password(DEMO_USER_PASSWORD, user.password_hash):
                user.password_hash = hash_password(DEMO_USER_PASSWORD)
                summary["password_synced"] = True
            if not user.api_token or user.api_token.startswith("revoked_"):
                user.api_token = generate_token()
            summary["user_created"] = False

        if reset:
            # Delete ONLY records owned exclusively by the demo account.
            demo_cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
            if demo_cart:
                db.execute(delete(CartItem).where(CartItem.cart_id == demo_cart.id))
                demo_cart.restaurant_id = None
            db.execute(delete(MessageFeedback).where(MessageFeedback.user_id == user.id))
            db.execute(delete(ConversationTurn).where(ConversationTurn.user_id == user.id))
            db.execute(delete(Conversation).where(Conversation.user_id == user.id))
            db.execute(delete(UserRepeatFood).where(UserRepeatFood.user_id == user.id))
            db.execute(delete(FoodGroup).where(FoodGroup.host_user_id == user.id))
            db.execute(delete(FoodGroupContribution).where(FoodGroupContribution.user_id == user.id))
            db.execute(delete(FoodGroupMember).where(FoodGroupMember.user_id == user.id))
            db.execute(delete(Order).where(Order.user_id == user.id))
            db.flush()

        # Ensure demo cart exists
        cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
        if cart is None:
            db.add(Cart(id=str(uuid.uuid4()), user_id=user.id, restaurant_id=None))
            db.flush()

        # Pick an existing open veg-friendly restaurant and sample veg dishes
        rest = db.scalar(
            select(Restaurant)
            .where(Restaurant.is_open.is_(True), Restaurant.city == DEMO_USER_CITY)
            .order_by(Restaurant.rating.desc())
            .limit(1)
        ) or db.scalar(select(Restaurant).order_by(Restaurant.id.asc()).limit(1))

        veg_dishes = []
        if rest:
            veg_dishes = db.scalars(
                select(Dish)
                .where(Dish.restaurant_id == rest.id, Dish.veg_type == "veg")
                .order_by(Dish.price.asc())
                .limit(3)
            ).all()

        # Seed sample order if demo account has none
        has_order = db.scalar(select(Order.id).where(Order.user_id == user.id).limit(1))
        if not has_order and rest and veg_dishes:
            dish = veg_dishes[0]
            subtotal = float(dish.price) * 2
            tax = round(subtotal * 0.05, 2)
            fee = 0.0 if subtotal >= 500 else 30.0
            total = round(subtotal + tax + fee, 2)
            order_id = f"TG-DEMO-{uuid.uuid4().hex[:6].upper()}"
            db.add(
                Order(
                    id=order_id,
                    user_id=user.id,
                    restaurant_id=rest.id,
                    status="DELIVERED",
                    subtotal=subtotal,
                    tax_amount=tax,
                    delivery_fee=fee,
                    total_amount=total,
                    delivery_address=user.address,
                    eta_minutes=28,
                    confirmation_token=f"demo_seed_{uuid.uuid4().hex[:10]}",
                    confirmed_at=now - timedelta(days=1),
                    created_at=now - timedelta(days=1),
                )
            )
            db.flush()
            db.add(
                OrderItem(
                    id=str(uuid.uuid4()),
                    order_id=order_id,
                    dish_id=dish.id,
                    dish_name=dish.name,
                    quantity=2,
                    unit_price=float(dish.price),
                    line_total=subtotal,
                )
            )
            db.add(
                OrderTracking(
                    id=str(uuid.uuid4()),
                    order_id=order_id,
                    status="DELIVERED",
                    note="Sample demo order delivered.",
                    timestamp=now - timedelta(hours=23),
                )
            )
            summary["sample_order_created"] = order_id

        # Seed sample Repeat Foods if demo account has none
        has_repeat = db.scalar(select(UserRepeatFood.id).where(UserRepeatFood.user_id == user.id).limit(1))
        if not has_repeat and rest and veg_dishes:
            for idx, dish in enumerate(veg_dishes[:2]):
                db.add(
                    UserRepeatFood(
                        id=str(uuid.uuid4()),
                        user_id=user.id,
                        dish_id=dish.id,
                        restaurant_id=rest.id,
                        saved_price=float(dish.price),
                        is_favourite=(idx == 0),
                    )
                )
            summary["sample_repeat_foods_created"] = len(veg_dishes[:2])

        db.commit()

        # Seed sample Group Food Share group if demo account hosts none
        has_group = db.scalar(select(FoodGroup.id).where(FoodGroup.host_user_id == user.id).limit(1))
        if not has_group and rest:
            grp = create_group(
                db=db,
                host=user,
                name="Team Lunch Demo Group",
                restaurant_id=rest.id,
                order_deadline=now + timedelta(days=7),
                description="Sample Group Food Share room for evaluating split ordering.",
                budget=1200.0,
                split_method="equal",
            )
            summary["sample_group_created"] = grp.get("id") or (grp.get("group") or {}).get("id")

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed or reset ONLY the Twiggy Genie shared demo account.")
    parser.add_argument("--reset", action="store_true", help="Clear demo-user-owned records before re-seeding.")
    args = parser.parse_args()
    result = ensure_demo_environment(reset=args.reset)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
