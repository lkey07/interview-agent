"""The schema as the application itself used to create it at startup.

Every statement tolerates objects that already exist, so a database from before Alembic is adopted
as it is: missing tables and columns are added and nothing is dropped.
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TABLES = """
CREATE EXTENSION IF NOT EXISTS vector;

-- Sessions ---------------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS interview_sessions (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    state JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS interview_receipts (
    owner_id TEXT NOT NULL,
    session_scope TEXT NOT NULL,
    action TEXT NOT NULL,
    key TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    result JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (owner_id, session_scope, action, key)
);
ALTER TABLE interview_receipts ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP;

CREATE TABLE IF NOT EXISTS interview_run_observations (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
    run_id TEXT NOT NULL,
    action TEXT NOT NULL,
    started_at DOUBLE PRECISION NOT NULL,
    observation JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS interview_run_observations_run ON interview_run_observations (run_id, started_at);
CREATE INDEX IF NOT EXISTS interview_run_observations_started ON interview_run_observations (started_at);
CREATE INDEX IF NOT EXISTS interview_run_observations_session_prepare
    ON interview_run_observations (session_id, started_at DESC) WHERE action = 'prepare';
CREATE TABLE IF NOT EXISTS interview_model_usage_checks (
    observation_id BIGINT NOT NULL REFERENCES interview_run_observations(id) ON DELETE CASCADE,
    generation_id TEXT NOT NULL,
    next_check TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    attempts INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',
    result JSONB,
    PRIMARY KEY (observation_id, generation_id)
);
CREATE INDEX IF NOT EXISTS interview_model_usage_checks_due
    ON interview_model_usage_checks (next_check) WHERE status = 'pending';

-- Traces -----------------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS agent_traces (
    id BIGSERIAL PRIMARY KEY,
    user_id TEXT,
    session_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    node TEXT NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    duration_ms DOUBLE PRECISION NOT NULL DEFAULT 0,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_agent_traces_user_created ON agent_traces (user_id, created_at DESC);
CREATE TABLE IF NOT EXISTS interview_trace_events (
    seq BIGSERIAL PRIMARY KEY,
    owner_id VARCHAR NOT NULL,
    session_id VARCHAR NOT NULL,
    turn_id VARCHAR NOT NULL,
    operation_id VARCHAR NOT NULL,
    run_id VARCHAR NOT NULL,
    span_id VARCHAR NOT NULL,
    parent_id VARCHAR,
    name VARCHAR NOT NULL,
    type VARCHAR NOT NULL,
    status VARCHAR NOT NULL,
    duration_ms DOUBLE PRECISION NOT NULL,
    attempt INTEGER,
    error_code VARCHAR,
    timestamp VARCHAR NOT NULL,
    created_at DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_trace_turn ON interview_trace_events (owner_id, session_id, turn_id, seq);

-- Accounts and long-term memory ------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS auth_users (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
    failed_login_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until DOUBLE PRECISION,
    created_at DOUBLE PRECISION NOT NULL,
    updated_at DOUBLE PRECISION NOT NULL,
    token_version INTEGER NOT NULL DEFAULT 1,
    consented_at DOUBLE PRECISION,
    speech_consent BOOLEAN NOT NULL DEFAULT FALSE,
    role TEXT NOT NULL DEFAULT 'member'
);
ALTER TABLE auth_users ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE auth_users ADD COLUMN IF NOT EXISTS consented_at DOUBLE PRECISION;
ALTER TABLE auth_users ADD COLUMN IF NOT EXISTS speech_consent BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE auth_users ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'member';
CREATE TABLE IF NOT EXISTS auth_otps (
    email TEXT NOT NULL,
    purpose TEXT NOT NULL,
    code_hash TEXT NOT NULL,
    expires_at DOUBLE PRECISION NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    sent_at DOUBLE PRECISION NOT NULL,
    send_window_start DOUBLE PRECISION NOT NULL,
    send_count INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (email, purpose)
);
CREATE TABLE IF NOT EXISTS candidate_memories (
    candidate_id TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS memory_audit_logs (
    id BIGSERIAL PRIMARY KEY,
    candidate_id TEXT NOT NULL,
    action TEXT NOT NULL,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Coding exercises (also the job queue of sandbox/worker.py) -------------------------------------
CREATE TABLE IF NOT EXISTS coding_submissions (
    id UUID PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
    problem_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('run', 'submit')),
    source TEXT,
    custom_cases JSONB,
    result JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE coding_submissions ADD COLUMN IF NOT EXISTS custom_cases JSONB;
ALTER TABLE coding_submissions ADD COLUMN IF NOT EXISTS review JSONB;
-- Rows created before the single-submission policy keep their historical scores.
ALTER TABLE coding_submissions ADD COLUMN IF NOT EXISTS official BOOLEAN NOT NULL DEFAULT false;
CREATE INDEX IF NOT EXISTS coding_session_history ON coding_submissions (session_id, created_at DESC);
CREATE INDEX IF NOT EXISTS coding_pending ON coding_submissions (created_at) WHERE result IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS coding_one_official
    ON coding_submissions (session_id, version, problem_id) WHERE official;

-- Embeddings, with the columns langchain_postgres expects ----------------------------------------
CREATE TABLE IF NOT EXISTS langchain_pg_collection (
    uuid UUID PRIMARY KEY,
    name VARCHAR NOT NULL UNIQUE,
    cmetadata JSON
);
CREATE TABLE IF NOT EXISTS langchain_pg_embedding (
    id VARCHAR PRIMARY KEY,
    collection_id UUID REFERENCES langchain_pg_collection(uuid) ON DELETE CASCADE,
    embedding VECTOR,
    document VARCHAR,
    cmetadata JSONB
);
CREATE INDEX IF NOT EXISTS ix_cmetadata_gin ON langchain_pg_embedding USING gin (cmetadata jsonb_path_ops);

-- README text and citations; langchain_pg_embedding only holds search copies ---------------------
CREATE TABLE IF NOT EXISTS github_readme_sources (
    source_id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    cv_id TEXT NOT NULL,
    repo_url TEXT NOT NULL,
    readme_path TEXT,
    commit_sha TEXT,
    content_sha256 TEXT,
    raw_markdown TEXT,
    status TEXT NOT NULL CHECK (status IN ('pending', 'ready', 'failed')),
    error_code TEXT,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (owner_id, cv_id, repo_url)
);
CREATE TABLE IF NOT EXISTS github_readme_chunks (
    chunk_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES github_readme_sources(source_id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    content_type TEXT NOT NULL,
    original_text TEXT NOT NULL,
    embedding_text TEXT,
    heading_path JSONB NOT NULL DEFAULT '[]'::jsonb,
    start_offset INTEGER NOT NULL,
    end_offset INTEGER NOT NULL,
    line_start INTEGER NOT NULL,
    line_end INTEGER NOT NULL,
    block_line_start INTEGER NOT NULL,
    block_line_end INTEGER NOT NULL,
    source_url TEXT NOT NULL,
    UNIQUE (source_id, chunk_index),
    CHECK (start_offset < end_offset AND line_start <= line_end)
);
CREATE INDEX IF NOT EXISTS github_readme_chunks_source_idx ON github_readme_chunks (source_id);
CREATE TABLE IF NOT EXISTS github_readme_session_sources (
    owner_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES github_readme_sources(source_id) ON DELETE CASCADE,
    PRIMARY KEY (owner_id, session_id, source_id)
);
CREATE INDEX IF NOT EXISTS github_readme_session_sources_source_idx ON github_readme_session_sources (source_id);

-- interview-kb MCP server ------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS kb_question_submissions (
    id BIGSERIAL PRIMARY KEY,
    client_id VARCHAR NOT NULL,
    status VARCHAR NOT NULL,
    competency_id VARCHAR NOT NULL,
    level VARCHAR NOT NULL,
    language VARCHAR NOT NULL,
    payload TEXT NOT NULL,
    flags TEXT NOT NULL,
    submitted_at DOUBLE PRECISION NOT NULL,
    reviewed_by VARCHAR,
    reviewed_at DOUBLE PRECISION,
    review_note TEXT
);
CREATE INDEX IF NOT EXISTS ix_kb_submissions_status ON kb_question_submissions (status, id);
CREATE TABLE IF NOT EXISTS kb_approved_questions (
    question_id VARCHAR PRIMARY KEY,
    competency_id VARCHAR NOT NULL,
    role VARCHAR NOT NULL,
    level VARCHAR NOT NULL,
    language VARCHAR NOT NULL,
    type VARCHAR NOT NULL,
    difficulty VARCHAR NOT NULL,
    text TEXT NOT NULL,
    status VARCHAR NOT NULL,
    submitted_by VARCHAR NOT NULL,
    approved_by VARCHAR NOT NULL,
    approved_at DOUBLE PRECISION NOT NULL,
    retired_by VARCHAR,
    retired_at DOUBLE PRECISION,
    retire_reason TEXT,
    updated_at DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_kb_approved_status ON kb_approved_questions (status, competency_id);
CREATE TABLE IF NOT EXISTS kb_approved_guidance (
    question_id VARCHAR PRIMARY KEY,
    expected_signals TEXT NOT NULL,
    follow_up_hints TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kb_mcp_audit (
    seq BIGSERIAL PRIMARY KEY,
    ts DOUBLE PRECISION NOT NULL,
    call_id VARCHAR NOT NULL,
    client_id VARCHAR NOT NULL,
    scopes VARCHAR NOT NULL,
    transport VARCHAR NOT NULL,
    method VARCHAR NOT NULL,
    target VARCHAR NOT NULL,
    outcome VARCHAR NOT NULL,
    error_code VARCHAR,
    params TEXT NOT NULL,
    result TEXT NOT NULL,
    session_id VARCHAR,
    run_id VARCHAR,
    duration_ms DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_kb_audit_client ON kb_mcp_audit (client_id, seq);
CREATE OR REPLACE FUNCTION kb_mcp_audit_append_only() RETURNS trigger AS $$
    BEGIN RAISE EXCEPTION 'kb_mcp_audit is append-only'; END; $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS kb_mcp_audit_no_change ON kb_mcp_audit;
CREATE TRIGGER kb_mcp_audit_no_change BEFORE UPDATE OR DELETE ON kb_mcp_audit
    FOR EACH ROW EXECUTE FUNCTION kb_mcp_audit_append_only();
"""


def upgrade() -> None:
    connection = op.get_bind()
    connection.exec_driver_sql(TABLES)
    # The first releases stored these two as seconds since 1970.
    for table in ("interview_sessions", "interview_receipts"):
        data_type = connection.exec_driver_sql(
            "SELECT data_type FROM information_schema.columns WHERE table_schema = current_schema() "
            f"AND table_name = '{table}' AND column_name = 'created_at'").scalar()
        if not data_type.startswith("timestamp"):
            connection.exec_driver_sql(
                f"ALTER TABLE {table} ALTER created_at DROP DEFAULT, "
                "ALTER created_at TYPE TIMESTAMPTZ USING to_timestamp(created_at), "
                "ALTER created_at SET DEFAULT CURRENT_TIMESTAMP")


def downgrade() -> None:
    raise NotImplementedError("The initial schema holds all data; drop the database instead.")
