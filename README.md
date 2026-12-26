# Twiggy Genie — AI-Powered Conversational Food Ordering over MCP

> **India AI Open 2026 · Round 2 · AI Engineer (Build)**
> For system architecture, database schema, security design, and walkthrough notes, see [ARCHITECTURE.md](./ARCHITECTURE.md).
> For per-intent evaluation metrics, see [docs/eval_report.md](./docs/eval_report.md).

Twiggy Genie lets users discover restaurants, explore menus, manage multi-restaurant carts, preview orders, confirm safely, and track deliveries (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) through **any MCP-capable AI assistant** (Claude Desktop, Cursor, MCP Inspector) or the **Genie web app** in **English, Tamil, Tanglish, Hindi, and Hinglish**.

---

## Project Structure

```text
Accico_job/
├── twiggy_genie_v1/      # Original organisation dataset (READ-ONLY, untouched)
├── data/                 # Verified working copy + generated SQLite DB (twiggy_genie.db)
├── backend/              # FastAPI REST API, SQLAlchemy models, auth, safety, dataset loader
│   ├── config.py
│   ├── database.py
│   ├── main.py           # Mounts /api/*, /api/eval/token, /mcp, and optional frontend/dist
│   ├── models.py
│   ├── schemas.py
│   ├── routes/           # agent.py, auth.py, cart.py, dishes.py, eval.py, orders.py, restaurants.py, system.py
│   └── services/         # auth_service.py, commerce_service.py, dataset_loader.py, safety.py
├── mcp_server/           # Official Python MCP SDK server (Streamable HTTP + Bearer auth)
│   ├── server.py
│   └── tools/commerce_tools.py
├── ai_agent/             # LangGraph StateGraph agent + multilingual detection + memory
│   ├── agent.py
│   ├── graph.py
│   ├── language.py       # English, Tamil, Tanglish, Hindi, Hinglish detection & replies
│   ├── prompts.py
│   └── state.py
├── frontend/             # React 18 + Vite + Tailwind CSS + Lucide + Axios SPA
│   └── src/
├── evals/
│   └── run_evals.py      # Reproducible M6 evaluation suite (all 40 intents)
├── tests/                # Pytest suite (dataset, backend, MCP, agent, safety)
├── docs/                 # API notes, eval report, development plan
├── Dockerfile            # Multi-stage single-URL production image
├── render.yaml           # Render deployment blueprint
├── requirements.txt
├── .env.example
├── .gitignore
├── ARCHITECTURE.md
└── README.md
```

---

## 1. Prerequisites

| Tool                                 | Tested Version                                         | Notes                                                                        |
| :----------------------------------- | :----------------------------------------------------- | :--------------------------------------------------------------------------- |
| **Git**                        | 2.40+                                                  | Cloning & pushing repository                                                 |
| **Python**                     | **3.13.x** (3.11+ compatible)                    | Backend, MCP server, LangGraph agent, tests                                  |
| **pip**                        | Latest                                                 | Installing Python packages from `requirements.txt`                         |
| **Node.js & npm**              | **Node 24.x / npm 11.x** (18+ compatible)        | React + Vite frontend                                                        |
| **Database**                   | **SQLite** (built into Python)                   | Zero external DB server required locally                                     |
| **Docker** *(optional)*      | 24+                                                    | Single-URL container build & deployment                                      |
| **LLM API Key** *(optional)* | Groq (`GROQ_API_KEY`) or Gemini (`GEMINI_API_KEY`) | Enables live LLM phrasing & NLU; safe deterministic fallback runs when unset |

---

## 2. Clone Repository

```powershell
git clone YOUR_PUBLIC_GITHUB_REPOSITORY_URL
cd YOUR_PROJECT_FOLDER
```

---

## 3. Environment Configuration

Create `backend/.env` from `backend/.env.example` (or `.env` in the project root from `.env.example`):

**Windows PowerShell:**

```powershell
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env
```

**Linux / macOS:**

```bash
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env
```

### Environment Variables (`backend/.env` / `.env`)

| Variable                       | Default                                                               | Purpose                                               |
| :----------------------------- | :-------------------------------------------------------------------- | :---------------------------------------------------- |
| `APP_NAME`                   | `Twiggy Genie`                                                      | Application display name                              |
| `APP_ENV`                    | `development`                                                       | Environment label                                     |
| `DATA_DIR`                   | `./data`                                                            | Working copy of dataset + SQLite DB directory         |
| `DATABASE_URL`               | `sqlite:///./data/twiggy_genie.db`                                  | SQLAlchemy connection string                          |
| `BACKEND_HOST`               | `127.0.0.1`                                                         | FastAPI bind host                                     |
| `BACKEND_PORT`               | `8000`                                                              | FastAPI port                                          |
| `MCP_HOST`                   | `127.0.0.1`                                                         | Standalone MCP server bind host                       |
| `MCP_PORT`                   | `8001`                                                              | Standalone MCP server port                            |
| `CORS_ORIGINS`               | `http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000` | Allowed frontend origins                              |
| `LLM_PROVIDER`               | `auto`                                                              | `groq`, `gemini`, `auto`, or `none`           |
| `GEMINI_API_KEY`             | *(empty)*                                                           | Optional Google Gemini API key                        |
| `GEMINI_MODEL`               | `gemini-2.0-flash`                                                  | Gemini model name                                     |
| `GROQ_API_KEY`               | *(empty)*                                                           | Optional Groq API key                                 |
| `GROQ_MODEL`                 | `llama-3.3-70b-versatile`                                           | Groq model name                                       |
| `GST_RATE`                   | `0.05`                                                              | Tax rate (5%)                                         |
| `BASE_DELIVERY_FEE`          | `30.0`                                                              | Delivery charge below free threshold                  |
| `FREE_DELIVERY_THRESHOLD`    | `500.0`                                                             | Subtotal for free delivery                            |
| `HIGH_VALUE_ORDER_THRESHOLD` | `2000.0`                                                            | Orders above this require extra explicit confirmation |

> **Security:** `.env` is ignored by `.gitignore`. Never commit API keys or secrets.

---

## 4. Database Setup & Dataset Import

Twiggy Genie uses **SQLite** (`data/twiggy_genie.db`), created automatically with foreign keys enabled (`PRAGMA foreign_keys=ON`) and indexed columns.

The official dataset (**120 restaurants** `R001`–`R120`, **3,000 dishes** `D0001`–`D3000`, **40 sample intents**) lives in `twiggy_genie_v1/` (read-only) and is verified-copied into `data/`.

On server startup, `backend/main.py` automatically runs `init_db()` and `import_dataset_to_db(db)` idempotently (zero duplicates).

Manual initialization & verification command:

```powershell
python -c "from backend.database import init_db, SessionLocal; from backend.services.dataset_loader import import_dataset_to_db; init_db(); db=SessionLocal(); print(import_dataset_to_db(db))"
```

Expected output:

```text
{'valid': True, 'db_restaurant_count': 120, 'db_dish_count': 3000, 'verified': True, ...}
```

---

## 5. Backend Execution (FastAPI — port 8000)

**Windows PowerShell:**

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

> **Windows tip:** If `python` opens the Microsoft Store or fails to run, create the virtual environment with the Python Launcher instead: `py -3.12 -m venv .venv`. If PowerShell blocks `.venv\Scripts\activate`, run `.venv\Scripts\python.exe -m pip install -r requirements.txt` and `.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000` directly.

**Linux / macOS:**

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Verify health:

- `http://127.0.0.1:8000/api/health` → `{"status": "ok", "restaurants_loaded": 120, "dishes_loaded": 3000, ...}`
- Swagger UI: `http://127.0.0.1:8000/docs`
- Mounted MCP endpoint: `http://127.0.0.1:8000/mcp`

---

## 6. Frontend Execution (React + Vite — port 5173)

```powershell
cd frontend
npm install
npm run dev
```

- Development UI: **`http://localhost:5173`** (configured via `frontend/.env`; Vite proxies `/api` and `/mcp` to `http://127.0.0.1:8000`)
- Production build:
  ```powershell
  cd frontend
  npm run build
  ```

  *(Outputs static files to `frontend/dist`, served automatically at `http://127.0.0.1:8000/` by FastAPI.)*

---

## 7. MCP Server & Evaluation Contract

### Endpoint URLs

- **Mounted on main backend URL (single-URL deploy):** `http://127.0.0.1:8000/mcp`
- **Standalone MCP server (optional, separate port):**
  ```powershell
  python -m mcp_server.server
  ```

  → `http://127.0.0.1:8001/mcp`

### Generate a Test Bearer Token (`POST /api/eval/token`)

Every call creates a fresh isolated user profile and returns a Bearer token usable on `/mcp` and `/api/*`.

**PowerShell:**

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token `
  -ContentType "application/json" `
  -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

**curl (Linux / macOS / Git Bash):**

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

### Connect via MCP Inspector / Claude Desktop / Cursor

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer <TOKEN_FROM_POST_API_EVAL_TOKEN>"
      }
    }
  }
}
```

*(Missing or invalid Bearer tokens return `401 Unauthorized`.)*

### MCP Tools (Exact Contract)

| Tool                    | Inputs                                                                                                                                                | Output / Safety Behavior                                                                                                  |
| :---------------------- | :---------------------------------------------------------------------------------------------------------------------------------------------------- | :------------------------------------------------------------------------------------------------------------------------ |
| `search_restaurants`  | `query`, `city`, `cuisine`, `only_open`, `min_rating`, `max_price_band`, `diet`, `exclude_allergens`, `limit`                       | Returns real restaurants with ETA, distance & sanitized descriptions                                                      |
| `get_menu`            | `restaurant_id`, `diet`, `exclude_allergens`, `max_price`, `min_spice`, `max_spice`, `query`                                            | Filtered menu from SQLite with allergen status                                                                            |
| `add_to_cart`         | `dish_id`, `quantity`, `replace_cart`                                                                                                           | **Blocks in code:** closed restaurants (`409`), diet violations (`400`), restricted/unknown allergens (`400`) |
| `view_cart`           | *(none — scoped to Bearer user)*                                                                                                                   | Itemized cart, restaurant names, subtotal, GST, delivery, total                                                           |
| `preview_order`       | `delivery_address`                                                                                                                                  | Returns itemized summary, ETA, warnings & **expiring `confirmation_id`** (15 min TTL)                             |
| `place_order`         | `confirmation_id`, `confirmed`, `high_value_confirmed`, `idempotency_key`                                                                     | Rejects missing/invalid/expired/reused `confirmation_id` & orders > ₹2,000 without `high_value_confirmed=True`       |
| `track_order`         | `order_id`                                                                                                                                          | Owner-only status (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) + timeline                       |
| `cancel_order`        | `order_id`, `reason`                                                                                                                              | Owner-only cancellation for cancellable states                                                                            |
| `get_recommendations` | `query`, `city`, `cuisine`, `diet`, `exclude_allergens`, `max_price`, `min_spice`, `max_spice`, `max_eta`, `strict_allergen_safe` | Personalized ranked dishes with safety metadata                                                                           |

---

## 8. AI Agent Configuration & Multilingual Support

- Set `LLM_PROVIDER=groq` and `GROQ_API_KEY=...` (or `LLM_PROVIDER=gemini` and `GEMINI_API_KEY=...`) in `.env`.
- LangGraph workflow (`ai_agent/graph.py`): `understand_intent → safety_gate → execute_tools → respond`.
- **Conversation memory** is persisted per authenticated user and `session_id` in SQLite (`conversation_turns`): tracks last recommendations, shown dish IDs (so `"suggest something different"` never repeats), last selected dish (`"make it two"`, `"change it to something less spicy"`), language preference, and pending `confirmation_id`.
- **Languages supported:** English (`en-IN`), Tamil (`ta-IN`), Tanglish (`ta-Latn`), Hindi (`hi-IN`), Hinglish (`hi-Latn`), plus voice I/O support for Telugu, Kannada, Malayalam, Marathi, and Bengali.
- **Safety recovery:** If the LLM key is missing, invalid, or rate-limited (`max_retries=0, timeout=12`), the agent cleanly falls back to verified tool-grounded responses without hanging.

---

## 9. Complete Two-Terminal Startup (Windows PowerShell)

### Environment Files

- Backend config template: [backend/.env.example](./backend/.env.example) → copy to `backend/.env` (never expose API keys in `frontend/.env`).
- Frontend config template: [frontend/.env.example](./frontend/.env.example) → copy to `frontend/.env` (`VITE_API_BASE_URL=/api`, `VITE_API_PROXY_TARGET=http://127.0.0.1:8000`).

> Existing credentials in root `.env` continue to be loaded automatically as fallback for any key not defined in `backend/.env`.

### Terminal 1 — Frontend (React + Vite, port 5173)

```powershell
cd frontend
npm install
npm run dev
```

Open **`http://localhost:5173`** in your browser.

### Terminal 2 — Backend + Mounted `/mcp` (FastAPI, port 8000)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Endpoints:
- Backend API: **`http://127.0.0.1:8000`**
- Health check: **`http://127.0.0.1:8000/api/health`**
- Swagger UI: **`http://127.0.0.1:8000/docs`**
- Mounted MCP Server: **`http://127.0.0.1:8000/mcp`**

### Optional Terminal 3 — Standalone MCP Server (port 8001)

```powershell
python -m mcp_server.server
```

### Stopping and Restarting Both Servers

- **Stop cleanly:** Press `Ctrl + C` in Terminal 1 (frontend) and Terminal 2 (backend).
- **Force-stop if a port stays busy (Windows PowerShell):**
  ```powershell
  Get-NetTCPConnection -LocalPort 8000, 5173 -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique |
    ForEach-Object { Stop-Process -Id $_ -Force }
  ```
- **Restart backend:** Re-run `python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000` inside `backend/` (with `.venv` activated).
- **Restart frontend:** Re-run `npm run dev` inside `frontend/`.

*(Restart Vite after changing `frontend/.env` or `frontend/vite.config.js`. Restart uvicorn after changing `backend/.env`.)*

---

## 10. Testing & M6 Evaluation Instructions

```powershell
# Run full automated pytest suite (dataset, backend, MCP, agent, safety)
cd d:\KAMALI\Accico_job
pytest -v

# Run reproducible M6 40-intent evaluation (deterministic tool-grounded mode)
python evals/run_evals.py --no-llm

# Run M6 evaluation with configured Groq/Gemini LLM
python evals/run_evals.py
```

### Actual Verified M6 Evaluation Results (`python evals/run_evals.py --no-llm`)

| Metric                                    | Result                     |
| :---------------------------------------- | :------------------------- |
| **Total intents evaluated**         | **40**               |
| **Task success**                    | **40 / 40 (100.0%)** |
| **Constraint violations**           | **0**                |
| **Average MCP tool calls / intent** | **0.9**              |
| **Average latency**                 | **27.5 ms**          |
| **P95 latency**                     | **41.3 ms**          |
| **Estimated total LLM cost**        | **$0.0000**          |

---

## 11. Troubleshooting

| Issue                                                                        | Fix                                                                                                                                                                                        |
| :--------------------------------------------------------------------------- | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Port 8000 already in use**                                           | Stop the existing process on port 8000 (`Get-NetTCPConnection -LocalPort 8000`), or run uvicorn with another port (e.g. `--port 8080`) and update `VITE_API_PROXY_TARGET` in `frontend/.env`. |
| **Docker engine pipe not found**                                       | Open **Docker Desktop** from the Start Menu and wait until status shows *Engine running*, then re-run `docker build` / `docker run`.                                           |
| **Frontend cannot connect to backend**                                 | Confirm Terminal 2 is running `python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000` from `backend/` and verify `http://127.0.0.1:8000/api/health`. Restart `npm run dev` if `frontend/.env` or `vite.config.js` changed. |
| **401 Unauthorized on `/mcp`**                                       | Include header `Authorization: Bearer <token>` using a token generated from `POST /api/eval/token` or `POST /api/auth/login`.                                                        |
| **Allergen safety block on `add_to_cart`**                           | Expected! Dishes containing a user's restricted allergen **or** dishes with empty/unknown allergen metadata (`allergen_status="unknown"`) are strictly blocked for allergic users. |
| **Order confirmation rejected (`token_expired` / `cart_changed`)** | Re-run `preview_order` to obtain a fresh `confirmation_id` matching the current cart snapshot (valid for 15 minutes).                                                                  |
| **Invalid Groq/Gemini API key**                                        | Check `.env` (`GROQ_API_KEY` / `GEMINI_API_KEY`). The agent automatically falls back to `deterministic_fallback` rather than crashing.                                             |
| **Tamil / Tanglish replies**                                           | Detection runs automatically on every message (`ai_agent/language.py`). You can also pick a language from the globe dropdown in **AI Genie**.                                      |

---

## 12. Production Deployment (Single-URL Docker / Render)

1. Push this repository (confirm `.env` is **not** committed) to a public GitHub repo.
2. On **Render** (or Railway/Fly.io), create a new **Web Service** using Docker (auto-detects [Dockerfile](./Dockerfile) and [render.yaml](./render.yaml)).
3. Add environment variable `GROQ_API_KEY` (and `LLM_PROVIDER=groq`) in the dashboard.
4. Once live, verify:
   - App UI: `https://<your-live-domain>/`
   - Health check: `https://<your-live-domain>/api/health`
   - Eval token: `POST https://<your-live-domain>/api/eval/token`
   - MCP endpoint: `https://<your-live-domain>/mcp` (`Authorization: Bearer <token>`)
