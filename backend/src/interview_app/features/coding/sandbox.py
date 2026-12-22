"""Runs Python in the isolated worker (`sandbox/`), which takes its jobs from a PostgreSQL table."""

from __future__ import annotations

import asyncio
import time
from uuid import uuid4

from sqlalchemy import text

from interview_core.contracts import CallContext
from interview_core.ports import NOTHING_PRINTED, SANDBOX_BUSY

from .bank import VERSION

SCRIPT_WAIT_S = 15
POLL_INTERVAL_S = 0.25


class PostgresCodingSandboxAdapter:
    """Implements `CodingSandboxPort`. A row of the queue is removed once its result has been read."""

    def __init__(self, engine) -> None:
        self.engine = engine

    def _execute(self, statement: str, **values):
        with self.engine.begin() as db:
            return db.execute(text(statement), values)

    async def _start(self, ctx: CallContext, mode: str, source: str, problem_id: str = "") -> str:
        job_id = str(uuid4())
        await asyncio.to_thread(self._execute, """
            INSERT INTO coding_submissions (id, session_id, problem_id, version, mode, source)
            SELECT CAST(:id AS uuid), id, :problem_id, :version, :mode, :source FROM interview_sessions
            WHERE id = :sid AND owner_id = :owner
        """, id=job_id, problem_id=problem_id, version=VERSION, mode=mode, source=source,
            sid=ctx.session_id, owner=ctx.owner_id)
        return job_id

    async def _result(self, ctx: CallContext, job_id: str) -> dict | None:
        return await asyncio.to_thread(lambda: self._execute(
            "SELECT result FROM coding_submissions WHERE id = CAST(:id AS uuid) AND session_id = :sid",
            id=job_id, sid=ctx.session_id).scalar())

    async def _remove(self, job_id: str) -> None:
        await asyncio.to_thread(self._execute, "DELETE FROM coding_submissions WHERE id = CAST(:id AS uuid)", id=job_id)

    async def run_script(self, ctx: CallContext, source: str) -> str:
        """Run a plain script and return what it printed."""
        job_id = await self._start(ctx, "script", source)
        try:
            deadline = time.monotonic() + SCRIPT_WAIT_S
            while time.monotonic() < deadline:
                result = await self._result(ctx, job_id)
                if result is not None:
                    printed, error = result.get("stdout") or "", result.get("error") or ""
                    return "\n".join(part for part in (printed, error) if part) or NOTHING_PRINTED
                await asyncio.sleep(POLL_INTERVAL_S)
            return SANDBOX_BUSY
        finally:
            await self._remove(job_id)

    async def start_judging(self, ctx: CallContext, problem_id: str, source: str) -> str:
        return await self._start(ctx, "submit", source, problem_id)

    async def judged(self, ctx: CallContext, job_id: str) -> dict | None:
        result = await self._result(ctx, job_id)
        if result is not None:
            await self._remove(job_id)
        return result
