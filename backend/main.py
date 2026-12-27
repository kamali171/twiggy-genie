"""FastAPI application entry point for Twiggy Genie.

Serves:
- REST Commerce & Agent API under /api/*
- Evaluation contract token issuer at POST /api/eval/token
- Authenticated Streamable HTTP MCP endpoint at /mcp (Bearer token per user)
- Optional built React SPA from frontend/dist for single-URL deployment
"""

from __future__ import annotations

import logging
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

# Ensure the project root is importable when running `uvicorn main:app` from inside `backend/`.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

logger = logging.getLogger("twiggy_genie.api")

from backend.config import APP_NAME, APP_VERSION, BASE_DIR, CORS_ORIGINS, CORS_ORIGIN_REGEX
from backend.database import init_db, session_scope
from backend.routes import account, admin_ai, agent, auth, cart, dishes, eval as eval_route, groups, orders, repeat_foods, restaurants, system
from backend.services.dataset_loader import import_dataset_to_db
from mcp_server.server import get_authenticated_mcp_asgi_app, mounted_mcp

mcp_asgi_app = get_authenticated_mcp_asgi_app(mounted_mcp)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema, seed dataset idempotently, and manage MCP session lifecycle."""
    init_db()
    with session_scope() as db:
        summary = import_dataset_to_db(db)
        print(
            f"[Twiggy Genie] DB ready: {summary['db_restaurant_count']} restaurants, "
            f"{summary['db_dish_count']} dishes (verified={summary['verified']})"
        )
    async with mounted_mcp.session_manager.run():
        yield


app = FastAPI(
    title=f"{APP_NAME} API",
    version=APP_VERSION,
    description=(
        "AI-Powered Conversational Food Ordering Platform using Model Context Protocol (MCP) "
        "and LangGraph. Built for India AI Open 2026 Round 2."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=CORS_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_request_timing(request: Request, call_next):
    """Structured server-side timing & error logging without leaking secrets or tokens."""
    t0 = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception as exc:
        ms = round((time.perf_counter() - t0) * 1000, 1)
        logger.error(
            "api_error method=%s path=%s duration_ms=%.1f error_type=%s",
            request.method,
            request.url.path,
            ms,
            type(exc).__name__,
        )
        raise
    ms = round((time.perf_counter() - t0) * 1000, 1)
    response.headers["X-Process-Time-Ms"] = str(ms)
    if request.url.path.startswith("/api/") and (response.status_code >= 400 or ms >= 1000):
        logger.info(
            "api_request method=%s path=%s status=%d duration_ms=%.1f",
            request.method,
            request.url.path,
            response.status_code,
            ms,
        )
    return response

app.include_router(system.router)
app.include_router(eval_route.router)
app.include_router(auth.router)
app.include_router(account.router)
app.include_router(restaurants.router)
app.include_router(groups.router)
app.include_router(dishes.router)
app.include_router(repeat_foods.router)
app.include_router(cart.router)
app.include_router(orders.router)
app.include_router(agent.router)
app.include_router(admin_ai.router)

# Mount authenticated Streamable HTTP MCP server right at /mcp on the same live URL
app.mount("/mcp", mcp_asgi_app)

# Serve built React frontend in single-service deployments (Docker / Render / Railway)
_DIST_DIR = Path(BASE_DIR) / "frontend" / "dist"
if _DIST_DIR.exists() and (_DIST_DIR / "index.html").exists():
    _assets = _DIST_DIR / "assets"
    if _assets.exists():
        app.mount("/assets", StaticFiles(directory=str(_assets)), name="assets")

    @app.get("/", include_in_schema=False)
    def serve_spa_root():
        return FileResponse(str(_DIST_DIR / "index.html"))
else:
    @app.get("/", tags=["System"])
    def root():
        return {
            "name": APP_NAME,
            "tagline": "Your AI Food Companion",
            "version": APP_VERSION,
            "docs": "/docs",
            "health": "/api/health",
            "mcp_endpoint": "/mcp",
            "eval_token_endpoint": "/api/eval/token",
        }
