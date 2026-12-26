"""Centralized Twiggy Genie Website Capability & Knowledge Registry.

Single maintainable source of truth describing:
- Every page, workflow, control/button, form, validation, business rule, and error state.
- Live pricing/tax/delivery/safety constants imported directly from `backend.config`.
- Dynamically discovered frontend pages, backend routes, MCP tools, and DB tables.

Customer-facing responses derived from this registry NEVER expose internal MCP tool names,
intent identifiers, backend route paths, SQL table names, secrets, or debugging labels.
"""

from __future__ import annotations

from typing import Any

from backend.config import (
    BASE_DELIVERY_FEE,
    FREE_DELIVERY_THRESHOLD,
    GST_RATE,
    HIGH_VALUE_ORDER_THRESHOLD,
)


def get_business_rules() -> dict[str, Any]:
    """Read live pricing, tax, delivery, and safety rules straight from config."""
    return {
        "gst_rate": GST_RATE,
        "gst_percent": round(GST_RATE * 100, 2),
        "base_delivery_fee": BASE_DELIVERY_FEE,
        "free_delivery_threshold": FREE_DELIVERY_THRESHOLD,
        "high_value_order_threshold": HIGH_VALUE_ORDER_THRESHOLD,
        "max_item_quantity": 50,
        "password_min_length": 6,
        "allergen_model": "4-state (Allergen Conflict, No Listed Conflict, Unknown, Restaurant Cross-Contact)",
        "peanut_tree_nut_separate": True,
        "confirmation_required_before_order": True,
    }


# Customer-facing registry of Twiggy Genie pages, controls, workflows & error explanations
FEATURE_REGISTRY: dict[str, dict[str, Any]] = {
    "home": {
        "title": "Home",
        "location": "Top navigation → Home",
        "summary": "Showcases featured open restaurants and dishes, quick stats, and shortcuts to AI Genie or Discover.",
        "actions": ["Click any dish card to open the Food Details popup", "Click Add to Cart to show the bottom-right notification with ADD ONE MORE", "Click the repeat icon to save a dish to Repeat Foods"],
        "rules": ["Only verified database dishes and restaurants are shown."],
    },
    "ai_genie": {
        "title": "AI Genie",
        "location": "Top navigation → AI Genie",
        "summary": "Your multilingual text and voice food-ordering assistant with a pinned message composer, Live Cart Panel, and persistent chat history.",
        "actions": ["Type or speak in English, Tamil, Tanglish, Malayalam, Kannada, Hindi, Hinglish, and more", "Use the microphone to record, review/edit the transcription, and send", "Use Copy, Speak, and Thumbs Up/Down actions on messages", "Click Chats to reopen your latest previous conversation or New Chat to start fresh"],
        "rules": ["Strictly scoped to Twiggy Genie", "Never places an order without your explicit preview confirmation", "Never applies your location automatically for ordinary food searches"],
    },
    "discover": {
        "title": "Discover",
        "location": "Top navigation → Discover",
        "summary": "Two separate browsing experiences: Restaurants and Food & Dishes, backed by the full live catalog.",
        "actions": ["Switch between Restaurants and Food & Dishes tabs", "Filter restaurants by name, city, cuisine, rating, open now, and distance", "Filter dishes by name, restaurant, city, Veg/Non-Veg, cuisine, dual-handle price slider (Below/Above/Between/Exact), spice level, prep time, rating, and allergens to avoid", "Click a restaurant card to open its dedicated menu page"],
        "rules": ["Restaurant filters and food filters stay independent", "Distance is shown only when your saved coordinates exist"],
    },
    "for_you": {
        "title": "For You",
        "location": "Top navigation → For You",
        "summary": "Personalized food recommendations ranked using your saved diet, default budget, spice preference, and allergen safety restrictions.",
        "actions": ["Browse personalized dish cards", "Open Food Details popup", "Save dishes to Repeat Foods or Add to Cart"],
        "rules": ["Blocks dishes matching restricted allergens and unknown-allergen dishes when restrictions are active."],
    },
    "repeat_foods": {
        "title": "Repeat Foods & Favourites",
        "location": "Top navigation → Repeat Foods (immediately before Cart)",
        "summary": "Personal saved food collection organized into Veg, Non-Veg, Sweet, Favourites, Morning, Afternoon, Evening, Night, and Uncategorized.",
        "actions": ["Click the repeat icon on any food card to save without duplicates", "Toggle the heart icon to mark/unmark a dish as a Favourite (stays saved in Repeat Foods when un-favourited)", "Assign a dish to one or more meal-time categories without duplicating the saved entry", "Click Repeat Order to re-check availability, current price, diet, and allergens before adding to your cart"],
        "rules": ["Repeat Order adds to your cart — it never places an order immediately", "Price changes are highlighted automatically when re-adding", "Blocked or unavailable dishes cannot be silently ordered"],
    },
    "cart": {
        "title": "Cart",
        "location": "Top navigation → Cart (and Live Cart Panel inside AI Genie)",
        "summary": "Holds selected items with live quantity controls and automatic price, GST, and delivery fee calculation.",
        "actions": ["Click Add to Cart on any dish to open the bottom-right popup with ADD ONE MORE", "Adjust quantities (+ / −), remove items, or clear the cart", "Click Preview Order to review itemized totals and allergen disclosures before placing the order"],
        "rules": [
            f"GST is calculated at {float(GST_RATE * 100):g}% of the food subtotal.",
            f"Delivery fee is ₹{BASE_DELIVERY_FEE:.0f} on orders below ₹{FREE_DELIVERY_THRESHOLD:.0f}, and FREE at ₹{FREE_DELIVERY_THRESHOLD:.0f} or more.",
            f"Orders totaling more than ₹{HIGH_VALUE_ORDER_THRESHOLD:.0f} require an explicit extra confirmation checkbox.",
            "Maximum quantity per dish is 50.",
            "Adding the same dish again increments its quantity instead of creating a duplicate entry.",
        ],
    },
    "checkout": {
        "title": "Order Preview & Checkout",
        "location": "Cart → Preview Order (or AI Genie → Preview Order)",
        "summary": "Itemized confirmation step before any order is placed, showing subtotal, GST, delivery fee, final total, delivery address, ETA, and allergen disclosures.",
        "actions": ["Review all items and allergen notices", "Confirm the high-value checkbox if the total exceeds ₹2,000", "Click Confirm & Place Order to create the order"],
        "rules": ["Confirmation previews expire automatically for safety", "Orders with blocked allergen conflicts cannot be placed until resolved"],
    },
    "orders": {
        "title": "Track Orders",
        "location": "Top navigation → Track Orders",
        "summary": "Shows your order history and step-by-step delivery status timeline.",
        "actions": ["View past and active orders with dish images and totals", "Track statuses: Placed → Accepted → Preparing → Out for Delivery → Delivered", "Cancel eligible active orders (Placed, Accepted, or Preparing)"],
        "rules": ["Delivered or already-cancelled orders cannot be cancelled", "You can only view and manage your own orders"],
    },
    "preferences": {
        "title": "Preferences",
        "location": "Profile icon → Preferences (left sidebar)",
        "summary": "Manage your name, city, delivery address (with interactive map pin picker), diet, default budget, preferred spice level (0–5), and allergens to avoid.",
        "actions": ["Click the location-pin icon to pick/move your delivery marker on the map and reverse-geocode your address", "Choose No Allergens or expand Show All Allergens to pick multiple allergens (Peanut and Tree Nut are tracked separately)", "Click Save Preferences to update your account immediately"],
        "rules": ["Active allergen restrictions automatically block matching AND unknown-allergen dishes across Discover, For You, AI Genie, Cart, Repeat Foods, and Order Preview."],
    },
    "account": {
        "title": "My Account & Food Spending",
        "location": "Profile icon → My Account (left sidebar)",
        "summary": "Displays your account info, saved delivery addresses (Home/Office/Other), and My Food Spending analytics dashboard.",
        "actions": ["Edit full name, email, or mobile number (with verification)", "Add, edit, delete, or set a default delivery address using the map picker", "Filter My Food Spending by Day, Week, Month, Year, or Custom dates", "Inspect charts, top restaurants, most ordered foods, subtotal/GST/delivery/discount/refund breakdown", "Download Excel (.xlsx) or PDF (.pdf) spending reports"],
        "rules": ["Only one default delivery address per customer", "Spending analytics uses completed orders — never cart estimates — and distinguishes refunds from gross spend"],
    },
    "security": {
        "title": "Security",
        "location": "Profile icon → Security (left sidebar)",
        "summary": "Shows email and mobile verification status, Change Password form, and session sign-out.",
        "actions": ["Change your password (requires current password and new password of at least 6 characters)", "Check email and mobile verification badges", "Click Log Out at the bottom of the sidebar to invalidate your session and return to Login"],
        "rules": ["Passwords are securely hashed and never shown or exposed", "Logging out invalidates your session token and redirects to the Login page"],
    },
    "auth": {
        "title": "Login, Sign Up & Password Recovery",
        "location": "/login, /signup, /forgot-password, /reset-password",
        "summary": "Protects all personalized pages and customer APIs behind verified authentication.",
        "actions": ["Sign in with email and password (with show/hide toggle and Remember me option)", "Create a new account with full name, email, optional mobile number, password, and Terms acceptance", "Use Forgot Password to generate an expiring 6-digit reset code and Reset Password to set a new password"],
        "rules": ["Duplicate email addresses cannot register twice", "Protected pages redirect unauthenticated visitors to Login", "Resetting your password signs out older sessions"],
    },
}

COMMON_ERRORS: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        ("401", "unauthorized", "session expired", "please log in", "invalid or expired"),
        "A **session expired / please log in** error happens when you are signed out, your session token was invalidated after logging out or resetting your password, or the token is missing. Simply log in again on the Login page to start a fresh session.",
    ),
    (
        ("allergen", "unknown allergen", "safety block"),
        "An **allergen block** means the dish either contains one of your restricted allergens or has incomplete (`unknown`) allergen metadata. For your safety, Twiggy Genie refuses to silently add or order it while restrictions are active. Pick a verified safe dish or verify directly with the restaurant.",
    ),
    (
        ("diet violation", "doesn't match your diet", "does not match your"),
        "A **diet restriction error** occurs when you try to add a dish that conflicts with your saved diet setting (for example, adding a non-veg dish while your profile is set to Vegetarian or Jain). You can choose a matching dish or update your diet in **Profile → Preferences**.",
    ),
    (
        ("closed", "restaurant is closed", "currently closed"),
        "A **restaurant closed** error means the restaurant is outside its open hours right now, so Twiggy Genie blocks adding items or placing orders from it until it reopens.",
    ),
    (
        ("high-value", "high value", "2000", "2,000"),
        f"Orders exceeding **₹{HIGH_VALUE_ORDER_THRESHOLD:.0f}** require an extra explicit confirmation checkbox during **Order Preview** to prevent accidental large orders.",
    ),
    (
        ("already exists", "duplicate email", "409"),
        "An **account already exists** error means that email address is already registered on Twiggy Genie. Please log in instead, or use **Forgot password?** if you need to reset your password.",
    ),
    (
        ("reset code", "expired code", "invalid code"),
        "A **password reset code** is valid for **15 minutes** and can only be used once. Request a new code from **Forgot password?** if yours expired.",
    ),
)

FEATURE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "cart": ("cart", "gst", "tax", "delivery fee", "subtotal", "total higher", "total is higher", "add one more", "free delivery", "why is my total"),
    "checkout": ("checkout", "order preview", "preview order", "confirm order", "place order", "2000", "2,000", "high-value", "high value"),
    "orders": ("track order", "delivery status", "cancel order", "order delayed", "delay", "delivered order", "timeline"),
    "repeat_foods": ("repeat food", "repeat foods", "repeat order", "favourite", "favorite", "uncategorized", "meal-time", "meal time"),
    "discover": ("discover", "dual-handle", "price slider", "restaurant filter", "food filter"),
    "for_you": ("for you", "personalized recommendation"),
    "preferences": ("preference", "preferences", "allergen", "spice level", "default budget", "location pin", "map picker"),
    "account": ("my account", "spending", "expense", "excel", "pdf", "download report", "delivery address", "addresses"),
    "security": ("security", "change password", "log out", "logout", "verification"),
    "auth": ("login", "log in", "sign up", "signup", "register", "forgot password", "reset password", "remember me", "create account"),
    "ai_genie": ("ai genie", "voice", "microphone", "new chat", "previous chat", "multilingual", "whisper", "hover action"),
    "home": ("home page", "landing page"),
}


def detect_topic(raw_text: str, memory_topic: str | None = None) -> str | None:
    low = (raw_text or "").lower()
    for topic, kws in FEATURE_KEYWORDS.items():
        if any(k in low for k in kws):
            return topic
    # Carry forward active topic on short follow-up questions ("Why is it higher?", "How is it calculated?", "What happens next?")
    if memory_topic and any(
        p in low for p in ("it", "that", "this", "higher", "calculated", "calculate", "why", "how much", "next", "after", "cost", "extra", "more")
    ):
        return memory_topic
    return None
