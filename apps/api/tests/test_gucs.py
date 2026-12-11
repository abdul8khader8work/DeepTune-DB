"""GUC fingerprint and divergence detection (B1)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import pytest

from src.services.gucs import guc_diverges, read_guc_fingerprint


class FakeConn:
    """Minimal fake asyncpg connection returning pg_settings rows."""

    def __init__(self, rows: list[dict[str, str]]) -> None:
        self._rows = rows

    async def fetch(self, sql: str, *args: Any) -> list[dict[str, str]]:
        return self._rows

    async def close(self):
        return None


def test_read_guc_fingerprint_is_deterministic() -> None:
    rows = [
        {"name": "work_mem", "setting": "64MB"},
        {"name": "jit", "setting": "off"},
    ]
    conn = FakeConn(rows)
    import asyncio

    settings, fp = asyncio.run(read_guc_fingerprint(conn))  # type: ignore[arg-type]
    assert settings == {"work_mem": "64MB", "jit": "off"}
    assert len(fp) == 16  # blake2b digest_size=8 hex


def test_read_guc_fingerprint_changes_when_setting_changes() -> None:
    rows_a = [{"name": "work_mem", "setting": "64MB"}]
    rows_b = [{"name": "work_mem", "setting": "256MB"}]
    conn_a = FakeConn(rows_a)
    conn_b = FakeConn(rows_b)
    import asyncio

    _, fp_a = asyncio.run(read_guc_fingerprint(conn_a))  # type: ignore[arg-type]
    _, fp_b = asyncio.run(read_guc_fingerprint(conn_b))  # type: ignore[arg-type]
    assert fp_a != fp_b


def test_guc_diverges_when_fingerprints_differ() -> None:
    assert guc_diverges({"work_mem": "256MB"}, "abc") is True


def test_guc_diverges_is_false_when_same() -> None:
    _, fp = _hash({"work_mem": "64MB"})
    assert guc_diverges({"work_mem": "64MB"}, fp) is False


def test_guc_diverges_is_false_when_no_training_fingerprint() -> None:
    assert guc_diverges({"work_mem": "256MB"}, None) is False


def _hash(settings: dict[str, str]) -> tuple[dict[str, str], str]:
    raw = json.dumps(settings, sort_keys=True, separators=(",", ":")).encode()
    return settings, hashlib.blake2b(raw, digest_size=8).hexdigest()
