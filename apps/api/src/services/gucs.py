"""GUC fingerprint: hash of tracked planner settings on the target database.

Ships value now, costs nothing, does *not* make the model GUC-aware. This is
the correct substitute for an always-on B1, which would mandate a retrain on
constant features and teach the model to ignore a constant vector.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

import asyncpg

TRACKED_GUCS = (
    "work_mem",
    "effective_cache_size",
    "random_page_cost",
    "seq_page_cost",
    "max_parallel_workers_per_gather",
    "jit",
    "enable_hashjoin",
    "enable_mergejoin",
    "enable_nestloop",
)


async def read_guc_fingerprint(conn: asyncpg.Connection) -> tuple[dict[str, str], str]:
    """Hash the raw setting strings. No unit parsing needed for a fingerprint."""
    rows = await conn.fetch(
        "SELECT name, setting FROM pg_settings WHERE name = ANY($1::text[])",
        list(TRACKED_GUCS),
    )
    settings = {r["name"]: r["setting"] for r in rows}
    raw = json.dumps(settings, sort_keys=True, separators=(",", ":")).encode()
    return settings, hashlib.blake2b(raw, digest_size=8).hexdigest()


def guc_diverges(
    target_settings: dict[str, str],
    training_fingerprint: str | None,
) -> bool:
    """True when the target's GUC fingerprint differs from training's."""
    if not training_fingerprint:
        return False
    _, fp = _hash_settings(target_settings)
    return fp != training_fingerprint


def _hash_settings(settings: dict[str, str]) -> tuple[dict[str, str], str]:
    raw = json.dumps(settings, sort_keys=True, separators=(",", ":")).encode()
    return settings, hashlib.blake2b(raw, digest_size=8).hexdigest()
