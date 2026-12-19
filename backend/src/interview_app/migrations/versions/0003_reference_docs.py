"""Passages of official documentation for fact checking, and sandbox jobs that run a plain script."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS reference_passages (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            source TEXT NOT NULL,
            title TEXT NOT NULL,
            url TEXT NOT NULL,
            body TEXT NOT NULL,
            title_terms TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', title)) STORED,
            terms TSVECTOR GENERATED ALWAYS AS (
                setweight(to_tsvector('english', title), 'A') || setweight(to_tsvector('english', body), 'D')
            ) STORED
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS reference_passages_terms ON reference_passages USING gin (terms)")
    op.execute("CREATE INDEX IF NOT EXISTS reference_passages_title ON reference_passages USING gin (title_terms)")
    op.execute("CREATE INDEX IF NOT EXISTS reference_passages_source ON reference_passages (source)")
    op.execute("ALTER TABLE coding_submissions DROP CONSTRAINT IF EXISTS coding_submissions_mode_check")
    op.execute("ALTER TABLE coding_submissions ADD CONSTRAINT coding_submissions_mode_check "
               "CHECK (mode IN ('run', 'submit', 'script'))")


def downgrade() -> None:
    op.execute("DELETE FROM coding_submissions WHERE mode = 'script'")
    op.execute("ALTER TABLE coding_submissions DROP CONSTRAINT IF EXISTS coding_submissions_mode_check")
    op.execute("ALTER TABLE coding_submissions ADD CONSTRAINT coding_submissions_mode_check "
               "CHECK (mode IN ('run', 'submit'))")
    op.execute("DROP TABLE IF EXISTS reference_passages")
