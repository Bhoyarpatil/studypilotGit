"""
EduTechAI — Structured Performance Tracing & Instrumentation

Lightweight, zero-overhead performance tracing utility for correlating
API requests, DB operations, LLM calls, agent executions, and WebSocket events
using a trace/session ID without logging sensitive data.
"""

from __future__ import annotations

import contextvars
import logging
import time
from contextlib import contextmanager
from typing import Any, Iterator

logger = logging.getLogger("edutechai.perf")

_trace_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("edutechai_trace_id", default="-")


def set_trace_id(trace_id: str | None) -> contextvars.Token[str]:
    """Bind a trace/session ID to the current async execution context."""
    return _trace_id_var.set(trace_id or "-")


def reset_trace_id(token: contextvars.Token[str]) -> None:
    """Restore the previous trace ID in the current async execution context."""
    _trace_id_var.reset(token)


def get_trace_id() -> str:
    """Retrieve the active trace/session ID for the current async context."""
    return _trace_id_var.get()


def record_perf_event(
    operation: str,
    duration_ms: float,
    *,
    trace_id: str | None = None,
    agent: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    success: bool = True,
    retries: int = 0,
    extra: dict[str, Any] | None = None,
) -> None:
    """
    Emit a structured performance trace log entry.

    Never accepts or logs API keys, passwords, user PII, or prompt bodies.
    """
    tid = trace_id or get_trace_id()
    parts = [
        f"trace={tid}",
        f"op={operation}",
        f"dur_ms={duration_ms:.2f}",
        f"ok={success}",
    ]
    if agent:
        parts.append(f"agent={agent}")
    if provider:
        parts.append(f"provider={provider}")
    if model:
        parts.append(f"model={model}")
    if retries:
        parts.append(f"retries={retries}")
    if extra:
        for k, v in extra.items():
            if k.lower() in {"api_key", "password", "token", "secret", "authorization"}:
                continue
            parts.append(f"{k}={v}")

    logger.info("[PERF] %s", " | ".join(parts))


@contextmanager
def trace_span(
    operation: str,
    *,
    trace_id: str | None = None,
    agent: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    extra: dict[str, Any] | None = None,
) -> Iterator[dict[str, Any]]:
    """Context manager measuring wall-clock duration in milliseconds for an operation."""
    start_ts = time.perf_counter()
    meta: dict[str, Any] = dict(extra or {})
    success = True
    try:
        yield meta
    except Exception:
        success = False
        raise
    finally:
        dur_ms = (time.perf_counter() - start_ts) * 1000.0
        record_perf_event(
            operation,
            dur_ms,
            trace_id=trace_id,
            agent=agent,
            provider=provider,
            model=model,
            success=success,
            extra=meta or None,
        )
