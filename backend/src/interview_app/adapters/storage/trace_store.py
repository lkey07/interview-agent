"""PostgreSQL persistence for user-scoped agent trace logs and token usage stats."""

from __future__ import annotations

import asyncio
import json

from sqlalchemy import text
from sqlalchemy.engine import Engine

from interview_core.telemetry import TraceEvent


class PostgresTraceSink:
    """Persist trace events to PostgreSQL and query per-user token statistics."""

    def __init__(self, engine: Engine) -> None:
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQL is required for trace storage")
        self.engine = engine
        with self.engine.begin() as db:
            db.execute(text("""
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
                )
            """))
            db.execute(text("""
                CREATE INDEX IF NOT EXISTS idx_agent_traces_user_created
                ON agent_traces (user_id, created_at DESC)
            """))

    def _insert_sync(self, event: TraceEvent) -> None:
        with self.engine.begin() as db:
            db.execute(
                text("""
                    INSERT INTO agent_traces (
                        user_id, session_id, run_id, node, name, kind, status,
                        duration_ms, input_tokens, output_tokens, details, error
                    )
                    VALUES (
                        :user_id, :session_id, :run_id, :node, :name, :kind, :status,
                        :duration_ms, :input_tokens, :output_tokens,
                        CAST(:details AS jsonb), :error
                    )
                """),
                {
                    "user_id": event.user_id,
                    "session_id": event.session_id,
                    "run_id": event.run_id,
                    "node": event.node,
                    "name": event.name,
                    "kind": event.kind,
                    "status": event.status,
                    "duration_ms": float(event.duration_ms),
                    "input_tokens": int(event.input_tokens),
                    "output_tokens": int(event.output_tokens),
                    "details": json.dumps(event.details or {}, ensure_ascii=False),
                    "error": event.error,
                },
            )

    async def emit(self, event: TraceEvent) -> None:
        try:
            await asyncio.to_thread(self._insert_sync, event)
        except Exception:
            # Telemetry must never fail user requests.
            pass

    def _usage_sync(self, user_id: str) -> dict[str, int]:
        with self.engine.connect() as db:
            row = db.execute(
                text("""
                    SELECT
                        COALESCE(SUM(CASE WHEN created_at >= date_trunc('day', CURRENT_TIMESTAMP)
                                          THEN input_tokens ELSE 0 END), 0) AS today_in,
                        COALESCE(SUM(CASE WHEN created_at >= date_trunc('day', CURRENT_TIMESTAMP)
                                          THEN output_tokens ELSE 0 END), 0) AS today_out,
                        COALESCE(SUM(CASE WHEN created_at >= date_trunc('day', CURRENT_TIMESTAMP)
                                           AND kind = 'model_call'
                                          THEN 1 ELSE 0 END), 0) AS today_calls,
                        COALESCE(SUM(input_tokens), 0) AS total_in,
                        COALESCE(SUM(output_tokens), 0) AS total_out,
                        COALESCE(SUM(CASE WHEN kind = 'model_call' THEN 1 ELSE 0 END), 0) AS total_calls
                    FROM agent_traces
                    WHERE user_id = :user_id
                """),
                {"user_id": user_id},
            ).first()
            today_in = int(row.today_in) if row else 0
            today_out = int(row.today_out) if row else 0
            total_in = int(row.total_in) if row else 0
            total_out = int(row.total_out) if row else 0
            return {
                "today_input_tokens": today_in,
                "today_output_tokens": today_out,
                "today_total_tokens": today_in + today_out,
                "today_model_calls": int(row.today_calls) if row else 0,
                "total_input_tokens": total_in,
                "total_output_tokens": total_out,
                "total_tokens": total_in + total_out,
                "total_model_calls": int(row.total_calls) if row else 0,
            }

    async def get_user_usage(self, user_id: str) -> dict[str, int]:
        return await asyncio.to_thread(self._usage_sync, user_id)

    def _delete_sync(self, user_id: str) -> int:
        with self.engine.begin() as db:
            res = db.execute(
                text("DELETE FROM agent_traces WHERE user_id = :user_id"),
                {"user_id": user_id},
            )
            return int(res.rowcount or 0)

    async def delete_owner(self, user_id: str) -> int:
        return await asyncio.to_thread(self._delete_sync, user_id)
