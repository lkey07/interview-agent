"""Session operations on PostgreSQL: users never wait for each other, and nothing is lost or doubled."""

import asyncio
import time
from types import SimpleNamespace

import pytest

from interview_app.adapters.storage.postgres import PostgresSessionStore
from interview_core.assessment import AssessmentService
from interview_core.config import CoreSettings
from interview_core.contracts import (
    CommandResult,
    ControlInput,
    FeedbackReport,
    Principal,
    SessionConfig,
    SessionState,
)
from interview_core.errors import CoreError
from interview_core.service import CoreDependencies, CoreService

CONFIG = SessionConfig(cv_id="cv", jd_id="jd", role="Backend Engineer", level="junior", consent_ref="c")
OK = CommandResult(http_status=200, body={"ok": True})


async def create(store, session_id, owner="ana"):
    async with store.operation(owner, None, "create", f"create-{session_id}", "fp", None) as op:
        await op.commit(SessionState(session_id=session_id, owner_id=owner, config=CONFIG), OK)


async def change(store, session_id, key, *, owner="ana", work=0.0, warning="w", expected=None):
    async with store.operation(owner, session_id, "answer", key, "fp", expected) as op:
        if op.cached_result:
            return "cached"
        await asyncio.sleep(work)  # The AI calls of a turn.
        op.state.warnings.append(warning)
        op.state.revision = op.base_revision + 1
        await op.commit(op.state, OK)
        return "done"


def test_users_do_not_wait_for_each_other(memory_store):
    async def run():
        for name in ("s1", "s2", "s3"):
            await create(memory_store, name, owner=name)
        started = time.monotonic()
        await asyncio.gather(*(change(memory_store, name, "k", owner=name, work=0.5) for name in ("s1", "s2", "s3")))
        return time.monotonic() - started

    assert asyncio.run(run()) < 1.0


def test_no_connection_is_held_while_the_agent_works(memory_store):
    async def run():
        await create(memory_store, "s1")
        async with memory_store.operation("ana", "s1", "answer", "k", "fp", None):
            return memory_store.engine.pool.checkedout()

    assert asyncio.run(run()) == 0


def test_same_session_runs_one_turn_at_a_time_and_a_resent_request_is_answered_once(memory_store):
    async def run():
        await create(memory_store, "s1")
        results = await asyncio.gather(
            change(memory_store, "s1", "a", work=0.1, warning="a"),
            change(memory_store, "s1", "a", work=0.1, warning="a"),
            change(memory_store, "s1", "b", work=0.1, warning="b"),
        )
        return results, await memory_store.get_owned("s1", "ana")

    results, state = asyncio.run(run())
    assert sorted(results) == ["cached", "done", "done"]
    assert (sorted(state.warnings), state.revision) == (["a", "b"], 2)


def test_another_server_process_cannot_overwrite_a_turn(memory_store):
    other = PostgresSessionStore(memory_store.engine)  # Own in-process locks, like a second worker.

    async def run():
        await create(memory_store, "s1")
        slow = asyncio.create_task(change(memory_store, "s1", "slow", work=0.4, warning="slow"))
        await asyncio.sleep(0.1)
        await change(other, "s1", "fast", warning="fast")
        with pytest.raises(CoreError, match="REVISION_CONFLICT"):
            await slow
        # The conflicting request left nothing behind, so the client can send it again.
        await change(memory_store, "s1", "slow", warning="slow")
        return await memory_store.get_owned("s1", "ana")

    state = asyncio.run(run())
    assert (state.warnings, state.revision) == (["fast", "slow"], 2)


def test_a_failed_turn_changes_nothing_and_frees_the_session(memory_store):
    async def fail():
        async with memory_store.operation("ana", "s1", "answer", "k", "fp", None) as op:
            op.state.warnings.append("lost")
            raise RuntimeError("model failed")

    async def run():
        await create(memory_store, "s1")
        with pytest.raises(RuntimeError):
            await fail()
        return await change(memory_store, "s1", "k"), await memory_store.get_owned("s1", "ana")

    result, state = asyncio.run(run())
    assert (result, state.warnings) == ("done", ["w"])


def test_conflicts_are_reported(memory_store):
    async def run():
        await create(memory_store, "s1")
        await change(memory_store, "s1", "k", expected=0)
        with pytest.raises(CoreError, match="REVISION_CONFLICT"):
            await change(memory_store, "s1", "k2", expected=0)
        with pytest.raises(CoreError, match="IDEMPOTENCY_CONFLICT"):
            async with memory_store.operation("ana", "s1", "answer", "k", "other body", None):
                pass
        with pytest.raises(CoreError, match="SESSION_NOT_FOUND"):
            await change(memory_store, "s1", "k", owner="eve")

    asyncio.run(run())


def test_interview_result_never_waits_for_coding_and_failed_grading_can_be_repeated(memory_store, monkeypatch):
    service = CoreService(CoreSettings(mode="demo"), CoreDependencies(
        store=memory_store, privacy=None, clock=SimpleNamespace(now=lambda: 1.0),
        coding_duration_seconds=lambda _state: 600, coding_report=lambda _state: None))
    ana = Principal(owner_id="ana")

    async def grade(_service, state, ctx, budget):
        state.status, state.report, state.warnings = "COMPLETED", FeedbackReport(summary="", competencies=[]), []
        return 200

    monkeypatch.setattr(AssessmentService, "finish", grade)

    async def run():
        await create(memory_store, "s1")
        async with memory_store.operation("ana", "s1", "answer", "failed", "fp", None) as op:
            op.state.status, op.state.grading_operation_id, op.state.warnings = "COMPLETED", "g", ["GRADING_UNAVAILABLE"]
            op.state.report = FeedbackReport(summary="", competencies=[], warnings=["GRADING_UNAVAILABLE"])
            op.state.revision = op.base_revision + 1
            await op.commit(op.state, OK)
        failed = await service.report(ana, "s1")
        view = await service.get(ana, "s1")
        again = await service.finish(ana, "s1", ControlInput(expected_revision=view.revision), "again")
        return failed, view, again, await service.report(ana, "s1"), await memory_store.list_owned("ana")

    failed, view, again, report, [listed] = asyncio.run(run())
    assert (failed.http_status, failed.body["coding_pending"], view.coding_minutes) == (200, True, 10)
    assert (again.body["status"], again.body["warnings"], report.body["warnings"]) == ("COMPLETED", [], [])
    assert (listed["cv_id"], listed["jd_id"]) == ("cv", "jd")  # A new interview can use the documents again.
