"""LLM provider management with explicit failover and structured error classification.

Supports Gemini (`gemini-3-flash-preview`), Groq (`qwen/qwen3.8-27b`), and `auto` failover.
Never exposes API keys or silently falls back without recording the exact reason.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from backend.config import (
    GEMINI_API_KEY,
    GEMINI_MODEL,
    GROQ_API_KEY,
    GROQ_MODEL,
    LLM_PROVIDER,
)

logger = logging.getLogger("twiggy_genie.llm")


def classify_llm_error(exc: Exception) -> str:
    """Classify provider exceptions into actionable debugging categories."""
    msg = str(exc).lower()
    if "401" in msg or "invalid api key" in msg or "unauthorized" in msg or "api_key_invalid" in msg:
        return "invalid_api_key"
    if "404" in msg or "model_not_found" in msg or "no longer available" in msg or "not found" in msg:
        return "unsupported_model"
    if "429" in msg or "rate limit" in msg or "quota" in msg or "too many requests" in msg or "resource_exhausted" in msg:
        return "rate_limit"
    if "timeout" in msg or "timed out" in msg:
        return "timeout"
    if "json" in msg or "structured" in msg:
        return "invalid_structured_output"
    if "connect" in msg or "getaddrinfo" in msg or "network" in msg or "503" in msg or "unavailable" in msg:
        return "connection_failure"
    return f"provider_error:{type(exc).__name__}"


def _build_client(provider: str) -> tuple[Any | None, str, str | None]:
    if provider == "gemini":
        if not GEMINI_API_KEY:
            return None, GEMINI_MODEL, "missing_api_key"
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
            client = ChatGoogleGenerativeAI(
                model=GEMINI_MODEL,
                google_api_key=GEMINI_API_KEY,
                temperature=0.2,
                max_retries=0,
                timeout=12,
            )
            return client, GEMINI_MODEL, None
        except Exception as exc:
            return None, GEMINI_MODEL, classify_llm_error(exc)

    if provider == "groq":
        if not GROQ_API_KEY:
            return None, GROQ_MODEL, "missing_api_key"
        try:
            from langchain_groq import ChatGroq
            client = ChatGroq(
                model=GROQ_MODEL,
                groq_api_key=GROQ_API_KEY,
                temperature=0.2,
                max_retries=0,
                timeout=12,
            )
            return client, GROQ_MODEL, None
        except Exception as exc:
            return None, GROQ_MODEL, classify_llm_error(exc)

    return None, "", "unsupported_provider"


def get_provider_order(force_provider: str | None = None) -> list[str]:
    pref = (force_provider or LLM_PROVIDER or "auto").strip().lower()
    if pref == "none":
        return []
    if pref == "gemini":
        # Honor explicit provider selection, but still fail over to Groq if configured
        return ["gemini", "groq"] if GROQ_API_KEY else ["gemini"]
    if pref == "groq":
        return ["groq", "gemini"] if GEMINI_API_KEY else ["groq"]
    # Auto: try Groq first (low latency) then Gemini
    order: list[str] = []
    if GROQ_API_KEY:
        order.append("groq")
    if GEMINI_API_KEY:
        order.append("gemini")
    return order


def invoke_llm_with_failover(
    messages: list[Any],
    force_provider: str | None = None,
    purpose: str = "chat",
) -> dict[str, Any]:
    """Invoke LLM with transparent failover and structured execution diagnostics.

    Returns dict:
      ok, content, provider, model, llm_invoked, fallback_used, fallback_reason,
      attempts, duration_ms
    """
    t0 = time.perf_counter()
    order = get_provider_order(force_provider)
    attempts: list[dict[str, Any]] = []

    if not order:
        return {
            "ok": False,
            "content": "",
            "provider": None,
            "model": None,
            "llm_invoked": False,
            "fallback_used": True,
            "fallback_reason": "missing_api_key",
            "attempts": attempts,
            "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    last_reason = "provider_unavailable"
    for idx, prov in enumerate(order):
        client, model, init_err = _build_client(prov)
        if init_err or client is None:
            last_reason = init_err or "provider_unavailable"
            attempts.append({"provider": prov, "model": model, "ok": False, "error": last_reason})
            continue
        p_t0 = time.perf_counter()
        try:
            resp = client.invoke(messages)
            content = getattr(resp, "content", "")
            # Handle list-of-parts responses returned by newer Gemini SDKs
            if isinstance(content, list):
                parts = []
                for p in content:
                    if isinstance(p, dict) and p.get("type") == "text":
                        parts.append(p.get("text", ""))
                    elif isinstance(p, str):
                        parts.append(p)
                content = "".join(parts)
            text = str(content or "").strip()
            ms = round((time.perf_counter() - p_t0) * 1000, 1)
            if not text:
                last_reason = "invalid_structured_output"
                attempts.append({"provider": prov, "model": model, "ok": False, "error": last_reason, "duration_ms": ms})
                continue
            attempts.append({"provider": prov, "model": model, "ok": True, "duration_ms": ms})
            logger.info(
                "[LLM] purpose=%s provider=%s model=%s ok=True ms=%s failover=%s",
                purpose, prov, model, ms, idx > 0,
            )
            return {
                "ok": True,
                "content": text,
                "provider": prov,
                "model": model,
                "llm_invoked": True,
                "fallback_used": idx > 0,
                "fallback_reason": (f"failed_over_from_{order[0]}:{last_reason}" if idx > 0 else None),
                "attempts": attempts,
                "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
            }
        except Exception as exc:
            err_code = classify_llm_error(exc)
            ms = round((time.perf_counter() - p_t0) * 1000, 1)
            last_reason = err_code
            attempts.append({"provider": prov, "model": model, "ok": False, "error": err_code, "duration_ms": ms})
            logger.warning(
                "[LLM] purpose=%s provider=%s model=%s ok=False error=%s ms=%s",
                purpose, prov, model, err_code, ms,
            )

    return {
        "ok": False,
        "content": "",
        "provider": None,
        "model": None,
        "llm_invoked": True,
        "fallback_used": True,
        "fallback_reason": last_reason,
        "attempts": attempts,
        "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
    }
