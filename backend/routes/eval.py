"""Evaluation contract route for automated Round 2 grading."""

from __future__ import annotations

import uuid
from typing import Literal
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.services.auth_service import register_user, user_to_profile_dict

router = APIRouter(prefix="/api/eval", tags=["Evaluation"])


class EvalTokenRequest(BaseModel):
    diet: Literal["veg", "jain", "egg", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: float = Field(default=500.0, gt=0)
    address: str | None = None
    name: str | None = None


@router.post("/token", status_code=status.HTTP_201_CREATED)
def create_eval_token(payload: EvalTokenRequest, db: Session = Depends(get_db)):
    """Create a fresh isolated user with the requested profile and return a Bearer token usable on /mcp."""
    diet_map = {"eggetarian": "egg"}
    normalized_diet = diet_map.get(payload.diet.lower(), payload.diet.lower())
    uid_suffix = uuid.uuid4().hex[:10]
    email = f"eval_{uid_suffix}@twiggygenie.local"
    name = (payload.name or f"Eval User ({normalized_diet})").strip()
    city = (payload.city or "Bengaluru").strip()
    address = (payload.address or f"Central {city}, {city}").strip()

    user, token = register_user(
        db=db,
        email=email,
        name=name,
        password=f"Eval!{uuid.uuid4().hex}",
        city=city,
        address=address,
        diet=normalized_diet,
        allergens=payload.allergens,
        default_budget=float(payload.budget),
        preferred_spice=3,
    )
    return {
        "token": token,
        "token_type": "bearer",
        "user_id": user.id,
        "profile": user_to_profile_dict(user),
    }
