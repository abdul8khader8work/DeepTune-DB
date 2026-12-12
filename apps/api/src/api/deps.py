"""Shared FastAPI dependencies and application state."""

from dataclasses import dataclass

from fastapi import Header, Request

from src.core.config import Settings
from src.core.errors import ApiError, unauthorized
from src.core.security import decode_access_token
from src.db.metadata import ConnectionStore
from src.services.engine import EngineBundle
from src.services.runs import AppliedRegistry, RunRegistry

#: Subject used when authentication is explicitly disabled for local dev.
ANONYMOUS_SUBJECT = "anonymous"
#: Subject the console's injected demo token resolves to.
DEMO_SUBJECT = "demo-user"
#: Non-JWT sentinel the web console injects when ``health.demo_mode`` is true.
DEMO_SENTINEL_TOKEN = "demo-dev-token-do-not-use-in-production"


@dataclass
class AppState:
    """Long-lived objects created once in the lifespan hook."""

    settings: Settings
    store: ConnectionStore
    runs: RunRegistry
    applied: AppliedRegistry
    engine: EngineBundle


def get_state(request: Request) -> AppState:
    state = getattr(request.app.state, "deeptune", None)
    if not isinstance(state, AppState):  # pragma: no cover - lifespan guard
        raise RuntimeError("Application state is not initialised")
    return state


def get_engine(request: Request) -> EngineBundle:
    return get_state(request).engine


def resolve_subject(token: str | None, settings: Settings) -> str | None:
    """Map a presented credential to a subject, or ``None`` when unauthorised.

    Shared by the REST dependency and the WebSocket helpers so a run created
    over HTTP and a socket subscribing to it agree on exactly one subject.
    """
    if settings.demo_mode:
        if not token:
            return None
        if token == DEMO_SENTINEL_TOKEN:
            return DEMO_SUBJECT
        try:
            return decode_access_token(token, settings)
        except ApiError:
            return None
    if not settings.auth_enabled:
        return ANONYMOUS_SUBJECT
    if not token:
        return None
    try:
        return decode_access_token(token, settings)
    except ApiError:
        return None


def _bearer(authorization: str | None) -> str:
    if not authorization:
        return ""
    scheme, _, token = authorization.partition(" ")
    return token.strip() if scheme.lower() == "bearer" else ""


async def require_auth(
    request: Request,
    authorization: str | None = Header(default=None),
) -> str:
    """Verify the HS256 bearer token unless auth is disabled for local dev.

    Demo mode must never stall a live presentation on a pasted JWT, but it still
    resolves a subject: the sentinel the console injects maps to ``demo-user``,
    and a real token keeps its own subject. That keeps the socket ACL meaningful
    instead of turning demo mode into an authorisation hole.
    """
    settings = get_state(request).settings
    token = _bearer(authorization)

    if settings.demo_mode:
        if token and token != DEMO_SENTINEL_TOKEN:
            subject = resolve_subject(token, settings)
            if subject is not None:
                return subject
        return DEMO_SUBJECT

    if not settings.auth_enabled:
        return ANONYMOUS_SUBJECT
    if not token:
        raise unauthorized()
    return decode_access_token(token, settings)
