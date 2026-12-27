"""Account, Preferences, Allergen Registry, Delivery Addresses, Security & Food Spending routes."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import tempfile
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import DATA_DIR
from backend.database import get_db
from backend.models import AccountVerification, Dish, User, UserAddress
from backend.services import spending_service as ss
from backend.services.auth_service import (
    get_current_user,
    hash_password,
    is_demo_account,
    user_to_profile_dict,
    verify_password,
)
from backend.services.safety import CITY_COORDS, normalize_allergens

router = APIRouter(prefix="/api/account", tags=["Account & Preferences"])

def _resolve_avatar_dir() -> Path:
    """Use DATA_DIR/uploads/avatars locally; fall back to temp dir on read-only serverless hosts."""
    tmp_dir = Path(tempfile.gettempdir()) / "twiggy_uploads" / "avatars"
    candidates = [Path(DATA_DIR) / "uploads" / "avatars", tmp_dir]
    if os.getenv("VERCEL"):
        candidates.reverse()
    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            return candidate
        except OSError:
            continue
    return tmp_dir


AVATAR_DIR = _resolve_avatar_dir()
ALLOWED_IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
MAX_AVATAR_BYTES = 5 * 1024 * 1024

ALLERGEN_LABELS = {
    "dairy": "Dairy",
    "egg": "Egg",
    "gluten": "Gluten",
    "peanut": "Peanut",
    "shellfish": "Shellfish",
    "soy": "Soy",
    "tree_nut": "Tree Nut",
}


# ---------- Schemas ----------
class PreferencesPayload(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    city: str | None = Field(default=None, min_length=1, max_length=80)
    address: str | None = Field(default=None, max_length=400)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    diet: Literal["veg", "jain", "egg", "nonveg"] | None = None
    diet_is_strict: bool | None = None
    allergens: list[str] | None = None
    default_budget: float | None = Field(default=None, gt=0, le=100000)
    preferred_spice: int | None = Field(default=None, ge=0, le=5)


class ProfileUpdatePayload(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    email: str | None = Field(default=None, min_length=5, max_length=255)
    phone: str | None = Field(default=None, max_length=24)


class VerifyContactPayload(BaseModel):
    channel: Literal["email", "phone"]
    code: str = Field(..., min_length=4, max_length=12)


class ChangePasswordPayload(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6, max_length=128)


class AddressPayload(BaseModel):
    label: Literal["Home", "Office", "Other"] = "Home"
    recipient_name: str = Field(..., min_length=1, max_length=120)
    mobile_number: str = Field(default="", max_length=24)
    complete_address: str = Field(..., min_length=4, max_length=500)
    city: str = Field(..., min_length=1, max_length=80)
    state: str = Field(default="", max_length=80)
    postal_code: str = Field(default="", max_length=20)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    is_default: bool = False


def _serialize_address(a: UserAddress) -> dict[str, Any]:
    return {
        "id": a.id,
        "label": a.label,
        "recipient_name": a.recipient_name,
        "mobile_number": a.mobile_number,
        "complete_address": a.complete_address,
        "city": a.city,
        "state": a.state,
        "postal_code": a.postal_code,
        "lat": a.lat,
        "lng": a.lng,
        "is_default": bool(a.is_default),
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "updated_at": a.updated_at.isoformat() if a.updated_at else None,
    }


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.strip().encode("utf-8")).hexdigest()


def _apply_preferences(user: User, payload: PreferencesPayload) -> None:
    if payload.name is not None:
        user.name = payload.name.strip()
    if payload.city is not None:
        user.city = payload.city.strip()
    if payload.address is not None:
        user.address = payload.address.strip()
    # Never silently mix coordinates from a hardcoded city table when saving preferences
    if payload.lat is not None and payload.lng is not None:
        user.lat = float(payload.lat)
        user.lng = float(payload.lng)
    if payload.diet is not None:
        user.diet = payload.diet
    if payload.diet_is_strict is not None:
        user.diet_is_strict = bool(payload.diet_is_strict)
    if payload.allergens is not None:
        # Keeps peanut and tree_nut strictly separate; clears all if empty
        clean = [a for a in normalize_allergens(payload.allergens) if a not in {"none", "no_allergens"}]
        user.allergens_json = json.dumps(clean)
    if payload.default_budget is not None:
        user.default_budget = float(payload.default_budget)
    if payload.preferred_spice is not None:
        user.preferred_spice = int(payload.preferred_spice)


def _create_otp(db: Session, user_id: str, channel: str, target_value: str) -> str:
    code = f"{secrets.randbelow(900000) + 100000}"
    db.add(
        AccountVerification(
            id=str(uuid.uuid4()),
            user_id=user_id,
            channel=channel,
            target_value=target_value,
            code_hash=_hash_code(code),
            used=False,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
        )
    )
    return code


# ---------- ALLERGENS REGISTRY (FROM ACTUAL DB, TTL-CACHED) ----------
_ALLERGEN_CACHE: dict[str, Any] = {"ts": 0.0, "payload": None}
_ALLERGEN_CACHE_TTL_SEC = 300.0


@router.get("/allergens")
def list_allergens(db: Session = Depends(get_db)):
    """Return distinct real allergens discovered directly from dishes.allergens_json.

    Never uses AI-generated ingredients to determine allergens.
    Strictly keeps peanut and tree_nut separate.
    """
    now_ts = datetime.now(timezone.utc).timestamp()
    if _ALLERGEN_CACHE["payload"] is not None and (now_ts - _ALLERGEN_CACHE["ts"]) < _ALLERGEN_CACHE_TTL_SEC:
        return _ALLERGEN_CACHE["payload"]

    rows = db.scalars(select(Dish.allergens_json)).all()
    counts: Counter[str] = Counter()
    unknown_count = 0
    for raw in rows:
        try:
            items = normalize_allergens(json.loads(raw or "[]"))
        except Exception:
            items = []
        if not items:
            unknown_count += 1
        for a in items:
            counts[a] += 1

    # Stable priority order by frequency desc then name
    allergens = [
        {
            "key": k,
            "label": ALLERGEN_LABELS.get(k, k.replace("_", " ").title()),
            "dish_count": int(cnt),
        }
        for k, cnt in sorted(counts.items(), key=lambda x: (-x[1], x[0]))
    ]
    payload = {
        "allergens": allergens,
        "total_allergens": len(allergens),
        "unknown_allergen_dishes": unknown_count,
        "source": "dishes.allergens_json",
    }
    _ALLERGEN_CACHE["ts"] = now_ts
    _ALLERGEN_CACHE["payload"] = payload
    return payload


# ---------- PREFERENCES ----------
@router.get("/preferences")
def get_preferences(current_user: User = Depends(get_current_user)):
    prof = user_to_profile_dict(current_user)
    return {
        "name": prof["name"],
        "city": prof["city"],
        "address": prof["address"],
        "lat": prof["lat"],
        "lng": prof["lng"],
        "diet": prof["diet"],
        "diet_is_strict": prof["diet_is_strict"],
        "allergens": prof["allergens"],
        "default_budget": prof["default_budget"],
        "preferred_spice": prof["preferred_spice"],
    }


@router.put("/preferences")
def update_preferences(
    payload: PreferencesPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _apply_preferences(current_user, payload)
    db.commit()
    db.refresh(current_user)
    return user_to_profile_dict(current_user)


@router.post("/preferences/save")
def save_preferences(
    payload: PreferencesPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _apply_preferences(current_user, payload)
    db.commit()
    db.refresh(current_user)
    return {"ok": True, "user": user_to_profile_dict(current_user)}


# ---------- PROFILE & PHOTO ----------
@router.get("/profile")
def get_account_profile(current_user: User = Depends(get_current_user)):
    return user_to_profile_dict(current_user)


@router.put("/profile")
def update_account_profile(
    payload: ProfileUpdatePayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verification_steps: list[dict[str, Any]] = []
    if payload.name is not None:
        current_user.name = payload.name.strip()

    if payload.email is not None:
        clean_email = payload.email.strip().lower()
        if clean_email != current_user.email:
            if is_demo_account(current_user):
                raise HTTPException(
                    status_code=403,
                    detail="Email changes are disabled on the shared demo account.",
                )
            exists = db.scalar(select(User).where(User.email == clean_email, User.id != current_user.id))
            if exists:
                raise HTTPException(status_code=409, detail="That email address is already registered.")
            code = _create_otp(db, current_user.id, "email", clean_email)
            current_user.pending_email = clean_email
            verification_steps.append({
                "channel": "email",
                "target": clean_email,
                "message": "Verification required to finalize email change. Enter the 6-digit code.",
                # Local demo mode (no SMTP configured)
                "local_verification_code": code,
            })

    if payload.phone is not None:
        clean_phone = payload.phone.strip()
        if clean_phone != (current_user.phone or ""):
            if is_demo_account(current_user):
                raise HTTPException(
                    status_code=403,
                    detail="Phone number changes are disabled on the shared demo account.",
                )
            if clean_phone:
                code = _create_otp(db, current_user.id, "phone", clean_phone)
                current_user.pending_phone = clean_phone
                verification_steps.append({
                    "channel": "phone",
                    "target": clean_phone,
                    "message": "Verification required to finalize mobile update. Enter the 6-digit code.",
                    "local_verification_code": code,
                })
            else:
                current_user.phone = None
                current_user.phone_verified = False
                current_user.pending_phone = None

    db.commit()
    db.refresh(current_user)
    return {
        "user": user_to_profile_dict(current_user),
        "verification_required": bool(verification_steps),
        "verifications": verification_steps,
    }


@router.post("/profile/verify")
def verify_contact_change(
    payload: VerifyContactPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rec = db.scalar(
        select(AccountVerification)
        .where(
            AccountVerification.user_id == current_user.id,
            AccountVerification.channel == payload.channel,
            AccountVerification.used.is_(False),
        )
        .order_by(AccountVerification.created_at.desc())
    )
    if not rec:
        raise HTTPException(status_code=404, detail=f"No pending {payload.channel} verification found.")
    exp = rec.expires_at if rec.expires_at.tzinfo else rec.expires_at.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) > exp:
        raise HTTPException(status_code=400, detail="Verification code has expired. Please request a new update.")
    if rec.code_hash != _hash_code(payload.code):
        raise HTTPException(status_code=400, detail="Invalid verification code.")

    rec.used = True
    if payload.channel == "email":
        dup = db.scalar(select(User).where(User.email == rec.target_value, User.id != current_user.id))
        if dup:
            raise HTTPException(status_code=409, detail="Email already taken by another account.")
        current_user.email = rec.target_value
        current_user.email_verified = True
        current_user.pending_email = None
    else:
        current_user.phone = rec.target_value
        current_user.phone_verified = True
        current_user.pending_phone = None

    db.commit()
    db.refresh(current_user)
    return {"ok": True, "user": user_to_profile_dict(current_user)}


@router.post("/profile/photo")
async def upload_profile_photo(
    photo: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if is_demo_account(current_user):
        raise HTTPException(
            status_code=403,
            detail="Profile photo changes are disabled on the shared demo account.",
        )
    ctype = (photo.content_type or "").lower()
    ext = ALLOWED_IMAGE_TYPES.get(ctype)
    if not ext:
        raise HTTPException(status_code=400, detail="Only JPEG, PNG, or WebP images are allowed.")
    raw = await photo.read()
    if len(raw) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(raw) > MAX_AVATAR_BYTES:
        raise HTTPException(status_code=400, detail="Profile photo must be 5 MB or smaller.")

    # Basic magic-byte sanity check
    is_jpeg = raw[:3] == b"\xff\xd8\xff"
    is_png = raw[:8] == b"\x89PNG\r\n\x1a\n"
    is_webp = raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
    if not (is_jpeg or is_png or is_webp):
        raise HTTPException(status_code=400, detail="Invalid image file content.")

    # Remove old avatar files for this user
    for old in AVATAR_DIR.glob(f"{current_user.id}.*"):
        try:
            old.unlink()
        except OSError:
            pass

    target = AVATAR_DIR / f"{current_user.id}{ext}"
    target.write_bytes(raw)
    stamp = int(datetime.now(timezone.utc).timestamp())
    current_user.profile_photo_url = f"/api/account/profile/photo/{current_user.id}?v={stamp}"
    db.commit()
    db.refresh(current_user)
    return {"ok": True, "profile_photo_url": current_user.profile_photo_url, "user": user_to_profile_dict(current_user)}


@router.get("/profile/photo/{user_id}")
def get_profile_photo(user_id: str):
    clean_id = Path(user_id).name
    for ext in (".jpg", ".png", ".webp"):
        p = AVATAR_DIR / f"{clean_id}{ext}"
        if p.exists() and p.is_file():
            media = "image/jpeg" if ext == ".jpg" else "image/png" if ext == ".png" else "image/webp"
            return FileResponse(str(p), media_type=media)
    raise HTTPException(status_code=404, detail="Profile photo not found.")


# ---------- SECURITY ----------
@router.post("/security/change-password")
def change_password(
    payload: ChangePasswordPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if is_demo_account(current_user):
        raise HTTPException(
            status_code=403,
            detail="Password changes are disabled on the shared demo account.",
        )
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    if payload.new_password == payload.current_password:
        raise HTTPException(status_code=400, detail="New password must differ from current password.")
    current_user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"ok": True, "message": "Password updated successfully."}


# ---------- DELIVERY ADDRESSES ----------
@router.get("/addresses")
def list_addresses(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(UserAddress)
        .where(UserAddress.user_id == current_user.id)
        .order_by(UserAddress.is_default.desc(), UserAddress.updated_at.desc())
    ).all()
    return [_serialize_address(r) for r in rows]


@router.post("/addresses", status_code=status.HTTP_201_CREATED)
def create_address(
    payload: AddressPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    existing = db.scalars(select(UserAddress).where(UserAddress.user_id == current_user.id)).all()
    make_default = payload.is_default or len(existing) == 0
    if make_default:
        for row in existing:
            row.is_default = False
    addr = UserAddress(
        id=str(uuid.uuid4()),
        user_id=current_user.id,
        label=payload.label,
        recipient_name=payload.recipient_name.strip(),
        mobile_number=payload.mobile_number.strip(),
        complete_address=payload.complete_address.strip(),
        city=payload.city.strip(),
        state=payload.state.strip(),
        postal_code=payload.postal_code.strip(),
        lat=payload.lat,
        lng=payload.lng,
        is_default=make_default,
    )
    db.add(addr)
    if make_default:
        current_user.address = addr.complete_address
        current_user.city = addr.city
        if addr.lat is not None and addr.lng is not None:
            current_user.lat = addr.lat
            current_user.lng = addr.lng
    db.commit()
    db.refresh(addr)
    return _serialize_address(addr)


@router.put("/addresses/{address_id}")
def update_address(
    address_id: str,
    payload: AddressPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    addr = db.get(UserAddress, address_id)
    if not addr or addr.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Address not found.")
    if payload.is_default:
        others = db.scalars(
            select(UserAddress).where(UserAddress.user_id == current_user.id, UserAddress.id != addr.id)
        ).all()
        for o in others:
            o.is_default = False
    addr.label = payload.label
    addr.recipient_name = payload.recipient_name.strip()
    addr.mobile_number = payload.mobile_number.strip()
    addr.complete_address = payload.complete_address.strip()
    addr.city = payload.city.strip()
    addr.state = payload.state.strip()
    addr.postal_code = payload.postal_code.strip()
    addr.lat = payload.lat
    addr.lng = payload.lng
    if payload.is_default:
        addr.is_default = True
    if addr.is_default:
        current_user.address = addr.complete_address
        current_user.city = addr.city
        if addr.lat is not None and addr.lng is not None:
            current_user.lat = addr.lat
            current_user.lng = addr.lng
    db.commit()
    db.refresh(addr)
    return _serialize_address(addr)


@router.delete("/addresses/{address_id}")
def delete_address(
    address_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    addr = db.get(UserAddress, address_id)
    if not addr or addr.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Address not found.")
    was_default = addr.is_default
    db.delete(addr)
    db.flush()
    if was_default:
        replacement = db.scalar(
            select(UserAddress)
            .where(UserAddress.user_id == current_user.id)
            .order_by(UserAddress.updated_at.desc())
        )
        if replacement:
            replacement.is_default = True
            current_user.address = replacement.complete_address
            current_user.city = replacement.city
            if replacement.lat is not None and replacement.lng is not None:
                current_user.lat = replacement.lat
                current_user.lng = replacement.lng
    db.commit()
    return {"ok": True, "deleted_id": address_id}


@router.put("/addresses/{address_id}/default")
def set_default_address(
    address_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    addr = db.get(UserAddress, address_id)
    if not addr or addr.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Address not found.")
    all_rows = db.scalars(select(UserAddress).where(UserAddress.user_id == current_user.id)).all()
    for r in all_rows:
        r.is_default = (r.id == addr.id)
    current_user.address = addr.complete_address
    current_user.city = addr.city
    if addr.lat is not None and addr.lng is not None:
        current_user.lat = addr.lat
        current_user.lng = addr.lng
    db.commit()
    db.refresh(addr)
    return _serialize_address(addr)


# ---------- FOOD SPENDING ANALYTICS ----------
def _handle_val_err(exc: ValueError):
    raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/spending/summary")
def spending_summary(
    period: str = Query(default="month"),
    start_date: str | None = None,
    end_date: str | None = None,
    tz_offset_minutes: int = Query(default=330, ge=-720, le=840),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return ss.get_spending_summary(db, current_user, period, start_date, end_date, tz_offset_minutes)
    except ValueError as exc:
        _handle_val_err(exc)


@router.get("/spending/daily")
def spending_daily(
    tz_offset_minutes: int = Query(default=330, ge=-720, le=840),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ss.get_spending_series(db, current_user, "day", tz_offset_minutes=tz_offset_minutes)


@router.get("/spending/weekly")
def spending_weekly(
    tz_offset_minutes: int = Query(default=330, ge=-720, le=840),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ss.get_spending_series(db, current_user, "week", tz_offset_minutes=tz_offset_minutes)


@router.get("/spending/monthly")
def spending_monthly(
    tz_offset_minutes: int = Query(default=330, ge=-720, le=840),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ss.get_spending_series(db, current_user, "month", tz_offset_minutes=tz_offset_minutes)


@router.get("/spending/yearly")
def spending_yearly(
    tz_offset_minutes: int = Query(default=330, ge=-720, le=840),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ss.get_spending_series(db, current_user, "year", tz_offset_minutes=tz_offset_minutes)


@router.get("/spending/custom")
def spending_custom(
    start_date: str = Query(...),
    end_date: str = Query(...),
    tz_offset_minutes: int = Query(default=330, ge=-720, le=840),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return ss.get_spending_series(db, current_user, "custom", start_date, end_date, tz_offset_minutes)
    except ValueError as exc:
        _handle_val_err(exc)


@router.get("/spending/restaurants")
def spending_restaurants(
    period: str = Query(default="month"),
    start_date: str | None = None,
    end_date: str | None = None,
    tz_offset_minutes: int = Query(default=330, ge=-720, le=840),
    limit: int = Query(default=10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return ss.get_top_restaurants(db, current_user, period, start_date, end_date, tz_offset_minutes, limit)
    except ValueError as exc:
        _handle_val_err(exc)


@router.get("/spending/top-dishes")
def spending_top_dishes(
    period: str = Query(default="month"),
    start_date: str | None = None,
    end_date: str | None = None,
    tz_offset_minutes: int = Query(default=330, ge=-720, le=840),
    limit: int = Query(default=10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return ss.get_top_dishes(db, current_user, period, start_date, end_date, tz_offset_minutes, limit)
    except ValueError as exc:
        _handle_val_err(exc)


@router.get("/spending/export")
def spending_export(
    format: Literal["xlsx", "pdf"] = Query(default="xlsx"),
    period: str = Query(default="month"),
    start_date: str | None = None,
    end_date: str | None = None,
    tz_offset_minutes: int = Query(default=330, ge=-720, le=840),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        if format == "pdf":
            blob, filename = ss.export_spending_pdf(db, current_user, period, start_date, end_date, tz_offset_minutes)
            media = "application/pdf"
        else:
            blob, filename = ss.export_spending_excel(db, current_user, period, start_date, end_date, tz_offset_minutes)
            media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    except ValueError as exc:
        _handle_val_err(exc)
    return Response(
        content=blob,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
