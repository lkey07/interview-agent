"""Answers are checked while the last question is answered, so that grading has less to wait for."""

import asyncio
from types import SimpleNamespace

import pytest
from council_fakes import QUESTIONS, make_state

from interview_core import early_checks
from interview_core.contracts import (
    CallContext,
    FactCheck,
    FactSource,
    PartCoverage,
    Turn,
)
from interview_core.early_checks import EarlyChecks

CTX = CallContext(owner_id="candidate", session_id="graded-session", run_id="r", operation_id="o")
FIRST, SECOND, LAST = ("q-db-1", "q-api-1", "q-qa-1")


@pytest.fixture
def checked(monkeypatch):
    """The questions of every round of checks; ``checked.fail`` makes the next round fail."""
    rounds = SimpleNamespace(asked=[], fail=False)

    async def facts(state, questions, ctx, settings, dependencies):
        ids = [question.question_id for question in questions]
        rounds.asked.append(ids)
        failed, rounds.fail = rounds.fail, False
        source = FactSource(kind="docs", title="t", url="https://x.org", quote="q")
        return None if failed else [FactCheck(question_id=key, turn_id=f"u-{key}", claim="c", verdict="correct",
                                              explanation="e", sources=[source]) for key in ids]

    async def parts(state, questions, settings, dependencies):
        return [PartCoverage(question_id=question.question_id, parts=2, unanswered=[]) for question in questions]
    monkeypatch.setattr(early_checks, "check_facts", facts)
    monkeypatch.setattr(early_checks, "check_parts", parts)
    return rounds


def interview(*answered):
    state = make_state({key: f"answer to {key}" for key in answered},
                       [item for item in QUESTIONS if item[0] in (FIRST, SECOND, LAST)])
    state.config.kind, state.status, state.question_index = "technical", "ACTIVE", len(answered)
    return state


def run(state, change=None):
    async def play():
        early = EarlyChecks(None, SimpleNamespace(runs=None))
        early.start(state)
        early.start(state)  # A follow-up to the last question starts nothing new.
        await asyncio.sleep(0.01)
        state.transcript.append(Turn(turn_id="u-last", role="user", question_id=LAST, text="the last answer"))
        if change:
            change(state)
        return await early.finish(state, CTX)
    facts, parts = asyncio.run(play())
    assert sorted(item.question_id for item in facts) == sorted(item.question_id for item in parts)
    return [item.question_id for item in facts]


def test_only_the_last_answer_is_left_to_check(checked):
    assert run(interview(FIRST, SECOND)) == [FIRST, SECOND, LAST]
    assert checked.asked == [[FIRST, SECOND], [LAST]]


def test_an_answer_given_again_is_checked_again(checked):
    def redo(state):
        next(turn for turn in state.transcript if turn.role == "user" and turn.question_id == SECOND).text = "a better answer"
    assert sorted(run(interview(FIRST, SECOND), redo)) == sorted([FIRST, SECOND, LAST])
    assert checked.asked == [[FIRST, SECOND], [SECOND, LAST]]


def test_everything_is_checked_at_the_end_when_the_early_checks_failed(checked):
    checked.fail = True
    assert run(interview(FIRST, SECOND)) == [FIRST, SECOND, LAST]
    assert checked.asked == [[FIRST, SECOND], [FIRST, SECOND, LAST]]


@pytest.mark.parametrize("change", [{"question_index": 1}, {"status": "PAUSED"}, {"kind": "behavioral"}])
def test_nothing_is_checked_early_in_other_moments(checked, change):
    state = interview(FIRST, SECOND)
    for name, value in change.items():
        setattr(state.config if name == "kind" else state, name, value)
    run(state)
    assert checked.asked == [[FIRST, SECOND, LAST]]
