"""PostgreSQL session state and idempotency receipts for the interview API."""

import asyncio
import json
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from interview_core.contracts import CommandResult, SessionState
from interview_core.errors import CoreError
from interview_core.observability import RunAction, RunAttempt


@dataclass
class PostgresOperation:
    """One change to a session. The AI work between opening and ``commit`` holds no connection."""

    store: "PostgresSessionStore"
    owner_id: str
    session_scope: str
    action: str
    key: str
    fingerprint: str
    state: SessionState | None
    base_revision: int
    cached_result: CommandResult | None = None
    operation_id: str = field(default_factory=lambda: str(uuid4()))

    async def commit(self, state: SessionState, result: CommandResult) -> None:
        await asyncio.to_thread(self._commit, state, result)

    def _commit(self, state: SessionState, result: CommandResult) -> None:
        values = {"id": state.session_id, "owner_id": self.owner_id, "state": state.model_dump_json()}
        with self.store.engine.begin() as db:
            if self.state is None:
                saved = db.execute(text(f"""
                    INSERT INTO interview_sessions (id, owner_id, state, created_at)
                    VALUES (:id, :owner_id, CAST(:state AS jsonb), {self.store.session_now_sql})
                    ON CONFLICT DO NOTHING
                """), values)
            else:
                # Another server process may have changed the session since it was read.
                saved = db.execute(text("""
                    UPDATE interview_sessions SET state = CAST(:state AS jsonb)
                    WHERE id = :id AND owner_id = :owner_id
                      AND COALESCE(CAST(state->>'revision' AS integer), 0) = :base_revision
                """), {**values, "base_revision": self.base_revision})
            receipt = db.execute(text(f"""
                INSERT INTO interview_receipts
                    (owner_id, session_scope, action, key, fingerprint, result, created_at)
                VALUES (:owner_id, :session_scope, :action, :key,
                        :fingerprint, CAST(:result AS jsonb), {self.store.receipt_now_sql})
                ON CONFLICT DO NOTHING
            """), {
                "owner_id": self.owner_id, "session_scope": self.session_scope,
                "action": self.action, "key": self.key,
                "fingerprint": self.fingerprint, "result": result.model_dump_json(),
            })
            if saved.rowcount != 1 or receipt.rowcount != 1:
                raise CoreError("REVISION_CONFLICT", status=409)  # Rolls back both statements.


class PostgresSessionStore:
    """Implements the core SessionStore using the same engine as pgvector."""

    def __init__(self, engine: Engine):
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQL is required for session storage")
        self.engine = engine
        # (owner, session) -> its lock and how many requests use or wait for it.
        self._locks: dict[tuple[str, str], tuple[asyncio.Lock, int]] = {}
        with self.engine.begin() as db:
            db.execute(text("""
                CREATE TABLE IF NOT EXISTS interview_sessions (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    state JSONB NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """))
            db.execute(text("""
                CREATE TABLE IF NOT EXISTS interview_receipts (
                    owner_id TEXT NOT NULL,
                    session_scope TEXT NOT NULL,
                    action TEXT NOT NULL,
                    key TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,
                    result JSONB NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (owner_id, session_scope, action, key)
                )
            """))
            db.execute(text("""
                CREATE TABLE IF NOT EXISTS interview_run_observations (
                    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    session_id TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
                    run_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    started_at DOUBLE PRECISION NOT NULL,
                    observation JSONB NOT NULL
                )
            """))
            db.execute(text("""
                CREATE INDEX IF NOT EXISTS interview_run_observations_run
                ON interview_run_observations (run_id, started_at)
            """))
            db.execute(text("""
                CREATE INDEX IF NOT EXISTS interview_run_observations_started
                ON interview_run_observations (started_at)
            """))
            db.execute(text("""
                CREATE INDEX IF NOT EXISTS interview_run_observations_session_prepare
                ON interview_run_observations (session_id, started_at DESC) WHERE action = 'prepare'
            """))
            db.execute(text("""
                CREATE TABLE IF NOT EXISTS interview_model_usage_checks (
                    observation_id BIGINT NOT NULL REFERENCES interview_run_observations(id) ON DELETE CASCADE,
                    generation_id TEXT NOT NULL,
                    next_check TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'pending',
                    result JSONB,
                    PRIMARY KEY (observation_id, generation_id)
                )
            """))
            db.execute(text("""
                CREATE INDEX IF NOT EXISTS interview_model_usage_checks_due
                ON interview_model_usage_checks (next_check) WHERE status = 'pending'
            """))
            db.execute(text("""
                ALTER TABLE interview_receipts
                ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ
                NOT NULL DEFAULT CURRENT_TIMESTAMP
            """))
            types = {row[0]: row[1] for row in db.execute(text("""
                SELECT table_name, data_type
                FROM information_schema.columns
                WHERE table_name IN ('interview_sessions', 'interview_receipts')
                  AND table_schema = current_schema()
                  AND column_name = 'created_at'
            """)).all()}
            self.session_is_timestamp = types['interview_sessions'].startswith('timestamp')
            self.receipt_is_timestamp = types['interview_receipts'].startswith('timestamp')
            self.session_now_sql = (
                'CURRENT_TIMESTAMP' if self.session_is_timestamp
                else 'EXTRACT(EPOCH FROM CURRENT_TIMESTAMP)'
            )
            self.receipt_now_sql = (
                'CURRENT_TIMESTAMP' if self.receipt_is_timestamp
                else 'EXTRACT(EPOCH FROM CURRENT_TIMESTAMP)'
            )
            cutoff = time.time() - 90 * 86400
            session_cutoff = 'to_timestamp(:cutoff)' if self.session_is_timestamp else ':cutoff'
            receipt_cutoff = 'to_timestamp(:cutoff)' if self.receipt_is_timestamp else ':cutoff'
            db.execute(text(f"DELETE FROM interview_sessions WHERE created_at < {session_cutoff}"),
                       {"cutoff": cutoff})
            db.execute(text(f"DELETE FROM interview_receipts WHERE created_at < {receipt_cutoff}"),
                       {"cutoff": cutoff})
            db.execute(text("""
                DELETE FROM interview_receipts
                WHERE session_scope <> ''
                  AND session_scope NOT IN (SELECT id FROM interview_sessions)
            """))

    @staticmethod
    def _get_owned(db: Connection, session_id: str, owner_id: str) -> SessionState:
        row = db.execute(text("""
            SELECT state FROM interview_sessions
            WHERE id = :session_id AND owner_id = :owner_id
        """), {"session_id": session_id, "owner_id": owner_id}).first()
        if row is None:
            raise CoreError("SESSION_NOT_FOUND", status=404)
        return SessionState.model_validate(row[0])

    def _read_owned(self, session_id: str, owner_id: str) -> SessionState:
        with self.engine.connect() as db:
            return self._get_owned(db, session_id, owner_id)

    async def get_owned(self, session_id: str, owner_id: str) -> SessionState:
        return await asyncio.to_thread(self._read_owned, session_id, owner_id)

    async def save_observability_run(self, owner_id: str, session_id: str, attempt: RunAttempt) -> None:
        await asyncio.to_thread(self._save_observability_run, owner_id, session_id, attempt)

    def _save_observability_run(self, owner_id: str, session_id: str, attempt: RunAttempt) -> None:
        generations = sorted({
            call.generation_id for call in attempt.model_call_records or []
            if call.reconciliation == 'pending' and call.generation_id
        })
        with self.engine.begin() as db:
            db.execute(text("""
                WITH observation AS (
                    INSERT INTO interview_run_observations
                        (session_id, run_id, action, started_at, observation)
                    SELECT id, :run_id, :action, :started_at, CAST(:observation AS jsonb)
                    FROM interview_sessions WHERE id = :session_id AND owner_id = :owner_id
                    RETURNING id
                )
                INSERT INTO interview_model_usage_checks (observation_id, generation_id)
                SELECT observation.id, generation.id
                FROM observation CROSS JOIN jsonb_array_elements_text(CAST(:generations AS jsonb)) generation(id)
            """), {
                "session_id": session_id, "owner_id": owner_id, "run_id": attempt.run_id,
                "action": attempt.action, "started_at": attempt.started_at,
                "observation": attempt.model_dump_json(),
                "generations": json.dumps(generations),
            })

    def claim_model_usage_checks(self) -> list[dict]:
        with self.engine.begin() as db:
            items = db.execute(text("""
                WITH due AS (
                    SELECT observation_id, generation_id FROM interview_model_usage_checks
                    WHERE status = 'pending' AND next_check <= now()
                    ORDER BY next_check, observation_id, generation_id
                    LIMIT 4 FOR UPDATE SKIP LOCKED
                )
                UPDATE interview_model_usage_checks job
                SET next_check = now() + interval '60 seconds', attempts = attempts + 1
                FROM due
                WHERE job.observation_id = due.observation_id AND job.generation_id = due.generation_id
                RETURNING job.observation_id, job.generation_id, job.attempts
            """)).mappings()
            return [dict(item) for item in items]

    def finish_model_usage_check(self, job: dict, usage: dict | None, retry: bool) -> None:
        with self.engine.begin() as db:
            db.execute(text("""
                UPDATE interview_model_usage_checks
                SET status = :status, result = CAST(:result AS jsonb),
                    next_check = now() + make_interval(secs => :delay)
                WHERE observation_id = :observation_id AND generation_id = :generation_id
                    AND status = 'pending' AND attempts = :attempts
            """), {
                **job, 'status': 'confirmed' if usage is not None else 'pending' if retry else 'unavailable',
                'result': json.dumps(usage), 'delay': min(900, 15 * 2 ** min(job['attempts'], 6)),
            })

    @staticmethod
    def _hydrate_attempt(observation: dict, usage: dict | None) -> RunAttempt:
        attempt = RunAttempt.model_validate(observation)
        if usage and attempt.model_call_records:
            for call in attempt.model_call_records:
                if call.reconciliation != 'pending' or call.generation_id not in usage:
                    continue
                update = usage[call.generation_id]
                call.reconciliation = update['reconciliation']
                if call.reconciliation == 'confirmed':
                    if call.input_tokens is None or call.estimated_input:
                        call.input_tokens = update['usage']['input_tokens']
                        call.estimated_input = False
                    if call.output_tokens is None or call.estimated_output:
                        call.output_tokens = update['usage']['output_tokens']
                        call.estimated_output = False
        return attempt

    def read_observability_runs(
        self,
        since: float,
        action: RunAction | None,
        *,
        owner_id: str | None = None,
        session_id: str | None = None,
    ) -> tuple[dict[str, list[RunAttempt]], list[dict]]:
        with self.engine.connect() as db:
            rows = db.execute(text("""
                SELECT o.run_id, o.observation, usage.results
                FROM interview_run_observations o
                JOIN interview_sessions s ON s.id = o.session_id
                LEFT JOIN LATERAL (
                    SELECT jsonb_object_agg(generation_id, jsonb_build_object(
                        'reconciliation', status, 'usage', result
                    )) AS results
                    FROM interview_model_usage_checks WHERE observation_id = o.id AND status <> 'pending'
                ) usage ON TRUE
                WHERE o.started_at >= :since
                    AND (CAST(:action AS text) IS NULL OR o.action = :action)
                    AND (CAST(:owner_id AS text) IS NULL OR s.owner_id = :owner_id)
                    AND (CAST(:session_id AS text) IS NULL OR o.session_id = :session_id)
                    AND NOT EXISTS (
                        SELECT 1 FROM interview_run_observations previous
                        WHERE previous.run_id = o.run_id AND previous.started_at < :since
                    )
                ORDER BY o.started_at, o.id
            """), {"since": since, "action": action, "owner_id": owner_id, "session_id": session_id})
            groups: dict[str, list[RunAttempt]] = {}
            for run_id, observation, usage in rows:
                groups.setdefault(run_id, []).append(self._hydrate_attempt(observation, usage))
            created_ts = 'EXTRACT(EPOCH FROM s.created_at)' if self.session_is_timestamp else 's.created_at'
            approvals = db.execute(text(f"""
                SELECT s.state->'config'->>'role' AS role, s.state->'config'->>'level' AS level,
                       CAST({created_ts} AS double precision) AS created_at, prepared.ready_at
                FROM interview_sessions s
                LEFT JOIN LATERAL (
                    SELECT CAST(o.observation->>'ended_at' AS double precision) AS ready_at
                    FROM interview_run_observations o
                    WHERE o.session_id = s.id AND o.action = 'prepare'
                        AND o.observation->>'status' = 'success'
                    ORDER BY o.started_at DESC, o.id DESC LIMIT 1
                ) prepared ON TRUE
                WHERE s.state->>'status' = 'READY'
                    AND s.state->'scenario' IS NOT NULL AND s.state->'scenario' <> 'null'::jsonb
                    AND (CAST(:owner_id AS text) IS NULL OR s.owner_id = :owner_id)
                    AND (CAST(:session_id AS text) IS NULL OR s.id = :session_id)
                ORDER BY COALESCE(prepared.ready_at, {created_ts}), s.id
            """), {"owner_id": owner_id, "session_id": session_id}).mappings()
            approval_entries = [dict(row) for row in approvals]
        return groups, approval_entries

    def read_observability_hierarchy(
        self, since: float, *, owner_id: str | None = None,
    ) -> tuple[list[dict], dict[str, dict[str, list[RunAttempt]]]]:
        """Read sessions (joined with auth_users if present) and their runs in the time window."""
        created_ts = 'EXTRACT(EPOCH FROM s.created_at)' if self.session_is_timestamp else 's.created_at'
        with self.engine.connect() as db:
            has_auth_users = bool(db.execute(text("SELECT to_regclass('auth_users')")).scalar())
            user_select = "u.email AS owner_email, u.is_verified AS owner_verified" if has_auth_users else (
                "CAST(NULL AS text) AS owner_email, CAST(NULL AS boolean) AS owner_verified"
            )
            user_join = "LEFT JOIN auth_users u ON u.id = s.owner_id" if has_auth_users else ""
            session_rows = db.execute(text(f"""
                SELECT
                    s.id AS session_id,
                    s.owner_id AS owner_id,
                    {user_select},
                    s.state->'config'->>'role' AS role,
                    s.state->'config'->>'level' AS level,
                    CAST(NULLIF(s.state->'config'->>'duration_min', '') AS integer) AS duration_min,
                    s.state->'config'->>'language' AS language,
                    s.state->>'status' AS session_status,
                    (
                        s.state->>'status' = 'READY'
                        AND s.state->'scenario' IS NOT NULL
                        AND s.state->'scenario' <> 'null'::jsonb
                    ) AS awaiting_approval,
                    CAST({created_ts} AS double precision) AS created_at,
                    prepared.ready_at AS ready_at
                FROM interview_sessions s
                {user_join}
                LEFT JOIN LATERAL (
                    SELECT CAST(o.observation->>'ended_at' AS double precision) AS ready_at
                    FROM interview_run_observations o
                    WHERE o.session_id = s.id AND o.action = 'prepare'
                        AND o.observation->>'status' = 'success'
                    ORDER BY o.started_at DESC, o.id DESC LIMIT 1
                ) prepared ON TRUE
                WHERE (CAST(:owner_id AS text) IS NULL OR s.owner_id = :owner_id)
                    AND (
                        CAST({created_ts} AS double precision) >= :since
                        OR EXISTS (
                            SELECT 1 FROM interview_run_observations o
                            WHERE o.session_id = s.id AND o.started_at >= :since
                        )
                        OR (
                            s.state->>'status' = 'READY'
                            AND s.state->'scenario' IS NOT NULL
                            AND s.state->'scenario' <> 'null'::jsonb
                        )
                    )
                ORDER BY CAST({created_ts} AS double precision) DESC, s.id
            """), {"since": since, "owner_id": owner_id}).mappings()
            sessions = [dict(row) for row in session_rows]

            run_rows = db.execute(text("""
                SELECT o.session_id, o.run_id, o.observation, usage.results
                FROM interview_run_observations o
                JOIN interview_sessions s ON s.id = o.session_id
                LEFT JOIN LATERAL (
                    SELECT jsonb_object_agg(generation_id, jsonb_build_object(
                        'reconciliation', status, 'usage', result
                    )) AS results
                    FROM interview_model_usage_checks WHERE observation_id = o.id AND status <> 'pending'
                ) usage ON TRUE
                WHERE o.started_at >= :since
                    AND (CAST(:owner_id AS text) IS NULL OR s.owner_id = :owner_id)
                    AND NOT EXISTS (
                        SELECT 1 FROM interview_run_observations previous
                        WHERE previous.run_id = o.run_id AND previous.started_at < :since
                    )
                ORDER BY o.started_at, o.id
            """), {"since": since, "owner_id": owner_id})
            runs_by_session: dict[str, dict[str, list[RunAttempt]]] = {}
            for sid, run_id, observation, usage in run_rows:
                runs_by_session.setdefault(sid, {}).setdefault(run_id, []).append(
                    self._hydrate_attempt(observation, usage)
                )

        return sessions, runs_by_session

    def read_observability_session_detail(
        self, session_id: str,
    ) -> tuple[dict, dict[str, list[RunAttempt]], dict[str, list[dict]]] | None:
        """Read complete session metadata, all runs, and turn trace spans for one session."""
        created_ts = 'EXTRACT(EPOCH FROM s.created_at)' if self.session_is_timestamp else 's.created_at'
        with self.engine.connect() as db:
            has_auth_users = bool(db.execute(text("SELECT to_regclass('auth_users')")).scalar())
            user_select = "u.email AS owner_email, u.is_verified AS owner_verified" if has_auth_users else (
                "CAST(NULL AS text) AS owner_email, CAST(NULL AS boolean) AS owner_verified"
            )
            user_join = "LEFT JOIN auth_users u ON u.id = s.owner_id" if has_auth_users else ""
            row = db.execute(text(f"""
                SELECT
                    s.id AS session_id,
                    s.owner_id AS owner_id,
                    {user_select},
                    s.state->'config'->>'role' AS role,
                    s.state->'config'->>'level' AS level,
                    CAST(NULLIF(s.state->'config'->>'duration_min', '') AS integer) AS duration_min,
                    s.state->'config'->>'language' AS language,
                    s.state->>'status' AS session_status,
                    (
                        s.state->>'status' = 'READY'
                        AND s.state->'scenario' IS NOT NULL
                        AND s.state->'scenario' <> 'null'::jsonb
                    ) AS awaiting_approval,
                    CAST({created_ts} AS double precision) AS created_at,
                    prepared.ready_at AS ready_at,
                    s.state AS _state
                FROM interview_sessions s
                {user_join}
                LEFT JOIN LATERAL (
                    SELECT CAST(o.observation->>'ended_at' AS double precision) AS ready_at
                    FROM interview_run_observations o
                    WHERE o.session_id = s.id AND o.action = 'prepare'
                        AND o.observation->>'status' = 'success'
                    ORDER BY o.started_at DESC, o.id DESC LIMIT 1
                ) prepared ON TRUE
                WHERE s.id = :session_id
            """), {"session_id": session_id}).mappings().first()
            if row is None:
                return None
            session_meta = dict(row)

            run_rows = db.execute(text("""
                SELECT o.run_id, o.observation, usage.results
                FROM interview_run_observations o
                LEFT JOIN LATERAL (
                    SELECT jsonb_object_agg(generation_id, jsonb_build_object(
                        'reconciliation', status, 'usage', result
                    )) AS results
                    FROM interview_model_usage_checks WHERE observation_id = o.id AND status <> 'pending'
                ) usage ON TRUE
                WHERE o.session_id = :session_id
                ORDER BY o.started_at, o.id
            """), {"session_id": session_id})
            groups: dict[str, list[RunAttempt]] = {}
            for run_id, observation, usage in run_rows:
                groups.setdefault(run_id, []).append(self._hydrate_attempt(observation, usage))

            spans_by_run: dict[str, list[dict]] = {}
            has_trace_events = bool(db.execute(text("SELECT to_regclass('interview_trace_events')")).scalar())
            if has_trace_events:
                span_rows = db.execute(text("""
                    SELECT run_id, span_id, parent_id, operation_id, turn_id, name, type, status,
                           duration_ms, attempt, error_code, timestamp
                    FROM interview_trace_events
                    WHERE session_id = :session_id AND status <> 'running'
                    ORDER BY seq ASC
                """), {"session_id": session_id}).mappings()
                for srow in span_rows:
                    spans_by_run.setdefault(srow['run_id'], []).append(dict(srow))

        return session_meta, groups, spans_by_run

    def _list_owned_sync(self, owner_id: str, limit: int) -> list[dict]:
        with self.engine.connect() as db:
            rows = db.execute(text("""
                SELECT state, created_at FROM interview_sessions
                WHERE owner_id = :owner_id
                ORDER BY created_at DESC
                LIMIT :limit
            """), {"owner_id": owner_id, "limit": limit}).all()
        items: list[dict] = []
        for raw_state, raw_created in rows:
            state = SessionState.model_validate(raw_state)
            if isinstance(raw_created, (int, float)):
                created_iso = datetime.fromtimestamp(float(raw_created), tz=UTC).isoformat()
            elif hasattr(raw_created, "isoformat"):
                created_iso = raw_created.isoformat()
            else:
                created_iso = str(raw_created)
            average_score = (
                state.report.conclusion.average_score
                if state.report and state.report.conclusion
                else None
            )
            items.append({
                "session_id": state.session_id,
                "status": state.status,
                "role": state.config.role,
                "level": state.config.level,
                "language": state.config.language,
                "duration_min": state.config.duration_min,
                "created_at": created_iso,
                "average_score": average_score,
            })
        return items

    async def list_owned(self, owner_id: str, limit: int = 20) -> list[dict]:
        return await asyncio.to_thread(self._list_owned_sync, owner_id, limit)

    def _assert_owned_sync(self, session_id: str, owner_id: str) -> None:
        with self.engine.connect() as db:
            row = db.execute(text(
                "SELECT 1 FROM interview_sessions WHERE id = :session_id AND owner_id = :owner_id"
            ), {"session_id": session_id, "owner_id": owner_id}).first()
        if row is None:
            raise CoreError("SESSION_NOT_FOUND", status=404)

    async def assert_owned(self, session_id: str, owner_id: str) -> None:
        """Ownership check without loading the (large) session state."""
        # Off the event loop: the turn trace asks this several times a second while a turn runs.
        await asyncio.to_thread(self._assert_owned_sync, session_id, owner_id)

    def delete_owner(self, owner_id: str) -> None:
        with self.engine.begin() as db:
            db.execute(text("DELETE FROM interview_receipts WHERE owner_id = :owner_id"),
                       {"owner_id": owner_id})
            db.execute(text("DELETE FROM interview_sessions WHERE owner_id = :owner_id"),
                       {"owner_id": owner_id})

    @asynccontextmanager
    async def _exclusive(self, owner_id: str, scope: str):
        """One operation at a time per session; other sessions are not affected."""
        key = (owner_id, scope)
        lock, users = self._locks.get(key) or (asyncio.Lock(), 0)
        self._locks[key] = (lock, users + 1)
        try:
            async with lock:
                yield
        finally:
            lock, users = self._locks.pop(key)
            if users > 1:
                self._locks[key] = (lock, users - 1)

    def _open(self, owner_id: str, session_id: str | None, action: str, key: str, fingerprint: str,
              expected_revision: int | None) -> PostgresOperation:
        scope = session_id or ""
        with self.engine.connect() as db:
            receipt = db.execute(text("""
                SELECT fingerprint, result FROM interview_receipts
                WHERE owner_id = :owner_id AND session_scope = :scope
                  AND action = :action AND key = :key
            """), {"owner_id": owner_id, "scope": scope, "action": action, "key": key}).first()
            if receipt is not None:
                if receipt[0] != fingerprint:
                    raise CoreError("IDEMPOTENCY_CONFLICT", status=409)
                return PostgresOperation(self, owner_id, scope, action, key, fingerprint, None, 0,
                                         cached_result=CommandResult.model_validate(receipt[1]))
            state = self._get_owned(db, session_id, owner_id) if session_id else None
        revision = state.revision if state else 0
        if expected_revision is not None and revision != expected_revision:
            raise CoreError("REVISION_CONFLICT", status=409)
        return PostgresOperation(self, owner_id, scope, action, key, fingerprint, state, revision)

    @asynccontextmanager
    async def operation(self, owner_id, session_id, action, key, fingerprint, expected_revision):
        """Read the session, let the caller work on it, and save it with ``commit``.

        Requests for the same session wait for each other inside this process. Across processes the
        revision decides: the second commit gets REVISION_CONFLICT and changes nothing.
        """
        async with self._exclusive(owner_id, session_id or ""):
            yield await asyncio.to_thread(
                self._open, owner_id, session_id, action, key, fingerprint, expected_revision)
