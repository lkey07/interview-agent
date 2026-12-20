"""Use the pgvector version that the database image ships, and drop the index of the removed rubric search."""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER EXTENSION vector UPDATE")
    op.execute("""
        DELETE FROM langchain_pg_embedding e USING langchain_pg_collection c
        WHERE e.collection_id = c.uuid AND c.name = 'rubric_knowledge_v1'
    """)
    op.execute("DELETE FROM langchain_pg_collection WHERE name = 'rubric_knowledge_v1'")


def downgrade() -> None:
    pass  # An extension cannot go back to an older version, and nothing reads the deleted index.
