"""Which parts of a question an answer left out ("how do you find AND fix ...").

Graders overlook this: asked within the grading itself, they quoted the question, or the answer to the
other part, as coverage. So a small call looks at nothing else, and all graders get its result. One call
per question: with a whole interview at once the model joined the parts or accepted any quote.
"""

import asyncio
import re

from pydantic import BaseModel, Field

from .answers import answers_question, is_dont_know_turn, is_skip_turn
from .contracts import PartCoverage
from .llm import Budget
from .privacy import Redactor
from .prompting import structured
from .quotes import locate_quote
from .telemetry import record_event, span

TIMEOUT_S = 25
PARALLEL = 3
# Without any of these a question asks for one thing.
_JOINS = re.compile(r'\b(?:và|rồi|hoặc|and|or)\b|[,;:]|\?.*\?', re.IGNORECASE | re.DOTALL)


class _Part(BaseModel):
    part: str = Field(min_length=1, max_length=200)
    says: str | None = Field(description='What the candidate tells about exactly this part, in a few words, or null.')
    answer_quote: str | None = Field(description='Verbatim span of the answer that answers this part, or null.')


class _Parts(BaseModel):
    parts: list[_Part] = Field(max_length=6)


async def check_parts(state, questions, ctx, settings, dependencies) -> list[PartCoverage]:
    """The questions with several parts, and the parts without an answer. Optional, like the fact check."""
    answers: dict[str, list[str]] = {}
    for turn in state.transcript:
        if answers_question(turn) and turn.text.strip() and not is_skip_turn(turn) and not is_dont_know_turn(turn):
            answers.setdefault(turn.question_id, []).append(turn.text)
    asked = [question for question in questions if question.question_id in answers and _JOINS.search(question.text)]
    if not asked or not hasattr(getattr(dependencies, 'model', None), 'structured'):
        return []
    running = asyncio.Semaphore(PARALLEL)

    async def check(question) -> PartCoverage | None:
        said = answers[question.question_id]
        try:
            async with running, asyncio.timeout(TIMEOUT_S):
                reply = await structured(dependencies.model, 'answer_parts', {'question': question.text, 'answer': said},
                                         _Parts, settings, Budget(max_requests=2, timeout=TIMEOUT_S),
                                         Redactor(dependencies.privacy))
        except Exception as exc:
            await record_event('error', 'check_parts', session_id=ctx.session_id, run_id=ctx.run_id, status='error',
                               error=getattr(exc, 'code', None) or type(exc).__name__, sink=getattr(dependencies, 'trace', None))
            return None
        if len(reply.parts) < 2:
            return None
        return PartCoverage(question_id=question.question_id, parts=len(reply.parts), unanswered=[
            part.part for part in reply.parts
            if not part.says or not any(locate_quote(part.answer_quote, text) for text in said)])

    async with span('step', 'check_parts'):
        return [found for found in await asyncio.gather(*map(check, asked)) if found]
