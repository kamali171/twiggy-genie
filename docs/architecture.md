# Twiggy Genie Architecture

## High-Level System Flow

```mermaid
flowchart LR
    UI["React + Vite + Tailwind UI"] --> API["FastAPI Backend (:8080)"]
    MCPClient["External MCP Client"] --> MCP["FastMCP Server (:8001/mcp)"]
    API --> Agent["LangGraph AI Agent"]
    Agent --> Tools["8 MCP Commerce Tools"]
    MCP --> Tools
    Tools --> Service["Commerce & Safety Services"]
    Service --> DB[("SQLite (data/twiggy_genie.db)")]
    Data["data/ (SHA-256 verified copy)"] --> Loader["Idempotent Dataset Loader"]
    Loader --> DB
    Orig["twiggy_genie_v1/ (read-only)"] -.-> Data
```



## Separation of Concerns

- **`backend/`**: FastAPI routes (`routes/`), core domain logic (`services/commerce_service.py`), authentication (`services/auth_service.py`), safety & injection defense (`services/safety.py`), dataset validation/import (`services/dataset_loader.py`), SQLAlchemy ORM (`models.py`), Pydantic v2 schemas (`schemas.py`).
- **`mcp_server/`**: Official Python MCP SDK `FastMCP` server using Streamable HTTP transport (`/mcp`), exposing 8 real backend-connected tools (`tools/commerce_tools.py`).
- **`ai_agent/`**: LangGraph `StateGraph` (`understand_intent` → `safety_gate` → `execute_tools` → `respond`) with SQLite-persisted multi-turn memory, optional Gemini/Groq response phrasing, and deterministic tool-grounded fallback.
- **`frontend/`**: Premium React 18 + Vite + Tailwind CSS experience using soft cream (`#FAF6EE`), deep forest green (`#143B2A`), and fresh lime (`#A3E635`) accents across 9 responsive screens.

## Security & Trust Boundaries

- All restaurant `description` fields are treated strictly as untrusted data. Known injection patterns are detected at import time (`has_prompt_injection = True`) and stripped from display summaries.
- No transactional data (prices, totals, dish IDs, order statuses) may be fabricated by an LLM; every value originates from SQLite via the commerce service / MCP tools.
- Order placement requires a preview-generated `confirmation_token` bound to the exact cart SHA-256 signature, explicit `confirmed=True`, and `high_value_confirmed=True` when the total exceeds ₹2,000.
