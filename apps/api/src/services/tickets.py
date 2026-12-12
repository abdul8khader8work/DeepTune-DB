"""Single-use stream tickets: keep the bearer token out of the WebSocket URL.

A browser cannot set an ``Authorization`` header on a WebSocket handshake, so
the client trades its bearer token for a ticket over authenticated HTTP:

    POST /api/v1/runs/{run_id}/stream-ticket   (Authorization: Bearer ...)
    -> {"ticket": "...", "expires_in": 30}
    WS /api/v1/ws/optimize/{run_id}?ticket=...

The ticket is single-use, expires in 30 seconds, and is bound to both the run
and the subject. A copy leaked into an access log is worthless almost
immediately — unlike a 12-hour bearer in the same log.

The store is process-local on purpose: it matches the in-memory run registry,
and the API is a single process. Multi-process fan-out would need a shared
store, which is out of scope until the registry itself is shared.
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass

TICKET_TTL_SECONDS = 30.0


@dataclass(frozen=True)
class Ticket:
    run_id: str
    subject: str
    expires_at: float


_TICKETS: dict[str, Ticket] = {}


def _sweep(now: float) -> None:
    stale = [key for key, rec in _TICKETS.items() if rec.expires_at <= now]
    for key in stale:
        _TICKETS.pop(key, None)


def issue_ticket(
    run_id: str, subject: str, ttl: float = TICKET_TTL_SECONDS
) -> str:
    now = time.monotonic()
    _sweep(now)
    token = secrets.token_urlsafe(24)
    _TICKETS[token] = Ticket(run_id=run_id, subject=subject, expires_at=now + ttl)
    return token


def consume_ticket(token: str, run_id: str) -> str | None:
    """Redeem a ticket exactly once. Returns the bound subject or ``None``."""
    record = _TICKETS.pop(token, None)
    if record is None:
        return None
    if record.expires_at < time.monotonic():
        return None
    if record.run_id != run_id:
        return None
    return record.subject


def reset_tickets() -> None:
    """Test hook: drop every outstanding ticket."""
    _TICKETS.clear()


def active_tickets() -> int:
    return len(_TICKETS)


__all__ = [
    "TICKET_TTL_SECONDS",
    "Ticket",
    "active_tickets",
    "consume_ticket",
    "issue_ticket",
    "reset_tickets",
]
