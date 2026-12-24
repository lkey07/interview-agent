"""A second reading of each answer, next to the interviewer's own.

After a few questions the interviewer lets false statements and unproven results pass, because it reads
the answer among everything said before. This call sees only what was asked and the answer. It runs while
the interviewer decides, so the candidate hardly waits for it, and it may fail without consequence.
What it takes for false is kept: the fact checker looks it up, and the graders weigh what stays open."""

import asyncio
from typing import NamedTuple

from pydantic import BaseModel, Field

from .contracts import AnswerDoubt
from .llm import Budget
from .privacy import Redactor
from .prompt_guard import wrap_candidate_response
from .prompting import structured
from .quotes import locate_quote
from .telemetry import record_error

# Its own small budget: when the model is overloaded the interviewer needs its retries for itself.
MAX_REQUESTS = 4
TIMEOUT_S = 15
# How long to wait for the check once the interviewer has decided; mostly it is there already.
GRACE_S = 4
# After a follow-up nothing is decided with the result.
FOLLOW_UP_GRACE_S = 1


class Claim(BaseModel):
    words: str = Field(description='A technical statement copied from the answer.')
    truth: str = Field(description='What is actually the case, in at most 15 words.')
    false: bool = Field(description='True only when documentation or basic theory contradicts the words.')


class AnswerCheck(BaseModel):
    claims: list[Claim] = Field(description='The technical statements of the answer, in order.')
    unproven_result: str | None = Field(default=None, description='Copied from the answer, or null.')


class Doubt(NamedTuple):
    words: str
    false: bool  # Else a result without proof.
    truth: str = ''


async def doubtful_words(state, answer: str, settings, dependencies) -> list[Doubt]:
    """The words of the answer that are false, and then a result without proof."""
    planned = state.current_question.text
    try:
        found = await structured(dependencies.model, 'answer_check', {
            'role': state.config.role, 'level': state.config.level,
            'question': state.pending_question,
            **({'follows_up_on': planned} if state.followup_count else {}), 'answer': wrap_candidate_response(answer),
        }, AnswerCheck, settings, Budget(max_requests=MAX_REQUESTS, timeout=TIMEOUT_S), Redactor(dependencies.privacy))
    except Exception as exc:
        record_error('check_answer', exc)
        return []
    doubts = [*(Doubt(claim.words, True, claim.truth) for claim in found.claims if claim.false),
              Doubt(found.unproven_result or '', False)]
    return [doubt for doubt in doubts if locate_quote(doubt.words, answer)]


def asks_about(span: str | None, words: str, answer: str) -> bool:
    """Whether the part of the answer that a follow-up asks about touches these words."""
    asked, meant = (locate_quote(text, answer) for text in (span, words))
    if not asked or not meant:
        return False
    start, other = answer.find(asked), answer.find(meant)
    return start < other + len(meant) and other < start + len(asked)


def keep_doubts(state, turn, doubts: list[Doubt]) -> None:
    """Remember what looked false in this answer until the interview is graded."""
    state.doubts += [AnswerDoubt(question_id=turn.question_id, turn_id=turn.turn_id, words=doubt.words, truth=doubt.truth)
                     for doubt in doubts if doubt.false]


def open_doubts(state) -> list[AnswerDoubt]:
    """The doubts about which the fact checker found no evidence either way."""
    said = {turn.turn_id: turn.text for turn in state.transcript}
    return [doubt for doubt in state.doubts if not any(
        check.turn_id == doubt.turn_id and asks_about(check.claim, doubt.words, said.get(doubt.turn_id, ''))
        for check in state.fact_checks or [])]


async def result_of(check: asyncio.Task, follow_up: bool = False) -> list[Doubt]:
    """What the check found, or nothing when the candidate would have to wait too long for it."""
    try:
        await asyncio.wait({check}, timeout=FOLLOW_UP_GRACE_S if follow_up else GRACE_S)
        return check.result() if check.done() else []
    finally:
        check.cancel()
