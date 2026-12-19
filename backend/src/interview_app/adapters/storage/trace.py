"""Persistent turn-trace sink: display metadata of each turn, readable while the turn runs.

Every event is committed on its own connection and transaction. The session store keeps
one transaction open for the whole command, so trace rows written inside it would stay
invisible until the turn is over.

Not to be confused with ``trace_store.PostgresTraceSink`` (table ``agent_traces``), which keeps
one record per operation for usage accounting. This store holds the start/end span events the
candidate's step list is built from.
"""

import asyncio
import time
from contextlib import suppress

from sqlalchemy import (
    BigInteger,
    Column,
    Float,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    delete,
    insert,
    select,
)
from sqlalchemy.engine import Engine

from interview_core.telemetry import SpanEvent, TraceEventView, sanitize_event

RETENTION_SECONDS = 30 * 86400

metadata = MetaData()
trace_events = Table(
    "interview_trace_events", metadata,
    Column("seq", BigInteger().with_variant(Integer(), "sqlite"), primary_key=True, autoincrement=True),
    Column("owner_id", String, nullable=False),
    Column("session_id", String, nullable=False),
    Column("turn_id", String, nullable=False),
    Column("operation_id", String, nullable=False),
    Column("run_id", String, nullable=False),
    Column("span_id", String, nullable=False),
    Column("parent_id", String),
    Column("name", String, nullable=False),
    Column("type", String, nullable=False),
    Column("status", String, nullable=False),
    Column("duration_ms", Float, nullable=False),
    Column("attempt", Integer),
    Column("error_code", String),
    Column("timestamp", String, nullable=False),
    Column("created_at", Float, nullable=False),
    Index("ix_trace_turn", "owner_id", "session_id", "turn_id", "seq"),
)


class SqlTraceStore:
    """TraceSink + TraceReader. Keeps only the whitelist from ``sanitize_event``."""

    def __init__(self, engine: Engine):
        self.engine = engine
        metadata.create_all(engine)
        self._purge_expired()

    def _purge_expired(self) -> None:
        with suppress(Exception), self.engine.begin() as db:
            db.execute(delete(trace_events).where(
                trace_events.c.created_at < time.time() - RETENTION_SECONDS))

    def _insert(self, row: dict) -> None:
        with self.engine.begin() as db:
            db.execute(insert(trace_events).values(**row, created_at=time.time()))

    async def emit(self, event: SpanEvent) -> None:
        row = sanitize_event(event)
        # Events outside a turn have nothing to be read back by.
        if not row["turn_id"] or not row["owner_id"]:
            return
        await asyncio.to_thread(self._insert, row)

    def _select(self, owner_id: str, session_id: str, turn_id: str, after: int, limit: int):
        with self.engine.connect() as db:
            return db.execute(
                select(trace_events)
                .where(trace_events.c.owner_id == owner_id, trace_events.c.session_id == session_id,
                       trace_events.c.turn_id == turn_id, trace_events.c.seq > after)
                .order_by(trace_events.c.seq).limit(limit)
            ).mappings().all()

    async def read(self, owner_id: str, session_id: str, turn_id: str, after: int, limit: int) -> list[TraceEventView]:
        rows = await asyncio.to_thread(self._select, owner_id, session_id, turn_id, after, limit)
        return [TraceEventView(
            seq=row["seq"], span_id=row["span_id"], parent_id=row["parent_id"],
            operation_id=row["operation_id"], name=row["name"], type=row["type"], status=row["status"],
            duration_ms=row["duration_ms"], attempt=row["attempt"], error_code=row["error_code"],
            timestamp=row["timestamp"],
        ) for row in rows]

    def _delete_owner(self, owner_id: str) -> None:
        with self.engine.begin() as db:
            db.execute(delete(trace_events).where(trace_events.c.owner_id == owner_id))

    async def delete_owner(self, owner_id: str) -> None:
        """Account deletion: drop every trace row of this owner."""
        await asyncio.to_thread(self._delete_owner, owner_id)
