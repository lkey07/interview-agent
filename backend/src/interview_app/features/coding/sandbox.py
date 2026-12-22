"""Runs Python in the isolated worker (`sandbox/`), which takes its jobs from a PostgreSQL table."""

from __future__ import annotations

import asyncio
import time
from uuid import uuid4

from sqlalchemy import text

from interview_core.contracts import CallContext
from interview_core.ports import SANDBOX_BUSY

from .bank import VERSION

SCRIPT_WAIT_S = 15
POLL_INTERVAL_S = 0.25


class PostgresCodingSandboxAdapter:
    """Implements `CodingSandboxPort`."""

    def __init__(self, engine) -> None:
        self.engine = engine

    async def run_script(self, ctx: CallContext, source: str) -> str:
        """Run a plain script for the fact checker; its queue row is removed once it has been read."""
        job = {"id": str(uuid4()), "sid": ctx.session_id, "owner": ctx.owner_id, "version": VERSION, "source": source}

        def execute(statement: str):
            with self.engine.begin() as db:
                return db.execute(text(statement), job)

        await asyncio.to_thread(execute, """
            INSERT INTO coding_submissions (id, session_id, problem_id, version, mode, source)
            SELECT CAST(:id AS uuid), id, '', :version, 'script', :source FROM interview_sessions
            WHERE id = :sid AND owner_id = :owner
        """)
        try:
            deadline = time.monotonic() + SCRIPT_WAIT_S
            while time.monotonic() < deadline:
                with_result = await asyncio.to_thread(
                    lambda: execute("SELECT result FROM coding_submissions WHERE id = CAST(:id AS uuid)").scalar())
                if with_result is not None:
                    printed, error = with_result.get("stdout") or "", with_result.get("error") or ""
                    return "\n".join(part for part in (printed, error) if part) or "(nothing was printed)"
                await asyncio.sleep(POLL_INTERVAL_S)
            return SANDBOX_BUSY
        finally:
            await asyncio.to_thread(execute, "DELETE FROM coding_submissions WHERE id = CAST(:id AS uuid)")
