"""Authentication and user profile routes."""

from __future__ import annotations

import json
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import User
from backend.schemas import (
    AuthResponse,
    UserLoginRequest,
    UserProfileResponse,
    UserRegisterRequest,
    UserUpdateRequest,
)
from backend.services.auth_service import (
    get_current_user,
    login_user,
    register_user,
    user_to_profile_dict,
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
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/login", response_model=AuthResponse)
def login(payload: UserLoginRequest, db: Session = Depends(get_db)):
    try:
        user, token = login_user(db, payload.email, payload.password)
        return {"token": token, "user": user_to_profile_dict(user)}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc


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
        lat, lng = CITY_COORDS.get(current_user.city, (current_user.lat, current_user.lng))
        current_user.lat = lat
        current_user.lng = lng
    if payload.address is not None:
        current_user.address = payload.address.strip()
    if payload.diet is not None:
        current_user.diet = payload.diet
    if payload.allergens is not None:
        current_user.allergens_json = json.dumps(normalize_allergens(payload.allergens))
    if payload.default_budget is not None:
        current_user.default_budget = float(payload.default_budget)
    if payload.preferred_spice is not None:
        current_user.preferred_spice = int(payload.preferred_spice)
    db.commit()
    db.refresh(current_user)
    return user_to_profile_dict(current_user)
