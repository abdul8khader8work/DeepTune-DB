"""B2 partial + expression candidate generation tests."""

from __future__ import annotations

from parsers.schema import (
    ColumnStats,
    SchemaCatalog,
    TableStats,
)
from config import MAX_CANDIDATES
from search.symbolic import generate_candidates


def catalog_with_mcf() -> SchemaCatalog:
    """orders.status='open' has MCF 0.004 (skewed) → partial candidate."""
    return SchemaCatalog(
        tables=(
            TableStats(
                name="orders",
                row_count=100_000,
                columns=(
                    ColumnStats("id", "bigint", is_primary_key=True, n_distinct=100_000),
                    ColumnStats(
                        "status",
                        "text",
                        n_distinct=20_000,
                        mcf=(("open", 0.004), ("closed", 0.6), ("pending", 0.396)),
                    ),
                    ColumnStats("total_cents", "integer", n_distinct=40_000),
                    ColumnStats("created_at", "timestamptz", n_distinct=90_000),
                ),
            ),
        )
    )


def catalog_with_mcf_high_freq() -> SchemaCatalog:
    """orders.status='open' has MCF 0.95 (>0.30) → no partial candidate."""
    return SchemaCatalog(
        tables=(
            TableStats(
                name="orders",
                row_count=100_000,
                columns=(
                    ColumnStats("id", "bigint", is_primary_key=True, n_distinct=100_000),
                    ColumnStats(
                        "status",
                        "text",
                        n_distinct=20_000,
                        mcf=(("open", 0.95), ("closed", 0.05)),
                    ),
                ),
            ),
        )
    )


def catalog_simple() -> SchemaCatalog:
    return SchemaCatalog(
        tables=(
            TableStats(
                name="users",
                row_count=50_000,
                columns=(
                    ColumnStats("id", "bigint", is_primary_key=True, n_distinct=50_000),
                    ColumnStats("email", "text", n_distinct=50_000),
                    ColumnStats("created_at", "timestamptz", n_distinct=45_000),
                ),
            ),
            TableStats(
                name="t",
                row_count=10_000,
                columns=(
                    ColumnStats("id", "bigint", is_primary_key=True, n_distinct=10_000),
                    ColumnStats("a", "integer", n_distinct=100),
                    ColumnStats("b", "integer", n_distinct=100),
                    ColumnStats("c", "integer", n_distinct=100),
                    ColumnStats("created_at", "timestamptz", n_distinct=9_000),
                ),
            ),
        )
    )


def test_partial_candidate_for_skewed_equality() -> None:
    r = generate_candidates(
        "SELECT * FROM orders WHERE status = 'open'",
        catalog_with_mcf(),
        "balanced",
    )
    assert any("WHERE" in c.create_sql for c in r.candidates), r.candidates


def test_no_partial_for_common_value() -> None:
    r = generate_candidates(
        "SELECT * FROM orders WHERE status = 'open'",
        catalog_with_mcf_high_freq(),
        "balanced",
    )
    assert not any(c.partial_where for c in r.candidates)


def test_expression_candidate_for_lower() -> None:
    r = generate_candidates(
        "SELECT * FROM users WHERE lower(email) = 'a@b.c'",
        catalog_simple(),
        "balanced",
    )
    assert any("lower(" in c.create_sql.lower() for c in r.candidates), r.candidates


def test_volatile_expression_is_rejected() -> None:
    """now() does not wrap a column, so no expression candidate is produced."""
    r = generate_candidates(
        "SELECT * FROM t WHERE created_at > now()",
        catalog_simple(),
        "balanced",
    )
    assert not any(c.expressions for c in r.candidates)


def test_primary_candidates_survive_the_cap() -> None:
    sql = "SELECT * FROM t WHERE id = 1 AND created_at > '2020-01-01'"
    r = generate_candidates(sql, catalog_simple(), "balanced")
    assert len(r.candidates) <= MAX_CANDIDATES
    assert r.candidates[0].expressions is None
    assert r.candidates[0].partial_where is None
