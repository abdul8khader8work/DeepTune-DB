"""Run the metadata schema migrations from the FastAPI lifespan.

Runs exactly once per process, before the connection store or run archive is
created, and off the event loop (Alembic's command API is synchronous). A
migration failure is fatal on purpose: serving requests against an
un-migrated metadata schema would silently corrupt runs.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

APP_DIR = Path(__file__).resolve().parent.parent.parent
ALEMBIC_INI = APP_DIR / "alembic.ini"


def _async_dsn(dsn: str) -> str:
    if not dsn:
        return dsn
    if dsn.startswith(("postgresql+asyncpg://", "postgresql+psycopg://", "postgresql+psycopg2://")):
        return dsn
    if dsn.startswith("postgres://"):
        dsn = "postgresql://" + dsn[len("postgres://") :]
    if dsn.startswith("postgresql://"):
        return "postgresql+asyncpg://" + dsn[len("postgresql://") :]
    return dsn


def upgrade_to_head(dsn: str) -> None:
    """Stamp/upgrade the metadata database to the latest revision."""
    from alembic import command
    from alembic.config import Config

    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(APP_DIR / "migrations"))
    config.set_main_option("sqlalchemy.url", _async_dsn(dsn))
    # env.py prefers an injected sqlalchemy.url, but make the DSN visible to any
    # code path that reads the environment too.
    os.environ.setdefault("METADATA_DB_DSN", dsn)
    command.upgrade(config, "head")


async def run_migrations(dsn: str) -> None:
    """Best-effort wrapper: no DSN means the in-memory fallback is in use."""
    if not dsn:
        logger.info("METADATA_DB_DSN not set; skipping metadata migrations")
        return
    import asyncio

    await asyncio.to_thread(upgrade_to_head, dsn)
    logger.info("Metadata schema is at head")


__all__ = ["run_migrations", "upgrade_to_head"]
