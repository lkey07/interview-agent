"""PostgreSQL session state and idempotency receipts for the interview API."""

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from interview_app.utils.logging_config import get_logger
from interview_core.contracts import CommandResult, Question, SessionState
from interview_core.errors import CoreError

logger = get_logger(__name__)

# A new interview brings other questions than this many before it.
REMEMBERED_INTERVIEWS = 10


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
                saved = db.execute(text("""
                    INSERT INTO interview_sessions (id, owner_id, state)
                    VALUES (:id, :owner_id, CAST(:state AS jsonb))
                    ON CONFLICT DO NOTHING
                """), values)
            else:
                # Another server process may have changed the session since it was read.
                saved = db.execute(text("""
                    UPDATE interview_sessions SET state = CAST(:state AS jsonb)
                    WHERE id = :id AND owner_id = :owner_id
                      AND COALESCE(CAST(state->>'revision' AS integer), 0) = :base_revision
                """), {**values, "base_revision": self.base_revision})
            receipt = db.execute(text("""
                INSERT INTO interview_receipts (owner_id, session_scope, action, key, fingerprint, result)
                VALUES (:owner_id, :session_scope, :action, :key, :fingerprint, CAST(:result AS jsonb))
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

    async def asked_questions(self, owner_id: str, kind: str) -> list[Question]:
        """What the candidate was asked in the last interviews of this kind, also in unfinished ones; the
        latest interview first."""
        return await asyncio.to_thread(self._asked_questions, owner_id, kind)

    def _asked_questions(self, owner_id: str, kind: str) -> list[Question]:
        with self.engine.connect() as db:
            rows = db.execute(text("""
                SELECT state->'scenario'->'sections', state->'transcript' FROM interview_sessions
                WHERE owner_id = :owner_id AND COALESCE(state->'config'->>'kind', 'technical') = :kind
                    AND jsonb_array_length(state->'transcript') > 0
                ORDER BY created_at DESC LIMIT :interviews
            """), {"owner_id": owner_id, "kind": kind, "interviews": REMEMBERED_INTERVIEWS}).all()
        questions = []
        for sections, transcript in rows:
            asked = {turn["question_id"] for turn in transcript if turn["role"] == "assistant"}
            questions += [Question.model_validate(question) for section in sections or []
                          for question in section["questions"] if question["question_id"] in asked]
        return questions

    def _list_owned_sync(self, owner_id: str, limit: int) -> list[dict]:
        with self.engine.connect() as db:
            rows = db.execute(text("""
                SELECT id, state, created_at FROM interview_sessions
                WHERE owner_id = :owner_id
                ORDER BY created_at DESC
                LIMIT :limit
            """), {"owner_id": owner_id, "limit": limit}).all()
        items: list[dict] = []
        for session_id, raw_state, raw_created in rows:
            try:
                state = SessionState.model_validate(raw_state)
            except ValidationError as exc:
                # The list still opens. The log names no content: the state holds the candidate's words.
                logger.error("Left session %s out of the list: %d unreadable fields", session_id, exc.error_count())
                continue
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
                "mode": state.config.mode,
                "kind": state.config.kind,
                # Lets a new session use the same documents again.
                "cv_id": state.config.cv_id,
                "jd_id": state.config.jd_id,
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
