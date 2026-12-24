"""A second reading of each answer, next to the interviewer's own.

After a few questions the interviewer lets false statements and unproven results pass, because it reads
the answer among everything said before. This call sees only the question and the answer. It runs while
the interviewer decides, so the candidate hardly waits for it, and it may fail without consequence."""

import asyncio

from pydantic import BaseModel, Field

from .llm import Budget
from .privacy import Redactor
from .prompt_guard import wrap_candidate_response
from .prompting import structured
from .quotes import locate_quote
from .telemetry import record_event

# Its own small budget: when the model is overloaded the interviewer needs its retries for itself.
MAX_REQUESTS = 4
TIMEOUT_S = 15
# How long to wait for the check once the interviewer wants to move on; mostly it is there already.
GRACE_S = 4


class Claim(BaseModel):
    words: str = Field(description='A technical statement copied from the answer.')
    truth: str = Field(description='What is actually the case, in at most 15 words.')
    false: bool = Field(description='True only when documentation or basic theory contradicts the words.')


class AnswerCheck(BaseModel):
    claims: list[Claim] = Field(description='The technical statements of the answer, in order.')
    unproven_result: str | None = Field(default=None, description='Copied from the answer, or null.')


async def doubtful_words(state, answer: str, ctx, settings, dependencies) -> str | None:
    """The words of the answer that are false, or else a result without proof; None when there are none."""
    try:
        found = await structured(dependencies.model, 'answer_check', {
            'role': state.config.role, 'level': state.config.level,
            'question': state.pending_question, 'answer': wrap_candidate_response(answer),
        }, AnswerCheck, settings, Budget(max_requests=MAX_REQUESTS, timeout=TIMEOUT_S), Redactor(dependencies.privacy))
    except Exception as exc:
        await record_event('error', 'check_answer', session_id=ctx.session_id, run_id=ctx.run_id, status='error',
                           error=getattr(exc, 'code', None) or type(exc).__name__,
                           sink=getattr(dependencies, 'trace', None))
        return None
    return next((words for words in (*(claim.words for claim in found.claims if claim.false), found.unproven_result)
                 if words and locate_quote(words, answer)), None)


async def result_of(check: asyncio.Task) -> str | None:
    """What the check found, or None when the candidate would have to wait too long for it."""
    try:
        await asyncio.wait({check}, timeout=GRACE_S)
        return check.result() if check.done() else None
    finally:
        check.cancel()
