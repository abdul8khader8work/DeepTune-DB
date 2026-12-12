"""Patch File Ops O2: the metadata schema has exactly one Alembic head."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest

APP_DIR = Path(__file__).resolve().parents[1]


def _alembic(*args: str, dsn: str = "") -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["METADATA_DB_DSN"] = dsn
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=APP_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_migrations_directory_is_a_single_head() -> None:
    result = _alembic("heads")
    assert result.returncode == 0, result.stderr
    heads = [line for line in result.stdout.splitlines() if line.strip()]
    assert len(heads) == 1, heads
    assert heads[0].startswith("0002_run_subject")


@pytest.mark.integration
def test_upgrade_head_reproduces_the_metadata_schema() -> None:
    """Runs against a live metadata DB supplied via METADATA_TEST_DSN."""
    dsn = os.environ.get("METADATA_TEST_DSN", "")
    if not dsn:
        pytest.skip("set METADATA_TEST_DSN to a disposable PostgreSQL database")

    upgrade = _alembic("upgrade", "head", dsn=dsn)
    assert upgrade.returncode == 0, upgrade.stderr

    import asyncpg

    async def _columns() -> set[tuple[str, str]]:
        conn = await asyncpg.connect(dsn)
        try:
            rows = await conn.fetch(
                """
                SELECT table_name, column_name
                FROM information_schema.columns
                WHERE table_schema = 'public'
                """
            )
        finally:
            await conn.close()
        return {(row["table_name"], row["column_name"]) for row in rows}

    columns = asyncio.run(_columns())
    tables = {table for table, _ in columns}
    assert {"target_databases", "analysis_runs"} <= tables
    assert {
        ("analysis_runs", "engine"),
        ("analysis_runs", "error"),
        ("analysis_runs", "result"),
        ("analysis_runs", "updated_at"),
        ("analysis_runs", "subject"),
    } <= columns

    downgrade = _alembic("downgrade", "base", dsn=dsn)
    assert downgrade.returncode == 0, downgrade.stderr
