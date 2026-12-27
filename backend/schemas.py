"""Pydantic v2 request and response schemas for Twiggy Genie."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field


# ---------- Auth & User ----------
class UserRegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    name: str = Field(..., min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=24)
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


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)


class ResetPasswordRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    code: str = Field(..., min_length=4, max_length=12)
    new_password: str = Field(..., min_length=6, max_length=128)


class UserUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    city: str | None = None
    address: str | None = None
    lat: float | None = None
    lng: float | None = None
    diet: Literal["veg", "jain", "egg", "nonveg"] | None = None
    diet_is_strict: bool | None = None
    allergens: list[str] | None = None
    default_budget: float | None = Field(default=None, gt=0)
    preferred_spice: int | None = Field(default=None, ge=0, le=5)


class UserProfileResponse(BaseModel):
    id: str
    email: str
    name: str
    phone: str | None = None
    email_verified: bool = True
    phone_verified: bool = False
    profile_photo_url: str | None = None
    member_since: str | None = None
    pending_email: str | None = None
    pending_phone: str | None = None
    city: str
    address: str
    lat: float
    lng: float
    diet: str
    diet_is_strict: bool = False
    allergens: list[str]
    default_budget: float
    preferred_spice: int
    is_demo: bool = False


class AuthResponse(BaseModel):
    token: str
    user: UserProfileResponse


# ---------- Restaurants & Dishes ----------
class RestaurantOut(BaseModel):
    id: str
    name: str
    city: str
    state: str | None = None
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
    image_url: str | None = None
    cross_contact_status: str = "unverified"
    cross_contact_label: str = "Cross-contact unverified"
    cross_contact_info: str | None = None
    recommendation_reason: str | None = None
    suggested_group_qty: int | None = None
    estimated_group_total: float | None = None
    allergen_conflict_count: int | None = None
    allergen_unknown_count: int | None = None
    allergen_no_conflict_count: int | None = None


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
    image_url: str | None = None
    safety_status: str | None = None
    safety_label: str | None = None
    safety_blocked: bool = False
    safety_warning: str | None = None
    allergen_conflicts: list[str] = Field(default_factory=list)
    cross_contact_status: str = "unverified"
    cross_contact_label: str = "Cross-contact unverified"
    cross_contact_info: str | None = None
    recommendation_reason: str | None = None
    suggested_group_qty: int | None = None
    estimated_group_total: float | None = None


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
    restaurant_cuisine: str | None = None
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    allergen_status: str
    quantity: int
    unit_price: float
    line_total: float
    image_url: str | None = None
    safety_status: str | None = None
    safety_label: str | None = None
    safety_blocked: bool = False
    safety_warning: str = ""
    cross_contact_status: str = "unverified"
    cross_contact_label: str = "Cross-contact unverified"
    cross_contact_info: str | None = None
    recommendation_reason: str | None = None
    suggested_group_qty: int | None = None
    estimated_group_total: float | None = None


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
    image_url: str | None = None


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
    client_message_id: str | None = Field(default=None, max_length=64)
    language: str = "en-IN"
    confirm_order: bool = False
    high_value_confirmed: bool = False
    confirmation_token: str | None = None
    override_profile: dict[str, Any] | None = None


class ChatResponse(BaseModel):
    session_id: str
    message_id: str | None = None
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
    weather: dict[str, Any] | None = None
    trace: dict[str, Any] | None = None
    safety_flags: list[str] = Field(default_factory=list)
    requires_confirmation: bool = False
    requires_clarification: bool = False
    llm_mode: str = "deterministic_fallback"
    navigate_to: str | None = None
    navigate_section: str | None = None
    capability: str | None = None
    risk_level: str | None = None
    sources: list[dict[str, Any]] = Field(default_factory=list)
    group_summary: dict[str, Any] | None = None
    active_context: dict[str, Any] = Field(default_factory=dict)


class MessageFeedbackRequest(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    message_id: str = Field(..., min_length=1, max_length=64)
    reaction: Literal["up", "down", "none"]
    message_preview: str = Field(default="", max_length=240)


# ---------- Dish Details & Repeat Foods ----------
class DishDetailOut(DishOut):
    description: str | None = None
    description_source: str | None = None
    description_source_label: str | None = None
    ingredients: list[str] | None = None
    serving_size: str | None = None
    portion_info: str | None = None
    category: str | None = None
    restaurant: RestaurantOut | None = None
    is_repeat_saved: bool = False


class RepeatFoodCreateRequest(BaseModel):
    dish_id: str = Field(..., min_length=1, max_length=16)


class RepeatFoodAddToCartRequest(BaseModel):
    quantity: int = Field(default=1, ge=1, le=50)
    replace_cart: bool = False


class RepeatFoodOut(BaseModel):
    id: str
    dish_id: str
    restaurant_id: str
    name: str
    restaurant_name: str
    restaurant_city: str
    restaurant_cuisine: str
    restaurant_rating: float | None = None
    restaurant_is_open: bool
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    allergen_status: str
    prep_minutes: int
    rating: float
    eta_minutes: int | None = None
    image_url: str | None = None
    saved_price: float
    price: float
    price_changed: bool = False
    price_diff: float = 0.0
    available: bool = True
    unavailable_reason: str | None = None
    safety_status: str | None = None
    safety_label: str | None = None
    safety_blocked: bool = False
    safety_warning: str | None = None
    cross_contact_status: str = "unverified"
    cross_contact_label: str = "Cross-contact unverified"
    cross_contact_info: str | None = None
    recommendation_reason: str | None = None
    suggested_group_qty: int | None = None
    estimated_group_total: float | None = None
    is_favourite: bool = False
    categories: list[str] = Field(default_factory=list)
    is_uncategorized: bool = True
    created_at: datetime
    updated_at: datetime


class RepeatFoodSaveResponse(BaseModel):
    ok: bool = True
    already_saved: bool = False
    item: RepeatFoodOut
