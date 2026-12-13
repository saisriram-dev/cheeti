"""One shared keep-alive HTTP client for Sarvam (speech-to-text + text-to-speech).

A new client per call paid a fresh TCP + TLS handshake every time. The client is kept per
event loop (the server has one; tests make a new loop per request).
"""

from __future__ import annotations

import asyncio
import weakref

import httpx

TIMEOUT_S = 30.0
_clients: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient]" = \
    weakref.WeakKeyDictionary()


def client() -> httpx.AsyncClient:
    """The shared AsyncClient for the running loop (made on first use)."""
    loop = asyncio.get_running_loop()
    shared = _clients.get(loop)
    if shared is None or getattr(shared, "is_closed", False):
        shared = httpx.AsyncClient(timeout=TIMEOUT_S, limits=httpx.Limits(
            max_connections=16, max_keepalive_connections=8, keepalive_expiry=120))
        _clients[loop] = shared
    return shared
