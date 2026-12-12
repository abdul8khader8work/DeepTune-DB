"""Patch File Ops O3a + O3c: subject-scoped WebSocket authorisation via tickets.

A run records the JWT subject that created it. A socket presents a single-use,
30-second ticket minted over authenticated HTTP; the socket may only subscribe
when the ticket's subject matches the run's subject. The bearer token itself
never appears in a WebSocket URL.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from src.api.deps import DEMO_SENTINEL_TOKEN, DEMO_SUBJECT, resolve_subject
from src.api.v1.sockets import socket_may_read, socket_subject
from src.core.config import Settings
from src.core.security import create_access_token
from src.schemas.analysis import AnalysisResult
from src.services.runs import Run, RunRegistry
from src.services.tickets import active_tickets, consume_ticket, issue_ticket
from ws_helpers import mint_ticket, ws_url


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


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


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


def test_demo_mode_does_not_bypass_a_missing_ticket(settings: Settings) -> None:
    state = _state(settings, demo_mode=True)
    assert socket_subject(_FakeSocket(), "authz-run") is None
    assert state.settings.demo_mode is True


def test_demo_sentinel_resolves_to_the_demo_subject(settings: Settings) -> None:
    demo = settings.model_copy(update={"demo_mode": True})
    assert resolve_subject(DEMO_SENTINEL_TOKEN, demo) == DEMO_SUBJECT
    # A tokenless demo socket is still unauthenticated.
    assert resolve_subject(None, demo) is None


# --- ticket store ----------------------------------------------------------


def test_ticket_is_single_use_and_run_bound() -> None:
    token = issue_ticket("run-a", "alice")
    assert consume_ticket(token, "run-b") is None  # wrong run, and popped
    assert consume_ticket(token, "run-a") is None  # already consumed

    token = issue_ticket("run-a", "alice")
    assert consume_ticket(token, "run-a") == "alice"
    assert consume_ticket(token, "run-a") is None


def test_expired_ticket_is_rejected() -> None:
    token = issue_ticket("run-a", "alice", ttl=-1.0)
    assert consume_ticket(token, "run-a") is None


# --- ticket endpoint -------------------------------------------------------


def test_ticket_endpoint_requires_a_token(client: TestClient) -> None:
    _seed(client, "authz-run", "alice")
    response = client.post("/api/v1/runs/authz-run/stream-ticket")
    assert response.status_code == 401


def test_ticket_endpoint_rejects_unknown_run(
    client: TestClient, settings: Settings
) -> None:
    response = client.post(
        "/api/v1/runs/does-not-exist/stream-ticket",
        headers=_auth(_token(settings, "alice")),
    )
    assert response.status_code == 404


def test_ticket_endpoint_forbids_another_subject(
    client: TestClient, settings: Settings
) -> None:
    _seed(client, "authz-run", "alice")
    response = client.post(
        "/api/v1/runs/authz-run/stream-ticket",
        headers=_auth(_token(settings, "bob")),
    )
    assert response.status_code == 403


def test_ticket_endpoint_forbids_an_untagged_run(
    client: TestClient, settings: Settings
) -> None:
    _seed(client, "authz-run", None)
    response = client.post(
        "/api/v1/runs/authz-run/stream-ticket",
        headers=_auth(_token(settings, "alice")),
    )
    assert response.status_code == 403


def test_ticket_endpoint_issues_a_ticket_to_the_owner(
    client: TestClient, settings: Settings
) -> None:
    _seed(client, "authz-run", "alice")
    before = active_tickets()
    response = client.post(
        "/api/v1/runs/authz-run/stream-ticket",
        headers=_auth(_token(settings, "alice")),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ticket"]
    assert body["expires_in"] == 30
    assert active_tickets() == before + 1


# --- end-to-end over the TestClient --------------------------------------


def test_missing_ticket_closes_with_4401(client: TestClient) -> None:
    _seed(client, "authz-run", "alice")
    with pytest.raises(WebSocketDisconnect) as excinfo:
        with client.websocket_connect("/api/v1/ws/optimize/authz-run"):
            pass
    assert excinfo.value.code == 4401


def test_owner_is_allowed_to_stream(client: TestClient, settings: Settings) -> None:
    _seed(client, "authz-run", "alice")
    ticket = mint_ticket(client, _token(settings, "alice"), "authz-run")
    with client.websocket_connect(ws_url("optimize", "authz-run", ticket)) as socket:
        while socket.receive_json()["type"] != "complete":
            continue


def test_a_spent_ticket_cannot_open_a_second_socket(
    client: TestClient, settings: Settings
) -> None:
    _seed(client, "authz-run", "alice")
    ticket = mint_ticket(client, _token(settings, "alice"), "authz-run")

    with client.websocket_connect(ws_url("optimize", "authz-run", ticket)) as socket:
        while socket.receive_json()["type"] != "complete":
            continue

    with pytest.raises(WebSocketDisconnect) as excinfo:
        with client.websocket_connect(ws_url("optimize", "authz-run", ticket)):
            pass
    assert excinfo.value.code == 4401


def test_ticket_is_bound_to_one_run(client: TestClient, settings: Settings) -> None:
    _seed(client, "authz-run", "alice")
    _seed(client, "other-run", "alice")
    ticket = mint_ticket(client, _token(settings, "alice"), "authz-run")
    with pytest.raises(WebSocketDisconnect) as excinfo:
        with client.websocket_connect(ws_url("optimize", "other-run", ticket)):
            pass
    assert excinfo.value.code == 4401


def test_a_ticket_with_the_wrong_subject_is_forbidden(
    client: TestClient,
) -> None:
    _seed(client, "authz-run", "alice")
    # Simulate a ticket that was somehow bound to the wrong subject.
    ticket = issue_ticket("authz-run", "bob")
    with pytest.raises(WebSocketDisconnect) as excinfo:
        with client.websocket_connect(ws_url("optimize", "authz-run", ticket)):
            pass
    assert excinfo.value.code == 4403


def test_untagged_run_is_readable_by_nobody(client: TestClient) -> None:
    _seed(client, "authz-run", None)
    ticket = issue_ticket("authz-run", "alice")
    with pytest.raises(WebSocketDisconnect) as excinfo:
        with client.websocket_connect(ws_url("optimize", "authz-run", ticket)):
            pass
    assert excinfo.value.code == 4403


def test_bearer_is_no_longer_in_the_websocket_url() -> None:
    api_ts = (
        Path(__file__).resolve().parents[3] / "apps" / "web" / "src" / "lib" / "api.ts"
    )
    if not api_ts.is_file():  # pragma: no cover - frontend absent
        pytest.skip("web client source not available")
    source = api_ts.read_text(encoding="utf-8")
    assert "?token=" not in source
    assert "stream-ticket" in source
