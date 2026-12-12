"""Shared state/auth helpers for the two WebSocket endpoints.

Browsers cannot set an ``Authorization`` header on a WebSocket handshake, so a
socket presents a single-use ticket as ``?ticket=``. The ticket is minted by
``POST /runs/{run_id}/stream-ticket`` from a normal bearer token and is bound to
one ``(run_id, subject)`` pair for 30 seconds. The bearer token itself never
appears in a URL, an access log, or browser history.

Close codes are part of the wire contract: ``4401`` missing, expired, or reused
ticket; ``4403`` the ticket's subject does not own the run; ``4404`` unknown run;
``1011`` unexpected server fault.
"""

from __future__ import annotations

from fastapi import WebSocket

from src.api.deps import AppState
from src.services.tickets import consume_ticket

WS_UNAUTHORIZED = 4401
WS_FORBIDDEN = 4403
WS_NOT_FOUND = 4404
WS_INTERNAL_ERROR = 1011


def socket_state(websocket: WebSocket) -> AppState | None:
    state = getattr(websocket.app.state, "deeptune", None)
    return state if isinstance(state, AppState) else None


def socket_subject(websocket: WebSocket, run_id: str) -> str | None:
    """Redeem the ticket and return its subject, or ``None`` when unusable."""
    ticket = websocket.query_params.get("ticket")
    if not ticket:
        return None
    return consume_ticket(ticket, run_id)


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
