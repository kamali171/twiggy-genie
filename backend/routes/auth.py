"""Authentication and user profile routes."""

from __future__ import annotations

import json
import os
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import DEMO_USER_EMAIL, DEMO_USER_PASSWORD, PUBLIC_DEMO_ENABLED
from backend.database import get_db
from backend.models import User
from backend.schemas import (
    AuthResponse,
    ForgotPasswordRequest,
    ResetPasswordRequest,
    UserLoginRequest,
    UserProfileResponse,
    UserRegisterRequest,
    UserUpdateRequest,
)
from backend.services.auth_service import (
    create_password_reset_code,
    get_current_user,
    login_user,
    logout_user,
    register_user,
    reset_password_with_code,
    user_to_profile_dict,
    verify_password,
)
from backend.services.safety import CITY_COORDS, normalize_allergens

router = APIRouter(prefix="/api/auth", tags=["Auth & Profile"])


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegisterRequest, db: Session = Depends(get_db)):
    try:
        user, token = register_user(
            db,
            email=payload.email,
            name=payload.name,
            phone=payload.phone,
            password=payload.password,
            city=payload.city,
            address=payload.address,
            diet=payload.diet,
            allergens=payload.allergens,
            default_budget=payload.default_budget,
            preferred_spice=payload.preferred_spice,
        )
        return {"token": token, "user": user_to_profile_dict(user)}
    except ValueError as exc:
        code = status.HTTP_409_CONFLICT if "exists" in str(exc).lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=str(exc)) from exc


@router.post("/login", response_model=AuthResponse)
def login(payload: UserLoginRequest, db: Session = Depends(get_db)):
    try:
        user, token = login_user(db, payload.email, payload.password)
        return {"token": token, "user": user_to_profile_dict(user)}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc


@router.get("/demo-credentials")
def get_demo_credentials(db: Session = Depends(get_db)):
    """Return dedicated public demo credentials when enabled and verified present in the database."""
    if not PUBLIC_DEMO_ENABLED:
        return {
            "enabled": False,
            "message": "Public demo login is currently disabled. Please create an account to explore Twiggy Genie.",
        }

    demo_email = (DEMO_USER_EMAIL or "").strip().lower()
    admin_emails = {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}
    if not demo_email or not DEMO_USER_PASSWORD or demo_email in admin_emails:
        return {
            "enabled": False,
            "message": "Demo account is temporarily unavailable. Please create an account to explore Twiggy Genie.",
        }

    demo_user = db.scalar(select(User).where(User.email == demo_email))
    if not demo_user or not verify_password(DEMO_USER_PASSWORD, demo_user.password_hash):
        return {
            "enabled": False,
            "message": "Demo account is temporarily unavailable. Please create an account or try again later.",
        }

    return {
        "enabled": True,
        "email": demo_email,
        "password": DEMO_USER_PASSWORD,
        "label": "Shared Demo Account",
        "notice": "Shared public demo account with sample data. Admin access and sensitive account changes are disabled.",
    }


@router.post("/logout")
def logout(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    logout_user(db, current_user)
    return {"ok": True, "message": "You have been logged out successfully."}


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)):
    return create_password_reset_code(db, payload.email)


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    try:
        reset_password_with_code(db, payload.email, payload.code, payload.new_password)
        return {"ok": True, "message": "Your password has been reset successfully. Please log in with your new password."}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/me", response_model=UserProfileResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return user_to_profile_dict(current_user)


@router.put("/me", response_model=UserProfileResponse)
def update_me(
    payload: UserUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.name is not None:
        current_user.name = payload.name.strip()
    if payload.city is not None:
        current_user.city = payload.city.strip()
    if payload.lat is not None and payload.lng is not None:
        current_user.lat = float(payload.lat)
        current_user.lng = float(payload.lng)
    if payload.address is not None:
        current_user.address = payload.address.strip()
    if payload.diet is not None:
        current_user.diet = payload.diet
    if payload.diet_is_strict is not None:
        current_user.diet_is_strict = bool(payload.diet_is_strict)
    if payload.allergens is not None:
        current_user.allergens_json = json.dumps(normalize_allergens(payload.allergens))
    if payload.default_budget is not None:
        current_user.default_budget = float(payload.default_budget)
    if payload.preferred_spice is not None:
        current_user.preferred_spice = int(payload.preferred_spice)
    db.commit()
    db.refresh(current_user)
    return user_to_profile_dict(current_user)
