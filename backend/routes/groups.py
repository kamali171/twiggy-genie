"""FastAPI routes for the Twiggy Genie Group Food Share module."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Restaurant, User
from backend.services import commerce_service as cs
from backend.services import group_service as gs
from backend.services.auth_service import get_current_user
from backend.services.safety import (
    build_allergen_notice,
    check_allergen_safety,
    extract_restaurant_cross_contact,
    normalize_allergens,
    sanitize_untrusted_text,
)

router = APIRouter(prefix="/api/groups", tags=["Group Food Share"])


# ==================== SCHEMAS ====================


class GroupCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    restaurant_id: str = Field(..., min_length=2, max_length=16)
    order_deadline: datetime
    max_participants: int = Field(default=10, ge=2, le=50)
    fulfillment_type: Literal["delivery", "pickup"] = "delivery"
    delivery_address: str | None = Field(default=None, max_length=255)
    budget: float | None = Field(default=None, gt=0, le=500000)
    hard_budget_limit: bool = False
    min_order_amount: float | None = Field(default=None, gt=0, le=100000)
    split_method: Literal["individual", "equal"] = "individual"


class GroupUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    order_deadline: datetime | None = None
    max_participants: int | None = Field(default=None, ge=2, le=50)
    fulfillment_type: Literal["delivery", "pickup"] | None = None
    delivery_address: str | None = Field(default=None, max_length=255)
    budget: float | None = Field(default=None, ge=0, le=500000)
    hard_budget_limit: bool | None = None
    min_order_amount: float | None = Field(default=None, ge=0, le=100000)
    split_method: Literal["individual", "equal"] | None = None


class GroupJoinRequest(BaseModel):
    invite_code: str = Field(..., min_length=4, max_length=64)


class GroupInviteActionRequest(BaseModel):
    active: bool = True


class GroupItemAddRequest(BaseModel):
    dish_id: str = Field(..., min_length=2, max_length=16)
    quantity: int = Field(default=1, ge=1, le=30)
    item_notes: str | None = Field(default=None, max_length=240)


class GroupItemUpdateRequest(BaseModel):
    quantity: int | None = Field(default=None, ge=0, le=30)
    item_notes: str | None = Field(default=None, max_length=240)


class GroupContributionUpdateRequest(BaseModel):
    status: Literal["browsing", "added_items", "submitted", "cancelled"]
    notes: str | None = Field(default=None, max_length=240)


class GroupLockRequest(BaseModel):
    locked: bool = True


class GroupCancelRequest(BaseModel):
    reason: str = Field(default="Cancelled by host", max_length=200)


class GroupCheckoutRequest(BaseModel):
    delivery_address: str | None = Field(default=None, max_length=255)


class GroupAIRequest(BaseModel):
    prompt: str = Field(..., min_length=2, max_length=500)


def _raise(exc: gs.GroupError) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail=exc.message,
        headers={"X-Error-Code": exc.code} if exc.code else None,
    ) from exc


# ==================== ROUTES ====================


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "").strip()
    if fwd:
        return fwd.split(",", 1)[0].strip() or "unknown"
    return request.client.host if request.client and request.client.host else "unknown"


@router.get("/invite/{invite_code}")
def preview_group_invite(invite_code: str, request: Request, db: Session = Depends(get_db)):
    """Public-safe, rate-limited, non-enumerable preview of a group invitation."""
    try:
        return gs.preview_invite(db, invite_code, client_ip=_client_ip(request))
    except gs.GroupError as exc:
        _raise(exc)


@router.post("/join")
def join_group(
    payload: GroupJoinRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gs.join_group_by_code(db, current_user, payload.invite_code)
    except gs.GroupError as exc:
        _raise(exc)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_group(
    payload: GroupCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gs.create_group(
            db=db,
            host=current_user,
            name=payload.name,
            restaurant_id=payload.restaurant_id,
            order_deadline=payload.order_deadline,
            description=payload.description,
            max_participants=payload.max_participants,
            fulfillment_type=payload.fulfillment_type,
            delivery_address=payload.delivery_address,
            budget=payload.budget,
            hard_budget_limit=payload.hard_budget_limit,
            min_order_amount=payload.min_order_amount,
            split_method=payload.split_method,
        )
    except gs.GroupError as exc:
        _raise(exc)


@router.get("")
def list_my_groups(
    limit: int = Query(default=30, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return gs.list_user_groups(db, current_user, limit=limit, offset=offset)


@router.get("/{group_id}")
def get_group(
    group_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gs.get_group_detail(db, group_id, current_user.id)
    except gs.GroupError as exc:
        _raise(exc)


@router.patch("/{group_id}")
def update_group(
    group_id: str,
    payload: GroupUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gs.update_group_settings(db, group_id, current_user, payload.model_dump(exclude_unset=True))
    except gs.GroupError as exc:
        _raise(exc)


@router.post("/{group_id}/invite")
def manage_group_invite(
    group_id: str,
    payload: GroupInviteActionRequest = GroupInviteActionRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gs.rotate_invite(db, group_id, current_user, active=payload.active)
    except gs.GroupError as exc:
        _raise(exc)


@router.get("/{group_id}/members")
def get_group_members(
    group_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        detail = gs.get_group_detail(db, group_id, current_user.id)
        return {"group_id": group_id, "members": detail["cart"]["participants"]}
    except gs.GroupError as exc:
        _raise(exc)


@router.delete("/{group_id}/members/{member_user_id}")
def remove_group_member(
    group_id: str,
    member_user_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gs.remove_member(db, group_id, current_user, member_user_id)
    except gs.GroupError as exc:
        _raise(exc)


@router.get("/{group_id}/menu")
def get_group_menu(
    group_id: str,
    q: str | None = None,
    diet: str | None = None,
    max_price: float | None = Query(default=None, gt=0),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        group, _ = gs.require_member(db, group_id, current_user.id)
        data = cs.get_menu(
            db=db,
            restaurant_id=group.restaurant_id,
            diet=diet,
            max_price=max_price,
            max_spice=max_spice,
            query=q,
            user_lat=current_user.lat,
            user_lng=current_user.lng,
        )
        # Re-evaluate against current member's allergen profile
        user_allergens = normalize_allergens(json.loads(current_user.allergens_json or "[]"))
        if user_allergens:
            rest = db.get(Restaurant, group.restaurant_id)
            r_cc = extract_restaurant_cross_contact(sanitize_untrusted_text(rest.description)[0]) if rest else None
            for item in data["dishes"]:
                check = check_allergen_safety(
                    item.get("allergens") or [],
                    item.get("allergen_status") or "unknown",
                    user_allergens,
                    item.get("name") or "",
                    restaurant_cross_contact=r_cc,
                )
                item["safety_status"] = check["status"]
                item["safety_label"] = check["label"]
                item["safety_blocked"] = bool(check.get("blocked"))
                item["safety_warning"] = check["warning"]
                item["allergen_conflicts"] = check["conflicts"]
            data["allergen_notice"] = build_allergen_notice(user_allergens, data["dishes"], r_cc)
        return data
    except gs.GroupError as exc:
        _raise(exc)
    except cs.CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/{group_id}/contributions")
def list_group_contributions(
    group_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        detail = gs.get_group_detail(db, group_id, current_user.id)
        return {"group_id": group_id, "contributions": detail["cart"]["participants"]}
    except gs.GroupError as exc:
        _raise(exc)


@router.post("/{group_id}/contributions")
def add_my_contribution_item(
    group_id: str,
    payload: GroupItemAddRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gs.add_contribution_item(
            db, group_id, current_user, payload.dish_id, payload.quantity, payload.item_notes
        )
    except gs.GroupError as exc:
        _raise(exc)


@router.post("/{group_id}/contributions/{contribution_id}/items")
def add_item_to_contribution(
    group_id: str,
    contribution_id: str,
    payload: GroupItemAddRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gs.add_contribution_item(
            db,
            group_id,
            current_user,
            payload.dish_id,
            payload.quantity,
            payload.item_notes,
            target_contribution_id=contribution_id,
        )
    except gs.GroupError as exc:
        _raise(exc)


@router.patch("/{group_id}/contributions/{contribution_id}")
def update_my_contribution(
    group_id: str,
    contribution_id: str,
    payload: GroupContributionUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gs.update_contribution_status(
            db, group_id, contribution_id, current_user, payload.status, payload.notes
        )
    except gs.GroupError as exc:
        _raise(exc)


@router.patch("/{group_id}/items/{item_id}")
def patch_group_item(
    group_id: str,
    item_id: str,
    payload: GroupItemUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gs.update_contribution_item(
            db, group_id, item_id, current_user, quantity=payload.quantity, item_notes=payload.item_notes
        )
    except gs.GroupError as exc:
        _raise(exc)


@router.delete("/{group_id}/items/{item_id}")
def delete_group_item(
    group_id: str,
    item_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gs.delete_contribution_item(db, group_id, item_id, current_user)
    except gs.GroupError as exc:
        _raise(exc)


@router.get("/{group_id}/cart")
def get_group_cart(
    group_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        detail = gs.get_group_detail(db, group_id, current_user.id)
        return detail["cart"]
    except gs.GroupError as exc:
        _raise(exc)


@router.post("/{group_id}/lock")
def toggle_group_lock(
    group_id: str,
    payload: GroupLockRequest = GroupLockRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gs.lock_group(db, group_id, current_user, locked=payload.locked)
    except gs.GroupError as exc:
        _raise(exc)


@router.post("/{group_id}/cancel")
def cancel_group_order(
    group_id: str,
    payload: GroupCancelRequest = GroupCancelRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gs.cancel_group(db, group_id, current_user, reason=payload.reason)
    except gs.GroupError as exc:
        _raise(exc)


@router.post("/{group_id}/checkout")
def checkout_group(
    group_id: str,
    payload: GroupCheckoutRequest = GroupCheckoutRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gs.checkout_group_order(db, group_id, current_user, delivery_address=payload.delivery_address)
    except gs.GroupError as exc:
        _raise(exc)


@router.post("/{group_id}/ai-recommend")
def group_ai_recommend(
    group_id: str,
    payload: GroupAIRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gs.get_group_ai_recommendations(db, group_id, current_user, payload.prompt)
    except gs.GroupError as exc:
        _raise(exc)


@router.get("/{group_id}/activity")
def group_activity(
    group_id: str,
    limit: int = Query(default=30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return {"group_id": group_id, "activity": gs.get_group_activity(db, group_id, current_user.id, limit=limit)}
    except gs.GroupError as exc:
        _raise(exc)


@router.get("/{group_id}/notifications")
def group_notifications(
    group_id: str,
    mark_read: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return {"group_id": group_id, "notifications": gs.get_group_notifications(db, group_id, current_user.id, mark_read=mark_read)}
    except gs.GroupError as exc:
        _raise(exc)


@router.post("/{group_id}/leave")
def leave_group(
    group_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gs.leave_group(db, group_id, current_user)
    except gs.GroupError as exc:
        _raise(exc)
