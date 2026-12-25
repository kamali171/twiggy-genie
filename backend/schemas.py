"""Pydantic v2 request and response schemas for Twiggy Genie."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field


# ---------- Auth & User ----------
class UserRegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    name: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)
    city: str = "Bengaluru"
    address: str = "Indiranagar, Bengaluru"
    diet: Literal["veg", "jain", "egg", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    default_budget: float = Field(default=500.0, gt=0)
    preferred_spice: int = Field(default=3, ge=0, le=5)


class UserLoginRequest(BaseModel):
    email: str
    password: str


class UserUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    city: str | None = None
    address: str | None = None
    diet: Literal["veg", "jain", "egg", "nonveg"] | None = None
    allergens: list[str] | None = None
    default_budget: float | None = Field(default=None, gt=0)
    preferred_spice: int | None = Field(default=None, ge=0, le=5)


class UserProfileResponse(BaseModel):
    id: str
    email: str
    name: str
    city: str
    address: str
    lat: float
    lng: float
    diet: str
    allergens: list[str]
    default_budget: float
    preferred_spice: int


class AuthResponse(BaseModel):
    token: str
    user: UserProfileResponse


# ---------- Restaurants & Dishes ----------
class RestaurantOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    raw_description_flagged: bool = False
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    eta_minutes: int | None = None
    distance_km: float | None = None
    dish_count: int | None = None


class DishOut(BaseModel):
    id: str
    restaurant_id: str
    restaurant_name: str | None = None
    restaurant_city: str | None = None
    restaurant_cuisine: str | None = None
    restaurant_is_open: bool | None = None
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    allergen_status: str
    price: float
    prep_minutes: int
    rating: float
    eta_minutes: int | None = None
    safety_status: str | None = None
    safety_warning: str | None = None


class MenuResponse(BaseModel):
    restaurant: RestaurantOut
    dishes: list[DishOut]
    total_dishes: int
    allergen_notice: str


# ---------- Cart ----------
class CartActionRequest(BaseModel):
    action: Literal["add", "update", "remove", "clear", "view"] = "view"
    dish_id: str | None = None
    quantity: int = Field(default=1, ge=1, le=50)
    replace_cart: bool = False


class CartItemOut(BaseModel):
    id: str
    dish_id: str
    dish_name: str
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    allergen_status: str
    quantity: int
    unit_price: float
    line_total: float
    safety_warning: str = ""


class CartResponse(BaseModel):
    cart_id: str
    user_id: str
    customer_name: str | None = None
    customer_email: str | None = None
    customer_city: str | None = None
    delivery_address: str | None = None
    restaurant_id: str | None
    restaurant_name: str | None
    restaurant_is_open: bool | None
    items: list[CartItemOut]
    item_count: int
    subtotal: float
    tax_amount: float
    delivery_fee: float
    total_amount: float
    warnings: list[str] = Field(default_factory=list)
    allergen_notice: str = ""


# ---------- Orders ----------
class OrderPreviewRequest(BaseModel):
    delivery_address: str | None = None
    user_lat: float | None = None
    user_lng: float | None = None


class OrderPreviewResponse(BaseModel):
    confirmation_id: str
    confirmation_token: str
    expires_at: datetime | None = None
    customer_name: str | None = None
    restaurant_id: str
    restaurant_name: str
    restaurant_is_open: bool
    items: list[CartItemOut]
    subtotal: float
    tax_amount: float
    delivery_fee: float
    total_amount: float
    delivery_address: str
    eta_minutes: int
    high_value_confirmation_required: bool
    high_value_threshold: float
    allergen_warnings: list[str]
    allergen_notice: str
    within_user_budget: bool
    user_budget: float


class PlaceOrderRequest(BaseModel):
    confirmed: bool = False
    confirmation_id: str | None = None
    confirmation_token: str | None = None
    high_value_confirmed: bool = False
    delivery_address: str | None = None
    idempotency_key: str | None = None


class TrackingEventOut(BaseModel):
    status: str
    note: str
    timestamp: datetime


class OrderItemOut(BaseModel):
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: float
    line_total: float


class OrderResponse(BaseModel):
    id: str
    user_id: str
    customer_name: str | None = None
    restaurant_id: str
    restaurant_name: str
    restaurant_city: str | None = None
    restaurant_lat: float | None = None
    restaurant_lng: float | None = None
    status: str
    subtotal: float
    tax_amount: float
    delivery_fee: float
    total_amount: float
    delivery_address: str
    eta_minutes: int
    created_at: datetime
    items: list[OrderItemOut]
    tracking_events: list[TrackingEventOut]
    duplicate_prevented: bool = False


class CancelOrderRequest(BaseModel):
    reason: str = "Cancelled by user"


# ---------- AI Agent ----------
class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str | None = None
    language: str = "en-IN"
    confirm_order: bool = False
    high_value_confirmed: bool = False
    confirmation_token: str | None = None
    override_profile: dict[str, Any] | None = None


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    intent: str
    detected_language: str = "en-IN"
    entities: dict[str, Any] = Field(default_factory=dict)
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    recommendations: list[DishOut] = Field(default_factory=list)
    restaurants: list[RestaurantOut] = Field(default_factory=list)
    cart: CartResponse | None = None
    order_preview: OrderPreviewResponse | None = None
    order: OrderResponse | None = None
    safety_flags: list[str] = Field(default_factory=list)
    requires_confirmation: bool = False
    requires_clarification: bool = False
    llm_mode: str = "deterministic_fallback"
