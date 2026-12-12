"""Provenance contract: every number carries a measured-vs-estimated label."""

from src.schemas.analysis import AnalysisResult, FieldBasis, IndexRecommendation
from src.services.mock_demo import golden_result

FORBIDDEN = ("Shadow validation:", "median-of-5 measured", "GATv2 beam search")


def _rec(**kw):
    base = dict(
        id="r1",
        sql_statement="CREATE INDEX CONCURRENTLY i ON t (c)",
        target_table="t",
        target_columns=["c"],
        predicted_speedup_factor=1.8,
        storage_overhead_bytes=1000,
        write_impact_percentage=1.5,
        confidence_score=0.67,
        explanation="x",
    )
    return IndexRecommendation(**{**base, **kw})


def test_result_defaults_to_live():
    r = AnalysisResult(
        run_id="run-1",
        status="completed",
        original_metrics={"cost": 1.0, "time_ms": 1.0},
        optimized_metrics={"cost": 1.0, "time_ms": 1.0},
        original_dag=[],
        optimized_dag=[],
        edges=[],
        recommendations=[_rec()],
    )
    assert r.source == "live"
    assert r.plan_provenance.hypopg == 0


def test_recommendation_defaults_mark_estimates():
    rec = _rec()
    assert rec.basis.storage == "heuristic_estimate"
    assert rec.basis.write_impact == "heuristic_estimate"
    assert rec.basis.confidence == "heuristic_estimate"


def test_golden_path_is_labelled():
    r = golden_result("run-x")
    assert r.source == "golden_path"
    assert r.engine == "heuristic"
    assert r.source_note is not None


def test_golden_trace_makes_no_live_claims():
    joined = " ".join(golden_result("run-x").symbolic_trace)
    for token in FORBIDDEN:
        assert token not in joined, f"fabricated live claim: {token}"


def test_offline_fallback_is_counted():
    """When shadow DSN is empty, prefetch returns zero plans and zero requests."""
    from src.services import pipeline

    class FakeEngine:
        class Optimizer:
            def plan_requests(self, *a, **k):
                return ["req1", "req2", "req3"]

        optimizer = Optimizer()
        available = True

    class FakeSettings:
        shadow_dsn = ""
        shadow_validate = True
        hypopg_prefetch_limit = 10

    class FakeStore:
        async def get(self, connection_id):
            return None

    class FakeRuns:
        async def update(self, *a, **k):
            pass

    import asyncio

    deps = pipeline.PipelineDeps(
        settings=FakeSettings(),
        store=FakeStore(),
        runs=FakeRuns(),
        engine=FakeEngine(),
    )
    plans, requested = asyncio.run(
        pipeline._prefetch_hypothetical_plans("run-1", "SELECT 1", [], "balanced", deps)
    )
    assert plans == {}
    assert requested == 0  # shadow_dsn empty → no requests made


def test_plan_provenance_defaults_zero():
    """PlanProvenance defaults to zero counts."""
    from src.schemas.analysis import PlanProvenance

    pp = PlanProvenance()
    assert pp.hypopg == 0
    assert pp.offline_builder == 0


def test_analysis_result_carries_plan_provenance():
    """AnalysisResult accepts and returns plan_provenance."""
    from src.schemas.analysis import (
        AnalysisResult,
        DAGNode,
        DAGEdge,
        IndexRecommendation,
        PlanProvenance,
    )

    rec = IndexRecommendation(
        id="r1",
        sql_statement="CREATE INDEX i ON t (c)",
        target_table="t",
        target_columns=["c"],
        predicted_speedup_factor=1.8,
        storage_overhead_bytes=1000,
        write_impact_percentage=1.5,
        confidence_score=0.67,
        explanation="x",
    )
    result = AnalysisResult(
        run_id="run-1",
        status="completed",
        original_metrics={"cost": 1.0, "time_ms": 1.0},
        optimized_metrics={"cost": 1.0, "time_ms": 1.0},
        original_dag=[DAGNode(id="n1", operation_type="Seq Scan", relation_name="t", estimated_cost=1.0, estimated_rows=100)],
        optimized_dag=[DAGNode(id="n1", operation_type="Index Scan", relation_name="t", estimated_cost=0.5, estimated_rows=10)],
        edges=[DAGEdge(id="e1", source="n1", target="n1", rows_transferred=10)],
        recommendations=[rec],
        plan_provenance=PlanProvenance(hypopg=3, offline_builder=2),
    )
    assert result.plan_provenance.hypopg == 3
    assert result.plan_provenance.offline_builder == 2
    assert result.optimized_metrics_basis == "measured"


def test_golden_claims_no_model_output():
    """A canned payload ran no GNN; it cannot claim model provenance."""
    r = golden_result("run-x")
    assert r.source == "golden_path"
    assert r.engine == "heuristic"
    for rec in r.recommendations:
        assert rec.basis.predicted_speedup != "model_prediction", (
            "golden path ran no forward pass; predicted_speedup must not "
            "claim model_prediction"
        )


def test_golden_predicted_speedup_is_heuristic():
    # 1.8 is recommender.py's 1.0 + 0.8 * len(columns) for one column.
    rec = golden_result("run-x").recommendations[0]
    assert rec.basis.predicted_speedup == "heuristic_estimate"


def test_field_basis_default_is_fail_closed():
    assert FieldBasis().predicted_speedup == "heuristic_estimate"
