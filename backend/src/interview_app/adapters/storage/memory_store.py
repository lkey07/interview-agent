"""Long-term candidate memory stores (in-memory and PostgreSQL) with expiry and PII checks."""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

from interview_core.contracts import CandidateMemory
from interview_core.errors import CoreError
from interview_core.memory_guard import (
    audit_memory_pii,
    is_memory_expired,
    sanitize_memory,
)
from interview_core.ports import Clock

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine


class InMemoryCandidateMemoryStore:
    """Thread-safe / async in-memory implementation of MemoryPort for tests and local runs."""

    def __init__(self, clock: Clock | None = None) -> None:
        self.clock = clock
        self._records: dict[str, CandidateMemory] = {}

    def _now(self) -> float:
        return self.clock.now() if self.clock is not None else time.time()

    async def memory_read(self, owner_id: str) -> CandidateMemory | None:
        record = self._records.get(owner_id)
        if record is None:
            return None
        if is_memory_expired(record, self._now()):
            self._records.pop(owner_id, None)
            return None
        return record.model_copy(deep=True)

    async def memory_write(self, owner_id: str, memory: CandidateMemory) -> CandidateMemory:
        if memory.candidate_id != owner_id:
            raise CoreError("UNAUTHORIZED", status=403)
        cleaned, _ = sanitize_memory(memory)
        violations = audit_memory_pii(cleaned)
        if violations:
            raise CoreError("MEMORY_PII_DETECTED", status=422, detail={"violations": violations})
        self._records[owner_id] = cleaned.model_copy(deep=True)
        return cleaned.model_copy(deep=True)

    async def memory_delete(self, owner_id: str) -> bool:
        return self._records.pop(owner_id, None) is not None

    async def purge_expired(self, now_ts: float | None = None) -> int:
        now = self._now() if now_ts is None else now_ts
        expired_ids = [
            cid for cid, record in self._records.items() if is_memory_expired(record, now)
        ]
        for cid in expired_ids:
            self._records.pop(cid, None)
        return len(expired_ids)


class PostgresMemoryStore:
    """PostgreSQL implementation of MemoryPort. A practice plan goes with its memory (foreign key)."""

    def __init__(self, engine: Engine, clock: Clock | None = None) -> None:
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQL is required for candidate memory storage")

        self.engine = engine
        self.clock = clock
        self._lock = asyncio.Lock()

    def _now(self) -> float:
        return self.clock.now() if self.clock is not None else time.time()

    def _read_sync(self, owner_id: str, now_ts: float) -> CandidateMemory | None:
        from sqlalchemy import text

        with self.engine.begin() as db:
            row = db.execute(
                text("SELECT data FROM candidate_memories WHERE candidate_id = :cid"),
                {"cid": owner_id},
            ).first()
            if row is None:
                return None
            record = CandidateMemory.model_validate(row[0])
            if is_memory_expired(record, now_ts):
                db.execute(
                    text("DELETE FROM candidate_memories WHERE candidate_id = :cid"),
                    {"cid": owner_id},
                )
                return None
            return record

    def _write_sync(self, owner_id: str, cleaned: CandidateMemory) -> CandidateMemory:
        from sqlalchemy import text

        with self.engine.begin() as db:
            db.execute(
                text("""
                    INSERT INTO candidate_memories (candidate_id, data, updated_at, expires_at)
                    VALUES (:cid, CAST(:data AS jsonb), CAST(:updated_at AS timestamptz), CAST(:expires_at AS timestamptz))
                    ON CONFLICT (candidate_id) DO UPDATE SET
                        data = EXCLUDED.data,
                        updated_at = EXCLUDED.updated_at,
                        expires_at = EXCLUDED.expires_at
                """),
                {
                    "cid": owner_id,
                    "data": cleaned.model_dump_json(),
                    "updated_at": cleaned.updated_at,
                    "expires_at": cleaned.expires_at,
                },
            )
        return cleaned.model_copy(deep=True)

    def _delete_sync(self, owner_id: str) -> bool:
        from sqlalchemy import text

        with self.engine.begin() as db:
            result = db.execute(
                text("DELETE FROM candidate_memories WHERE candidate_id = :cid"),
                {"cid": owner_id},
            )
            return result.rowcount > 0

    def _purge_sync(self, now_ts: float) -> int:
        from sqlalchemy import text

        with self.engine.begin() as db:
            result = db.execute(
                text("DELETE FROM candidate_memories WHERE expires_at <= to_timestamp(:now_ts)"),
                {"now_ts": now_ts},
            )
            return result.rowcount

    async def memory_read(self, owner_id: str) -> CandidateMemory | None:
        async with self._lock:
            return await asyncio.to_thread(self._read_sync, owner_id, self._now())

    async def memory_write(self, owner_id: str, memory: CandidateMemory) -> CandidateMemory:
        if memory.candidate_id != owner_id:
            raise CoreError("UNAUTHORIZED", status=403)
        cleaned, _ = sanitize_memory(memory)
        violations = audit_memory_pii(cleaned)
        if violations:
            raise CoreError("MEMORY_PII_DETECTED", status=422, detail={"violations": violations})
        async with self._lock:
            return await asyncio.to_thread(self._write_sync, owner_id, cleaned)

    async def memory_delete(self, owner_id: str) -> bool:
        async with self._lock:
            return await asyncio.to_thread(self._delete_sync, owner_id)

    async def purge_expired(self, now_ts: float | None = None) -> int:
        now = self._now() if now_ts is None else now_ts
        async with self._lock:
            return await asyncio.to_thread(self._purge_sync, now)
