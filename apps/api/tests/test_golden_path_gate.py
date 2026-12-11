"""Golden-path gate: user errors must never be masked by the reference run."""

import pytest

from src.core.config import Settings
from src.schemas.analysis import QueryAnalysisRequest
from src.services import pipeline
from src.services.mock_demo import golden_result


class RecordingRuns:
    def __init__(self):
        self.completed = []
        self.failed = []

    async def update(self, *a, **k):
        pass

    async def complete(self, run_id, result, *a):
        self.completed.append(result)

    async def fail(self, run_id, message):
        self.failed.append(message)


class DummyStore:
    async def get(self, connection_id):
        return None


class DummyEngine:
    available = False


def _demo_deps(settings: Settings, runs: RecordingRuns) -> pipeline.PipelineDeps:
    return pipeline.PipelineDeps(
        settings=settings.model_copy(update={"demo_mode": True})
        if hasattr(settings, "model_copy")
        else settings,
        store=DummyStore(),
        runs=runs,
        engine=DummyEngine(),
    )


@pytest.mark.asyncio
async def test_bad_sql_never_serves_golden(settings: Settings):
    """A SQL validation error must surface as a failure, not a golden path."""
    runs = RecordingRuns()
    deps = _demo_deps(settings, runs)

    req = QueryAnalysisRequest(
        connection_id="c1",
        sql_query="DROP TABLE users",
    )
    await pipeline.execute("run-bad", req, deps)

    assert runs.failed, "SQL validation error was masked by the golden path"
    assert not runs.completed


@pytest.mark.asyncio
async def test_unknown_connection_never_serves_golden(settings: Settings):
    """An unknown connection_id must surface as a failure, not a golden path."""
    runs = RecordingRuns()
    deps = _demo_deps(settings, runs)

    req = QueryAnalysisRequest(
        connection_id="does-not-exist",
        sql_query="SELECT 1",
    )
    await pipeline.execute("run-404", req, deps)

    assert runs.failed
    assert not runs.completed


@pytest.mark.asyncio
async def test_infrastructure_failure_serves_labelled_golden(settings: Settings):
    """An infrastructure fault in demo mode serves the labelled golden path."""
    runs = RecordingRuns()
    deps = _demo_deps(settings, runs)

    req = QueryAnalysisRequest(
        connection_id="c1",
        sql_query="SELECT 1",
    )

    # Make the store return a valid connection so connect_target is reached,
    # then force connect_target to raise an infrastructure error.
    class DummyStored:
        dsn = "postgresql://u:p@localhost:5432/shop"

    class DummyStore:
        async def get(self, connection_id):
            return DummyStored()

    deps = pipeline.PipelineDeps(
        settings=settings.model_copy(update={"demo_mode": True})
        if hasattr(settings, "model_copy")
        else settings,
        store=DummyStore(),
        runs=runs,
        engine=DummyEngine(),
    )

    import src.services.pipeline as pipe

    async def explode_connect(stored, settings):
        raise OSError("shadow database unreachable")

    original_connect_target = pipe.connect_target
    pipe.connect_target = explode_connect
    try:
        await pipeline.execute("run-infra", req, deps)
    finally:
        pipe.connect_target = original_connect_target

    assert runs.completed, "infrastructure failure should serve golden path"
    result = runs.completed[0]
    assert result.source == "golden_path"
    assert result.engine == "heuristic"
