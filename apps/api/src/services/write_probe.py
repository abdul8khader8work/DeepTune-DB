"""Measured write-amplification probe on the disposable shadow database.

Times a bounded INSERT batch with and without the candidate index and reports
the median-of-N ratio. Every batch runs in its own rolled-back transaction, so
the shadow table is unchanged afterwards.

SCOPE: this measures the marginal cost of maintaining one index on the shadow
clone's shape and data. It is NOT production write throughput.

FAILURE: if a batch cannot be constructed (NOT NULL without a default, FK,
CHECK, unique collision, unsupported type), the probe returns
measurable=False with the Postgres error class. It never returns a formula.

Known caveat: rolled-back inserts leave dead tuples, so the indexed batch runs
against a slightly larger heap. With 200 rows on a demo table this is small;
state it in docs/. Do not silently VACUUM between phases — that changes what
you're measuring.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import asyncpg

logger = logging.getLogger(__name__)

SHADOW_APPLICATION_NAME = "deeptune-shadow"   # set by db/shadow.connect_shadow
DEFAULT_PROBE_ROWS = 200
DEFAULT_PROBE_RUNS = 3


class WriteProbeError(RuntimeError):
    """Raised when the probe is invoked outside the shadow session."""


@dataclass(frozen=True)
class WriteProbeResult:
    measurable: bool
    impact_percentage: float | None = None
    baseline_ms: float | None = None
    indexed_ms: float | None = None
    rows: int = 0
    runs: int = 0
    reason: str | None = None


async def _assert_shadow(conn: asyncpg.Connection) -> None:
    app = await conn.fetchval("SHOW application_name")
    if app != SHADOW_APPLICATION_NAME:
        raise WriteProbeError(
            f"write probe refuses to run on application_name={app!r}; "
            "only the disposable shadow session may receive writes"
        )


def _median_trimmed(samples: list[float]) -> float:
    """Same rule as explain_steady_state: drop fastest and slowest, take median."""
    ordered = sorted(samples)
    kept = ordered[1:-1] if len(ordered) >= 3 else ordered
    return kept[len(kept) // 2]


_LITERALS = {
    "smallint": lambda i: str(i),
    "integer": lambda i: str(i),
    "bigint": lambda i: str(i),
    "numeric": lambda i: str(i),
    "real": lambda i: str(i),
    "double precision": lambda i: str(i),
    "boolean": lambda i: "true" if i % 2 else "false",
    "text": lambda i: f"'probe_{i}'",
    "character varying": lambda i: f"'probe_{i}'",
    "character": lambda i: f"'probe_{i}'",
    "date": lambda i: f"CURRENT_DATE + {i}",
    "timestamp without time zone": lambda i: f"CURRENT_TIMESTAMP + interval '{i} sec'",
    "timestamp with time zone": lambda i: f"CURRENT_TIMESTAMP + interval '{i} sec'",
    "uuid": lambda i: "gen_random_uuid()",
    "json": lambda i: "'{}'::json",
    "jsonb": lambda i: "'{}'::jsonb",
}


async def _build_batch(
    conn: asyncpg.Connection, table: str, indexed_columns: list[str], rows: int
) -> tuple[str, str | None]:
    """Return (INSERT statement, reason_if_unbuildable)."""
    cols = await conn.fetch(
        """
        SELECT column_name, data_type, is_nullable, column_default, is_identity
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = $1
        ORDER BY ordinal_position
        """,
        table,
    )
    if not cols:
        return "", f"table {table!r} not present in the shadow database"

    chosen: list[tuple[str, object]] = []
    for c in cols:
        name = c["column_name"]
        supplied_by_sequence = (
            c["is_identity"] == "YES"
            or (c["column_default"] or "").startswith("nextval(")
        )
        needed = (
            name in indexed_columns
            or (c["is_nullable"] == "NO" and c["column_default"] is None)
        )
        if supplied_by_sequence or not needed:
            continue
        gen = _LITERALS.get(c["data_type"])
        if gen is None:
            return "", (
                f"column {name!r} has unsupported type {c['data_type']!r}; "
                "write impact not measurable for this table"
            )
        chosen.append((name, gen))

    if not chosen:
        return "", "no insertable columns resolved"

    names = ", ".join(f'"{n}"' for n, _ in chosen)
    tuples = [
        "(" + ", ".join(gen(i) for _, gen in chosen) + ")"
        for i in range(1, rows + 1)
    ]
    return f'INSERT INTO "public"."{table}" ({names}) VALUES ' + ", ".join(tuples), None


async def _time_batch(
    conn: asyncpg.Connection, statement: str, timeout_ms: int
) -> float:
    tx = conn.transaction()
    await tx.start()
    try:
        await conn.execute(f"SET LOCAL statement_timeout = '{int(timeout_ms)}'")
        start = time.perf_counter()
        await conn.execute(statement)
        return (time.perf_counter() - start) * 1000.0
    finally:
        await tx.rollback()


async def probe_write_impact(
    conn: asyncpg.Connection,
    table: str,
    indexed_columns: list[str],
    create_index_sql: str,
    *,
    rows: int = DEFAULT_PROBE_ROWS,
    runs: int = DEFAULT_PROBE_RUNS,
    timeout_ms: int = 5000,
) -> WriteProbeResult:
    from src.db.shadow import drop_shadow_index, shadow_index_sql, _shadow_index_name

    await _assert_shadow(conn)

    statement, reason = await _build_batch(conn, table, indexed_columns, rows)
    if reason:
        return WriteProbeResult(measurable=False, reason=reason, rows=rows, runs=runs)

    try:
        baseline = [await _time_batch(conn, statement, timeout_ms) for _ in range(runs)]
    except asyncpg.PostgresError as exc:
        return WriteProbeResult(
            measurable=False, rows=rows, runs=runs,
            reason=f"baseline batch rejected: {exc.__class__.__name__}",
        )

    name = _shadow_index_name()
    await drop_shadow_index(conn, name)
    try:
        await conn.execute(shadow_index_sql(create_index_sql, name))
        indexed = [await _time_batch(conn, statement, timeout_ms) for _ in range(runs)]
    except asyncpg.PostgresError as exc:
        return WriteProbeResult(
            measurable=False, rows=rows, runs=runs,
            reason=f"indexed batch rejected: {exc.__class__.__name__}",
        )
    finally:
        await drop_shadow_index(conn, name)

    base = _median_trimmed(baseline)
    after = _median_trimmed(indexed)
    impact = ((after - base) / base * 100.0) if base > 0 else 0.0
    logger.info(
        "write probe %s: rows=%d runs=%d baseline=%.3f ms indexed=%.3f ms impact=%.2f%%",
        table, rows, runs, base, after, impact,
    )
    return WriteProbeResult(
        measurable=True, impact_percentage=round(impact, 2),
        baseline_ms=round(base, 3), indexed_ms=round(after, 3),
        rows=rows, runs=runs,
    )
