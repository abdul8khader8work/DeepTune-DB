"""Patch File Ops O3b: run ownership is carried into the durable archive."""

from __future__ import annotations

from src.core.config import Settings
from src.services.runs import Run, RunRegistry


def test_archive_snapshot_carries_the_run_subject(settings: Settings) -> None:
    registry = RunRegistry(settings)
    tagged = Run(run_id="r1", connection_id="c1", subject="alice")
    untagged = Run(run_id="r2", connection_id="c1")

    assert registry._snapshot(tagged).subject == "alice"  # noqa: SLF001
    # An untagged run persists NULL, which the socket ACL treats as unreadable.
    assert registry._snapshot(untagged).subject is None  # noqa: SLF001
