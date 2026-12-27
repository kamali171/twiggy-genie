"""Authentication, password hashing, and user ownership helpers."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import DEMO_USER_EMAIL
from backend.database import get_db
from backend.models import AccountVerification, Cart, User
from backend.services.safety import CITY_COORDS, normalize_allergens


def is_demo_account(user: User | None) -> bool:
    """Identify the shared public demo account (never granted admin or destructive account access)."""
    if user is None:
        return False
    email = (getattr(user, "email", None) or "").strip().lower()
    demo_email = (os.getenv("DEMO_USER_EMAIL") or DEMO_USER_EMAIL or "").strip().lower()
    return bool((demo_email and email == demo_email) or getattr(user, "id", None) == "user-demo-001")


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, salt, expected_hex = stored_hash.split("$", 2)
        if algo != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
        return hmac.compare_digest(digest.hex(), expected_hex)
    except Exception:
        return False


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def user_to_profile_dict(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "phone": user.phone,
        "email_verified": bool(getattr(user, "email_verified", True)),
        "phone_verified": bool(getattr(user, "phone_verified", False)),
        "profile_photo_url": getattr(user, "profile_photo_url", None),
        "member_since": user.created_at.isoformat() if getattr(user, "created_at", None) else None,
        "pending_email": getattr(user, "pending_email", None),
        "pending_phone": getattr(user, "pending_phone", None),
        "city": user.city,
        "address": user.address,
        "lat": user.lat,
        "lng": user.lng,
        "diet": user.diet,
        "diet_is_strict": bool(getattr(user, "diet_is_strict", False)),
        "allergens": json.loads(user.allergens_json or "[]"),
        "default_budget": float(user.default_budget),
        "preferred_spice": int(user.preferred_spice),
        "is_demo": is_demo_account(user),
    }


def register_user(
    db: Session,
    email: str,
    name: str,
    password: str,
    city: str = "Bengaluru",
    address: str = "Indiranagar, Bengaluru",
    diet: str = "veg",
    allergens: list[str] | None = None,
    default_budget: float = 500.0,
    preferred_spice: int = 3,
    phone: str | None = None,
) -> tuple[User, str]:
    clean_email = email.strip().lower()
    if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        raise ValueError("Please enter a valid email address.")
    if db.scalar(select(User).where(User.email == clean_email)):
        raise ValueError("An account with this email already exists.")
    lat, lng = CITY_COORDS.get(city, CITY_COORDS["Bengaluru"])
    token = generate_token()
    user = User(
        id=str(uuid.uuid4()),
        email=clean_email,
        name=name.strip(),
        phone=(phone.strip() if phone and phone.strip() else None),
        password_hash=hash_password(password),
        api_token=token,
        city=city,
        address=address.strip(),
        lat=lat,
        lng=lng,
        diet=diet.lower(),
        allergens_json=json.dumps(normalize_allergens(allergens)),
        default_budget=float(default_budget),
        preferred_spice=int(preferred_spice),
    )
    db.add(user)
    db.flush()
    db.add(Cart(id=str(uuid.uuid4()), user_id=user.id, restaurant_id=None))
    db.commit()
    db.refresh(user)
    return user, token


def login_user(db: Session, email: str, password: str) -> tuple[User, str]:
    clean_email = email.strip().lower()
    user = db.scalar(select(User).where(User.email == clean_email))
    if not user or not verify_password(password, user.password_hash):
        raise ValueError("Invalid email or password.")
    # Issue a valid token only if missing or previously invalidated on logout
    if not user.api_token or user.api_token.startswith("revoked_"):
        user.api_token = generate_token()
        db.commit()
    return user, user.api_token


def logout_user(db: Session, user: User) -> None:
    """Invalidate active API token on logout for normal users.

    For the shared public demo account, keep the DB token active so one visitor logging out
    does not kick out other evaluators browsing concurrently; the client clears local storage.
    """
    if is_demo_account(user):
        return
    user.api_token = f"revoked_{generate_token()}"
    db.commit()


def create_password_reset_code(db: Session, email: str) -> dict:
    """Create an expiring hashed reset code in AccountVerification (reuses existing table)."""
    clean_email = email.strip().lower()
    user = db.scalar(select(User).where(User.email == clean_email))
    if not user or is_demo_account(user):
        return {"ok": True, "message": "If an account exists for that email, a reset code has been generated."}
    code = f"{secrets.randbelow(900000) + 100000}"
    expires = datetime.now(timezone.utc) + timedelta(minutes=15)
    db.add(
        AccountVerification(
            id=str(uuid.uuid4()),
            user_id=user.id,
            channel="password_reset",
            target_value=clean_email,
            code_hash=hash_password(code),
            used=False,
            expires_at=expires,
        )
    )
    db.commit()
    resp = {
        "ok": True,
        "message": "If an account exists for that email, a 6-digit password reset code has been generated (valid for 15 minutes).",
    }
    # Local development helper when SMTP is not configured (never leak in production)
    app_env = os.getenv("APP_ENV", os.getenv("ENV", "development")).strip().lower()
    if app_env != "production":
        resp["dev_reset_code"] = code
        resp["note"] = "Local dev mode (no SMTP server configured): use the code above to complete password reset."
    return resp


def reset_password_with_code(db: Session, email: str, code: str, new_password: str) -> None:
    """Verify expiring reset code, update password hash, and invalidate old session tokens."""
    clean_email = email.strip().lower()
    user = db.scalar(select(User).where(User.email == clean_email))
    if not user or is_demo_account(user):
        raise ValueError("Invalid email or reset code.")
    records = db.scalars(
        select(AccountVerification)
        .where(
            AccountVerification.user_id == user.id,
            AccountVerification.channel == "password_reset",
            AccountVerification.used.is_(False),
        )
        .order_by(AccountVerification.created_at.desc())
        .limit(5)
    ).all()
    now = datetime.now(timezone.utc)
    matched = None
    for rec in records:
        exp = rec.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < now:
            continue
        if verify_password(code.strip(), rec.code_hash):
            matched = rec
            break
    if not matched:
        raise ValueError("Invalid or expired password reset code.")
    matched.used = True
    user.password_hash = hash_password(new_password)
    # Invalidate any existing login tokens after password reset
    user.api_token = f"revoked_{generate_token()}"
    db.commit()


def get_current_user(
    x_user_token: str | None = Header(default=None, alias="X-User-Token"),
    authorization: str | None = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
) -> User:
    token = None
    if x_user_token:
        token = x_user_token.strip()
    elif authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()

    if not token or token.startswith("revoked_"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in.",
        )

    user = db.scalar(select(User).where(User.api_token == token))
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired user authentication token.",
        )
    return user


def resolve_user_by_id(db: Session, user_id: str | None) -> User:
    """Resolve user strictly by authenticated ID for MCP tools — NEVER falls back to a demo user."""
    if not user_id:
        raise PermissionError("Authentication required.")
    user = db.get(User, user_id)
    if not user:
        raise PermissionError(f"User '{user_id}' not found.")
    return user
