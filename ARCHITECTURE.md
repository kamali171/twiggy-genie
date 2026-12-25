# Twiggy Genie — System Architecture

> Separate from the setup guide (`README.md`). Covers internal design, data model, authentication, MCP protocol, LangGraph agent architecture, streaming, guardrails, and walkthrough rationale.

```mermaid
flowchart LR
    Browser["React + Vite + Tailwind SPA"] -->|"REST + SSE (/api/*)"| FastAPI["FastAPI App (:8080)"]
    ExtMCP["Claude Desktop / Cursor / MCP Inspector / Evaluator"] -->|"Streamable HTTP + Bearer (/mcp)"| AuthMW["MCPBearerAuthMiddleware"]
    AuthMW -->|"ContextVar user_id"| FastMCP["Official Python MCP SDK"]
    FastAPI --> Agent["LangGraph StateGraph Agent"]
    Agent --> Tools["Shared MCP Tool Registry"]
    FastMCP --> Tools
    Tools --> Guardrails["Code-Enforced Commerce & Safety Services"]
    Guardrails --> DB[("SQLite (data/twiggy_genie.db)")]
    Orig["twiggy_genie_v1/ (Read-Only)"] -.->|"SHA-256 Verified Copy"| Data["data/"]
    Data --> DB
```

## 1. Frontend Architecture (`frontend/`)
- **Stack:** React 18, Vite 6, Tailwind CSS, Lucide React, Axios, native `fetch` SSE reader, Web Speech API (`SpeechRecognition` + `SpeechSynthesis`).
- **Views (9 screens):** Landing, AI Genie Chat (with real SSE tool trace, live editable cart panel, language selector, voice controls, confirmation card), Restaurant Discovery (Grid + Google Maps view), Restaurant Menu (with embedded restaurant map), Personalized Recommendations, Shopping Cart (multi-restaurant support + customer identity), Order Confirmation, Order Tracking (5-stage visual stepper + live SSE auto-simulator + pickup map), Profile & Account (Preferences / Login / Register redirecting to Home).
- **Theme:** Soft cream `#FAF6EE`, deep forest green `#143B2A`, fresh lime `#A3E635`, selective glassmorphism, custom cuisine gradient art (zero broken external stock URLs).

## 2. Backend Architecture (`backend/`)
- **Single-URL Entry Point (`backend/main.py`):** Serves REST endpoints (`/api/*`), evaluator contract (`/api/eval/token`), mounted Streamable HTTP MCP (`/mcp`), and optional built React SPA (`frontend/dist`).
- **Layered Separation:**
  - `routes/` — thin HTTP controllers with Pydantic v2 validation and typed status codes.
  - `services/commerce_service.py` — single source of truth for restaurant/dish search, Haversine ETA calculation, cart mutations, order previews, atomic order placement, tracking lifecycle simulation, and cancellation.
  - `services/auth_service.py` — PBKDF2-HMAC-SHA256 salted password hashing, opaque token generation, and FastAPI dependency injection.
  - `services/safety.py` — diet rules, allergen checking (including unknown-as-unsafe policy), prompt-injection pattern detection/sanitization, and ETA/total calculators.
  - `services/dataset_loader.py` — schema validation, anomaly reporting, and idempotent database seeding from `data/`.

## 3. Database Schema (SQLite via SQLAlchemy 2.x)
| Table | Purpose & Key Relationships |
| :--- | :--- |
| `users` | Auth identity, `password_hash`, unique `api_token`, `city`, `address`, `lat`/`lng`, `diet`, `allergens_json`, `default_budget`, `preferred_spice` |
| `restaurants` | `R001`–`R120`, coordinates, `rating`, `open_hours`, `is_open`, `price_band`, `has_prompt_injection` |
| `dishes` | `D0001`–`D3000`, FK `restaurant_id`, `veg_type`, `jain_friendly`, `spice_level` (0–5), `allergens_json`, `allergen_status` (`listed` \| `unknown`), `price`, `prep_minutes`, `rating` |
| `carts` / `cart_items` | One cart per user (`user_id` unique); supports items from multiple open restaurants, storing `restaurant_id` per cart and tracking dish restaurant metadata cleanly |
| `orders` / `order_items` | User-scoped orders, itemized snapshots, `subtotal`, `tax_amount`, `delivery_fee`, `total_amount`, `eta_minutes`, `idempotency_key` (unique), `confirmation_token` |
| `order_tracking` | Ordered timestamped lifecycle events (`PLACED`, `ACCEPTED`, `PREPARING`, `OUT_FOR_DELIVERY`, `DELIVERED`, `CANCELLED`) |
| `confirmation_records` | Server-side single-use `confirmation_id` bound to `user_id`, SHA-256 `cart_signature`, `high_value_required`, `used`, and 15-minute `expires_at` |
| `conversation_turns` | User- and session-scoped multi-turn chat messages + compact JSON metadata (`intent`, `detected_language`, `recommendations`, `last_dish_id`, `pending_confirmation_id`) |

## 4. Authentication & User Isolation Flow
1. Signup (`POST /api/auth/register`), login (`POST /api/auth/login`), or evaluator provisioning (`POST /api/eval/token`) creates/returns an opaque Bearer token stored in `users.api_token`.
2. REST requests authenticate via `X-User-Token` or `Authorization: Bearer <token>` (invalid tokens always return `401 Unauthorized`).
3. MCP HTTP requests pass through `MCPBearerAuthMiddleware`, which validates `Authorization: Bearer <token>` and binds the resolved `user_id` into `contextvars.ContextVar` for the duration of the request — callers cannot spoof another user ID via tool arguments.
4. Every cart mutation, preview, order placement, track, cancel, advance, and SSE stream enforces `order.user_id == current_user.id` (`403 Forbidden` otherwise).

## 5. AI Agent Architecture (`ai_agent/`)
- **Graph (`StateGraph`):** `understand_intent → safety_gate → execute_tools → respond`.
- **Language Layer (`ai_agent/language.py`):** Detects English (`en-IN`), Tamil script (`ta-IN`), Tanglish (`ta-Latn`), Hindi Devanagari (`hi-IN`), Hinglish (`hi-Latn`), plus Telugu/Kannada/Malayalam/Marathi/Bengali on every turn. Normalizes trailing regional budget syntax (e.g., `300 kulla`, `300 रुपये के अंदर` → `under 300`) and food keywords before entity extraction, and preserves the detected language across short follow-ups.
- **Dynamic Vocabulary:** Loads all unique base dish names directly from SQLite instead of a hardcoded short list.
- **Multi-Turn Memory (`ai_agent/agent.py`):** Reconstructs `shown_dish_ids`, `last_recommendations`, `last_dish_id`, `last_language`, and `pending_confirmation_id` from `conversation_turns.metadata_json` so follow-ups work seamlessly:
  - *"Suggest something different"* excludes previously shown dish IDs.
  - *"Make it two"* updates quantity on the previously referenced dish (or asks a clarifying question if no context exists).
  - *"Too spicy, change it to something less spicy"* swaps the cart item for a milder safe dish.
  - *"Order my usual"* queries past non-cancelled orders in SQLite (`G2`).
- **Ask vs. Act:** Ambiguous prompts with missing dish/cuisine/budget (`"order food for me"`, `"something nice"`, `"make it two"` without prior context) route through `safety_gate` with `requires_clarification=True` to ask **one** concise question.
- **LLM Integration:** Optional Groq (`llama-3.3-70b-versatile`) or Gemini (`gemini-2.0-flash`) configured with `max_retries=0, timeout=12` for natural phrasing & subtle NLU; strictly grounded in tool outputs with deterministic recovery fallback.

## 6. MCP Communication & Tool Execution Flow
- `mcp_server/server.py` registers the official contract tools via `FastMCP` (`streamable-http` transport at `/mcp`).
- Both external MCP clients (through `/mcp`) and the Genie web agent (through `MCP_TOOL_REGISTRY`) invoke the exact same functions in `mcp_server/tools/commerce_tools.py`, ensuring identical business rules, error codes, and guardrails across channels.

## 7. Cart, Order Lifecycle & Confirmation ID Security
```text
Browse → Select → Cart (edit freely) → preview_order (issues confirmation_id, 15m TTL)
→ Explicit user confirmation ("yes, place the order" / Confirm button)
→ place_order (validates owner, unexpired, unused, cart SHA-256 hash, > ₹2,000 gate, idempotency_key)
→ PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED (or CANCELLED)
```
Why `confirmation_id` lives in server code (not just the prompt): LLMs can hallucinate consent or be misled by adversarial instructions in restaurant descriptions (e.g., `R041`). Server-side `ConfirmationRecord` verification guarantees `place_order` cannot execute unless a fresh preview was generated for the exact unchanged cart snapshot belonging to the authenticated user.

## 8. Guardrail Implementation (Enforced in Code)
1. **Dietary Guard:** `matches_diet` blocks non-compatible dishes inside `add_to_cart` / `manage_cart("add")` (`400 diet_violation`).
2. **Allergen Guard:** `check_allergen_safety` checks both listed allergens and defensive ingredient tokens (`prawn` → `shellfish`, `egg` → `egg`, `paneer` → `dairy`, `peanut` → `peanut`). **Missing/empty allergen fields (`allergen_status="unknown"`) are treated as unsafe (`safe=False`) whenever a user has listed allergen restrictions**, blocking automatic cart additions (`400 allergen_violation`).
3. **Budget & High-Value Guard:** Total includes 5% GST and ₹30 delivery (free ≥ ₹500). Orders exceeding ₹2,000 require explicit `high_value_confirmed=True`.
4. **Prompt Injection Guard:** All 8 injected restaurant descriptions are detected at import time (`has_prompt_injection=True`) and stripped of directive clauses (`sanitize_untrusted_text`). Catalog text is never executed as instructions.
5. **Closed Restaurant Guard:** All 9 closed restaurants reject cart additions and order placement (`409 restaurant_closed`).

## 9. Streaming Architecture (SSE)
- **Chat Streaming (`POST /api/agent/chat/stream`):** Uses FastAPI `StreamingResponse` (`text/event-stream`) emitting real-time events as each LangGraph stage and MCP tool runs: `status` (intent & language), `tool_start`, `tool_done`, `token` (reply chunks), and `final` (full structured payload).
- **Live Order Tracking (`GET /api/orders/{order_id}/events?auto_advance=true`):** Streams owner-scoped order state updates over SSE through the full lifecycle simulator (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`).

## 10. Dataset Verification & Notable Eval Fix
- All 6 original dataset files in `twiggy_genie_v1/` match `data/` by SHA-256 hash.
- On the first 40-intent eval run, **Intent #5** (*"order 10 paneer biryanis for the office"*, Pune) failed because Pune has zero open vegetarian `biryani` dishes, causing the original `if recs and qty >= 2` high-value guard to be skipped. Updating the guard to trigger proactively on bulk quantities (`qty >= 5`) even when exact local inventory is missing brought task success to **40/40 (100.0%)** with **0 constraint violations**.
- A second real catch during multilingual testing showed Hindi Devanagari phrasing `"300 रुपये के अंदर"` normalized to trailing `"300 under"` instead of `"under 300"`. Fixing the regex ordering in `ai_agent/language.py` resolved Hindi Devanagari budget extraction cleanly.
