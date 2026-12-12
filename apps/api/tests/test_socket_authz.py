"""Patch File Ops O3a: WebSocket subscriptions are subject-scoped.

A run records the JWT subject that created it. A socket may only subscribe when
its own subject matches, so a second operator with a valid token cannot read
another operator's plan, and an untagged historical run is readable by nobody.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from src.api.deps import (
    DEMO_SENTINEL_TOKEN,
    DEMO_SUBJECT,
    resolve_subject,
)
from src.api.v1.sockets import socket_may_read, socket_subject
from src.core.config import Settings
from src.core.security import create_access_token
from src.schemas.analysis import AnalysisResult
from src.services.runs import Run, RunRegistry


class _FakeSocket:
    def __init__(self, params: dict[str, str] | None = None) -> None:
        self.query_params = params or {}


def _state(settings: Settings, demo_mode: bool = False) -> Any:
    return SimpleNamespace(settings=settings.model_copy(update={"demo_mode": demo_mode}))


RESULT = AnalysisResult(
    run_id="authz-run",
    status="completed",
    engine="heuristic",
    original_metrics={"cost": 100.0, "time_ms": 10.0},
    optimized_metrics={"cost": 50.0, "time_ms": 5.0},
    original_dag=[],
    optimized_dag=[],
    edges=[],
    recommendations=[],
)


def _seed(client: TestClient, run_id: str, subject: str | None) -> None:
    client.app.state.deeptune.runs._runs[run_id] = Run(  # noqa: SLF001 - test seam
        run_id=run_id,
        connection_id="conn-1",
        subject=subject,
        status="completed",
        progress=100,
        log="Analysis complete.",
        result=RESULT.model_copy(update={"run_id": run_id}),
    )


def _token(settings: Settings, subject: str) -> str:
    return create_access_token(subject, settings)


# --- registry tagging ------------------------------------------------------


async def test_registry_tags_a_run_with_its_creator(settings: Settings) -> None:
    registry = RunRegistry(settings)
    run = await registry.create("conn-1", "alice")
    assert run.subject == "alice"
    untagged = await registry.create("conn-1")
    assert untagged.subject is None


# --- pure policy helpers ---------------------------------------------------


def test_socket_may_read_is_strict_equality() -> None:
    assert socket_may_read("alice", "alice") is True
    assert socket_may_read("alice", "bob") is False
    # Untagged historical run: fail closed.
    assert socket_may_read("alice", None) is False
    # No credential: fail closed.
    assert socket_may_read(None, "alice") is False


def test_demo_mode_does_not_bypass_a_missing_token(settings: Settings) -> None:
    state = _state(settings, demo_mode=True)
    assert socket_subject(_FakeSocket(), state) is None


def test_demo_sentinel_resolves_to_the_demo_subject(settings: Settings) -> None:
    demo = settings.model_copy(update={"demo_mode": True})
    assert resolve_subject(DEMO_SENTINEL_TOKEN, demo) == DEMO_SUBJECT
    # A tokenless demo socket is still unauthenticated.
    assert resolve_subject(None, demo) is None


# --- end-to-end over the TestClient --------------------------------------


def test_missing_token_closes_with_4401(client: TestClient) -> None:
    _seed(client, "authz-run", "alice")
    with pytest.raises(WebSocketDisconnect) as excinfo:
        with client.websocket_connect("/api/v1/ws/optimize/authz-run"):
            pass
    assert excinfo.value.code == 4401


def test_owner_is_allowed_to_stream(client: TestClient, settings: Settings) -> None:
    _seed(client, "authz-run", "alice")
    token = _token(settings, "alice")
    with client.websocket_connect(
        f"/api/v1/ws/optimize/authz-run?token={token}"
    ) as socket:
        while socket.receive_json()["type"] != "complete":
            continue


def test_other_subject_is_forbidden(client: TestClient, settings: Settings) -> None:
    _seed(client, "authz-run", "alice")
    token = _token(settings, "bob")
    with pytest.raises(WebSocketDisconnect) as excinfo:
        with client.websocket_connect(
            f"/api/v1/ws/optimize/authz-run?token={token}"
        ):
            pass
    assert excinfo.value.code == 4403


def test_untagged_run_is_readable_by_nobody(
    client: TestClient, settings: Settings
) -> None:
    _seed(client, "authz-run", None)
    token = _token(settings, "alice")
    with pytest.raises(WebSocketDisconnect) as excinfo:
        with client.websocket_connect(
            f"/api/v1/ws/optimize/authz-run?token={token}"
        ):
            pass
    assert excinfo.value.code == 4403
