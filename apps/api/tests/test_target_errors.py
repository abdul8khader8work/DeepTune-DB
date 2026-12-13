"""Database credential failures must not masquerade as bearer-token problems."""

import asyncio

import asyncpg
import pytest

from src.core.config import Settings
from src.core.errors import ApiError
from src.db import target as target_module
from src.db.target import StoredConnection, connect_target


def test_db_credential_rejection_is_not_a_bearer_401(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def reject(*args: object, **kwargs: object) -> None:
        raise asyncpg.InvalidPasswordError("password authentication failed")

    monkeypatch.setattr(target_module.asyncpg, "connect", reject)

    with pytest.raises(ApiError) as caught:
        asyncio.run(
            connect_target(
                StoredConnection(dsn="postgresql://u:p@localhost/db"),
                Settings(),
            )
        )

    error = caught.value
    assert error.status_code == 400
    assert error.error_code == "TARGET_AUTH_FAILED"
    assert error.suggestion is not None
    assert "password" in error.suggestion.lower()
    # A WWW-Authenticate header would tell the client to mint a new API token,
    # which cannot fix a database password.
    assert "WWW-Authenticate" not in (error.headers or {})
