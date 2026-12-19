"""The coach's plan per candidate, role and level. It goes when the candidate's memory goes."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS coach_plans (
            candidate_id TEXT NOT NULL REFERENCES candidate_memories(candidate_id) ON DELETE CASCADE,
            role TEXT NOT NULL,
            level TEXT NOT NULL,
            data JSONB NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (candidate_id, role, level)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS coach_plans")
