import pytest

pytestmark = pytest.mark.integration  # needs a live shadow/target DB

from src.db.shadow import validate_index
from src.services.write_probe import probe_write_impact, WriteProbeError


@pytest.fixture
def demo_query():
    return "SELECT * FROM order_items WHERE product_id = 1"


@pytest.fixture
def demo_create_sql():
    return 'CREATE INDEX CONCURRENTLY "idx_order_items_product_id" ON "order_items" ("product_id")'


async def _shadow_conn():
    from src.core.config import Settings
    import asyncpg

    settings = Settings()
    dsn = settings.shadow_dsn
    if not dsn:
        return None
    return await asyncpg.connect(
        dsn=dsn, server_settings={"application_name": "deeptune-shadow"}
    )


@pytest.fixture
async def shadow_conn():
    conn = await _shadow_conn()
    if conn is None:
        pytest.skip("SHADOW_DB_DSN not configured")
    try:
        yield conn
    finally:
        await conn.close()


@pytest.fixture
async def target_conn():
    """A connection that is NOT the shadow session (different application_name)."""
    from src.core.config import Settings
    import asyncpg

    settings = Settings()
    dsn = settings.shadow_dsn
    if not dsn:
        pytest.skip("SHADOW_DB_DSN not configured")
    conn = await asyncpg.connect(dsn=dsn, server_settings={"application_name": "psql"})
    try:
        yield conn
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_index_size_is_measured(shadow_conn, demo_query, demo_create_sql):
    out = await validate_index(
        shadow_conn,
        demo_query,
        demo_create_sql,
        timeout_ms=5000,
        runs=3,
        table_name="order_items",
    )
    assert out.index_size_bytes > 0, "real index built but size not read"
    assert out.table_size_bytes > 0


@pytest.mark.asyncio
async def test_probe_refuses_non_shadow_session(target_conn):
    with pytest.raises(WriteProbeError):
        await probe_write_impact(
            target_conn,
            "order_items",
            ["product_id"],
            'CREATE INDEX CONCURRENTLY "i" ON "order_items" ("product_id")',
        )


@pytest.mark.asyncio
async def test_probe_leaves_table_unchanged(shadow_conn):
    before = await shadow_conn.fetchval("SELECT count(*) FROM order_items")
    await probe_write_impact(
        shadow_conn,
        "order_items",
        ["product_id"],
        'CREATE INDEX CONCURRENTLY "i" ON "order_items" ("product_id")',
    )
    after = await shadow_conn.fetchval("SELECT count(*) FROM order_items")
    assert before == after


@pytest.mark.asyncio
async def test_probe_reports_measured_or_reason(shadow_conn):
    r = await probe_write_impact(
        shadow_conn,
        "order_items",
        ["product_id"],
        'CREATE INDEX CONCURRENTLY "i" ON "order_items" ("product_id")',
    )
    if r.measurable:
        assert r.impact_percentage is not None
        assert r.baseline_ms and r.indexed_ms
    else:
        assert r.reason
        assert r.impact_percentage is None  # never a fabricated number


@pytest.mark.asyncio
async def test_unsupported_type_is_declared(shadow_conn):
    # Create a scratch table with a column type the probe cannot generate
    # literals for, then confirm it is declared unmeasurable (never faked).
    await shadow_conn.execute(
        'CREATE TEMP TABLE odd_table (id serial PRIMARY KEY, c bytea NOT NULL)'
    )
    try:
        r = await probe_write_impact(
            shadow_conn,
            "odd_table",
            ["c"],
            'CREATE INDEX CONCURRENTLY "i" ON "odd_table" ("c")',
        )
        assert not r.measurable
        assert "unsupported type" in r.reason
        assert r.impact_percentage is None
    finally:
        await shadow_conn.execute("DROP TABLE IF EXISTS odd_table")
