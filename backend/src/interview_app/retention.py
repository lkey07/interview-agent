"""Remove personal data the app no longer needs. Runs once a day inside the backend.

Long-term memory has its own expiry chosen by the candidate (PostgresMemoryStore.purge_expired).
Accounts, the question bank and the append-only MCP audit log are never touched here.
"""

import asyncio

from sqlalchemy import text
from sqlalchemy.engine import Engine

from interview_app.utils.logging_config import get_logger

logger = get_logger(__name__)

# Shown to candidates in frontend/src/lib/data-notice.ts: change both together.
SESSION_DAYS = 90
TRACE_DAYS = 30
CHECK_INTERVAL_S = 24 * 60 * 60

# Coding submissions and run observations go with their session (ON DELETE CASCADE). Uploaded
# documents go once no session uses them; one day leaves time to start a session after an upload.
_USED_BY_A_SESSION = """
    SELECT 1 FROM interview_sessions s
    WHERE s.owner_id = {owner} AND {document} IN (s.state->'config'->>'cv_id', s.state->'config'->>'jd_id')
"""
_STEPS = {
    "sessions": "DELETE FROM interview_sessions WHERE created_at < now() - make_interval(days => :session_days)",
    "receipts": """
        DELETE FROM interview_receipts r
        WHERE r.created_at < now() - make_interval(days => :session_days)
           OR (r.session_scope <> '' AND NOT EXISTS (SELECT 1 FROM interview_sessions s WHERE s.id = r.session_scope))
    """,
    "document passages": f"""
        DELETE FROM langchain_pg_embedding e
        WHERE e.cmetadata->>'owner_id' IS NOT NULL
          AND e.cmetadata->>'document_type' IN ('cv', 'jd', 'readme')
          AND COALESCE(CAST(e.cmetadata->>'ingested_at' AS double precision), 0)
              < extract(epoch FROM now() - interval '1 day')
          AND NOT EXISTS ({_USED_BY_A_SESSION.format(
              owner="e.cmetadata->>'owner_id'",
              document="COALESCE(e.cmetadata->>'cv_id', e.cmetadata->>'source_id')")})
    """,
    "README copies": f"""
        DELETE FROM github_readme_sources g
        WHERE g.created_at < now() - interval '1 day'
          AND NOT EXISTS ({_USED_BY_A_SESSION.format(owner="g.owner_id", document="g.cv_id")})
    """,
    "usage": "DELETE FROM ai_usage WHERE created_at < now() - interval '1 day'",
    "agent traces": "DELETE FROM agent_traces WHERE created_at < now() - make_interval(days => :trace_days)",
    "turn traces": """
        DELETE FROM interview_trace_events
        WHERE created_at < extract(epoch FROM now() - make_interval(days => :trace_days))
    """,
}


def remove_expired(engine: Engine) -> dict[str, int]:
    """Delete what has expired; returns the number of rows per kind."""
    days = {"session_days": SESSION_DAYS, "trace_days": TRACE_DAYS}
    with engine.begin() as db:
        return {name: db.execute(text(statement), days).rowcount for name, statement in _STEPS.items()}


async def run_daily(engine: Engine) -> None:
    while True:
        try:
            removed = {name: count for name, count in (await asyncio.to_thread(remove_expired, engine)).items() if count}
            if removed:
                logger.info("Removed expired data: %s", removed)
        except Exception:
            logger.warning("Could not remove expired data; trying again tomorrow", exc_info=True)
        await asyncio.sleep(CHECK_INTERVAL_S)
