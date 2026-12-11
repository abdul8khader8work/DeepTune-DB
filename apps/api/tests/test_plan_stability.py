"""Plan stability: fingerprint checks catch flipping/confounded plans."""

from __future__ import annotations

from typing import Any

import pytest

from src.services import explain as explain_module
from src.services.explain import (
    ExplainResult,
    SteadyStateResult,
    explain_steady_state,
)
from src.services.plan_signature import plan_fingerprint


def _fake_explain_result(plan: dict) -> ExplainResult:
    return ExplainResult(
        plan=plan,
        planning_time_ms=0.1,
        execution_time_ms=1.0,
        total_cost=float(plan.get("Total Cost", 10.0)),
        root_rows=int(plan.get("Actual Rows", 1)),
        fingerprint=plan_fingerprint(plan),
    )


@pytest.fixture()
def flipping_plans() -> list[dict]:
    return [
        {"Node Type": "Seq Scan", "Relation Name": "t"},
        {"Node Type": "Index Scan", "Relation Name": "t", "Index Name": "i"},
        {"Node Type": "Seq Scan", "Relation Name": "t"},
    ]


@pytest.fixture()
def stable_plan() -> dict:
    return {"Node Type": "Seq Scan", "Relation Name": "t"}


@pytest.mark.asyncio
async def test_flip_across_samples_is_flagged(
    flipping_plans: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    plans = iter(flipping_plans)

    async def fake_explain_analyze(conn, sql, timeout_ms):
        try:
            plan = next(plans)
        except StopIteration:
            plan = {"Node Type": "Seq Scan", "Relation Name": "t"}
        return _fake_explain_result(plan)

    monkeypatch.setattr(explain_module, "explain_analyze", fake_explain_analyze)
    fake_conn = object()
    r = await explain_steady_state(fake_conn, "SELECT 1", 5000, runs=3)
    assert not r.plan_stable
    assert len(set(r.fingerprints)) > 1


@pytest.mark.asyncio
async def test_stable_plan_is_not_flagged(
    stable_plan: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_explain_analyze(conn, sql, timeout_ms):
        return _fake_explain_result(stable_plan)

    monkeypatch.setattr(explain_module, "explain_analyze", fake_explain_analyze)
    fake_conn = object()
    r = await explain_steady_state(fake_conn, "SELECT 1", 5000, runs=3)
    assert r.plan_stable
    assert len(set(r.fingerprints)) == 1


def test_fingerprint_ignores_cost_but_not_index() -> None:
    a = {
        "Node Type": "Seq Scan",
        "Relation Name": "t",
        "Total Cost": 10.0,
    }
    assert plan_fingerprint(a) == plan_fingerprint({**a, "Total Cost": 999.0})
    assert plan_fingerprint(a) != plan_fingerprint(
        {**a, "Node Type": "Index Scan", "Relation Name": "t", "Index Name": "i"}
    )


def test_unstable_baseline_is_disclosed() -> None:
    from src.schemas.analysis import AnalysisResult

    result = AnalysisResult(
        run_id="run-1",
        status="completed",
        original_metrics={"cost": 1.0, "time_ms": 1.0},
        optimized_metrics={"cost": 1.0, "time_ms": 1.0},
        original_dag=[],
        optimized_dag=[],
        edges=[],
        recommendations=[],
        plan_stable=False,
        symbolic_trace=["plan fingerprint changed between baseline and validation; speedup may be confounded."],
    )
    assert result.plan_stable is False
    assert any("confounded" in line for line in result.symbolic_trace)
