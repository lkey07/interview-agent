"""The questions written for one candidate and one job.

The application decides what each question is about: the candidate's own work, a line of the job
description or a passage of their code. The model words it and notes what a good answer covers, a second
call checks it, and a question that does not pass is written again. What still fails is left out for the
caller to replace, so one bad question never costs the candidate the interview.
"""

from typing import Literal, NamedTuple

from pydantic import BaseModel, Field

from .contracts import EvidenceChunk, SourceRef
from .errors import CoreError
from .language import MAX_QUESTION_WORDS
from .prompting import structured
from .sources import locate, question_problem
from .telemetry import record_event

ROUNDS = 3


class Slot(BaseModel):
    """What one question has to be about."""
    slot: int
    competency_id: str = Field(exclude=True)
    competency: str
    source: Literal['cv', 'job', 'code']
    # 'cv': the line of the CV to ask about.
    evidence: str | None = None
    # 'cv' and 'job': what the job description asks for here, the most important first.
    requirements: list[str] = Field(default_factory=list)
    # 'code': the passage, what the investigator noticed there and what is worth asking.
    ref: SourceRef | None = Field(default=None, exclude=True)
    code: str | None = None
    observation: str | None = None
    question_angle: str | None = None


class _Written(BaseModel):
    slot: int
    quote: str = Field(description='The words the question is about, copied exactly, one line at most.')
    question: str
    answer_points: list[str] = Field(description='2 to 4 things a good answer says, one short sentence each.')
    topic: str = Field(description='What the question tests, 2 to 5 words.')


class _Questions(BaseModel):
    questions: list[_Written]


class _Verdict(BaseModel):
    slot: int
    problem: str = Field(description='The first problem found and its repair in one sentence, or "none".')
    ok: bool


class _Verdicts(BaseModel):
    questions: list[_Verdict]


class WrittenQuestion(NamedTuple):
    text: str
    refs: list[SourceRef]
    answer_points: list[str]
    topic: str


async def write_questions(slots: list[Slot], passages: dict[str, list[EvidenceChunk]], *, language: str, about: dict,
                          already_asked: list[str], ctx, budget, settings, dependencies, redactor,
                          ) -> dict[int, WrittenQuestion]:
    """A question for each slot that got a good one. ``passages`` are the CV, README and JD, ``about`` the
    role and level of the interview and what the candidate wishes."""
    data = {**about, 'write_in': 'Vietnamese' if language == 'vi' else 'English',
            # A model does not count well: asking for fewer keeps the questions within the limit.
            'max_words': MAX_QUESTION_WORDS[language] * 3 // 4, 'already_asked': already_asked,
            'cv': [chunk.text for chunk in passages['cv']],
            'readme': [{'label': chunk.label, 'text': chunk.text} for chunk in passages['readme']],
            'job_description': [chunk.text for chunk in passages['jd']]}
    accepted: dict[int, WrittenQuestion] = {}
    open_slots, rejected = list(slots), []
    for attempt in range(ROUNDS):
        try:
            reply = await structured(dependencies.model, 'write_questions', {
                **data, 'slots': [slot.model_dump(exclude_defaults=True) for slot in open_slots],
                **({'accepted': [item.text for item in accepted.values()], 'rejected': rejected} if rejected else {}),
            }, _Questions, settings, budget, redactor)
        except CoreError as exc:
            if not attempt or exc.code == 'DEADLINE_EXCEEDED':
                raise
            break  # The questions that did pass are kept.
        written = {item.slot: item for item in reply.questions}
        drafts: dict[int, WrittenQuestion] = {}
        problems: dict[int, str] = {}
        for slot in open_slots:
            item = written.get(slot.slot)
            draft, problem = _draft(item, slot, passages, language, [
                *already_asked, *(kept.text for kept in (*accepted.values(), *drafts.values()))])
            if problem:
                problems[slot.slot] = problem
            else:
                drafts[slot.slot] = draft
        problems |= await _check(drafts, open_slots, data, ctx, budget, settings, dependencies, redactor)
        accepted |= {key: draft for key, draft in drafts.items() if key not in problems}
        rejected = [{'slot': key, 'question': written[key].question if key in written else None, 'problem': problem}
                    for key, problem in problems.items()]
        for item in rejected:
            await record_event('error', 'question_rejected', session_id=ctx.session_id, run_id=ctx.run_id, status='error',
                               error='QUESTION_REJECTED', details={'attempt': attempt + 1, **item}, sink=dependencies.trace)
        open_slots = [slot for slot in open_slots if slot.slot in problems]
        if not open_slots:
            break
    return accepted


def _draft(item: _Written | None, slot: Slot, passages, language: str, taken: list[str],
           ) -> tuple[WrittenQuestion | None, str | None]:
    """The question with its citation, or what the application itself can tell is wrong with it."""
    if item is None:
        return None, 'No question was written for this slot.'
    text = ' '.join(item.question.split())
    if problem := question_problem(text, language, quote=item.quote):
        return None, problem
    if text.casefold() in {other.casefold() for other in taken}:
        return None, 'The same question is asked already.'
    kinds = ('cv', 'readme') if slot.source == 'cv' else ('jd', 'cv', 'readme')
    ref = slot.ref or locate(item.quote, [chunk for kind in kinds for chunk in passages[kind]])
    if ref is None:
        return None, f'quote is not in the {"CV" if slot.source == "cv" else "job description or CV"}. Copy it exactly.'
    points = [point.strip() for point in item.answer_points if point.strip()]
    if len(points) < 2:
        return None, 'answer_points needs at least two points.'
    return WrittenQuestion(text, [ref], points[:4], item.topic.strip()), None


async def _check(drafts: dict[int, WrittenQuestion], slots, data, ctx, budget, settings, dependencies, redactor,
                 ) -> dict[int, str]:
    """Slot -> what a second reader finds wrong. Without an answer the questions are asked unchecked."""
    if not drafts:
        return {}
    by_slot = {slot.slot: slot for slot in slots}
    try:
        reply = await structured(dependencies.model, 'check_questions', {
            **{key: data[key] for key in ('role', 'level', 'cv', 'readme', 'job_description', 'already_asked')},
            'questions': [{
                'slot': key, 'competency': by_slot[key].competency, 'source': by_slot[key].source,
                'based_on': draft.refs[0].quote, **({'code': by_slot[key].code} if by_slot[key].code else {}),
                'question': draft.text, 'answer_points': draft.answer_points,
            } for key, draft in drafts.items()],
        }, _Verdicts, settings, budget, redactor)
    except CoreError as exc:
        if exc.code == 'DEADLINE_EXCEEDED':
            raise
        await record_event('error', 'check_questions', session_id=ctx.session_id, run_id=ctx.run_id, status='error',
                           error=exc.code, sink=dependencies.trace)
        return {}
    return {item.slot: item.problem for item in reply.questions if not item.ok and item.slot in drafts}
