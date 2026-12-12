"""Helpers for the ticket-based WebSocket handshakes used in tests."""

from __future__ import annotations

from fastapi.testclient import TestClient


def mint_ticket(client: TestClient, token: str, run_id: str) -> str:
    response = client.post(
        f"/api/v1/runs/{run_id}/stream-ticket",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200, response.text
    return response.json()["ticket"]


def ws_url(kind: str, run_id: str, ticket: str) -> str:
    return f"/api/v1/ws/{kind}/{run_id}?ticket={ticket}"
