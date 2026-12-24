"""What a candidate tells about their own work is noted for the next interview, and is theirs to change."""

import asyncio
from types import SimpleNamespace

import httpx
import pytest
from council_fakes import (
    BEHAV,
    CRITIC,
    TECH,
    NoopPrivacy,
    ScriptedGrader,
    make_state,
    run_council,
)
from fastapi import FastAPI

from interview_app.adapters.storage.memory_store import InMemoryCandidateMemoryStore
from interview_app.api.memory import register_memory_routes
from interview_core.config import CoreSettings
from interview_core.contracts import MemorySessionRecord
from interview_core.errors import CoreError
from interview_core.llm import Budget
from interview_core.memory_guard import MAX_TOLD, merge_session_into_memory
from interview_core.told import TIMEOUT_S, what_was_told

SAID = "Index giúp tìm nhanh. Ở cửa hàng ShopX em chuyển gửi email sang hàng đợi vì trang thanh toán bị chậm."
QUOTE = "em chuyển gửi email sang hàng đợi"
NOTE = "Bạn đã chuyển việc gửi email của ShopX sang hàng đợi."


class Model:
    def __init__(self, *notes, error=None):
        self.notes, self.error, self.seen = notes, error, []

    async def structured(self, messages, schema, budget):
        self.seen.append(str(messages[-1].content))
        if self.error:
            raise self.error
        return schema.model_validate({"notes": [{"quote": quote, "text": text} for quote, text in self.notes]})


def told(*notes, answers=None, kind="technical", known=(), error=None, seconds=60):
    model, state = Model(*notes, error=error), make_state(answers or {"q-db-1": SAID, "q-db-2": "Em không biết ạ."})
    state.config.kind = kind
    deps = SimpleNamespace(model=model, privacy=NoopPrivacy())
    return asyncio.run(what_was_told(state, list(known), CoreSettings(), deps, Budget(timeout=seconds))), model


def test_a_note_needs_the_words_of_an_answer():
    notes, model = told((QUOTE, NOTE), ("em dẫn dắt nhóm mười người", "Bạn đã dẫn dắt nhóm mười người."))
    assert notes == [("DATABASE", NOTE)]
    assert "ShopX" in model.seen[0] and "không biết" not in model.seen[0]


@pytest.mark.parametrize("text", [
    "Bạn tên Nguyễn Văn An, email an.nguyen@example.com.", "Bạn đã kết hôn và làm ở ShopX.", "x" * 300, " "])
def test_a_personal_or_endless_note_is_dropped(text):
    assert told((QUOTE, text), (QUOTE, NOTE))[0] == [("DATABASE", NOTE)]


def test_nothing_is_noted_twice():
    assert told((QUOTE, NOTE), (QUOTE, NOTE))[0] == [("DATABASE", NOTE)]
    assert told((QUOTE, NOTE), known=[NOTE])[0] == []


@pytest.mark.parametrize("case", [
    {"kind": "live_code"}, {"kind": "system_design"},  # About a given problem, not about the candidate.
    {"answers": {"q-db-1": "Em không biết ạ."}},
    {"seconds": TIMEOUT_S},  # A graded report must not be lost to the time limit.
])
def test_the_model_is_not_asked_without_need(case):
    notes, model = told((QUOTE, NOTE), **case)
    assert notes == [] and model.seen == []


def test_a_failure_only_means_no_notes():
    assert told(error=CoreError("MODEL_UNAVAILABLE", status=503))[0] == []


def merged(memory, day, notes):
    return merge_session_into_memory(memory, candidate_id="c", now_ts=1_800_000_000 + day, improvement_plan_text="", told=notes,
                                     session=MemorySessionRecord(session_id=f"s{day}", date=f"2027-01-{day:02}T00:00:00Z",
                                                                 role="Backend Developer", scores={"DATABASE": 4}))


def test_the_notes_are_written_while_the_feedback_is():
    clock = SimpleNamespace(now=lambda: 1_700_000_000.0)
    memory, model = InMemoryCandidateMemoryStore(clock=clock), Model((QUOTE, NOTE))
    state = make_state({"q-db-1": SAID})
    state.config.kind, state.fact_checks = "technical", []
    together = []

    class Feedback:
        async def generate_feedback(self, ctx, request):
            async with asyncio.timeout(5):
                while not model.seen:
                    await asyncio.sleep(0)
            together.append(True)
            raise CoreError("INVALID_MODEL_OUTPUT")  # Notes do not depend on the feedback either.

    status, report = asyncio.run(run_council(state, {gid: ScriptedGrader({"DATABASE": 3}) for gid in (TECH, BEHAV, CRITIC)},
                                             model=model, memory=memory, feedback=Feedback(), clock=clock, settings=CoreSettings()))
    assert together and status == 200 and report.warnings == ["PRACTICE_FEEDBACK_UNAVAILABLE"]
    assert [note.text for note in asyncio.run(memory.memory_read(state.owner_id)).told] == [NOTE]


def test_the_newest_notes_are_kept_and_grading_again_replaces_them():
    memory = None
    for day in range(1, 8):
        memory = merged(memory, day, [("DATABASE", f"Bạn đã làm dự án {day}{letter}.") for letter in "abcd"])
    assert len(memory.told) == MAX_TOLD and memory.told[0].text == "Bạn đã làm dự án 7a." and memory.told[0].session_id == "s7"
    again = merged(memory, 7, [("DATABASE", "Bạn đã làm dự án khác.")])
    assert [note.text for note in again.told if note.session_id == "s7"] == ["Bạn đã làm dự án khác."]


def test_the_candidate_changes_and_forgets_notes():
    async def resolve(token):
        return SimpleNamespace(owner_id="c")

    async def run():
        memories, app = InMemoryCandidateMemoryStore(), FastAPI()
        register_memory_routes(app, memory_store=memories, identity=SimpleNamespace(resolve=resolve),
                               clock=SimpleNamespace(now=lambda: 1_800_000_000), catalog=SimpleNamespace(competencies={}))
        await memories.memory_write("c", merged(None, 1, [("DATABASE", f"Bạn đã làm {name}.") for name in "ABC"]))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test",
                                     headers={"Authorization": "Bearer c"}) as client:
            await client.put("/api/v1/memory", json={"target_role": "AI Engineer"})
            assert len((await memories.memory_read("c")).told) == 3  # Changing something else leaves them alone.
            saved = (await client.put("/api/v1/memory", json={"told": [
                {"note_id": "s1-1", "text": "Bạn đã làm A bằng Go."}, {"note_id": "s1-2", "text": " "},
                {"note_id": "made-up", "text": "Bạn là chuyên gia."}]})).json()["memory"]["told"]
        assert [(note["note_id"], note["text"]) for note in saved] == [("s1-1", "Bạn đã làm A bằng Go.")]

    asyncio.run(run())
