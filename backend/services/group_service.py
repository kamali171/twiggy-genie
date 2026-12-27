"""Core domain service for Twiggy Genie Group Food Share.

Enforces authentication, membership isolation, strict host/member permissions,
participant contribution ownership (even host cannot edit another member's items),
hashed invite codes, exact Decimal cost splitting, allergen safety validation,
and single transactional combined checkout reusing the existing Order model.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.config import (
    BASE_DELIVERY_FEE,
    FREE_DELIVERY_THRESHOLD,
    GST_RATE,
)
from backend.models import (
    ApiRateLimitEvent,
    Dish,
    FoodGroup,
    FoodGroupActivity,
    FoodGroupContribution,
    FoodGroupContributionItem,
    FoodGroupInvitation,
    FoodGroupMember,
    FoodGroupNotification,
    Order,
    OrderItem,
    OrderTracking,
    Restaurant,
    User,
)
from backend.services.image_service import get_dish_image_url, get_restaurant_image_url
from backend.services.safety import (
    check_allergen_safety,
    compute_order_totals,
    extract_restaurant_cross_contact,
    matches_diet,
    normalize_allergens,
    sanitize_untrusted_text,
)

# Sliding-window rate limits for invite preview, join, and rotation.
# Persistent DB-backed `api_rate_limits` is used on API paths so limits work across
# multi-worker and serverless deployments. `_RATE_BUCKETS` remains only as a fallback helper.
_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_INVITE_RATE_LIMIT = (10, 60.0)          # 10 rotations / 60s per host
_INVITE_PREVIEW_RATE_LIMIT = (15, 60.0)  # 15 previews / 60s per client IP hash
_JOIN_RATE_LIMIT = (20, 60.0)            # 20 joins / 60s per user
_NON_ENUMERABLE_INVITE_ERROR = "Invitation code is invalid or no longer active."

_EDITABLE_GROUP_STATUSES = {"CREATED", "OPEN", "CLOSING_SOON"}
_TERMINAL_GROUP_STATUSES = {"DELIVERED", "CANCELLED", "EXPIRED"}
_ORDER_TO_GROUP_STATUS = {
    "PLACED": "PLACED",
    "ACCEPTED": "PLACED",
    "PREPARING": "PREPARING",
    "OUT_FOR_DELIVERY": "OUT_FOR_DELIVERY",
    "DELIVERED": "DELIVERED",
    "CANCELLED": "CANCELLED",
}
_TWO_DP = Decimal("0.01")


class GroupError(Exception):
    def __init__(self, message: str, status_code: int = 400, code: str = "group_error"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return _utcnow()
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _to_dec(val: Any) -> Decimal:
    return Decimal(str(val or 0)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)


def hash_invite_token(raw_code: str) -> str:
    return hashlib.sha256(raw_code.strip().upper().encode("utf-8")).hexdigest()


def _generate_invite_code() -> str:
    # 20 uppercase hex characters = 80 bits of cryptographic entropy + prefix.
    raw = secrets.token_hex(10).upper()
    return f"TG-{raw[0:4]}-{raw[4:8]}-{raw[8:12]}-{raw[12:16]}-{raw[16:20]}"


def _hash_rate_limit_subject(subject: str) -> str:
    return hashlib.sha256((subject or "unknown").strip().encode("utf-8")).hexdigest()[:24]


def check_persistent_rate_limit(db: Session, bucket_key: str, limit: int, window_sec: float) -> None:
    """Enforce a DB-backed sliding-window rate limit shared across workers and serverless instances."""
    now = _utcnow()
    cutoff = now - timedelta(seconds=float(window_sec))
    db.execute(
        delete(ApiRateLimitEvent).where(
            ApiRateLimitEvent.bucket_key == bucket_key,
            ApiRateLimitEvent.created_at < cutoff,
        )
    )
    current_count = int(
        db.scalar(
            select(func.count(ApiRateLimitEvent.id)).where(
                ApiRateLimitEvent.bucket_key == bucket_key,
                ApiRateLimitEvent.created_at >= cutoff,
            )
        )
        or 0
    )
    if current_count >= limit:
        db.commit()
        raise GroupError(
            "Too many requests. Please wait a moment and try again.",
            status_code=429,
            code="rate_limited",
        )
    db.add(
        ApiRateLimitEvent(
            id=str(uuid.uuid4()),
            bucket_key=bucket_key[:160],
            created_at=now,
        )
    )
    db.commit()


def check_rate_limit(bucket_key: str, limit: int, window_sec: float) -> None:
    now = time.monotonic()
    q = _RATE_BUCKETS[bucket_key]
    while q and (now - q[0]) > window_sec:
        q.popleft()
    if len(q) >= limit:
        raise GroupError("Too many requests. Please wait a moment and try again.", status_code=429, code="rate_limited")
    q.append(now)


def _safe_display_name(user: User | None) -> str:
    if not user or not user.name:
        return "Member"
    return user.name.strip()


def _log_activity(
    db: Session,
    group_id: str,
    actor_user_id: str | None,
    action: str,
    summary: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    db.add(
        FoodGroupActivity(
            id=str(uuid.uuid4()),
            group_id=group_id,
            actor_user_id=actor_user_id,
            action=action,
            summary=summary[:280],
            metadata_json=json.dumps(metadata or {}, default=str),
            created_at=_utcnow(),
        )
    )


def _notify_members(
    db: Session,
    group_id: str,
    user_ids: list[str],
    event_type: str,
    message: str,
    exclude_user_id: str | None = None,
) -> None:
    seen: set[str] = set()
    now = _utcnow()
    for uid in user_ids:
        if not uid or uid == exclude_user_id or uid in seen:
            continue
        seen.add(uid)
        db.add(
            FoodGroupNotification(
                id=str(uuid.uuid4()),
                group_id=group_id,
                user_id=uid,
                event_type=event_type,
                message=message[:280],
                is_read=False,
                created_at=now,
            )
        )


def _active_member_ids(db: Session, group_id: str) -> list[str]:
    return list(
        db.scalars(
            select(FoodGroupMember.user_id).where(
                FoodGroupMember.group_id == group_id,
                FoodGroupMember.status != "left",
            )
        ).all()
    )


def sync_group_status(db: Session, group: FoodGroup, commit: bool = False) -> bool:
    """Keep group status aligned with order deadline and linked Order lifecycle."""
    changed = False
    now = _utcnow()

    if group.order_id:
        order_status = db.scalar(select(Order.status).where(Order.id == group.order_id))
        if order_status:
            mapped = _ORDER_TO_GROUP_STATUS.get(order_status, group.status)
            if mapped != group.status:
                prev = group.status
                group.status = mapped
                group.updated_at = now
                changed = True
                _log_activity(db, group.id, None, "order_status_changed", f"Group order status updated: {prev} → {mapped}")
                _notify_members(
                    db,
                    group.id,
                    _active_member_ids(db, group.id),
                    "order_status_changed",
                    f"Order update for '{group.name}': status is now {mapped.replace('_', ' ').title()}.",
                )
    elif group.status in _EDITABLE_GROUP_STATUSES:
        dl = _as_utc(group.order_deadline)
        if now >= dl:
            group.status = "EXPIRED"
            group.updated_at = now
            changed = True
            _log_activity(db, group.id, None, "group_expired", "Order deadline passed; group ordering closed.")
            _notify_members(
                db,
                group.id,
                [group.host_user_id],
                "deadline_expired",
                f"The deadline for '{group.name}' has passed. You can review, lock, or cancel the group.",
            )
        elif (dl - now) <= timedelta(minutes=30) and group.status != "CLOSING_SOON":
            group.status = "CLOSING_SOON"
            group.updated_at = now
            changed = True
            _notify_members(
                db,
                group.id,
                _active_member_ids(db, group.id),
                "deadline_approaching",
                f"'{group.name}' is closing soon — finalize your items before the deadline.",
            )

    if changed and commit:
        db.commit()
    return changed


def require_member(db: Session, group_id: str, user_id: str) -> tuple[FoodGroup, FoodGroupMember]:
    group = db.get(FoodGroup, group_id)
    if not group:
        raise GroupError("Group not found.", status_code=404, code="not_found")
    member = db.scalar(
        select(FoodGroupMember).where(
            FoodGroupMember.group_id == group_id,
            FoodGroupMember.user_id == user_id,
            FoodGroupMember.status != "left",
        )
    )
    if not member:
        raise GroupError("Access denied: you are not a member of this group.", status_code=403, code="forbidden")
    sync_group_status(db, group, commit=True)
    return group, member


def require_host(db: Session, group_id: str, user_id: str) -> tuple[FoodGroup, FoodGroupMember]:
    group, member = require_member(db, group_id, user_id)
    if group.host_user_id != user_id or member.role != "host":
        raise GroupError("Only the group host can perform this action.", status_code=403, code="host_only")
    return group, member


def _get_or_create_contribution(db: Session, group_id: str, user_id: str) -> FoodGroupContribution:
    contrib = db.scalar(
        select(FoodGroupContribution).where(
            FoodGroupContribution.group_id == group_id,
            FoodGroupContribution.user_id == user_id,
        )
    )
    if contrib is None:
        contrib = FoodGroupContribution(
            id=str(uuid.uuid4()),
            group_id=group_id,
            user_id=user_id,
            status="browsing",
            subtotal=0.0,
        )
        db.add(contrib)
        db.flush()
    return contrib


def _recalc_contribution(db: Session, contrib: FoodGroupContribution, member: FoodGroupMember | None = None) -> float:
    items = db.scalars(
        select(FoodGroupContributionItem).where(FoodGroupContributionItem.contribution_id == contrib.id)
    ).all()
    total = sum((_to_dec(i.unit_price_snapshot) * int(i.quantity) for i in items), Decimal("0.00"))
    contrib.subtotal = float(total)
    contrib.updated_at = _utcnow()
    if not items and contrib.status in {"added_items", "submitted"}:
        contrib.status = "browsing"
    elif items and contrib.status == "browsing":
        contrib.status = "added_items"
    if member is not None:
        member.status = contrib.status
    return float(total)


def compute_cost_split(
    subtotal_dec: Decimal,
    taxes_dec: Decimal,
    delivery_dec: Decimal,
    discount_dec: Decimal,
    final_total_dec: Decimal,
    participant_subtotals: list[tuple[str, str, Decimal]],  # (user_id, display_name, food_subtotal)
    split_method: str = "individual",
) -> list[dict[str, Any]]:
    """Allocate final_total exactly across participants with zero rounding drift."""
    method = "equal" if (split_method or "").lower() == "equal" else "individual"
    charges_dec = (taxes_dec + delivery_dec - discount_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP)

    if not participant_subtotals:
        return []

    allocations: list[dict[str, Any]] = []
    if method == "equal":
        # Divide equally among contributors (or all members if subtotal is zero)
        targets = [p for p in participant_subtotals if p[2] > 0] or participant_subtotals
        target_ids = {p[0] for p in targets}
        n = len(targets)
        base_share = (final_total_dec / Decimal(n)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        running_pay = Decimal("0.00")
        base_charge = (charges_dec / Decimal(n)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        assigned_count = 0
        for uid, name, food_sub in participant_subtotals:
            if uid not in target_ids:
                allocations.append({
                    "user_id": uid,
                    "display_name": name,
                    "food_subtotal": float(food_sub),
                    "allocated_charges": 0.0,
                    "payable_amount": 0.0,
                    "payment_status": "PENDING",
                })
                continue
            assigned_count += 1
            if assigned_count == n:
                payable = (final_total_dec - running_pay).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
                chg = (charges_dec - base_charge * Decimal(n - 1)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            else:
                payable = base_share
                chg = base_charge
                running_pay += payable
            allocations.append({
                "user_id": uid,
                "display_name": name,
                "food_subtotal": float(food_sub),
                "allocated_charges": float(chg),
                "payable_amount": float(payable),
                "payment_status": "PENDING",
            })
        return allocations

    # Individual split: each pays own food subtotal + proportional share of taxes/delivery/discount
    if subtotal_dec <= Decimal("0.00"):
        return [
            {
                "user_id": uid,
                "display_name": name,
                "food_subtotal": 0.0,
                "allocated_charges": 0.0,
                "payable_amount": 0.0,
                "payment_status": "PENDING",
            }
            for uid, name, _ in participant_subtotals
        ]

    contributors = [i for i, p in enumerate(participant_subtotals) if p[2] > 0]
    last_contrib_idx = contributors[-1] if contributors else -1
    running_charges = Decimal("0.00")
    for idx, (uid, name, food_sub) in enumerate(participant_subtotals):
        if food_sub <= Decimal("0.00"):
            chg = Decimal("0.00")
        elif idx == last_contrib_idx:
            chg = (charges_dec - running_charges).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        else:
            chg = (charges_dec * (food_sub / subtotal_dec)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            running_charges += chg
        payable = (food_sub + chg).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
        allocations.append({
            "user_id": uid,
            "display_name": name,
            "food_subtotal": float(food_sub),
            "allocated_charges": float(chg),
            "payable_amount": float(payable),
            "payment_status": "PENDING",
        })
    return allocations


# ==================== PUBLIC SERIALIZERS ====================


def _serialize_restaurant_brief(rest: Restaurant | None) -> dict[str, Any]:
    if not rest:
        return {"id": None, "name": "Unknown Restaurant", "cuisine": "", "city": "", "rating": 0.0, "is_open": False, "image_url": None}
    return {
        "id": rest.id,
        "name": rest.name,
        "cuisine": rest.cuisine,
        "city": rest.city,
        "rating": float(rest.rating),
        "open_hours": rest.open_hours,
        "is_open": bool(rest.is_open),
        "price_band": int(rest.price_band),
        "image_url": get_restaurant_image_url(rest.id, rest.cuisine),
    }


def _build_shared_cart_and_split(db: Session, group: FoodGroup, viewer_user_id: str) -> dict[str, Any]:
    """Batch-load members, users, contributions, items, and dishes in O(1) SQL queries."""
    members = db.scalars(
        select(FoodGroupMember)
        .where(FoodGroupMember.group_id == group.id, FoodGroupMember.status != "left")
        .order_by(FoodGroupMember.joined_at.asc())
    ).all()
    user_ids = [m.user_id for m in members]
    users_map = (
        {u.id: u for u in db.scalars(select(User).where(User.id.in_(user_ids))).all()}
        if user_ids
        else {}
    )
    contribs = db.scalars(
        select(FoodGroupContribution).where(FoodGroupContribution.group_id == group.id)
    ).all()
    contrib_by_user = {c.user_id: c for c in contribs}
    contrib_ids = [c.id for c in contribs]
    items = (
        db.scalars(
            select(FoodGroupContributionItem)
            .where(FoodGroupContributionItem.contribution_id.in_(contrib_ids))
            .order_by(FoodGroupContributionItem.created_at.asc())
        ).all()
        if contrib_ids
        else []
    )
    dish_ids = list({i.dish_id for i in items})
    dish_map = (
        {d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(dish_ids))).all()}
        if dish_ids
        else {}
    )
    items_by_contrib: dict[str, list[FoodGroupContributionItem]] = defaultdict(list)
    for it in items:
        items_by_contrib[it.contribution_id].append(it)

    participants_out: list[dict[str, Any]] = []
    participant_subtotals: list[tuple[str, str, Decimal]] = []
    group_subtotal_dec = Decimal("0.00")
    total_qty = 0

    for m in members:
        u = users_map.get(m.user_id)
        dname = _safe_display_name(u)
        c = contrib_by_user.get(m.user_id)
        c_items_raw = items_by_contrib.get(c.id, []) if c else []
        serialized_items: list[dict[str, Any]] = []
        p_sub_dec = Decimal("0.00")
        for it in c_items_raw:
            d = dish_map.get(it.dish_id)
            unit_p = _to_dec(it.unit_price_snapshot)
            line_p = (unit_p * int(it.quantity)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)
            p_sub_dec += line_p
            total_qty += int(it.quantity)
            serialized_items.append({
                "id": it.id,
                "dish_id": it.dish_id,
                "dish_name": d.name if d else it.dish_id,
                "current_price": float(d.price) if d else float(unit_p),
                "price_changed": bool(d and abs(float(d.price) - float(unit_p)) > 0.01),
                "unit_price": float(unit_p),
                "quantity": int(it.quantity),
                "line_total": float(line_p),
                "item_notes": it.item_notes,
                "veg_type": d.veg_type if d else "veg",
                "image_url": get_dish_image_url(it.dish_id, d.name if d else None),
            })

        group_subtotal_dec += p_sub_dec
        participant_subtotals.append((m.user_id, dname, p_sub_dec))
        participants_out.append({
            "user_id": m.user_id,
            "display_name": dname,
            "avatar_url": getattr(u, "profile_photo_url", None) if u else None,
            "role": m.role,
            "member_status": m.status,
            "joined_at": _as_utc(m.joined_at).isoformat(),
            "contribution_id": c.id if c else None,
            "contribution_status": c.status if c else "browsing",
            "subtotal": float(p_sub_dec),
            "item_count": sum(i["quantity"] for i in serialized_items),
            "items": serialized_items,
            "is_me": m.user_id == viewer_user_id,
        })

    # Reuse exact Twiggy Genie order totals formula (0 delivery fee on pickup)
    base_deliv = 0.0 if group.fulfillment_type == "pickup" else BASE_DELIVERY_FEE
    totals = compute_order_totals(float(group_subtotal_dec), GST_RATE, base_deliv, FREE_DELIVERY_THRESHOLD)
    subtotal_dec = _to_dec(totals["subtotal"])
    tax_dec = _to_dec(totals["tax_amount"])
    deliv_dec = _to_dec(totals["delivery_fee"])
    discount_dec = Decimal("0.00")
    final_dec = _to_dec(totals["total_amount"])

    splits = compute_cost_split(
        subtotal_dec,
        tax_dec,
        deliv_dec,
        discount_dec,
        final_dec,
        participant_subtotals,
        split_method=group.split_method,
    )
    split_by_user = {s["user_id"]: s for s in splits}
    for p in participants_out:
        p["split"] = split_by_user.get(p["user_id"])

    budget_info = None
    if group.budget is not None and group.budget > 0:
        b = _to_dec(group.budget)
        remaining = float((b - final_dec).quantize(_TWO_DP, rounding=ROUND_HALF_UP))
        util = round(float((final_dec / b) * Decimal("100")), 1)
        budget_info = {
            "budget": float(b),
            "hard_limit": bool(group.hard_budget_limit),
            "food_subtotal": float(subtotal_dec),
            "estimated_total": float(final_dec),
            "remaining": remaining,
            "utilization_pct": util,
            "exceeded": final_dec > b,
        }

    return {
        "group_id": group.id,
        "split_method": group.split_method,
        "participant_count": len(participants_out),
        "total_items": total_qty,
        "subtotal": float(subtotal_dec),
        "tax_amount": float(tax_dec),
        "delivery_fee": float(deliv_dec),
        "discount_amount": float(discount_dec),
        "final_total": float(final_dec),
        "payment_status": "PENDING",
        "budget_info": budget_info,
        "participants": participants_out,
        "splits": splits,
    }


def _serialize_group_summary(
    group: FoodGroup,
    rest: Restaurant | None,
    host: User | None,
    member_count: int,
    my_role: str,
    my_status: str,
    food_subtotal: float,
) -> dict[str, Any]:
    return {
        "id": group.id,
        "name": group.name,
        "description": group.description,
        "status": group.status,
        "host_user_id": group.host_user_id,
        "host_name": _safe_display_name(host),
        "my_role": my_role,
        "my_status": my_status,
        "restaurant": _serialize_restaurant_brief(rest),
        "invite_code_hint": group.invite_code_hint,
        "budget": group.budget,
        "hard_budget_limit": bool(group.hard_budget_limit),
        "min_order_amount": group.min_order_amount,
        "max_participants": int(group.max_participants),
        "participant_count": member_count,
        "fulfillment_type": group.fulfillment_type,
        "order_deadline": _as_utc(group.order_deadline).isoformat(),
        "split_method": group.split_method,
        "order_id": group.order_id,
        "food_subtotal": round(food_subtotal, 2),
        "created_at": _as_utc(group.created_at).isoformat(),
        "updated_at": _as_utc(group.updated_at).isoformat(),
    }


# ==================== GROUP CRUD & INVITATIONS ====================


def create_group(
    db: Session,
    host: User,
    name: str,
    restaurant_id: str,
    order_deadline: datetime,
    description: str | None = None,
    max_participants: int = 10,
    fulfillment_type: str = "delivery",
    delivery_address: str | None = None,
    budget: float | None = None,
    hard_budget_limit: bool = False,
    min_order_amount: float | None = None,
    split_method: str = "individual",
) -> dict[str, Any]:
    clean_name = name.strip()
    if len(clean_name) < 2:
        raise GroupError("Group name must be at least 2 characters.")
    clean_rest_id = restaurant_id.strip().upper()
    rest = db.get(Restaurant, clean_rest_id)
    if not rest:
        raise GroupError(f"Restaurant '{clean_rest_id}' not found.", status_code=404)
    if not rest.is_open:
        raise GroupError(f"'{rest.name}' is currently closed. Please choose an open restaurant.", status_code=409)

    dl = _as_utc(order_deadline)
    if dl <= _utcnow() + timedelta(minutes=2):
        raise GroupError("Order deadline must be in the future.")

    raw_code = _generate_invite_code()
    code_hash = hash_invite_token(raw_code)
    group_id = f"grp_{uuid.uuid4().hex[:12]}"
    now = _utcnow()

    group = FoodGroup(
        id=group_id,
        name=clean_name,
        description=(description.strip() if description else None),
        host_user_id=host.id,
        restaurant_id=rest.id,
        invite_code_hash=code_hash,
        invite_code_hint=raw_code[-4:],
        status="OPEN",
        budget=(float(budget) if budget is not None and budget > 0 else None),
        hard_budget_limit=bool(hard_budget_limit),
        min_order_amount=(float(min_order_amount) if min_order_amount is not None and min_order_amount > 0 else None),
        max_participants=max(2, min(50, int(max_participants))),
        fulfillment_type=("pickup" if fulfillment_type == "pickup" else "delivery"),
        delivery_address=(delivery_address.strip() if delivery_address else host.address),
        order_deadline=dl,
        split_method=("equal" if split_method == "equal" else "individual"),
        created_at=now,
        updated_at=now,
    )
    db.add(group)
    db.flush()

    db.add(FoodGroupMember(
        id=str(uuid.uuid4()),
        group_id=group_id,
        user_id=host.id,
        role="host",
        status="joined",
        joined_at=now,
    ))
    db.add(FoodGroupContribution(
        id=str(uuid.uuid4()),
        group_id=group_id,
        user_id=host.id,
        status="browsing",
        subtotal=0.0,
    ))
    db.add(FoodGroupInvitation(
        id=str(uuid.uuid4()),
        group_id=group_id,
        token_hash=code_hash,
        created_by_user_id=host.id,
        max_uses=group.max_participants,
        uses_count=0,
        is_active=True,
        expires_at=dl,
    ))
    _log_activity(db, group_id, host.id, "group_created", f"{_safe_display_name(host)} created group '{clean_name}' for {rest.name}.")
    db.commit()
    db.refresh(group)

    detail = get_group_detail(db, group.id, host.id)
    detail["invite_code"] = raw_code  # Returned ONLY on creation/rotation
    return detail


def list_user_groups(db: Session, user: User, limit: int = 30, offset: int = 0) -> dict[str, Any]:
    """List groups the authenticated user belongs to, with real dashboard stats."""
    memberships = db.scalars(
        select(FoodGroupMember)
        .where(FoodGroupMember.user_id == user.id, FoodGroupMember.status != "left")
    ).all()
    if not memberships:
        return {
            "stats": {"active_groups": 0, "groups_joined": 0, "pending_contributions": 0, "completed_group_orders": 0},
            "groups": [],
            "recent_orders": [],
            "notifications": [],
            "activity": [],
        }

    group_ids = [m.group_id for m in memberships]
    member_by_group = {m.group_id: m for m in memberships}
    groups = db.scalars(
        select(FoodGroup)
        .where(FoodGroup.id.in_(group_ids))
        .order_by(FoodGroup.updated_at.desc())
    ).all()

    for g in groups:
        sync_group_status(db, g, commit=False)
    db.commit()

    rest_ids = list({g.restaurant_id for g in groups})
    host_ids = list({g.host_user_id for g in groups})
    rest_map = {r.id: r for r in db.scalars(select(Restaurant).where(Restaurant.id.in_(rest_ids))).all()}
    host_map = {u.id: u for u in db.scalars(select(User).where(User.id.in_(host_ids))).all()}

    member_counts = dict(
        db.execute(
            select(FoodGroupMember.group_id, func.count(FoodGroupMember.id))
            .where(FoodGroupMember.group_id.in_(group_ids), FoodGroupMember.status != "left")
            .group_by(FoodGroupMember.group_id)
        ).all()
    )
    subtotals = dict(
        db.execute(
            select(FoodGroupContribution.group_id, func.coalesce(func.sum(FoodGroupContribution.subtotal), 0.0))
            .where(FoodGroupContribution.group_id.in_(group_ids))
            .group_by(FoodGroupContribution.group_id)
        ).all()
    )
    my_contribs = {
        c.group_id: c
        for c in db.scalars(
            select(FoodGroupContribution).where(
                FoodGroupContribution.group_id.in_(group_ids),
                FoodGroupContribution.user_id == user.id,
            )
        ).all()
    }

    summaries = [
        _serialize_group_summary(
            g,
            rest_map.get(g.restaurant_id),
            host_map.get(g.host_user_id),
            int(member_counts.get(g.id, 1)),
            member_by_group[g.id].role,
            (my_contribs[g.id].status if g.id in my_contribs else member_by_group[g.id].status),
            float(subtotals.get(g.id, 0.0) or 0.0),
        )
        for g in groups
    ]

    active_groups = sum(1 for g in groups if g.status in _EDITABLE_GROUP_STATUSES | {"LOCKED", "CHECKOUT_PENDING"})
    completed_orders = sum(1 for g in groups if g.status == "DELIVERED" or (g.order_id and g.status != "CANCELLED"))
    pending_contribs = sum(
        1 for g in groups
        if g.status in _EDITABLE_GROUP_STATUSES and (g.id not in my_contribs or my_contribs[g.id].status in {"browsing", "added_items", "pending"})
    )

    notifs = db.scalars(
        select(FoodGroupNotification)
        .where(FoodGroupNotification.user_id == user.id)
        .order_by(FoodGroupNotification.created_at.desc())
        .limit(15)
    ).all()
    recent_acts = db.scalars(
        select(FoodGroupActivity)
        .where(FoodGroupActivity.group_id.in_(group_ids))
        .order_by(FoodGroupActivity.created_at.desc())
        .limit(15)
    ).all()
    group_name_map = {g.id: g.name for g in groups}

    page = summaries[max(0, int(offset)) : max(0, int(offset)) + max(1, min(50, int(limit)))]
    return {
        "stats": {
            "active_groups": active_groups,
            "groups_joined": len(groups),
            "pending_contributions": pending_contribs,
            "completed_group_orders": completed_orders,
        },
        "groups": page,
        "recent_orders": [s for s in summaries if s["order_id"]][:10],
        "notifications": [
            {
                "id": n.id,
                "group_id": n.group_id,
                "group_name": group_name_map.get(n.group_id, "Group"),
                "event_type": n.event_type,
                "message": n.message,
                "is_read": bool(n.is_read),
                "created_at": _as_utc(n.created_at).isoformat(),
            }
            for n in notifs
        ],
        "activity": [
            {
                "id": a.id,
                "group_id": a.group_id,
                "group_name": group_name_map.get(a.group_id, "Group"),
                "action": a.action,
                "summary": a.summary,
                "created_at": _as_utc(a.created_at).isoformat(),
            }
            for a in recent_acts
        ],
    }


def get_group_detail(db: Session, group_id: str, user_id: str) -> dict[str, Any]:
    group, member = require_member(db, group_id, user_id)
    rest = db.get(Restaurant, group.restaurant_id)
    host = db.get(User, group.host_user_id)
    cart_split = _build_shared_cart_and_split(db, group, user_id)

    order_info = None
    if group.order_id:
        order = db.get(Order, group.order_id)
        if order:
            events = db.scalars(
                select(OrderTracking)
                .where(OrderTracking.order_id == order.id)
                .order_by(OrderTracking.timestamp.asc())
            ).all()
            order_info = {
                "id": order.id,
                "status": order.status,
                "total_amount": float(order.total_amount),
                "eta_minutes": int(order.eta_minutes),
                "created_at": _as_utc(order.created_at).isoformat(),
                "tracking_events": [
                    {"status": e.status, "note": e.note, "timestamp": _as_utc(e.timestamp).isoformat()}
                    for e in events
                ],
            }

    return {
        "id": group.id,
        "name": group.name,
        "description": group.description,
        "status": group.status,
        "host_user_id": group.host_user_id,
        "host_name": _safe_display_name(host),
        "is_host": group.host_user_id == user_id,
        "my_role": member.role,
        "my_status": member.status,
        "restaurant": _serialize_restaurant_brief(rest),
        "invite_code_hint": group.invite_code_hint,
        "budget": group.budget,
        "hard_budget_limit": bool(group.hard_budget_limit),
        "min_order_amount": group.min_order_amount,
        "max_participants": int(group.max_participants),
        "participant_count": cart_split["participant_count"],
        "fulfillment_type": group.fulfillment_type,
        "delivery_address": group.delivery_address if group.host_user_id == user_id else None,
        "order_deadline": _as_utc(group.order_deadline).isoformat(),
        "split_method": group.split_method,
        "order_id": group.order_id,
        "order": order_info,
        "cart": cart_split,
        "created_at": _as_utc(group.created_at).isoformat(),
        "updated_at": _as_utc(group.updated_at).isoformat(),
    }


def preview_invite(db: Session, raw_code: str, client_ip: str = "unknown") -> dict[str, Any]:
    """Public-safe, rate-limited, non-enumerable invitation preview.

    Never exposes emails, phones, addresses, member lists, or whether an invalid/inactive/expired
    code ever existed. All non-joinable states return the exact same 404 error message.
    """
    check_persistent_rate_limit(
        db,
        f"invite_preview:{_hash_rate_limit_subject(client_ip)}",
        *_INVITE_PREVIEW_RATE_LIMIT,
    )
    clean = (raw_code or "").strip().upper()
    if len(clean) < 4:
        raise GroupError(_NON_ENUMERABLE_INVITE_ERROR, status_code=404, code="invalid_invite")
    code_hash = hash_invite_token(clean)
    inv = db.scalar(select(FoodGroupInvitation).where(FoodGroupInvitation.token_hash == code_hash))
    if not inv:
        raise GroupError(_NON_ENUMERABLE_INVITE_ERROR, status_code=404, code="invalid_invite")
    group = db.get(FoodGroup, inv.group_id)
    if not group:
        raise GroupError(_NON_ENUMERABLE_INVITE_ERROR, status_code=404, code="invalid_invite")
    sync_group_status(db, group, commit=True)

    count = int(
        db.scalar(
            select(func.count(FoodGroupMember.id)).where(
                FoodGroupMember.group_id == group.id, FoodGroupMember.status != "left"
            )
        ) or 0
    )
    expired = (not inv.is_active) or (_utcnow() >= _as_utc(inv.expires_at)) or (group.status not in _EDITABLE_GROUP_STATUSES)
    full = count >= int(group.max_participants)
    exhausted = inv.max_uses is not None and inv.uses_count >= inv.max_uses
    if expired or full or exhausted:
        raise GroupError(_NON_ENUMERABLE_INVITE_ERROR, status_code=404, code="invalid_invite")

    rest = db.get(Restaurant, group.restaurant_id)
    host = db.get(User, group.host_user_id)
    return {
        "group_id": group.id,
        "name": group.name,
        "restaurant": _serialize_restaurant_brief(rest),
        "host_name": _safe_display_name(host),
        "participant_count": count,
        "max_participants": int(group.max_participants),
        "order_deadline": _as_utc(group.order_deadline).isoformat(),
        "status": group.status,
        "is_joinable": True,
        "reason": None,
    }


def join_group_by_code(db: Session, user: User, raw_code: str) -> dict[str, Any]:
    check_persistent_rate_limit(db, f"join:{_hash_rate_limit_subject(user.id)}", *_JOIN_RATE_LIMIT)
    clean = (raw_code or "").strip().upper()
    if len(clean) < 4:
        raise GroupError("Please enter a valid invitation code.", status_code=400)

    code_hash = hash_invite_token(clean)
    inv = db.scalar(select(FoodGroupInvitation).where(FoodGroupInvitation.token_hash == code_hash))
    if not inv or not inv.is_active:
        raise GroupError("Invalid or revoked group invitation code.", status_code=404, code="invalid_invite")
    if _utcnow() >= _as_utc(inv.expires_at):
        raise GroupError("This invitation has expired.", status_code=410, code="invite_expired")

    group = db.get(FoodGroup, inv.group_id)
    if not group:
        raise GroupError("Group not found.", status_code=404)
    sync_group_status(db, group, commit=True)
    if group.status not in _EDITABLE_GROUP_STATUSES:
        raise GroupError(f"Cannot join group in status '{group.status}'.", status_code=409, code="group_closed")

    existing = db.scalar(
        select(FoodGroupMember).where(FoodGroupMember.group_id == group.id, FoodGroupMember.user_id == user.id)
    )
    if existing and existing.status != "left":
        raise GroupError("You are already a member of this group.", status_code=409, code="already_member")

    active_count = int(
        db.scalar(
            select(func.count(FoodGroupMember.id)).where(
                FoodGroupMember.group_id == group.id, FoodGroupMember.status != "left"
            )
        ) or 0
    )
    if active_count >= int(group.max_participants):
        raise GroupError("This group is full.", status_code=409, code="group_full")
    if inv.max_uses is not None and inv.uses_count >= inv.max_uses:
        raise GroupError("This invitation has reached its usage limit.", status_code=409, code="invite_exhausted")

    now = _utcnow()
    if existing:
        existing.status = "joined"
        existing.joined_at = now
    else:
        db.add(FoodGroupMember(
            id=str(uuid.uuid4()),
            group_id=group.id,
            user_id=user.id,
            role="member",
            status="joined",
            joined_at=now,
        ))
    _get_or_create_contribution(db, group.id, user.id)
    inv.uses_count = int(inv.uses_count) + 1
    _log_activity(db, group.id, user.id, "member_joined", f"{_safe_display_name(user)} joined the group.")
    _notify_members(
        db,
        group.id,
        _active_member_ids(db, group.id),
        "member_joined",
        f"{_safe_display_name(user)} joined '{group.name}'.",
        exclude_user_id=user.id,
    )
    db.commit()
    return get_group_detail(db, group.id, user.id)


def rotate_invite(db: Session, group_id: str, host: User, active: bool = True) -> dict[str, Any]:
    check_persistent_rate_limit(db, f"invite:{_hash_rate_limit_subject(host.id)}", *_INVITE_RATE_LIMIT)
    group, _ = require_host(db, group_id, host.id)
    if group.status not in _EDITABLE_GROUP_STATUSES:
        raise GroupError("Cannot manage invitations after group is closed.", status_code=409)

    for inv in db.scalars(select(FoodGroupInvitation).where(FoodGroupInvitation.group_id == group.id)).all():
        inv.is_active = False

    if not active:
        _log_activity(db, group.id, host.id, "invite_disabled", "Host disabled invitations.")
        db.commit()
        return {"group_id": group.id, "active": False, "invite_code": None}

    raw_code = _generate_invite_code()
    code_hash = hash_invite_token(raw_code)
    group.invite_code_hash = code_hash
    group.invite_code_hint = raw_code[-4:]
    group.updated_at = _utcnow()
    db.add(FoodGroupInvitation(
        id=str(uuid.uuid4()),
        group_id=group.id,
        token_hash=code_hash,
        created_by_user_id=host.id,
        max_uses=group.max_participants,
        uses_count=0,
        is_active=True,
        expires_at=group.order_deadline,
    ))
    _log_activity(db, group.id, host.id, "invite_rotated", "Host generated a new invitation code.")
    db.commit()
    return {
        "group_id": group.id,
        "active": True,
        "invite_code": raw_code,
        "invite_code_hint": group.invite_code_hint,
        "expires_at": _as_utc(group.order_deadline).isoformat(),
    }


def update_group_settings(db: Session, group_id: str, host: User, updates: dict[str, Any]) -> dict[str, Any]:
    group, _ = require_host(db, group_id, host.id)
    if group.status in _TERMINAL_GROUP_STATUSES | {"PLACED", "PREPARING", "OUT_FOR_DELIVERY"}:
        raise GroupError("Group settings can no longer be edited after order placement.", status_code=409)
    if updates.get("name"):
        group.name = updates["name"].strip()
    if "description" in updates and updates["description"] is not None:
        group.description = updates["description"].strip() or None
    if "budget" in updates:
        b = updates["budget"]
        group.budget = float(b) if b is not None and float(b) > 0 else None
    if "hard_budget_limit" in updates and updates["hard_budget_limit"] is not None:
        group.hard_budget_limit = bool(updates["hard_budget_limit"])
    if "min_order_amount" in updates:
        m = updates["min_order_amount"]
        group.min_order_amount = float(m) if m is not None and float(m) > 0 else None
    if "max_participants" in updates and updates["max_participants"] is not None:
        group.max_participants = max(2, min(50, int(updates["max_participants"])))
    if updates.get("split_method") in {"individual", "equal"}:
        group.split_method = updates["split_method"]
    if updates.get("fulfillment_type") in {"delivery", "pickup"}:
        group.fulfillment_type = updates["fulfillment_type"]
    if "delivery_address" in updates and updates["delivery_address"] is not None:
        group.delivery_address = updates["delivery_address"].strip() or None
    if updates.get("order_deadline") is not None and group.status in _EDITABLE_GROUP_STATUSES:
        dl = _as_utc(updates["order_deadline"])
        if dl <= _utcnow() + timedelta(minutes=2):
            raise GroupError("New deadline must be in the future.")
        group.order_deadline = dl
        if group.status == "CLOSING_SOON" and (dl - _utcnow()) > timedelta(minutes=30):
            group.status = "OPEN"
    group.updated_at = _utcnow()
    _log_activity(db, group.id, host.id, "settings_updated", f"{_safe_display_name(host)} updated group settings.")
    db.commit()
    return get_group_detail(db, group.id, host.id)


# ==================== CONTRIBUTIONS & ITEMS (STRICT OWNERSHIP) ====================


def add_contribution_item(
    db: Session,
    group_id: str,
    user: User,
    dish_id: str,
    quantity: int = 1,
    item_notes: str | None = None,
    target_contribution_id: str | None = None,
) -> dict[str, Any]:
    group, member = require_member(db, group_id, user.id)
    if group.status not in _EDITABLE_GROUP_STATUSES:
        raise GroupError(f"Group is '{group.status}' and is not accepting dish changes.", status_code=409, code="group_locked")
    if quantity < 1 or quantity > 30:
        raise GroupError("Quantity must be between 1 and 30.")

    contrib = _get_or_create_contribution(db, group.id, user.id)
    # Strict ownership: even the host cannot add into another participant's contribution!
    if target_contribution_id and target_contribution_id != contrib.id:
        raise GroupError("You can only modify your own food contribution.", status_code=403, code="ownership_violation")

    clean_dish_id = dish_id.strip().upper()
    dish = db.get(Dish, clean_dish_id)
    if not dish:
        raise GroupError(f"Dish '{clean_dish_id}' not found.", status_code=404)
    if dish.restaurant_id != group.restaurant_id:
        raise GroupError("All group dishes must come from the group's selected restaurant.", status_code=400, code="wrong_restaurant")

    rest = db.get(Restaurant, group.restaurant_id)
    if not rest or not rest.is_open:
        raise GroupError("This restaurant is currently closed.", status_code=409, code="restaurant_closed")

    # Enforce user's allergen restrictions conservatively on backend:
    # - `conflict`: ALWAYS blocked.
    # - `unknown` (incomplete allergen metadata): BLOCKED when user has active restrictions;
    #   allowed with warning when user has no restrictions.
    user_allergens = normalize_allergens(json.loads(user.allergens_json or "[]"))
    dish_allergens = json.loads(dish.allergens_json or "[]")
    r_cc = extract_restaurant_cross_contact(sanitize_untrusted_text(rest.description)[0])
    safety = check_allergen_safety(dish_allergens, dish.allergen_status, user_allergens, dish.name, restaurant_cross_contact=r_cc)
    if safety["status"] == "conflict":
        raise GroupError(
            f"Allergen conflict: '{dish.name}' contains restricted allergen(s) ({', '.join(safety['conflicts'])}).",
            status_code=400,
            code="allergen_conflict",
        )
    if safety["status"] == "unknown" and user_allergens:
        raise GroupError(
            f"Allergen safety unknown: '{dish.name}' has incomplete allergen metadata and cannot be verified "
            f"against your restrictions ({', '.join(user_allergens)}).",
            status_code=400,
            code="allergen_unknown",
        )

    existing = db.scalar(
        select(FoodGroupContributionItem).where(
            FoodGroupContributionItem.contribution_id == contrib.id,
            FoodGroupContributionItem.dish_id == dish.id,
        )
    )
    new_qty = min(30, (existing.quantity + quantity) if existing else quantity)

    # Hard budget limit check if host explicitly enabled it
    if group.hard_budget_limit and group.budget:
        current_group_sub = Decimal(str(
            db.scalar(
                select(func.coalesce(func.sum(FoodGroupContribution.subtotal), 0.0)).where(
                    FoodGroupContribution.group_id == group.id
                )
            ) or 0.0
        ))
        delta = _to_dec(dish.price) * Decimal(quantity)
        base_deliv = 0.0 if group.fulfillment_type == "pickup" else BASE_DELIVERY_FEE
        est_total = compute_order_totals(float(current_group_sub + delta), GST_RATE, base_deliv, FREE_DELIVERY_THRESHOLD)["total_amount"]
        if est_total > float(group.budget) + 0.01:
            raise GroupError(
                f"Adding this item would exceed the group's hard budget of ₹{group.budget:.2f} (est. ₹{est_total:.2f}).",
                status_code=400,
                code="budget_exceeded",
            )

    if existing:
        existing.quantity = new_qty
        existing.unit_price_snapshot = float(dish.price)
        if item_notes is not None:
            existing.item_notes = item_notes.strip()[:240] or None
        existing.updated_at = _utcnow()
    else:
        db.add(FoodGroupContributionItem(
            id=str(uuid.uuid4()),
            contribution_id=contrib.id,
            dish_id=dish.id,
            quantity=new_qty,
            unit_price_snapshot=float(dish.price),
            item_notes=(item_notes.strip()[:240] if item_notes else None),
        ))
    db.flush()
    _recalc_contribution(db, contrib, member)
    _log_activity(db, group.id, user.id, "item_added", f"{_safe_display_name(user)} added {dish.name} (×{quantity}).")
    _notify_members(
        db, group.id, _active_member_ids(db, group.id), "item_added",
        f"{_safe_display_name(user)} added {dish.name} to '{group.name}'.",
        exclude_user_id=user.id,
    )
    db.commit()
    return get_group_detail(db, group.id, user.id)


def update_contribution_item(
    db: Session,
    group_id: str,
    item_id: str,
    user: User,
    quantity: int | None = None,
    item_notes: str | None = None,
) -> dict[str, Any]:
    group, member = require_member(db, group_id, user.id)
    if group.status not in _EDITABLE_GROUP_STATUSES:
        raise GroupError(f"Group is '{group.status}' and contributions are locked.", status_code=409)

    item = db.get(FoodGroupContributionItem, item_id)
    if not item:
        raise GroupError("Contribution item not found.", status_code=404)
    contrib = db.get(FoodGroupContribution, item.contribution_id)
    if not contrib or contrib.group_id != group.id:
        raise GroupError("Contribution item does not belong to this group.", status_code=404)
    # STRICT ownership: even the host cannot modify another member's item!
    if contrib.user_id != user.id:
        raise GroupError("Forbidden: you can only edit your own food selection.", status_code=403, code="ownership_violation")

    if quantity is not None:
        if quantity <= 0:
            db.delete(item)
        else:
            item.quantity = min(30, int(quantity))
            item.updated_at = _utcnow()
    if item_notes is not None and quantity != 0:
        item.item_notes = item_notes.strip()[:240] or None
        item.updated_at = _utcnow()
    db.flush()
    _recalc_contribution(db, contrib, member)
    db.commit()
    return get_group_detail(db, group.id, user.id)


def delete_contribution_item(db: Session, group_id: str, item_id: str, user: User) -> dict[str, Any]:
    return update_contribution_item(db, group_id, item_id, user, quantity=0)


def update_contribution_status(
    db: Session,
    group_id: str,
    contribution_id: str,
    user: User,
    status: str,
    notes: str | None = None,
) -> dict[str, Any]:
    group, member = require_member(db, group_id, user.id)
    if group.status not in _EDITABLE_GROUP_STATUSES:
        raise GroupError(f"Group is '{group.status}' and contributions are locked.", status_code=409)
    contrib = db.get(FoodGroupContribution, contribution_id)
    if not contrib or contrib.group_id != group.id:
        raise GroupError("Contribution not found in this group.", status_code=404)
    # STRICT ownership check
    if contrib.user_id != user.id:
        raise GroupError("Forbidden: you can only submit or update your own contribution.", status_code=403, code="ownership_violation")

    clean_status = status.strip().lower()
    if clean_status not in {"browsing", "added_items", "submitted", "cancelled"}:
        raise GroupError("Invalid contribution status.", status_code=400)
    contrib.status = clean_status
    if notes is not None:
        contrib.notes = notes.strip()[:240] or None
    contrib.updated_at = _utcnow()
    member.status = clean_status
    if clean_status == "submitted":
        _log_activity(db, group.id, user.id, "contribution_submitted", f"{_safe_display_name(user)} submitted their food selection.")
        _notify_members(
            db, group.id, _active_member_ids(db, group.id), "contribution_submitted",
            f"{_safe_display_name(user)} submitted their selection for '{group.name}'.",
            exclude_user_id=user.id,
        )
    db.commit()
    return get_group_detail(db, group.id, user.id)


# ==================== HOST CONTROLS, LEAVE & CHECKOUT ====================


def lock_group(db: Session, group_id: str, host: User, locked: bool = True) -> dict[str, Any]:
    group, _ = require_host(db, group_id, host.id)
    if group.order_id:
        raise GroupError("Group order has already been placed.", status_code=409)
    if group.status == "CANCELLED":
        raise GroupError("Cancelled groups cannot be locked or reopened.", status_code=409)

    group.status = "LOCKED" if locked else "OPEN"
    group.updated_at = _utcnow()
    action = "group_locked" if locked else "group_unlocked"
    msg = f"{_safe_display_name(host)} {'locked' if locked else 'reopened'} ordering for '{group.name}'."
    _log_activity(db, group.id, host.id, action, msg)
    _notify_members(db, group.id, _active_member_ids(db, group.id), action, msg, exclude_user_id=host.id)
    db.commit()
    return get_group_detail(db, group.id, host.id)


def remove_member(db: Session, group_id: str, host: User, target_user_id: str) -> dict[str, Any]:
    group, _ = require_host(db, group_id, host.id)
    if group.order_id:
        raise GroupError("Cannot remove members after the group order is placed.", status_code=409)
    if target_user_id == host.id:
        raise GroupError("Host cannot remove themselves. Cancel the group instead.", status_code=400)
    target = db.scalar(
        select(FoodGroupMember).where(
            FoodGroupMember.group_id == group.id,
            FoodGroupMember.user_id == target_user_id,
            FoodGroupMember.status != "left",
        )
    )
    if not target:
        raise GroupError("Member not found in this group.", status_code=404)
    target.status = "left"
    contrib = db.scalar(
        select(FoodGroupContribution).where(
            FoodGroupContribution.group_id == group.id,
            FoodGroupContribution.user_id == target_user_id,
        )
    )
    if contrib:
        for it in list(contrib.items):
            db.delete(it)
        contrib.subtotal = 0.0
        contrib.status = "cancelled"
    t_user = db.get(User, target_user_id)
    _log_activity(db, group.id, host.id, "member_removed", f"{_safe_display_name(t_user)} was removed by host.")
    db.commit()
    return get_group_detail(db, group.id, host.id)


def leave_group(db: Session, group_id: str, user: User) -> dict[str, Any]:
    group, member = require_member(db, group_id, user.id)
    if group.order_id:
        raise GroupError("Cannot leave after the group order has been placed.", status_code=409)
    if member.role == "host":
        raise GroupError("Hosts cannot leave their own group. Cancel the group instead.", status_code=400)
    member.status = "left"
    contrib = db.scalar(
        select(FoodGroupContribution).where(
            FoodGroupContribution.group_id == group.id,
            FoodGroupContribution.user_id == user.id,
        )
    )
    if contrib:
        for it in list(contrib.items):
            db.delete(it)
        contrib.subtotal = 0.0
        contrib.status = "cancelled"
    _log_activity(db, group.id, user.id, "member_left", f"{_safe_display_name(user)} left the group.")
    db.commit()
    return {"ok": True, "group_id": group.id}


def cancel_group(db: Session, group_id: str, host: User, reason: str = "Cancelled by host") -> dict[str, Any]:
    group, _ = require_host(db, group_id, host.id)
    if group.order_id:
        raise GroupError("Order has already been placed. Manage it in Track Orders.", status_code=409)
    group.status = "CANCELLED"
    group.updated_at = _utcnow()
    for inv in db.scalars(select(FoodGroupInvitation).where(FoodGroupInvitation.group_id == group.id)).all():
        inv.is_active = False
    _log_activity(db, group.id, host.id, "group_cancelled", f"Group cancelled: {reason}")
    _notify_members(
        db, group.id, _active_member_ids(db, group.id), "group_cancelled",
        f"'{group.name}' was cancelled by the host ({reason}).",
        exclude_user_id=host.id,
    )
    db.commit()
    return get_group_detail(db, group.id, host.id)


def checkout_group_order(db: Session, group_id: str, host: User, delivery_address: str | None = None) -> dict[str, Any]:
    """Transactionally finalize ONE combined Twiggy Genie Order for all group contributions."""
    group, _ = require_host(db, group_id, host.id)
    if group.order_id:
        raise GroupError("This group order has already been placed.", status_code=409, code="duplicate_checkout")
    if group.status == "CANCELLED":
        raise GroupError("Cannot check out a cancelled group.", status_code=409)

    rest = db.get(Restaurant, group.restaurant_id)
    if not rest or not rest.is_open:
        raise GroupError("Cannot check out because the selected restaurant is currently closed.", status_code=409, code="restaurant_closed")

    active_members = db.scalars(
        select(FoodGroupMember).where(FoodGroupMember.group_id == group.id, FoodGroupMember.status != "left")
    ).all()
    active_user_ids = [m.user_id for m in active_members]
    users_map = {u.id: u for u in db.scalars(select(User).where(User.id.in_(active_user_ids))).all()}

    contribs = db.scalars(
        select(FoodGroupContribution).where(
            FoodGroupContribution.group_id == group.id,
            FoodGroupContribution.user_id.in_(active_user_ids),
        )
    ).all()
    contrib_ids = [c.id for c in contribs]
    raw_items = (
        db.scalars(
            select(FoodGroupContributionItem).where(FoodGroupContributionItem.contribution_id.in_(contrib_ids))
        ).all()
        if contrib_ids
        else []
    )
    if not raw_items:
        raise GroupError("Cannot check out an empty group order. Add at least one dish first.", status_code=400, code="empty_group")

    dish_ids = list({i.dish_id for i in raw_items})
    dish_map = {d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(dish_ids))).all()}
    contrib_by_id = {c.id: c for c in contribs}
    r_cc = extract_restaurant_cross_contact(sanitize_untrusted_text(rest.description)[0])

    # Revalidate every dish, fresh DB price, restaurant consistency, and member allergen safety
    aggregated: dict[str, dict[str, Any]] = {}
    recalc_subtotal = Decimal("0.00")
    for it in raw_items:
        d = dish_map.get(it.dish_id)
        if not d:
            raise GroupError(f"Dish '{it.dish_id}' is no longer available.", status_code=400, code="dish_unavailable")
        if d.restaurant_id != rest.id:
            raise GroupError("Mixed-restaurant items detected. Checkout blocked.", status_code=400)
        owner_c = contrib_by_id[it.contribution_id]
        owner = users_map.get(owner_c.user_id)
        if owner:
            u_alg = normalize_allergens(json.loads(owner.allergens_json or "[]"))
            d_alg = json.loads(d.allergens_json or "[]")
            safety = check_allergen_safety(d_alg, d.allergen_status, u_alg, d.name, restaurant_cross_contact=r_cc)
            if safety["status"] == "conflict":
                raise GroupError(
                    f"Allergen conflict detected for a participant on '{d.name}'. Resolve before checkout.",
                    status_code=400,
                    code="allergen_conflict",
                )
            if safety["status"] == "unknown" and u_alg:
                raise GroupError(
                    f"Allergen safety unknown for a participant on '{d.name}' (incomplete allergen metadata). Resolve before checkout.",
                    status_code=400,
                    code="allergen_unknown",
                )
        fresh_price = _to_dec(d.price)
        it.unit_price_snapshot = float(fresh_price)
        line = fresh_price * int(it.quantity)
        recalc_subtotal += line
        agg = aggregated.setdefault(d.id, {"dish": d, "qty": 0, "unit_price": fresh_price})
        agg["qty"] += int(it.quantity)

    base_deliv = 0.0 if group.fulfillment_type == "pickup" else BASE_DELIVERY_FEE
    totals = compute_order_totals(float(recalc_subtotal), GST_RATE, base_deliv, FREE_DELIVERY_THRESHOLD)
    if group.min_order_amount and totals["subtotal"] < float(group.min_order_amount):
        raise GroupError(
            f"Minimum order amount for this group is ₹{group.min_order_amount:.2f} (current subtotal ₹{totals['subtotal']:.2f}).",
            status_code=400,
        )
    if group.hard_budget_limit and group.budget and totals["total_amount"] > float(group.budget) + 0.01:
        raise GroupError(
            f"Group total ₹{totals['total_amount']:.2f} exceeds hard budget ₹{group.budget:.2f}.",
            status_code=400,
        )

    final_addr = (delivery_address or group.delivery_address or host.address or rest.city).strip()
    if group.fulfillment_type == "pickup":
        final_addr = f"Pickup — {rest.name}, {rest.city}"

    now = _utcnow()
    order_id = f"ORD-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    idem_key = f"group:{group.id}"
    order = Order(
        id=order_id,
        user_id=host.id,
        restaurant_id=rest.id,
        status="PLACED",
        subtotal=totals["subtotal"],
        tax_amount=totals["tax_amount"],
        delivery_fee=totals["delivery_fee"],
        discount_amount=0.0,
        refund_amount=0.0,
        payment_status="PENDING",
        total_amount=totals["total_amount"],
        delivery_address=final_addr[:255],
        eta_minutes=35 if group.fulfillment_type == "delivery" else 20,
        idempotency_key=idem_key,
        confirmation_token=f"grp_cfm_{uuid.uuid4().hex[:16]}",
        confirmed_at=now,
        created_at=now,
        updated_at=now,
    )
    try:
        db.add(order)
        db.flush()

        for did, info in aggregated.items():
            d = info["dish"]
            up = info["unit_price"]
            qty = info["qty"]
            db.add(OrderItem(
                id=str(uuid.uuid4()),
                order_id=order.id,
                dish_id=did,
                dish_name=d.name,
                quantity=qty,
                unit_price=float(up),
                line_total=float((up * Decimal(qty)).quantize(_TWO_DP, rounding=ROUND_HALF_UP)),
            ))

        db.add(OrderTracking(
            id=str(uuid.uuid4()),
            order_id=order.id,
            status="PLACED",
            note=f"Combined Group Food Share order placed for '{group.name}' ({len(active_members)} participants). Payment pending.",
            timestamp=now,
        ))

        # Update contributions & group atomically
        for c in contribs:
            _recalc_contribution(db, c)
        group.order_id = order.id
        group.status = "PLACED"
        group.updated_at = now
        for inv in db.scalars(select(FoodGroupInvitation).where(FoodGroupInvitation.group_id == group.id)).all():
            inv.is_active = False

        _log_activity(db, group.id, host.id, "order_placed", f"Combined order {order.id} placed (₹{totals['total_amount']:.2f}). Payment pending.")
        _notify_members(
            db, group.id, active_user_ids, "order_placed",
            f"Group order {order.id} for '{group.name}' is placed! Total: ₹{totals['total_amount']:.2f} (payment pending).",
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise GroupError(
            "This group order has already been placed.",
            status_code=409,
            code="duplicate_checkout",
        ) from exc
    return get_group_detail(db, group.id, host.id)


# ==================== GROUP AI RECOMMENDATIONS ====================


def get_group_ai_recommendations(
    db: Session,
    group_id: str,
    user: User,
    prompt: str,
) -> dict[str, Any]:
    """Recommend dishes strictly from the group's restaurant respecting anonymized member diets & allergens."""
    group, _ = require_member(db, group_id, user.id)
    rest = db.get(Restaurant, group.restaurant_id)
    if not rest:
        raise GroupError("Restaurant not found.", status_code=404)

    # Anonymized dietary/allergen union across active members (never exposes who has which restriction!)
    active_ids = _active_member_ids(db, group.id)
    members = db.scalars(select(User).where(User.id.in_(active_ids))).all() if active_ids else [user]
    merged_allergens = normalize_allergens([
        a for m in members for a in json.loads(m.allergens_json or "[]")
    ])
    member_diets = {m.diet.lower() for m in members if m.diet}
    low = (prompt or "").lower()

    # Check if prompt explicitly asks for vegetarian / low spice / allergen
    require_veg = "veg" in low and "non-veg" not in low and "non veg" not in low
    if "jain" in low:
        effective_diet = "jain"
    elif require_veg:
        effective_diet = "veg"
    elif "jain" in member_diets:
        effective_diet = "jain"
    elif "veg" in member_diets and "nonveg" not in member_diets:
        effective_diet = "veg"
    else:
        effective_diet = None

    max_spice = 2 if ("low spice" in low or "mild" in low or "less spicy" in low) else None
    import re
    budget_match = re.search(r"(?:₹|rs\.?|inr|under|below|within)\s*([\d,]+)", low)
    target_budget = float(budget_match.group(1).replace(",", "")) if budget_match else (group.budget or None)

    extra_allergens = []
    for kw in ("peanut", "tree nut", "dairy", "gluten", "soy", "egg", "shellfish"):
        if kw in low:
            extra_allergens.append("tree_nut" if kw == "tree nut" else kw)
    effective_allergens = normalize_allergens(merged_allergens + extra_allergens)

    # Query ONLY this restaurant's menu (never all 3,000 dishes!)
    menu_dishes = db.scalars(
        select(Dish).where(Dish.restaurant_id == rest.id).order_by(Dish.rating.desc(), Dish.price.asc())
    ).all()
    r_cc = extract_restaurant_cross_contact(sanitize_untrusted_text(rest.description)[0])

    safe_dishes: list[dict[str, Any]] = []
    for d in menu_dishes:
        if effective_diet and not matches_diet(d.veg_type, d.jain_friendly, effective_diet):
            continue
        if max_spice is not None and int(d.spice_level) > max_spice:
            continue
        d_alg = json.loads(d.allergens_json or "[]")
        safety = check_allergen_safety(d_alg, d.allergen_status, effective_allergens, d.name, restaurant_cross_contact=r_cc)
        if safety["status"] == "conflict":
            continue
        if safety["status"] == "unknown" and effective_allergens:
            continue
        safe_dishes.append({
            "dish_id": d.id,
            "name": d.name,
            "price": float(d.price),
            "veg_type": d.veg_type,
            "jain_friendly": bool(d.jain_friendly),
            "spice_level": int(d.spice_level),
            "rating": float(d.rating),
            "prep_minutes": int(d.prep_minutes),
            "allergens": d_alg,
            "allergen_status": d.allergen_status,
            "safety_status": safety["status"],
            "safety_label": safety["label"],
            "image_url": get_dish_image_url(d.id, d.name),
        })

    # Pick balanced top choices within target budget if provided
    selected = safe_dishes[:8]
    if target_budget and safe_dishes:
        running = 0.0
        within = []
        for item in safe_dishes:
            if running + item["price"] <= target_budget:
                within.append(item)
                running += item["price"]
            if len(within) >= 8:
                break
        if within:
            selected = within

    # Use existing cached Groq/Gemini LLM client for concise grounded explanation
    explanation = ""
    llm_mode = "deterministic_fallback"
    if selected:
        compact_menu = "\n".join(
            f"- {d['name']} (₹{d['price']:.0f}, {d['veg_type']}, spice {d['spice_level']}/5, allergen_status={d['safety_status']})"
            for d in selected
        )
        constraints = [
            f"Restaurant: {rest.name} ({rest.cuisine})",
            f"Participants: {len(active_ids)}",
            f"Target budget: ₹{target_budget:.0f}" if target_budget else "Target budget: flexible",
            f"Diet focus: {effective_diet or 'mixed'}",
            f"Active restricted allergen count: {len(effective_allergens)} (conflicts already excluded)",
            "Never invent dishes not in the verified list below. Never claim unknown-allergen items are allergen-free.",
        ]
        try:
            from langchain_core.messages import HumanMessage, SystemMessage
            from ai_agent.llm_provider import invoke_llm_with_failover

            llm_res = invoke_llm_with_failover(
                [
                    SystemMessage(content="You are Twiggy Genie's Group Food Share assistant. Give a concise, helpful 2-4 sentence recommendation using ONLY the verified menu items provided."),
                    HumanMessage(content=f"Request: {prompt}\nConstraints:\n" + "\n".join(constraints) + "\nVerified Safe Menu Options:\n" + compact_menu),
                ],
                purpose="group_food_share_recommendation",
            )
            if llm_res.get("ok"):
                explanation = llm_res["content"]
                llm_mode = f"{llm_res['provider']}:{llm_res['model']}"
        except Exception:
            pass

    if not explanation:
        if selected:
            unknown_n = sum(1 for d in selected if d["safety_status"] == "unknown")
            warn = f" Note: {unknown_n} option(s) have incomplete allergen metadata — please confirm safety before adding." if unknown_n else ""
            explanation = (
                f"Here are {len(selected)} verified options from {rest.name} matching your group's filters"
                f"{f' within ₹{target_budget:.0f}' if target_budget else ''}.{warn}"
            )
        else:
            explanation = (
                f"No dishes at {rest.name} matched all of your group's strict filters"
                f"{f' (diet={effective_diet}, max spice={max_spice})' if (effective_diet or max_spice is not None) else ''}. "
                "Try adjusting the spice level, budget, or dietary filter."
            )

    return {
        "group_id": group.id,
        "restaurant_name": rest.name,
        "participant_count": len(active_ids),
        "target_budget": target_budget,
        "restricted_allergen_count": len(effective_allergens),
        "unknown_allergen_warning": any(d["safety_status"] == "unknown" for d in selected),
        "reply": explanation,
        "recommendations": selected,
        "llm_mode": llm_mode,
    }


def get_group_activity(db: Session, group_id: str, user_id: str, limit: int = 30) -> list[dict[str, Any]]:
    require_member(db, group_id, user_id)
    rows = db.scalars(
        select(FoodGroupActivity)
        .where(FoodGroupActivity.group_id == group_id)
        .order_by(FoodGroupActivity.created_at.desc())
        .limit(max(1, min(100, limit)))
    ).all()
    return [
        {
            "id": a.id,
            "action": a.action,
            "summary": a.summary,
            "created_at": _as_utc(a.created_at).isoformat(),
        }
        for a in rows
    ]


def get_group_notifications(db: Session, group_id: str, user_id: str, mark_read: bool = False) -> list[dict[str, Any]]:
    require_member(db, group_id, user_id)
    rows = db.scalars(
        select(FoodGroupNotification)
        .where(FoodGroupNotification.group_id == group_id, FoodGroupNotification.user_id == user_id)
        .order_by(FoodGroupNotification.created_at.desc())
        .limit(30)
    ).all()
    if mark_read and any(not n.is_read for n in rows):
        for n in rows:
            n.is_read = True
        db.commit()
    return [
        {
            "id": n.id,
            "event_type": n.event_type,
            "message": n.message,
            "is_read": bool(n.is_read),
            "created_at": _as_utc(n.created_at).isoformat(),
        }
        for n in rows
    ]
