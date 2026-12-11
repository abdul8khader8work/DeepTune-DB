"""baseline: matches infra/postgres/metadata.sql plus the run archive's columns

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-11

``infra/postgres/metadata.sql`` creates only the Phase-2 columns, but
``src/db/run_archive.py`` writes ``engine``, ``error``, ``result`` and
``updated_at``. The baseline reproduces the schema the code actually uses, so a
fresh volume and an upgraded volume converge. Every statement is idempotent, so
running this against a Docker-initialised database is a no-op that only stamps
the version.
"""

from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS target_databases (
            connection_id UUID PRIMARY KEY,
            encrypted_dsn TEXT NOT NULL,
            ssl_mode      TEXT NOT NULL DEFAULT 'prefer',
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS analysis_runs (
            run_id        UUID PRIMARY KEY,
            connection_id UUID NOT NULL,
            status        TEXT NOT NULL,
            progress      INTEGER NOT NULL DEFAULT 0,
            engine        TEXT,
            error         TEXT,
            result        JSONB,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    # Upgrade volumes whose analysis_runs came from the original metadata.sql.
    op.execute("ALTER TABLE analysis_runs ADD COLUMN IF NOT EXISTS engine TEXT")
    op.execute("ALTER TABLE analysis_runs ADD COLUMN IF NOT EXISTS error TEXT")
    op.execute("ALTER TABLE analysis_runs ADD COLUMN IF NOT EXISTS result JSONB")
    op.execute(
        "ALTER TABLE analysis_runs ADD COLUMN IF NOT EXISTS "
        "updated_at TIMESTAMPTZ NOT NULL DEFAULT now()"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS analysis_runs")
    op.execute("DROP TABLE IF EXISTS target_databases")
