"""Long-term candidate memory stores (in-memory and PostgreSQL) with retention & PII checks."""

from __future__ import annotations

import asyncio
import json
import time
from typing import TYPE_CHECKING, Any

from interview_core.contracts import CandidateMemory
from interview_core.errors import CoreError
from interview_core.memory_guard import (
    DEFAULT_RETENTION_DAYS,
    audit_memory_pii,
    is_memory_expired,
    iso_from_timestamp,
    sanitize_memory,
)
from interview_core.ports import Clock

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine


class InMemoryCandidateMemoryStore:
    """Thread-safe / async in-memory implementation of MemoryPort for tests and local runs."""

    def __init__(
        self,
        clock: Clock | None = None,
        retention_days: int = DEFAULT_RETENTION_DAYS,
    ) -> None:
        self.clock = clock
        self.retention_days = retention_days
        self._records: dict[str, CandidateMemory] = {}
        self.audit_logs: list[dict[str, Any]] = []

    def _now(self) -> float:
        return self.clock.now() if self.clock is not None else time.time()

    def _append_audit(self, candidate_id: str, action: str, details: dict[str, Any] | None = None) -> None:
        self.audit_logs.append({
            "candidate_id": candidate_id,
            "action": action,
            "details": details or {},
            "timestamp": iso_from_timestamp(self._now()),
        })

    async def memory_read(self, owner_id: str) -> CandidateMemory | None:
        record = self._records.get(owner_id)
        if record is None:
            return None
        if is_memory_expired(record, self._now()):
            self._records.pop(owner_id, None)
            self._append_audit(owner_id, "memory_expired_purged")
            return None
        return record.model_copy(deep=True)

    async def memory_write(self, owner_id: str, memory: CandidateMemory) -> CandidateMemory:
        if memory.candidate_id != owner_id:
            raise CoreError("UNAUTHORIZED", status=403)
        cleaned, redacted = sanitize_memory(memory)
        violations = audit_memory_pii(cleaned)
        if violations:
            raise CoreError("MEMORY_PII_DETECTED", status=422, detail={"violations": violations})
        self._records[owner_id] = cleaned.model_copy(deep=True)
        self._append_audit(
            owner_id,
            "memory_write",
            {
                "retention_days": cleaned.retention_days,
                "sessions_count": len(cleaned.sessions),
                "redacted_categories": redacted,
            },
        )
        return cleaned.model_copy(deep=True)

    async def memory_delete(self, owner_id: str) -> bool:
        existed = owner_id in self._records
        self._records.pop(owner_id, None)
        self._append_audit(owner_id, "memory_delete", {"existed": existed})
        return existed

    async def purge_expired(self, now_ts: float | None = None) -> int:
        now = self._now() if now_ts is None else now_ts
        expired_ids = [
            cid for cid, record in self._records.items() if is_memory_expired(record, now)
        ]
        for cid in expired_ids:
            self._records.pop(cid, None)
        if expired_ids:
            self._append_audit("system", "purge_expired", {"purged_count": len(expired_ids)})
        return len(expired_ids)


class PostgresMemoryStore:
    """PostgreSQL implementation of MemoryPort with retention TTL and append-only audit log."""

    def __init__(
        self,
        engine: Engine,
        clock: Clock | None = None,
        retention_days: int = DEFAULT_RETENTION_DAYS,
    ) -> None:
        if engine.dialect.name != "postgresql":
            raise ValueError("PostgreSQL is required for candidate memory storage")
        from sqlalchemy import text

        self.engine = engine
        self.clock = clock
        self.retention_days = retention_days
        self._lock = asyncio.Lock()
        with self.engine.begin() as db:
            db.execute(text("""
                CREATE TABLE IF NOT EXISTS candidate_memories (
                    candidate_id TEXT PRIMARY KEY,
                    data JSONB NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    expires_at TIMESTAMPTZ NOT NULL
                )
            """))
            db.execute(text("""
                CREATE TABLE IF NOT EXISTS memory_audit_logs (
                    id BIGSERIAL PRIMARY KEY,
                    candidate_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    details JSONB NOT NULL DEFAULT '{}'::jsonb,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """))
            db.execute(
                text("DELETE FROM candidate_memories WHERE expires_at <= to_timestamp(:now_ts)"),
                {"now_ts": self._now()},
            )

    def _now(self) -> float:
        return self.clock.now() if self.clock is not None else time.time()

    @staticmethod
    def _insert_audit(db, candidate_id: str, action: str, details: dict[str, Any] | None = None) -> None:
        from sqlalchemy import text

        db.execute(
            text("""
                INSERT INTO memory_audit_logs (candidate_id, action, details)
                VALUES (:candidate_id, :action, CAST(:details AS jsonb))
            """),
            {
                "candidate_id": candidate_id,
                "action": action,
                "details": json.dumps(details or {}, ensure_ascii=False),
            },
        )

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
                self._insert_audit(db, owner_id, "memory_expired_purged")
                return None
            return record

    def _write_sync(
        self,
        owner_id: str,
        cleaned: CandidateMemory,
        redacted: list[str],
    ) -> CandidateMemory:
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
            self._insert_audit(
                db,
                owner_id,
                "memory_write",
                {
                    "retention_days": cleaned.retention_days,
                    "sessions_count": len(cleaned.sessions),
                    "redacted_categories": redacted,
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
            existed = (result.rowcount or 0) > 0
            self._insert_audit(db, owner_id, "memory_delete", {"existed": existed})
            return existed

    def _purge_sync(self, now_ts: float) -> int:
        from sqlalchemy import text

        with self.engine.begin() as db:
            result = db.execute(
                text("DELETE FROM candidate_memories WHERE expires_at <= to_timestamp(:now_ts)"),
                {"now_ts": now_ts},
            )
            count = int(result.rowcount or 0)
            if count > 0:
                self._insert_audit(db, "system", "purge_expired", {"purged_count": count})
            return count

    async def memory_read(self, owner_id: str) -> CandidateMemory | None:
        async with self._lock:
            return await asyncio.to_thread(self._read_sync, owner_id, self._now())

    async def memory_write(self, owner_id: str, memory: CandidateMemory) -> CandidateMemory:
        if memory.candidate_id != owner_id:
            raise CoreError("UNAUTHORIZED", status=403)
        cleaned, redacted = sanitize_memory(memory)
        violations = audit_memory_pii(cleaned)
        if violations:
            raise CoreError("MEMORY_PII_DETECTED", status=422, detail={"violations": violations})
        async with self._lock:
            return await asyncio.to_thread(self._write_sync, owner_id, cleaned, redacted)

    async def memory_delete(self, owner_id: str) -> bool:
        async with self._lock:
            return await asyncio.to_thread(self._delete_sync, owner_id)

    def _delete_owner_all_sync(self, owner_id: str) -> None:
        from sqlalchemy import text

        with self.engine.begin() as db:
            db.execute(
                text("DELETE FROM candidate_memories WHERE candidate_id = :cid"),
                {"cid": owner_id},
            )
            db.execute(
                text("DELETE FROM memory_audit_logs WHERE candidate_id = :cid"),
                {"cid": owner_id},
            )

    async def delete_owner_all(self, owner_id: str) -> None:
        async with self._lock:
            await asyncio.to_thread(self._delete_owner_all_sync, owner_id)

    async def purge_expired(self, now_ts: float | None = None) -> int:
        now = self._now() if now_ts is None else now_ts
        async with self._lock:
            return await asyncio.to_thread(self._purge_sync, now)
