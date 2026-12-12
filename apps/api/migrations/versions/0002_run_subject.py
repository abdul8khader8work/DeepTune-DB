"""persist run ownership on analysis_runs

Revision ID: 0002_run_subject
Revises: 0001_baseline
Create Date: 2026-12-11

Existing rows get ``subject = NULL``. That is deliberate: ``socket_may_read``
fails closed on an untagged run, so a historical row is readable by nobody until
it is re-created by an owner. Do not backfill with a guessed subject.
"""

from alembic import op

revision = "0002_run_subject"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE analysis_runs ADD COLUMN IF NOT EXISTS subject TEXT")
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_runs_subject ON analysis_runs(subject)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_runs_subject")
    op.execute("ALTER TABLE analysis_runs DROP COLUMN IF EXISTS subject")
