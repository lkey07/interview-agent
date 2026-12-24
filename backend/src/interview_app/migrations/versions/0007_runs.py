"""One row per piece of AI work for the monitoring page, instead of three tables that overlapped."""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE interview_runs (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            owner_id TEXT NOT NULL,
            session_id TEXT REFERENCES interview_sessions(id) ON DELETE CASCADE,
            action TEXT NOT NULL,
            status TEXT NOT NULL,
            error TEXT,
            started_at DOUBLE PRECISION NOT NULL,
            duration_ms INTEGER NOT NULL,
            blocked JSONB,
            steps JSONB NOT NULL
        )
    """)
    op.execute("CREATE INDEX interview_runs_started ON interview_runs (started_at)")
    op.execute("CREATE INDEX interview_runs_session ON interview_runs (session_id)")
    # Of the old rows the model calls are kept; the start of a tool call was never stored.
    op.execute("""
        INSERT INTO interview_runs (owner_id, session_id, action, status, error, started_at, duration_ms, blocked, steps)
        SELECT s.owner_id, s.id, o.action, o.observation->>'status', o.observation->>'error_code', o.started_at,
               round((CAST(o.observation->>'ended_at' AS double precision) - o.started_at) * 1000),
               CASE WHEN o.observation->>'status' = 'blocked' THEN jsonb_build_object(
                   'text', o.observation->'guard_detail'->'blocked_text', 'reason', o.observation->'guard_detail'->'reason',
                   'score', o.observation->'guard_detail'->'malicious_score',
                   'threshold', o.observation->'guard_detail'->'threshold') END,
               COALESCE(calls.steps, '[]')
        FROM interview_run_observations o JOIN interview_sessions s ON s.id = o.session_id
        LEFT JOIN LATERAL (
            SELECT jsonb_agg(jsonb_strip_nulls(jsonb_build_object(
                       'kind', 'model_call', 'name', COALESCE(call->>'step', 'agent_model'),
                       'status', CASE WHEN call->>'reason' = 'cancelled' THEN 'cancelled' ELSE call->>'status' END,
                       'start_ms', round((CAST(call->>'started_at' AS double precision) - o.started_at) * 1000),
                       'ms', round(CAST(call->>'duration_ms' AS double precision)),
                       'model', call->'model', 'attempt', call->'attempt', 'reason', call->'reason',
                       'input_tokens', call->'input_tokens', 'output_tokens', call->'output_tokens',
                       'cached_tokens', call->'cached_tokens'
                   )) ORDER BY CAST(call->>'started_at' AS double precision)) AS steps
            FROM jsonb_path_query(o.observation, '$.model_call_records[*] ? (@.type() == "object")') call
        ) calls ON TRUE
        ORDER BY o.id
    """)
    op.execute("DROP TABLE interview_model_usage_checks, interview_run_observations, agent_traces")


def downgrade() -> None:
    pass  # The dropped tables only fed the monitoring page.
