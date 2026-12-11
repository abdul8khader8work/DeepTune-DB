"""Winner revalidation: independently re-measure the best candidate."""

from __future__ import annotations

from typing import Any

import pytest

from src.schemas.analysis import DAGEdge, DAGNode, IndexRecommendation
from src.services import pipeline
from src.services.stats import bootstrap_median_ci


RECOMMENDATION = IndexRecommendation(
    id="rec-1",
    sql_statement='CREATE INDEX CONCURRENTLY "idx_orders_status" ON "public"."orders" ("status")',
    target_table="orders",
    target_columns=["status"],
    predicted_speedup_factor=1.8,
    validated_speedup_factor=None,
    storage_overhead_bytes=14_000,
    write_impact_percentage=1.5,
    confidence_score=0.67,
    explanation="test",
)


def _fake_explain_result(plan: dict) -> Any:
    from src.services.explain import ExplainResult

    return ExplainResult(
        plan=plan,
        planning_time_ms=0.1,
        execution_time_ms=1.0,
        total_cost=float(plan.get("Total Cost", 10.0)),
        root_rows=1,
        fingerprint="abc",
    )


@pytest.fixture()
def settings_revalidate_on(settings) -> Any:
    """Settings with revalidate_winner enabled."""
    return settings.model_copy(update={"revalidate_winner": True, "revalidate_runs": 9})


@pytest.mark.asyncio
async def test_winner_carries_independent_remeasurement(
    settings_revalidate_on: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With revalidate_winner=true, the best candidate gets re-measured."""

    async def fake_validate_index(
        conn, sql_query, create_sql, timeout_ms, runs, table_name=None
    ) -> Any:
        from src.db.shadow import ValidationResult

        return ValidationResult(
            shadow_index_oid=1,
            index_name="idx_shadow",
            baseline_execution_time_ms=10.0,
            execution_time_ms=2.0,
            total_cost=50.0,
            plan={},
            index_size_bytes=1000,
            table_size_bytes=100000,
            baseline_stable=True,
            samples_ms=tuple(float(i) for i in range(1, 10)),  # 9 samples -> CI
        )

    monkeypatch.setattr(pipeline, "validate_index", fake_validate_index)

    async def fake_explain_analyze(conn, sql, timeout_ms):
        return _fake_explain_result(
            {"Node Type": "Seq Scan", "Relation Name": "t"}
        )

    monkeypatch.setattr(pipeline, "explain_analyze", fake_explain_analyze)

    async def fail_shadow(*args, **kwargs):
        from src.db.shadow import ShadowUnavailable

        raise ShadowUnavailable("shadow down")

    # We need connect_shadow to succeed for revalidation to run, so provide a
    # dummy conn; validate_index is mocked anyway.
    class DummyConn:
        async def close(self):
            return None

    async def dummy_connect(settings):
        return DummyConn()

    monkeypatch.setattr(pipeline, "connect_shadow", dummy_connect)

    recs, _dag, _metrics, _stable, traces = await pipeline._validate_candidates(
        "SELECT * FROM orders",
        [RECOMMENDATION],
        settings_revalidate_on,
        {"cost": 80.0, "time_ms": 1.2},
        baseline_fingerprint="abc",
    )

    assert len(recs) == 1
    rec = recs[0]
    assert rec.revalidated_speedup_factor is not None
    assert rec.revalidated_speedup_factor == 5.0  # 10.0 / 2.0
    assert rec.measurement_stable is True
    assert any("re-measured" in t for t in traces)


def test_bootstrap_median_ci_returns_none_below_nine_samples() -> None:
    assert bootstrap_median_ci([1.0, 2.0, 3.0, 4.0, 5.0]) is None


def test_bootstrap_median_ci_returns_ci_for_nine_samples() -> None:
    ci = bootstrap_median_ci([float(i) for i in range(1, 10)])
    assert ci is not None
    assert ci[0] <= ci[1]
