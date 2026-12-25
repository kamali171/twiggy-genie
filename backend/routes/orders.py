"""Order preview, placement, listing, tracking, and cancellation routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import User
from backend.schemas import (
    CancelOrderRequest,
    OrderPreviewRequest,
    OrderPreviewResponse,
    OrderResponse,
    PlaceOrderRequest,
)
from backend.services import commerce_service as cs
from backend.services.auth_service import get_current_user

router = APIRouter(prefix="/api/orders", tags=["Orders"])


@router.post("/preview", response_model=OrderPreviewResponse)
def preview_order(
    payload: OrderPreviewRequest = OrderPreviewRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return cs.preview_order(
            db=db,
            user=current_user,
            delivery_address=payload.delivery_address,
            user_lat=payload.user_lat,
            user_lng=payload.user_lng,
        )
    except cs.CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
def place_order(
    payload: PlaceOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return cs.place_order(
            db=db,
            user=current_user,
            confirmed=payload.confirmed,
            confirmation_token=payload.confirmation_id or payload.confirmation_token,
            high_value_confirmed=payload.high_value_confirmed,
            delivery_address=payload.delivery_address,
            idempotency_key=payload.idempotency_key,
        )
    except cs.CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("", response_model=list[OrderResponse])
def list_orders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return cs.list_orders(db, current_user)


@router.get("/{order_id}/track", response_model=OrderResponse)
def track_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return cs.track_order(db, current_user, order_id)
    except cs.CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/{order_id}/cancel", response_model=OrderResponse)
def cancel_order(
    order_id: str,
    payload: CancelOrderRequest = CancelOrderRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return cs.cancel_order(db, current_user, order_id, reason=payload.reason)
    except cs.CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/{order_id}/advance", response_model=OrderResponse)
def advance_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return cs.advance_order_status(db, current_user, order_id)
    except cs.CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/{order_id}/events")
def stream_order_events(
    order_id: str,
    auto_advance: bool = False,
    interval_seconds: float = 2.0,
    current_user: User = Depends(get_current_user),
):
    """Push live order status updates over Server-Sent Events (SSE), owner-only."""
    import json
    import time
    from fastapi.responses import StreamingResponse
    from backend.database import session_scope

    def gen():
        steps = 0
        while steps < 8:
            with session_scope() as db:
                try:
                    data = cs.track_order(db, current_user, order_id)
                except cs.CommerceError as exc:
                    yield f"data: {json.dumps({'type': 'error', 'status_code': exc.status_code, 'detail': exc.message})}\n\n"
                    return
                yield f"data: {json.dumps({'type': 'order_status', 'order': data}, default=str)}\n\n"
                if data["status"] in ("DELIVERED", "CANCELLED"):
                    return
                if not auto_advance:
                    return
                time.sleep(max(0.5, min(10.0, interval_seconds)))
                cs.advance_order_status(db, current_user, order_id)
            steps += 1

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
