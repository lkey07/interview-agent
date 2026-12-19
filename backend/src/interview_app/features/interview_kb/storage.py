"""Persistence of the ``interview-kb`` server: question submission queue and MCP audit log.

Both tables live in any SQLAlchemy database: PostgreSQL in Docker (shared by the backend and a
stand-alone ``interview-kb`` process), SQLite for a laptop run and for the evals.

* ``kb_question_submissions``: questions proposed through ``submit_question``. They never touch
  the catalog; an administrator approves or rejects them.
* ``kb_approved_questions`` / ``kb_approved_guidance``: questions an administrator approved. The
  question text (interviewer-visible) and its expected signals and follow-up hints (grader
  only) are kept in separate tables, as the catalog keeps questions and guidance in separate
  files. A retired question leaves search but stays readable for grading old sessions.
* ``kb_mcp_audit``: one row per MCP request (client, scopes, tool or resource, shortened
  parameters, outcome, shortened result). The table is append-only: a database trigger refuses
  UPDATE and DELETE, and this module offers no way to change a row.
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from sqlalchemy import (
    BigInteger,
    Column,
    Float,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    func,
    insert,
    select,
    update,
)
from sqlalchemy import text as sql_text
from sqlalchemy.engine import Engine

metadata = MetaData()

submissions = Table(
    "kb_question_submissions", metadata,
    Column("id", BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True),
    Column("client_id", String, nullable=False),
    Column("status", String, nullable=False),  # pending_review | approved | rejected
    Column("competency_id", String, nullable=False),
    Column("level", String, nullable=False),
    Column("language", String, nullable=False),
    Column("payload", Text, nullable=False),  # JSON of the proposed question and its guidance
    Column("flags", Text, nullable=False, default="[]"),
    Column("submitted_at", Float, nullable=False),
    Column("reviewed_by", String),
    Column("reviewed_at", Float),
    Column("review_note", Text),
    Index("ix_kb_submissions_status", "status", "id"),
)

approved_questions = Table(
    "kb_approved_questions", metadata,
    Column("question_id", String, primary_key=True),  # kbsub-<n>, the submission it came from
    Column("competency_id", String, nullable=False),
    Column("role", String, nullable=False),
    Column("level", String, nullable=False),
    Column("language", String, nullable=False),
    Column("type", String, nullable=False),
    Column("difficulty", String, nullable=False),
    Column("text", Text, nullable=False),
    Column("status", String, nullable=False),  # active | retired
    Column("submitted_by", String, nullable=False),
    Column("approved_by", String, nullable=False),
    Column("approved_at", Float, nullable=False),
    Column("retired_by", String),
    Column("retired_at", Float),
    Column("retire_reason", Text),
    Column("updated_at", Float, nullable=False),
    Index("ix_kb_approved_status", "status", "competency_id"),
)

approved_guidance = Table(
    "kb_approved_guidance", metadata,
    Column("question_id", String, primary_key=True),
    Column("expected_signals", Text, nullable=False),
    Column("follow_up_hints", Text, nullable=False),
)

audit = Table(
    "kb_mcp_audit", metadata,
    Column("seq", BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True),
    Column("ts", Float, nullable=False),
    Column("call_id", String, nullable=False),
    Column("client_id", String, nullable=False),
    Column("scopes", String, nullable=False),
    Column("transport", String, nullable=False),
    Column("method", String, nullable=False),
    Column("target", String, nullable=False),
    Column("outcome", String, nullable=False),  # ok | denied | invalid_params | not_found | error | unauthenticated
    Column("error_code", String),
    Column("params", Text, nullable=False),
    Column("result", Text, nullable=False),
    Column("session_id", String),
    Column("run_id", String),
    Column("duration_ms", Float, nullable=False),
    Index("ix_kb_audit_client", "client_id", "seq"),
)

_APPEND_ONLY = {
    "postgresql": [
        """CREATE OR REPLACE FUNCTION kb_mcp_audit_append_only() RETURNS trigger AS $$
           BEGIN RAISE EXCEPTION 'kb_mcp_audit is append-only'; END; $$ LANGUAGE plpgsql""",
        "DROP TRIGGER IF EXISTS kb_mcp_audit_no_change ON kb_mcp_audit",
        """CREATE TRIGGER kb_mcp_audit_no_change BEFORE UPDATE OR DELETE ON kb_mcp_audit
           FOR EACH ROW EXECUTE FUNCTION kb_mcp_audit_append_only()""",
    ],
    "sqlite": [
        """CREATE TRIGGER IF NOT EXISTS kb_mcp_audit_no_update BEFORE UPDATE ON kb_mcp_audit
           BEGIN SELECT RAISE(ABORT, 'kb_mcp_audit is append-only'); END""",
        """CREATE TRIGGER IF NOT EXISTS kb_mcp_audit_no_delete BEFORE DELETE ON kb_mcp_audit
           BEGIN SELECT RAISE(ABORT, 'kb_mcp_audit is append-only'); END""",
    ],
}


def ensure_schema(engine: Engine) -> None:
    metadata.create_all(engine, tables=[submissions, approved_questions, approved_guidance, audit])
    statements = _APPEND_ONLY.get(engine.dialect.name, [])
    if statements:
        with engine.begin() as conn:
            for statement in statements:
                conn.execute(sql_text(statement))


class SubmissionQueue:
    """Questions waiting for an administrator. Nothing here writes to the question catalog."""

    MAX_PENDING_PER_CLIENT = 50

    def __init__(self, engine: Engine, clock=time.time):
        self.engine = engine
        self.clock = clock

    def _row(self, row) -> dict[str, Any]:
        data = dict(row._mapping)
        data["payload"] = json.loads(data["payload"])
        data["flags"] = json.loads(data["flags"] or "[]")
        data["submission_id"] = f"kbsub-{data.pop('id')}"
        return data

    async def submit(self, client_id: str, payload: dict[str, Any], flags: list[str]) -> dict[str, Any]:
        def run():
            with self.engine.begin() as conn:
                pending = conn.execute(select(func.count()).select_from(submissions).where(
                    submissions.c.client_id == client_id,
                    submissions.c.status == "pending_review")).scalar_one()
                if pending >= self.MAX_PENDING_PER_CLIENT:
                    return None
                result = conn.execute(insert(submissions).values(
                    client_id=client_id, status="pending_review", competency_id=payload["competency_id"],
                    level=payload["level"], language=payload["language"],
                    payload=json.dumps(payload, ensure_ascii=False), flags=json.dumps(flags),
                    submitted_at=self.clock()))
                key = result.inserted_primary_key[0]
                return self._row(conn.execute(select(submissions).where(submissions.c.id == key)).one())
        return await asyncio.to_thread(run)

    async def list(self, status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        def run():
            query = select(submissions).order_by(submissions.c.id.desc()).limit(limit)
            if status:
                query = query.where(submissions.c.status == status)
            with self.engine.connect() as conn:
                return [self._row(row) for row in conn.execute(query)]
        return await asyncio.to_thread(run)

    async def get(self, submission_id: str) -> dict[str, Any] | None:
        key = _parse_id(submission_id)
        if key is None:
            return None

        def run():
            with self.engine.connect() as conn:
                row = conn.execute(select(submissions).where(submissions.c.id == key)).one_or_none()
                return self._row(row) if row is not None else None
        return await asyncio.to_thread(run)

    async def review(self, submission_id: str, decision: str, reviewer: str, note: str = "") -> dict[str, Any] | None:
        """Reject a pending submission; reviewed rows never change again.

        Approval goes through ``ApprovedQuestions.publish``, which also writes the bank.
        """
        if decision != "rejected":
            raise ValueError("only rejection goes through review(); approve with ApprovedQuestions.publish")
        key = _parse_id(submission_id)
        if key is None:
            return None

        def run():
            with self.engine.begin() as conn:
                changed = conn.execute(update(submissions).where(
                    submissions.c.id == key, submissions.c.status == "pending_review").values(
                    status=decision, reviewed_by=reviewer, reviewed_at=self.clock(), review_note=note[:1000]))
                row = conn.execute(select(submissions).where(submissions.c.id == key)).one_or_none()
                if row is None:
                    return None
                data = self._row(row)
                data["changed"] = bool(changed.rowcount)
                return data
        return await asyncio.to_thread(run)


class ApprovedQuestions:
    """Approved part of the bank. Publishing and the submission status change are one transaction."""

    def __init__(self, engine: Engine, clock=time.time):
        self.engine = engine
        self.clock = clock

    @staticmethod
    def _question(row) -> dict[str, Any]:
        return dict(row._mapping)

    async def publish(self, submission_id: str, reviewer: str, question: dict[str, Any], signals: list[str],
                      hints: list[str], note: str = "") -> dict[str, Any] | str:
        """Publish a pending submission. Returns the stored row, or an error code."""
        key = _parse_id(submission_id)
        if key is None:
            return "SUBMISSION_NOT_FOUND"

        def run():
            now = self.clock()
            with self.engine.begin() as conn:
                row = conn.execute(select(submissions).where(submissions.c.id == key)).one_or_none()
                if row is None:
                    return "SUBMISSION_NOT_FOUND"
                changed = conn.execute(update(submissions).where(
                    submissions.c.id == key, submissions.c.status == "pending_review").values(
                    status="approved", reviewed_by=reviewer, reviewed_at=now, review_note=note[:1000]))
                if not changed.rowcount:
                    return "SUBMISSION_ALREADY_REVIEWED"
                conn.execute(insert(approved_questions).values(
                    question_id=submission_id, status="active", submitted_by=row.client_id, approved_by=reviewer,
                    approved_at=now, updated_at=now, **question))
                conn.execute(insert(approved_guidance).values(
                    question_id=submission_id, expected_signals=json.dumps(signals, ensure_ascii=False),
                    follow_up_hints=json.dumps(hints, ensure_ascii=False)))
                return self._question(conn.execute(select(approved_questions).where(
                    approved_questions.c.question_id == submission_id)).one())
        return await asyncio.to_thread(run)

    async def retire(self, question_id: str, reviewer: str, reason: str = "") -> dict[str, Any] | str:
        def run():
            now = self.clock()
            with self.engine.begin() as conn:
                row = conn.execute(select(approved_questions).where(
                    approved_questions.c.question_id == question_id)).one_or_none()
                if row is None:
                    return "QUESTION_NOT_FOUND"
                if row.status != "active":
                    return "QUESTION_ALREADY_RETIRED"
                conn.execute(update(approved_questions).where(approved_questions.c.question_id == question_id).values(
                    status="retired", retired_by=reviewer, retired_at=now, retire_reason=reason[:1000], updated_at=now))
                return self._question(conn.execute(select(approved_questions).where(
                    approved_questions.c.question_id == question_id)).one())
        return await asyncio.to_thread(run)

    async def get(self, question_id: str) -> dict[str, Any] | None:
        def run():
            with self.engine.connect() as conn:
                row = conn.execute(select(approved_questions).where(
                    approved_questions.c.question_id == question_id)).one_or_none()
                return self._question(row) if row is not None else None
        return await asyncio.to_thread(run)

    async def guidance(self, question_id: str) -> tuple[list[str], list[str]]:
        def run():
            with self.engine.connect() as conn:
                row = conn.execute(select(approved_guidance).where(
                    approved_guidance.c.question_id == question_id)).one_or_none()
                if row is None:
                    return [], []
                return json.loads(row.expected_signals), json.loads(row.follow_up_hints)
        return await asyncio.to_thread(run)

    async def list(self, status: str | None = None, *, with_guidance: bool = False,
                   limit: int = 10_000) -> list[dict[str, Any]]:
        def run():
            query = select(approved_questions).order_by(approved_questions.c.approved_at.desc()).limit(limit)
            if status:
                query = query.where(approved_questions.c.status == status)
            with self.engine.connect() as conn:
                rows = [self._question(row) for row in conn.execute(query)]
                if with_guidance and rows:
                    found = {g.question_id: g for g in conn.execute(select(approved_guidance).where(
                        approved_guidance.c.question_id.in_([r["question_id"] for r in rows])))}
                    for r in rows:
                        g = found.get(r["question_id"])
                        r["expected_signals"] = json.loads(g.expected_signals) if g else []
                        r["follow_up_hints"] = json.loads(g.follow_up_hints) if g else []
                return rows
        return await asyncio.to_thread(run)

    async def marker(self) -> tuple[int, float]:
        """Changes whenever a question is published or retired (cheap check for other processes)."""
        def run():
            with self.engine.connect() as conn:
                count, latest = conn.execute(select(func.count(), func.max(approved_questions.c.updated_at))
                                             .select_from(approved_questions)).one()
                return int(count or 0), float(latest or 0.0)
        return await asyncio.to_thread(run)


def _parse_id(submission_id: str) -> int | None:
    value = (submission_id or "").strip()
    if not value.startswith("kbsub-") or not value[6:].isdigit():
        return None
    return int(value[6:])


class AuditLog:
    def __init__(self, engine: Engine):
        self.engine = engine

    async def append(self, entry: dict[str, Any]) -> None:
        row = dict(entry)
        row["params"] = json.dumps(row.get("params") or {}, ensure_ascii=False, default=str)
        row["result"] = json.dumps(row.get("result") or {}, ensure_ascii=False, default=str)

        def run():
            with self.engine.begin() as conn:
                conn.execute(insert(audit).values(**row))
        await asyncio.to_thread(run)

    async def recent(self, limit: int = 100, client_id: str | None = None) -> list[dict[str, Any]]:
        def run():
            query = select(audit).order_by(audit.c.seq.desc()).limit(limit)
            if client_id:
                query = query.where(audit.c.client_id == client_id)
            with self.engine.connect() as conn:
                rows = []
                for row in conn.execute(query):
                    data = dict(row._mapping)
                    data["params"] = json.loads(data["params"])
                    data["result"] = json.loads(data["result"])
                    rows.append(data)
                return rows
        return await asyncio.to_thread(run)
