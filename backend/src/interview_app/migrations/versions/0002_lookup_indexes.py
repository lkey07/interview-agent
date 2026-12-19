"""Indexes for the lookups that read whole tables: by owner, by session and by age."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

INDEXES = {
    # "My sessions", newest first; deleting an account
    "interview_sessions_owner": "interview_sessions (owner_id, created_at DESC)",
    # Deleting a session cascades here; the dashboard opens one session
    "interview_run_observations_session": "interview_run_observations (session_id, started_at)",
    # The CV and JD of one upload. Other rows (question bank, rubrics) have no owner.
    "langchain_embedding_owner": "langchain_pg_embedding ((cmetadata->>'owner_id'), (cmetadata->>'source_id')) "
                                 "WHERE cmetadata->>'owner_id' IS NOT NULL",
    # Daily removal of expired data (interview_app.retention)
    "interview_sessions_created": "interview_sessions (created_at)",
    "interview_receipts_created": "interview_receipts (created_at)",
    "agent_traces_created": "agent_traces (created_at)",
    "interview_trace_events_created": "interview_trace_events (created_at)",
}


def upgrade() -> None:
    for name, target in INDEXES.items():
        op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {target}")


def downgrade() -> None:
    for name in INDEXES:
        op.execute(f"DROP INDEX IF EXISTS {name}")
