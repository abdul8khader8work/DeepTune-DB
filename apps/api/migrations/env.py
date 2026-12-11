"""Alembic environment: async engine, no ORM metadata.

The codebase is asyncpg + hand-written SQL, so there is no SQLAlchemy metadata
to autogenerate from. Revisions are explicit ``op.execute`` statements that
mirror ``infra/postgres/metadata.sql`` plus the additive columns the run archive
writes. The URL comes from ``METADATA_DB_DSN`` (or an injected
``sqlalchemy.url``), never from this file.
"""

from __future__ import annotations

import asyncio
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def _async_url(dsn: str) -> str:
    """Normalise a plain asyncpg DSN into a SQLAlchemy asyncpg URL."""
    if not dsn:
        return dsn
    if dsn.startswith(("postgresql+asyncpg://", "postgresql+psycopg://", "postgresql+psycopg2://")):
        return dsn
    if dsn.startswith("postgres://"):
        dsn = "postgresql://" + dsn[len("postgres://") :]
    if dsn.startswith("postgresql://"):
        return "postgresql+asyncpg://" + dsn[len("postgresql://") :]
    return dsn


_dsn = config.get_main_option("sqlalchemy.url") or os.environ.get("METADATA_DB_DSN", "")
if _dsn:
    config.set_main_option("sqlalchemy.url", _async_url(_dsn))

target_metadata = None


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:  # noqa: ANN001 - alembic callback
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
