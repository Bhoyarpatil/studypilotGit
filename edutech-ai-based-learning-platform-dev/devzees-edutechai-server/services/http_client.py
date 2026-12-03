"""
EduTechAI — Shared Async HTTP Client Manager

Provides pooled, reusable httpx.AsyncClient instances bound to the active
asyncio event loop, with clean shutdown support in FastAPI lifespan.
"""

from __future__ import annotations

import asyncio
import httpx

_shared_client: httpx.AsyncClient | None = None
_shared_loop: asyncio.AbstractEventLoop | None = None


def get_shared_http_client() -> httpx.AsyncClient:
    """Return a reusable, connection-pooled AsyncClient bound to the current event loop."""
    global _shared_client, _shared_loop
    try:
        current_loop = asyncio.get_running_loop()
    except RuntimeError:
        current_loop = None

    if _shared_client is not None:
        if _shared_client.is_closed or (current_loop is not None and _shared_loop is not current_loop):
            _shared_client = None
            _shared_loop = None

    if _shared_client is None:
        _shared_client = httpx.AsyncClient(
            limits=httpx.Limits(
                max_keepalive_connections=20,
                max_connections=50,
                keepalive_expiry=30.0,
            ),
            timeout=httpx.Timeout(connect=5.0, read=10.0, write=10.0, pool=5.0),
        )
        _shared_loop = current_loop
    return _shared_client


async def close_shared_http_client() -> None:
    """Close the shared AsyncClient cleanly during application shutdown."""
    global _shared_client, _shared_loop
    if _shared_client is not None:
        try:
            if not _shared_client.is_closed:
                await _shared_client.aclose()
        except Exception:
            pass
        _shared_client = None
        _shared_loop = None
