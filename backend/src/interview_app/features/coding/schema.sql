CREATE TABLE IF NOT EXISTS coding_submissions (
    id uuid PRIMARY KEY,
    session_id text NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
    problem_id text NOT NULL,
    version integer NOT NULL,
    mode text NOT NULL CHECK (mode IN ('run','submit')),
    source text,
    custom_cases jsonb,
    result jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE coding_submissions ADD COLUMN IF NOT EXISTS custom_cases jsonb;
CREATE INDEX IF NOT EXISTS coding_session_history ON coding_submissions(session_id, created_at DESC);
CREATE INDEX IF NOT EXISTS coding_pending ON coding_submissions(created_at) WHERE result IS NULL;
ALTER TABLE coding_submissions ADD COLUMN IF NOT EXISTS review jsonb;
-- Rows created before the single-submission policy keep their historical scores.
ALTER TABLE coding_submissions ADD COLUMN IF NOT EXISTS official boolean NOT NULL DEFAULT false;
CREATE UNIQUE INDEX IF NOT EXISTS coding_one_official
    ON coding_submissions(session_id, version, problem_id) WHERE official;
