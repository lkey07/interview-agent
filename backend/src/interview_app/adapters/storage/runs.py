"""PostgreSQL storage of the runs on the monitoring page, and the numbers the page shows of them."""

import asyncio
import json
import time

from sqlalchemy import text
from sqlalchemy.engine import Engine

from interview_core.observability import Run

RUNS_PER_PAGE = 20

# A call that was stopped because nobody needed it any more is not a failure.
_FAILED = "step->>'status' IN ('error', 'timeout')"
# The runs of the chosen period with what their model calls used.
_RUNS = f"""
    WITH runs AS (
        SELECT r.*, used.* FROM interview_runs r CROSS JOIN LATERAL (
            SELECT count(*) AS calls, count(*) FILTER (WHERE {_FAILED}) AS failed_calls,
                   COALESCE(sum(CAST(step->>'input_tokens' AS integer)), 0) AS input_tokens,
                   COALESCE(sum(CAST(step->>'output_tokens' AS integer)), 0) AS output_tokens,
                   COALESCE(sum(CAST(step->>'cached_tokens' AS integer)), 0) AS cached_tokens
            FROM jsonb_array_elements(r.steps) step WHERE step->>'kind' = 'model_call'
        ) used
        WHERE r.started_at >= :since
    )
"""
_COUNTS = """
    count(*) AS runs, count(*) FILTER (WHERE status = 'error') AS failed,
    count(*) FILTER (WHERE status = 'blocked') AS blocked,
    CAST(COALESCE(sum(calls), 0) AS bigint) AS calls, CAST(COALESCE(sum(failed_calls), 0) AS bigint) AS failed_calls,
    CAST(COALESCE(sum(input_tokens), 0) AS bigint) AS input_tokens,
    CAST(COALESCE(sum(output_tokens), 0) AS bigint) AS output_tokens,
    CAST(COALESCE(sum(cached_tokens), 0) AS bigint) AS cached_tokens
"""
# Somebody sits in front of the screen during these.
_WAITING = "action IN ('answer', 'live')"


def _times(value: str = "duration_ms", only: str = "status IN ('success', 'error')") -> str:
    """The time that half of the cases stay under, and the one that 95 of 100 do."""
    return ", ".join(f"percentile_disc({part}) WITHIN GROUP (ORDER BY {value}) FILTER (WHERE {only}) AS {name}"
                     for part, name in ((0.5, "p50_ms"), (0.95, "p95_ms")))


_WAITING_TIMES = _times(only=f"{_WAITING} AND status IN ('success', 'error')")
_SHOWN = {"all": "TRUE", "problems": "(status = 'error' OR failed_calls > 0)", "blocked": "status = 'blocked'"}


def columns(days: int, offset_min: int, now: float) -> tuple[float, int, int]:
    """Start, length in seconds and number of the columns of the charts: the last 24 hours, or whole days of a
    viewer whose clock is ``offset_min`` ahead of UTC."""
    size, count = (3600, 24) if days == 1 else (86400, days)
    local = now + offset_min * 60
    return local - local % size - (count - 1) * size - offset_min * 60, size, count


class RunStore:
    def __init__(self, engine: Engine):
        self.engine = engine

    async def save(self, owner_id: str, session_id: str, run: Run) -> None:
        await asyncio.to_thread(self._save, owner_id, session_id, run)

    def _save(self, owner_id: str, session_id: str, run: Run) -> None:
        with self.engine.begin() as db:
            # The coach may work on an interview that is deleted by now.
            db.execute(text("""
                INSERT INTO interview_runs
                    (owner_id, session_id, action, status, error, started_at, duration_ms, blocked, steps)
                VALUES (:owner_id, (SELECT id FROM interview_sessions WHERE id = :session_id AND owner_id = :owner_id),
                        :action, :status, :error, :started_at, :duration_ms, CAST(:blocked AS jsonb), CAST(:steps AS jsonb))
            """), {"owner_id": owner_id, "session_id": session_id, "action": run.action, "status": run.status,
                   "error": run.error, "started_at": run.started_at, "duration_ms": run.duration_ms,
                   "blocked": json.dumps(run.blocked) if run.blocked else None, "steps": json.dumps(run.steps)})

    async def overview(self, days: int, offset_min: int) -> dict:
        return await asyncio.to_thread(self._overview, days, offset_min)

    def _overview(self, days: int, offset_min: int) -> dict:
        now = time.time()
        since, size, count = columns(days, offset_min, now)
        with self.engine.connect() as db:
            def rows(sql: str) -> list[dict]:
                return [dict(row) for row in db.execute(text(sql), {"since": since, "size": size}).mappings()]

            totals, = rows(f"{_RUNS} SELECT {_COUNTS}, {_WAITING_TIMES} FROM runs")
            by_column = {row.pop("position"): row for row in rows(f"""
                {_RUNS} SELECT CAST(floor((started_at - :since) / :size) AS integer) AS position,
                    {_COUNTS}, {_WAITING_TIMES} FROM runs GROUP BY position
            """)}
            actions = rows(f"{_RUNS} SELECT action, {_COUNTS}, {_times()} FROM runs GROUP BY action ORDER BY 2 DESC, 1")
            models = rows(f"""
                SELECT step->>'model' AS model, count(*) AS calls, count(*) FILTER (WHERE {_FAILED}) AS failed,
                       {_times("CAST(step->>'ms' AS integer)", "step->>'status' = 'ok'")},
                       CAST(COALESCE(sum(CAST(step->>'input_tokens' AS integer)), 0) AS bigint) AS input_tokens,
                       CAST(COALESCE(sum(CAST(step->>'output_tokens' AS integer)), 0) AS bigint) AS output_tokens
                FROM interview_runs r CROSS JOIN LATERAL jsonb_array_elements(r.steps) step
                WHERE r.started_at >= :since AND step->>'kind' = 'model_call' AND step->>'model' IS NOT NULL
                GROUP BY 1 ORDER BY 2 DESC, 1
            """)
            # Why calls failed, and outputs that did not fit although the call itself went well.
            reasons = rows(f"""
                SELECT step->>'model' AS model, COALESCE(step->>'reason', lower(step->>'error')) AS reason, count(*) AS times
                FROM interview_runs r CROSS JOIN LATERAL jsonb_array_elements(r.steps) step
                WHERE r.started_at >= :since AND {_FAILED} AND step->>'model' IS NOT NULL
                GROUP BY 1, 2 ORDER BY 3 DESC, 2
            """)
        nothing = {**dict.fromkeys(("runs", "failed", "blocked"), 0), "p50_ms": None, "p95_ms": None}
        return {
            "updated_at": now, "column_seconds": size, "totals": totals,
            "columns": [{"start": since + position * size, **{key: by_column.get(position, nothing)[key] for key in nothing}}
                        for position in range(count)],
            "actions": actions,
            "models": [{**model, "reasons": {item["reason"]: item["times"] for item in reasons
                                             if item["model"] == model["model"]}} for model in models],
        }

    async def page(self, days: int, offset_min: int, *, show: str, action: str | None, session_id: str | None,
                   page: int) -> dict:
        return await asyncio.to_thread(self._page, days, offset_min, show, action, session_id, page)

    def _page(self, days, offset_min, show, action, session_id, page) -> dict:
        values = {"since": columns(days, offset_min, time.time())[0], "action": action, "session_id": session_id,
                  "limit": RUNS_PER_PAGE, "skip": (page - 1) * RUNS_PER_PAGE}
        with self.engine.connect() as db:
            rows = db.execute(text(f"""
                {_RUNS} SELECT id, session_id, action, status, error, started_at, duration_ms, calls, failed_calls,
                    input_tokens, output_tokens, count(*) OVER () AS total
                FROM runs WHERE {_SHOWN[show]} AND (CAST(:action AS text) IS NULL OR action = :action)
                    AND (CAST(:session_id AS text) IS NULL OR session_id = :session_id)
                ORDER BY started_at DESC, id DESC LIMIT :limit OFFSET :skip
            """), values).mappings().all()
        return {"total": rows[0]["total"] if rows else 0, "per_page": RUNS_PER_PAGE,
                "runs": [{key: value for key, value in row.items() if key != "total"} for row in rows]}

    async def get(self, run_id: int) -> dict | None:
        return await asyncio.to_thread(self._get, run_id)

    def _get(self, run_id: int) -> dict | None:
        with self.engine.connect() as db:
            row = db.execute(text("""
                SELECT id, session_id, action, status, error, started_at, duration_ms, blocked, steps
                FROM interview_runs WHERE id = :id
            """), {"id": run_id}).mappings().first()
        return dict(row) if row else None
