"""What each account used in the last day, for the usage limits (interview_app.usage_limits)."""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS ai_usage (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            owner_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ai_usage_recent ON ai_usage (kind, created_at)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ai_usage")
