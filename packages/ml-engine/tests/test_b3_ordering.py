"""B3 ordering-aware prefix + composite redundancy tests."""

from parsers.schema import ColumnStats, SchemaCatalog, TableStats
from config import MAX_CANDIDATES
from search.symbolic import generate_candidates


def catalog_with_ordering() -> SchemaCatalog:
    return SchemaCatalog(
        tables=(
            TableStats(
                name="t",
                row_count=100_000,
                total_bytes=50_000_000,
                columns=(
                    ColumnStats("id", "bigint", is_primary_key=True, n_distinct=100_000),
                    ColumnStats("a", "integer", n_distinct=50_000),
                    ColumnStats("b", "integer", n_distinct=50_000),
                    ColumnStats("c", "integer", n_distinct=50_000),
                ),
            ),
        )
    )


def catalog_with_abc_index() -> SchemaCatalog:
    return SchemaCatalog(
        tables=(
            TableStats(
                name="t",
                row_count=100_000,
                total_bytes=50_000_000,
                columns=(
                    ColumnStats("id", "bigint", is_primary_key=True, n_distinct=100_000),
                    ColumnStats(
                        "a",
                        "integer",
                        n_distinct=50_000,
                        existing_indexes=("idx_t_a_b",),
                    ),
                    ColumnStats(
                        "b",
                        "integer",
                        n_distinct=50_000,
                        existing_indexes=("idx_t_a_b",),
                    ),
                    ColumnStats("c", "integer", n_distinct=50_000),
                ),
            ),
        )
    )


def test_ordering_led_prefix_is_generated() -> None:
    r = generate_candidates(
        "SELECT * FROM t WHERE a = 1 AND b > 2 ORDER BY c",
        catalog_with_ordering(),
        "read_performance",
    )
    assert ("a", "c", "b") in [c.columns for c in r.candidates], r.candidates


def test_no_extra_ordering_without_order_predicate() -> None:
    r = generate_candidates(
        "SELECT * FROM t WHERE a = 1 AND b > 2",
        catalog_with_ordering(),
        "balanced",
    )
    assert ("a", "b") in [c.columns for c in r.candidates]
    assert ("b", "a") not in [c.columns for c in r.candidates]


def test_redundant_composite_is_pruned() -> None:
    r = generate_candidates(
        "SELECT * FROM t WHERE a = 1 AND b = 2",
        catalog_with_abc_index(),
        "balanced",
    )
    assert not any(c.columns == ("a", "b") for c in r.candidates)
    assert any("redundant" in x.reason for x in r.rejected)


def test_primary_candidates_survive_the_cap() -> None:
    sql = "SELECT * FROM t WHERE id = 1 AND a = 2 AND b = 3 AND c = 4"
    r = generate_candidates(sql, catalog_with_ordering(), "balanced")
    assert len(r.candidates) <= MAX_CANDIDATES
    assert r.candidates[0].expressions is None
    assert r.candidates[0].partial_where is None
