"""Authentication, password hashing, and user ownership helpers."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import uuid

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import DEMO_USER_EMAIL
from backend.database import get_db
from backend.models import Cart, User
from backend.services.safety import CITY_COORDS, normalize_allergens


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
        "city": user.city,
        "address": user.address,
        "lat": user.lat,
        "lng": user.lng,
        "diet": user.diet,
        "allergens": json.loads(user.allergens_json or "[]"),
        "default_budget": float(user.default_budget),
        "preferred_spice": int(user.preferred_spice),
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
) -> tuple[User, str]:
    clean_email = email.strip().lower()
    if db.scalar(select(User).where(User.email == clean_email)):
        raise ValueError("An account with this email already exists.")
    lat, lng = CITY_COORDS.get(city, CITY_COORDS["Bengaluru"])
    token = generate_token()
    user = User(
        id=str(uuid.uuid4()),
        email=clean_email,
        name=name.strip(),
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
    db.refresh(user)
    return user, user.api_token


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

    if token:
        user = db.scalar(select(User).where(User.api_token == token))
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired user authentication token.",
            )
        return user

    # Default seamless demo user ONLY when no token header is supplied (never bypasses an invalid token)
    demo = db.scalar(select(User).where(User.email == DEMO_USER_EMAIL))
    if not demo:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return demo


def resolve_user_by_id(db: Session, user_id: str | None) -> User:
    """Resolve user strictly by ID for MCP tools; defaults to seeded demo user if omitted."""
    if user_id:
        user = db.get(User, user_id)
        if not user:
            raise PermissionError(f"User '{user_id}' not found.")
        return user
    demo = db.scalar(select(User).where(User.email == DEMO_USER_EMAIL))
    if not demo:
        raise RuntimeError("Demo user not initialized. Seed the database first.")
    return demo
