"""Answering one question of a finished interview again: graded alone, kept beside the report, never changing it."""

import asyncio
from types import SimpleNamespace

from council_fakes import (
    BEHAV,
    CRITIC,
    GOOD_ANSWERS,
    TECH,
    ScriptedGrader,
    ScriptedModerator,
    make_state,
    run_council,
)
from test_turn_trace import Harness

from interview_app.adapters.grading.council import GradingCouncil
from interview_app.adapters.identity.local import LocalPrivacy
from interview_core.contracts import CommandResult

BETTER = "Index B-tree giữ giá trị cột đã sắp xếp nên tìm theo khoá không phải quét cả bảng; đổi lại mỗi lần ghi phải cập nhật index."


def graders():
    return {gid: ScriptedGrader({"DATABASE": 4, "BACKEND_API": 4}) for gid in (TECH, BEHAV, CRITIC)}


async def finished(owner_id):
    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"], "q-api-1": None})
    await run_council(state, graders())
    assert state.status == "COMPLETED"
    return state.model_copy(update={"owner_id": owner_id, "session_id": "s-1"})


def harness(tmp_path):
    council = GradingCouncil(ScriptedModerator(), SimpleNamespace(timeout=30), models=graders())
    return Harness(tmp_path, grader=council)


async def save(h, state):
    async with h.store.operation(state.owner_id, None, "seed", "seed-s-1", "fp", None) as op:
        await op.commit(state, CommandResult(body={}))


async def retry(client, auth, question="q-db-1", answer=BETTER, key="k", **fields):
    revision = (await client.get("/core/v1/sessions/s-1", headers=auth)).json()["revision"]
    response = await client.post("/core/v1/sessions/s-1/retry", headers={**auth, "Idempotency-Key": key},
                                 json={"question_id": question, "answer": answer, "expected_revision": revision, **fields})
    return response.status_code, response.json().get("code")


def test_an_answer_given_again_is_graded_beside_the_report(tmp_path):
    h = harness(tmp_path)

    async def scenario():
        async with h.client() as client:
            auth, owner, _ = await h.new_owner(client)
            state = await finished(owner)
            before = state.report.model_dump()
            await save(h, state)
            assert (await retry(client, auth))[0] == 200
            report = (await client.get("/core/v1/sessions/s-1/report", headers=auth)).json()
            [again] = report["retries"]
            assert again["answer"] == BETTER and again["evaluation"]["status"] == "scored"
            assert report["max_retries"] == 3
            assert [(a["question_id"], a["role"]) for a in report["answers"]] == [("q-db-1", "user")]
            stored = await h.store.get_owned("s-1", owner)
            assert stored.report.model_dump() == before  # The interview's own grade stays as it was.
            # Only questions that were asked, and three times each.
            # One that was asked but left unanswered can be answered now; one never asked cannot.
            assert (await retry(client, auth, question="q-api-1", key="k1"))[0] == 200
            assert await retry(client, auth, question="q-qa-1", key="k2") == (409, "QUESTION_CONFLICT")
            for n in range(2):  # q-db-1 has one answer again so far.
                assert (await retry(client, auth, key=f"k{n + 3}"))[0] == 200
            assert await retry(client, auth, key="k9") == (429, "RETRY_LIMIT_REACHED")
    asyncio.run(scenario())


def test_a_spoken_answer_again_says_how_it_was_spoken(tmp_path, monkeypatch):
    async def allowed(self, principal):
        return True

    monkeypatch.setattr(LocalPrivacy, "check_speech_consent", allowed, raising=False)
    h = harness(tmp_path)
    timing = {"talk_ms": 20_000, "wait_ms": 1000, "pauses_ms": [4000, 5000]}

    async def scenario():
        async with h.client() as client:
            auth, owner, _ = await h.new_owner(client)
            await save(h, await finished(owner))
            assert (await retry(client, auth, input_mode="voice", timing=timing))[0] == 200
            assert (await retry(client, auth, key="k2", timing=timing))[0] == 200  # Typed: the timing says nothing.
            spoken, typed = (await client.get("/core/v1/sessions/s-1/report", headers=auth)).json()["retries"]
            assert (spoken["delivery"]["talk_seconds"], spoken["delivery"]["notes"]) == (20, ["long_pauses"])
            assert typed["delivery"] is None
    asyncio.run(scenario())


def test_only_a_finished_interview_can_be_answered_again(tmp_path):
    h = harness(tmp_path)

    async def scenario():
        async with h.client() as client:
            auth, owner, _ = await h.new_owner(client)
            await save(h, (await finished(owner)).model_copy(update={"status": "ACTIVE", "report": None}))
            assert await retry(client, auth) == (409, "INVALID_TRANSITION")
    asyncio.run(scenario())
