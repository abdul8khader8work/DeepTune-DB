"""Run-scoped HTTP endpoints (stream tickets)."""

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from src.api.deps import get_state, require_auth
from src.core.errors import forbidden, not_found
from src.services.tickets import TICKET_TTL_SECONDS, issue_ticket

router = APIRouter(
    prefix="/runs",
    tags=["runs"],
    dependencies=[Depends(require_auth)],
)


class StreamTicket(BaseModel):
    ticket: str = Field(description="Single-use WebSocket credential.")
    expires_in: int = Field(
        default=int(TICKET_TTL_SECONDS),
        description="Seconds until the ticket expires.",
    )


@router.post("/{run_id}/stream-ticket", response_model=StreamTicket)
async def create_stream_ticket(
    run_id: str,
    request: Request,
    subject: str = Depends(require_auth),
) -> StreamTicket:
    """Trade a bearer token for a short-lived, single-use socket ticket.

    Ownership is checked here, at the authenticated HTTP boundary, so the
    WebSocket handshake only has to redeem the ticket and compare subjects.
    """
    state = get_state(request)
    run = await state.runs.get(run_id)
    if run is None:
        raise not_found(
            "RUN_NOT_FOUND",
            "That run_id is unknown or has expired (runs live in memory).",
        )
    if run.subject != subject:
        raise forbidden(
            "RUN_FORBIDDEN",
            "That run belongs to another subject.",
            "Request a ticket with the token that created the run.",
        )
    return StreamTicket(ticket=issue_ticket(run_id, subject))


__all__ = ["router"]
