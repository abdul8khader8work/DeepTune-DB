"""FastAPI application factory: lifespan, CORS, rate limits, error envelope."""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.api.deps import AppState
from src.api.legacy import router as legacy_router
from src.api.v1.router import router as v1_router
from src.core.cache import init_cache
from src.core.config import Settings, get_settings
from src.core.errors import ApiError
from src.core.security import build_dsn
from src.core.logging import configure_logging
from src.core.ratelimit import limiter
from src.db.metadata import create_connection_store
from src.db.migrations import run_migrations
from src.db.run_archive import create_run_archive
from src.db.target import StoredConnection, connect_target
from src.services.engine import load_engine
from src.services.runs import AppliedRegistry, RunRegistry
from src.services.ws_registry import optimize_registry

logger = logging.getLogger(__name__)


async def _broadcast_progress(run_id: str, frame: dict[str, object]) -> bool:
    """Patch 3: pipeline progress goes to ``WS /ws/optimize/{run_id}`` only."""
    return await optimize_registry.broadcast(run_id, frame)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = get_settings()
    configure_logging()
    # Patch 3: process-local LRU+TTL cache. Initialised before any request can
    # reach a @cached function; no Redis client is constructed anywhere.
    init_cache(settings.cache_maxsize, settings.cache_ttl_seconds)
    # Patch File Ops O2: schema is migrated before anything reads it. No DSN
    # means the in-memory fallbacks are in use and there is nothing to migrate.
    await run_migrations(settings.metadata_dsn)
    store = await create_connection_store(settings)
    archive = await create_run_archive(settings.metadata_dsn)
    # The GATv2 checkpoint is loaded exactly once, off the event loop. A failure
    # here must not stop the API: the pipeline degrades to heuristics.
    engine = await asyncio.to_thread(load_engine, settings)
    state = AppState(
        settings=settings,
        store=store,
        runs=RunRegistry(settings, archive, broadcaster=_broadcast_progress),
        applied=AppliedRegistry(),
        engine=engine,
    )
    app.state.deeptune = state
    logger.info(
        "DeepTune API %s ready (%s) — engine=%s",
        settings.app_version,
        settings.app_env,
        engine.status.backend,
    )
    # Patch File Final: in demo mode, auto-connect to the pre-configured demo
    # target DB on startup so the frontend never shows a connection modal.
    demo_connection_id: str | None = None
    if settings.demo_mode:
        try:
            dsn = build_dsn(
                host=settings.demo_db_host,
                port=settings.demo_db_port,
                dbname=settings.demo_db_name,
                user=settings.demo_db_user,
                password=settings.demo_db_password,
            )
            stored = StoredConnection(dsn=dsn, ssl_mode="prefer")
            connection = await connect_target(stored, settings)
            try:
                await connection.fetchval("SHOW server_version")
            finally:
                await connection.close()
            demo_connection_id = str(uuid.uuid4())
            await state.store.save(demo_connection_id, dsn, "prefer")
            logger.info(
                "Demo mode: auto-connected to demo target DB (connection_id=%s)",
                demo_connection_id,
            )
        except Exception:  # pragma: no cover - demo best-effort
            logger.exception("Demo mode: could not auto-connect to demo target DB")
    app.state.demo_connection_id = demo_connection_id
    try:
        yield
    finally:
        await app.state.deeptune.applied.close_all()
        await archive.close()
        await store.close()
        logger.info("DeepTune API stopped")


def _error(
    status_code: int,
    error_code: str,
    message: str,
    suggestion: str | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    detail: dict[str, str] = {"error_code": error_code, "message": message}
    if suggestion:
        detail["suggestion"] = suggestion
    return JSONResponse(status_code=status_code, content={"detail": detail}, headers=headers)


async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=exc.to_body(),
        headers=exc.headers,
    )


async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    parts: list[str] = []
    for error in exc.errors()[:3]:
        location = ".".join(str(item) for item in error.get("loc", ()))
        parts.append(f"{location}: {error.get('msg', 'invalid value')}")
    return _error(
        422,
        "VALIDATION_ERROR",
        "; ".join(parts) or "Request body failed validation.",
        "Check field types and allowed values in the OpenAPI schema.",
    )


async def rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    return _error(
        429,
        "RATE_LIMITED",
        f"Analyze rate limit exceeded ({exc.detail}).",
        "Wait before retrying; the limit is per client IP.",
        headers={"Retry-After": "60"},
    )


async def http_error_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    if isinstance(exc.detail, dict):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    try:
        code = HTTPStatus(exc.status_code).phrase.upper().replace(" ", "_")
    except ValueError:
        code = "HTTP_ERROR"
    return _error(exc.status_code, code, str(exc.detail))


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="DeepTune API",
        version=settings.app_version,
        description=(
            "Read-only PostgreSQL plan analysis, shadow-index validation "
            "with hypopg, and reviewable index recommendations."
        ),
        lifespan=lifespan,
    )
    app.state.limiter = limiter
    app.add_exception_handler(ApiError, api_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(RateLimitExceeded, rate_limit_handler)
    app.add_exception_handler(StarletteHTTPException, http_error_handler)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.include_router(v1_router, prefix=settings.api_v1_prefix)
    app.include_router(legacy_router)
    return app


app = create_app()
