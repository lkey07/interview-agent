"""Drop the log of changes to candidate memories: it was written and never read."""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DROP TABLE IF EXISTS memory_audit_logs")


def downgrade() -> None:
    pass
