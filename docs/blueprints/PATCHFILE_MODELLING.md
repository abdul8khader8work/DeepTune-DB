# PATCHFILE: MEASUREMENT

> **Design specification, v1.** This file holds the **measurement** specification
> even though its filename says MODELLING — the names drifted during drafting; see
> `docs/README.md`. Shipped as written (M1–M5); the canonical protocol it defines
> is reproduced in `docs/README.md`.
**Scope:** verified items 5 (write impact) and 6 (storage). Replace two formulas
with measurements where measurement is possible; report `unmeasurable` where it isn't.
**Prerequisite:** integrity T1 (`FieldBasis`, `MetricBasis`).
**Ship order:** M1 → M2 → M3 → M4 → M5. M1 is independently shippable.

---

## M1 — Measure the index you already build

**File:** `apps/api/src/db/shadow.py`

Add:
```python
async def _relation_size_bytes(conn: asyncpg.Connection, relation: str) -> int:
    """NULL-safe: to_regclass returns NULL for a missing relation."""
    value = await conn.fetchval("SELECT pg_relation_size(to_regclass($1))", relation)
    return int(value or 0)
```

Extend `ValidationResult`:
```python
@dataclass(frozen=True)
class ValidationResult:
    shadow_index_oid: int
    index_name: str
    baseline_execution_time_ms: float
    execution_time_ms: float
    total_cost: float
    plan: dict
    index_size_bytes: int = 0          # NEW: measured, exact
    table_size_bytes: int = 0          # NEW: measured, exact
```

Add an optional table parameter (caller already has `candidate.target_table`,
so no sqlglot shape guesswork):
```python
async def validate_index(
    conn: asyncpg.Connection,
    sql_query: str,
    create_sql: str,
    timeout_ms: int,
    runs: int = 1,
    table_name: str | None = None,     # NEW
) -> ValidationResult:
```

Inside the existing `try`, after `after = await explain_steady_state(...)`:
```python
        oid = await _index_oid(conn, name)
        index_size = await _relation_size_bytes(conn, name)
        table_size = (
            await _relation_size_bytes(conn, table_name) if table_name else 0
        )
```
Return them. The index still lives inside the `try`; the `finally` drop is unchanged.

**Test:** `apps/api/tests/test_measurement.py`
```python
import pytest

pytestmark = pytest.mark.integration   # needs a live shadow DB

@pytest.mark.asyncio
async def test_index_size_is_measured(shadow_conn, demo_query, demo_create_sql):
    out = await validate_index(
        shadow_conn, demo_query, demo_create_sql,
        timeout_ms=5000, runs=3, table_name="order_items",
    )
    assert out.index_size_bytes > 0, "real index built but size not read"
    assert out.table_size_bytes > 0
```
Reuse the existing shadow fixtures; add `shadow_conn` if absent.

**Before:** `ValidationResult` has no `index_size_bytes` → `TypeError`/`AttributeError`.
**After:** measured bytes, exact, no formula involved.

---

## M2 — Write-amplification probe (with an honest failure path)

**New file:** `apps/api/src/services/write_probe.py`

```python
"""Measured write-amplification probe on the disposable shadow database.

Times a bounded INSERT batch with and without the candidate index and reports
the median-of-N ratio. Every batch runs in its own rolled-back transaction, so
the shadow table is unchanged afterwards.

SCOPE: this measures the marginal cost of maintaining one index on the shadow
clone's shape and data. It is NOT production write throughput.

FAILURE: if a batch cannot be constructed (NOT NULL without a default, FK,
CHECK, unique collision, unsupported type), the probe returns
measurable=False with the Postgres error class. It never returns a formula.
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
```

Value generation — a small explicit map, unsupported types are a **declared
failure**, not a guess:

```python
_LITERALS = {
    "smallint":   lambda i: str(i),
    "integer":    lambda i: str(i),
    "bigint":     lambda i: str(i),
    "numeric":    lambda i: str(i),
    "real":       lambda i: str(i),
    "double precision": lambda i: str(i),
    "boolean":    lambda i: "true" if i % 2 else "false",
    "text":       lambda i: f"'probe_{i}'",
    "character varying": lambda i: f"'probe_{i}'",
    "character":  lambda i: f"'probe_{i}'",
    "date":       lambda i: f"CURRENT_DATE + {i}",
    "timestamp without time zone": lambda i: f"CURRENT_TIMESTAMP + interval '{i} sec'",
    "timestamp with time zone":    lambda i: f"CURRENT_TIMESTAMP + interval '{i} sec'",
    "uuid":       lambda i: "gen_random_uuid()",
    "json":       lambda i: "'{}'::json",
    "jsonb":      lambda i: "'{}'::jsonb",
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
```

The probe itself:

```python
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
```

**Known caveat to document, not hide:** rolled-back inserts leave dead tuples, so
the indexed batch runs against a slightly larger heap. With 200 rows on a demo
table this is small; state it in the docstring and in `docs/`. Do not silently
`VACUUM` between phases — that changes what you're measuring.

**Tests:**
```python
@pytest.mark.asyncio
async def test_probe_refuses_non_shadow_session(target_conn):
    with pytest.raises(WriteProbeError):
        await probe_write_impact(target_conn, "order_items", ["product_id"],
                                 "CREATE INDEX CONCURRENTLY i ON order_items (product_id)")

@pytest.mark.asyncio
async def test_probe_leaves_table_unchanged(shadow_conn):
    before = await shadow_conn.fetchval("SELECT count(*) FROM order_items")
    await probe_write_impact(shadow_conn, "order_items", ["product_id"],
                             "CREATE INDEX CONCURRENTLY i ON order_items (product_id)")
    after = await shadow_conn.fetchval("SELECT count(*) FROM order_items")
    assert before == after

@pytest.mark.asyncio
async def test_probe_reports_measured_or_reason(shadow_conn):
    r = await probe_write_impact(shadow_conn, "order_items", ["product_id"],
                                 "CREATE INDEX CONCURRENTLY i ON order_items (product_id)")
    if r.measurable:
        assert r.impact_percentage is not None
        assert r.baseline_ms and r.indexed_ms
    else:
        assert r.reason
        assert r.impact_percentage is None   # never a fabricated number

@pytest.mark.asyncio
async def test_unsupported_type_is_declared(shadow_conn_with_odd_column):
    r = await probe_write_impact(shadow_conn_with_odd_column, "odd_table", ["c"],
                                 "CREATE INDEX CONCURRENTLY i ON odd_table (c)")
    assert not r.measurable
    assert "unsupported type" in r.reason
```

**Before:** module doesn't exist → import error.
**After:** measured percentage or an explicit reason. Never a formula.

---

## M3 — Wire measurements into the recommendation

**File:** `apps/api/src/services/pipeline.py`, in `_validate_candidates`

Replace the `model_copy` block:
```python
            basis = candidate.basis
            updates: dict = {"validated_speedup_factor": round(speedup, 2)}

            if outcome.index_size_bytes > 0:
                updates["storage_overhead_bytes"] = outcome.index_size_bytes
                basis = basis.model_copy(update={"storage": "measured"})

            if settings.write_probe_enabled:
                probe = await probe_write_impact(
                    conn,
                    candidate.target_table,
                    candidate.target_columns,
                    candidate.sql_statement,
                    rows=settings.write_probe_rows,
                    runs=settings.write_probe_runs,
                    timeout_ms=settings.explain_timeout_ms,
                )
                if probe.measurable:
                    updates["write_impact_percentage"] = probe.impact_percentage
                    basis = basis.model_copy(update={"write_impact": "measured"})
                else:
                    logger.info(
                        "write impact not measurable for %s: %s",
                        candidate.target_table, probe.reason,
                    )

            updates["basis"] = basis
            validated.append(candidate.model_copy(update=updates))
```

Pass the table through to `validate_index`:
```python
                outcome = await validate_index(
                    conn, sql_query, candidate.sql_statement,
                    settings.explain_timeout_ms,
                    settings.explain_measurement_runs,
                    table_name=candidate.target_table,
                )
```

**File:** `apps/api/src/core/config.py` — add settings.
**Read the file first** and match its existing naming/typing convention:
```python
    write_probe_enabled: bool = False   # opt-in: adds 2N write batches per candidate
    write_probe_rows: int = 200
    write_probe_runs: int = 3
```
Default **off** so the demo's latency budget is unchanged until you choose to
enable it. Add the three vars to `.env.example` and `docker-compose.yml`.

**Test:**
```python
@pytest.mark.asyncio
async def test_storage_basis_flips_to_measured(result_with_shadow):
    rec = result_with_shadow.recommendations[0]
    assert rec.basis.storage == "measured"
    assert rec.storage_overhead_bytes > 0

@pytest.mark.asyncio
async def test_write_basis_stays_estimate_when_probe_disabled(result_probe_off):
    rec = result_probe_off.recommendations[0]
    assert rec.basis.write_impact == "heuristic_estimate"
```

---

## M4 — Keep the estimate where it belongs

**File:** `packages/ml-engine/src/search/symbolic.py`

**No behaviour change.** Pruning must still work without a database — you cannot
build every candidate to size it. Annotate the boundary:

```python
def _storage_bytes(table: TableStats, column_count: int) -> int:
    """ESTIMATE for search-space pruning only.

    The figure reported to the user is measured with pg_relation_size on the
    real shadow index in apps/api/src/db/shadow.py. This estimate exists because
    pruning runs before any index is built.
    """
```
Same note above `write_impact = 0.8 + 0.7 * len(prefix)`.

**Test:**
```python
def test_pruning_requires_no_database(symbolic_catalog, symbolic_sql):
    result = generate_candidates(symbolic_sql, symbolic_catalog, "balanced")
    assert result.candidates
    assert all(c.storage_bytes > 0 for c in result.candidates)
```
Passes before and after — it guards against someone "fixing" pruning by adding
a DB call.

---

## M5 — Show measured vs estimated

**File:** `apps/web/src/components/right/RecommendCard.tsx`

```tsx
const storageMeasured = rec.basis?.storage === "measured";
const writeMeasured   = rec.basis?.write_impact === "measured";

// storage row
<Metric label="Storage" value={formatBytes(rec.storage_overhead_bytes)}>
  {!storageMeasured && <Badge variant="warn">Estimate</Badge>}
</Metric>

// write row
<Metric label="Write impact" value={`+${rec.write_impact_percentage}%`}>
  {!writeMeasured && <Badge variant="warn">Estimate</Badge>}
</Metric>
```
Tooltip on the estimate chip: `"Closed-form estimate. Enable the write probe / shadow validation for a measured figure."`

**Acceptance:** `npm run typecheck && npm run lint && npm run build`, plus a
manual check that the chips disappear when the probe runs successfully.

---

## Acceptance for the whole patch

```bash
cd apps/api && python -m pytest tests/test_measurement.py -v -m integration
cd apps/api && python -m pytest          # full suite, no regressions
cd packages/ml-engine && python -m pytest
cd apps/web && npm run typecheck && npm run build
```

Manual, with `WRITE_PROBE_ENABLED=true` and shadow up:
1. Run the demo query → storage shows a measured byte figure, no `Estimate` chip.
2. Write impact shows a measured percentage, or the log states the reason and
   the `Estimate` chip remains.
3. `SELECT count(*) FROM order_items` on shadow is unchanged before/after.
4. Point the probe at a target connection → `WriteProbeError`, nothing written.

## Explicitly out of scope
- Calibrating `confidence_score` (still `0.55 + 0.12 × cols`) — separate patch.
- Schema-fingerprint gating so the probe is meaningful for non-demo targets
  (verified item 27) — separate patch.
- `UPDATE`/`DELETE` probes. INSERT only for now; say so in the docs.
- CI, Alembic, Inspector/History.

## Rollback
M1 is additive with defaults. Set `WRITE_PROBE_ENABLED=false` to disable M2/M3
without a revert. Revert order: M5 → M3 → M2 → M1.