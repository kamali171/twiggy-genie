"""LLM provider management with client reuse, rate-limit cooldown, streaming & failover.

Supports Gemini (`gemini-3-flash-preview`), Groq (`qwen/qwen3.8-27b`), and `auto` failover.
Never exposes API keys or conversation contents in logs.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Generator

from backend.config import (
    GEMINI_API_KEY,
    GEMINI_MODEL,
    GROQ_API_KEY,
    GROQ_MODEL,
    LLM_PROVIDER,
)

logger = logging.getLogger("twiggy_genie.llm")

# Thread-safe cached clients avoid paying 1.4s (Groq) / 3.4s (Gemini) init cost on every call
_CLIENT_LOCK = threading.Lock()
_CLIENT_CACHE: dict[tuple[str, str], Any] = {}

# Brief circuit-breaker cooldown prevents wasting RTT on rate-limited/timed-out providers
_COOLDOWN_UNTIL: dict[str, float] = {}
_RATE_LIMIT_COOLDOWN_SEC = 30.0
_TIMEOUT_COOLDOWN_SEC = 15.0
_LLM_TIMEOUT_SEC = 8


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


def _mark_cooldown(provider: str, err_code: str) -> None:
    if err_code == "rate_limit":
        _COOLDOWN_UNTIL[provider] = time.monotonic() + _RATE_LIMIT_COOLDOWN_SEC
    elif err_code == "timeout":
        _COOLDOWN_UNTIL[provider] = time.monotonic() + _TIMEOUT_COOLDOWN_SEC


def _is_cooling_down(provider: str) -> bool:
    return time.monotonic() < _COOLDOWN_UNTIL.get(provider, 0.0)


def _extract_chunk_text(content: Any) -> str:
    if isinstance(content, list):
        parts = []
        for p in content:
            if isinstance(p, dict) and p.get("type") == "text":
                parts.append(p.get("text", ""))
            elif isinstance(p, str):
                parts.append(p)
        return "".join(parts)
    return str(content or "")


def _get_or_build_client(provider: str) -> tuple[Any | None, str, str | None]:
    if provider == "gemini":
        if not GEMINI_API_KEY:
            return None, GEMINI_MODEL, "missing_api_key"
        key = ("gemini", GEMINI_MODEL)
        cached = _CLIENT_CACHE.get(key)
        if cached is not None:
            return cached, GEMINI_MODEL, None
        with _CLIENT_LOCK:
            cached = _CLIENT_CACHE.get(key)
            if cached is not None:
                return cached, GEMINI_MODEL, None
            try:
                from langchain_google_genai import ChatGoogleGenerativeAI
                client = ChatGoogleGenerativeAI(
                    model=GEMINI_MODEL,
                    google_api_key=GEMINI_API_KEY,
                    temperature=0.2,
                    max_retries=0,
                    timeout=_LLM_TIMEOUT_SEC,
                )
                _CLIENT_CACHE[key] = client
                return client, GEMINI_MODEL, None
            except Exception as exc:
                return None, GEMINI_MODEL, classify_llm_error(exc)

    if provider == "groq":
        if not GROQ_API_KEY:
            return None, GROQ_MODEL, "missing_api_key"
        key = ("groq", GROQ_MODEL)
        cached = _CLIENT_CACHE.get(key)
        if cached is not None:
            return cached, GROQ_MODEL, None
        with _CLIENT_LOCK:
            cached = _CLIENT_CACHE.get(key)
            if cached is not None:
                return cached, GROQ_MODEL, None
            try:
                from langchain_groq import ChatGroq
                client = ChatGroq(
                    model=GROQ_MODEL,
                    groq_api_key=GROQ_API_KEY,
                    temperature=0.2,
                    max_retries=0,
                    timeout=_LLM_TIMEOUT_SEC,
                )
                _CLIENT_CACHE[key] = client
                return client, GROQ_MODEL, None
            except Exception as exc:
                return None, GROQ_MODEL, classify_llm_error(exc)

    return None, "", "unsupported_provider"


def get_provider_order(force_provider: str | None = None) -> list[str]:
    pref = (force_provider or LLM_PROVIDER or "auto").strip().lower()
    if pref == "none":
        return []
    if pref == "gemini":
        order = ["gemini", "groq"] if GROQ_API_KEY else ["gemini"]
    elif pref == "groq":
        order = ["groq", "gemini"] if GEMINI_API_KEY else ["groq"]
    else:
        # Auto: Groq first (measured TTFT ~140ms, total ~185-526ms) then Gemini
        order = []
        if GROQ_API_KEY:
            order.append("groq")
        if GEMINI_API_KEY:
            order.append("gemini")

    # Skip providers currently in cooldown unless every provider is cooling down
    active = [p for p in order if not _is_cooling_down(p)]
    return active if active else order


def invoke_llm_with_failover(
    messages: list[Any],
    force_provider: str | None = None,
    purpose: str = "chat",
) -> dict[str, Any]:
    """Invoke LLM with cached client reuse, cooldown skipping, and transparent failover."""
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
        client, model, init_err = _get_or_build_client(prov)
        if init_err or client is None:
            last_reason = init_err or "provider_unavailable"
            attempts.append({"provider": prov, "model": model, "ok": False, "error": last_reason})
            continue
        p_t0 = time.perf_counter()
        max_attempts = 2
        for attempt_num in range(1, max_attempts + 1):
            try:
                resp = client.invoke(messages)
                text = _extract_chunk_text(getattr(resp, "content", "")).strip()
                ms = round((time.perf_counter() - p_t0) * 1000, 1)
                if not text:
                    last_reason = "invalid_structured_output"
                    attempts.append({"provider": prov, "model": model, "ok": False, "error": last_reason, "duration_ms": ms})
                    break
                attempts.append({"provider": prov, "model": model, "ok": True, "duration_ms": ms, "attempt": attempt_num})
                logger.info(
                    "[LLM] purpose=%s provider=%s model=%s ok=True ms=%s failover=%s attempt=%d",
                    purpose, prov, model, ms, idx > 0, attempt_num,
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
                attempts.append({"provider": prov, "model": model, "ok": False, "error": err_code, "duration_ms": ms, "attempt": attempt_num})
                logger.warning(
                    "[LLM] purpose=%s provider=%s model=%s ok=False error=%s ms=%s attempt=%d",
                    purpose, prov, model, err_code, ms, attempt_num,
                )
                if err_code in {"timeout", "connection_failure"} and attempt_num < max_attempts:
                    time.sleep(0.15)
                    continue
                _mark_cooldown(prov, err_code)
                break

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


def stream_llm_with_failover(
    messages: list[Any],
    force_provider: str | None = None,
    purpose: str = "response_stream",
) -> Generator[tuple[str, Any], None, None]:
    """Stream real tokens from LLM with failover before the first emitted token.

    Yields `("token", text_chunk)` progressively and concludes with `("meta", result_dict)`.
    """
    t0 = time.perf_counter()
    order = get_provider_order(force_provider)
    attempts: list[dict[str, Any]] = []

    if not order:
        yield (
            "meta",
            {
                "ok": False,
                "content": "",
                "provider": None,
                "model": None,
                "llm_invoked": False,
                "fallback_used": True,
                "fallback_reason": "missing_api_key",
                "attempts": attempts,
                "ttft_ms": None,
                "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
            },
        )
        return

    last_reason = "provider_unavailable"
    for idx, prov in enumerate(order):
        client, model, init_err = _get_or_build_client(prov)
        if init_err or client is None:
            last_reason = init_err or "provider_unavailable"
            attempts.append({"provider": prov, "model": model, "ok": False, "error": last_reason})
            continue
        p_t0 = time.perf_counter()
        emitted: list[str] = []
        ttft_ms: float | None = None
        try:
            for chunk in client.stream(messages):
                piece = _extract_chunk_text(getattr(chunk, "content", ""))
                if not piece:
                    continue
                if ttft_ms is None:
                    ttft_ms = round((time.perf_counter() - p_t0) * 1000, 1)
                emitted.append(piece)
                yield ("token", piece)
            full_text = "".join(emitted).strip()
            ms = round((time.perf_counter() - p_t0) * 1000, 1)
            if not full_text:
                last_reason = "invalid_structured_output"
                attempts.append({"provider": prov, "model": model, "ok": False, "error": last_reason, "duration_ms": ms})
                continue
            attempts.append({"provider": prov, "model": model, "ok": True, "duration_ms": ms, "ttft_ms": ttft_ms})
            logger.info(
                "[LLM-STREAM] purpose=%s provider=%s model=%s ok=True ttft_ms=%s ms=%s failover=%s",
                purpose, prov, model, ttft_ms, ms, idx > 0,
            )
            yield (
                "meta",
                {
                    "ok": True,
                    "content": full_text,
                    "provider": prov,
                    "model": model,
                    "llm_invoked": True,
                    "fallback_used": idx > 0,
                    "fallback_reason": (f"failed_over_from_{order[0]}:{last_reason}" if idx > 0 else None),
                    "attempts": attempts,
                    "ttft_ms": ttft_ms,
                    "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
                },
            )
            return
        except Exception as exc:
            err_code = classify_llm_error(exc)
            _mark_cooldown(prov, err_code)
            ms = round((time.perf_counter() - p_t0) * 1000, 1)
            last_reason = err_code
            attempts.append({"provider": prov, "model": model, "ok": False, "error": err_code, "duration_ms": ms})
            logger.warning(
                "[LLM-STREAM] purpose=%s provider=%s model=%s ok=False error=%s ms=%s",
                purpose, prov, model, err_code, ms,
            )
            # Do not restart from another provider if partial tokens already streamed to the UI
            if emitted:
                full_partial = "".join(emitted).strip()
                yield (
                    "meta",
                    {
                        "ok": bool(full_partial),
                        "content": full_partial,
                        "provider": prov,
                        "model": model,
                        "llm_invoked": True,
                        "fallback_used": False,
                        "fallback_reason": f"partial_stream:{err_code}",
                        "attempts": attempts,
                        "ttft_ms": ttft_ms,
                        "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
                    },
                )
                return

    yield (
        "meta",
        {
            "ok": False,
            "content": "",
            "provider": None,
            "model": None,
            "llm_invoked": True,
            "fallback_used": True,
            "fallback_reason": last_reason,
            "attempts": attempts,
            "ttft_ms": None,
            "duration_ms": round((time.perf_counter() - t0) * 1000, 1),
        },
    )
