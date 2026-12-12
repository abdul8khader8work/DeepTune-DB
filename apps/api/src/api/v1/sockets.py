"""Shared state/auth helpers for the two WebSocket endpoints.

Browsers cannot set an ``Authorization`` header on a WebSocket handshake, so a
socket presents a credential as a query parameter. Close codes are part of the
wire contract:

``4401`` missing or invalid credential, ``4403`` the run belongs to another
subject, ``4404`` unknown run, ``1011`` unexpected server fault.

There is no demo-mode bypass here. Demo mode still resolves a subject (the
sentinel token the console injects), so a socket can never subscribe to an
arbitrary run just because ``DEMO_MODE`` is on.
"""

from __future__ import annotations

from fastapi import WebSocket

from src.api.deps import AppState, resolve_subject
from src.core.errors import ApiError

WS_UNAUTHORIZED = 4401
WS_FORBIDDEN = 4403
WS_NOT_FOUND = 4404
WS_INTERNAL_ERROR = 1011


def socket_state(websocket: WebSocket) -> AppState | None:
    state = getattr(websocket.app.state, "deeptune", None)
    return state if isinstance(state, AppState) else None


def socket_subject(websocket: WebSocket, state: AppState) -> str | None:
    """Return the authenticated subject, or ``None``. Never bypasses auth."""
    token = websocket.query_params.get("token")
    if token is None:
        return None
    try:
        return resolve_subject(token, state.settings)
    except ApiError:
        return None


def socket_may_read(subject: str | None, run_subject: str | None) -> bool:
    """Strict equality. An untagged historical run is readable by nobody."""
    if subject is None:
        return False
    if run_subject is None:
        return False
    return subject == run_subject


__all__ = [
    "WS_FORBIDDEN",
    "WS_INTERNAL_ERROR",
    "WS_NOT_FOUND",
    "WS_UNAUTHORIZED",
    "socket_may_read",
    "socket_state",
    "socket_subject",
]
