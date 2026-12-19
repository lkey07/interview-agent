-- Canonical README text and citations live here. pgvector stores search copies only.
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

CREATE INDEX IF NOT EXISTS github_readme_chunks_source_idx ON github_readme_chunks(source_id);

-- Verify session ownership and configuration through SessionStore before
-- writing or reading this mapping.
CREATE TABLE IF NOT EXISTS github_readme_session_sources (
    owner_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES github_readme_sources(source_id) ON DELETE CASCADE,
    PRIMARY KEY (owner_id, session_id, source_id)
);

CREATE INDEX IF NOT EXISTS github_readme_session_sources_source_idx
    ON github_readme_session_sources(source_id);
