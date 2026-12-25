# Twiggy Genie Development Plan

## Completed Phases
- [x] **Dataset Protection & Verification:** Copied `twiggy_genie_v1/` → `data/` with 6/6 SHA-256 hash matches. Original folder left untouched.
- [x] **Phase 1 — Database & Dataset Loader:** SQLAlchemy ORM models (Users, Restaurants, Dishes, Carts, CartItems, Orders, OrderItems, OrderTracking, ConversationTurns, ConfirmationRecords) + idempotent importer preserving `R001`–`R120` and `D0001`–`D3000`.
- [x] **Phase 2 — FastAPI Commerce Backend:** REST routes for auth, restaurants, menus, dishes, recommendations, cart, order preview, placement, tracking, cancellation, and system health/stats.
- [x] **Phase 3 — MCP Server:** Official Python MCP SDK `FastMCP` server with Streamable HTTP transport exposing 8 real backend-backed tools.
- [x] **Phase 4 — LangGraph AI Agent:** Multi-turn `StateGraph` workflow with intent extraction, safety gate, MCP tool execution, prompt-injection defense, allergen conflict handling, high-value gate, and optional Gemini/Groq phrasing.
- [x] **Phase 5 — Premium React Frontend:** All 9 screens styled with Twiggy Genie's forest-green / cream / fresh-lime visual system.
- [x] **Phase 6 — Automated Tests & 40-Intent Evaluation:** Pytest suite covering dataset integrity, REST backend, MCP tools, safety policies, and all 40 dataset intents.

## Known Operational Notes
- External LLM phrasing (Gemini / Groq) activates automatically when `GEMINI_API_KEY` or `GROQ_API_KEY` is added to `.env`; otherwise the deterministic tool-grounded engine handles all flows cleanly.
- SQLite is used for local development and hackathon submission; production deployment should swap `DATABASE_URL` to PostgreSQL and add rate limiting + HTTPS.
