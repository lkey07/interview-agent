"""The coach agent: works on the candidate's weak points across interviews until they are gone.

After an interview it looks at what went wrong, picks a way to work on it, writes exercises and
leaves a question for the next interview. That interview decides whether it worked: the score comes
from the graders, never from the coach. When a weak point stays, the coach has to try another way.
"""

import asyncio
import json
import re
import secrets
from collections.abc import Awaitable, Callable, Iterator
from difflib import SequenceMatcher
from statistics import fmean
from typing import Any, Literal, NamedTuple, get_args
from uuid import uuid4

from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field, ValidationError, create_model, model_validator

from .agent_loop import InvalidToolUse, declare_tool, run_agent
from .answers import answers_question, is_skip_turn
from .contracts import (
    CandidateMemory,
    CoachApproach,
    CoachExercise,
    CoachFocus,
    CoachPlan,
    ExerciseAttempt,
    QueuedTopic,
    ReadingLink,
    RecheckResult,
    ReferencePassage,
    SessionState,
)
from .errors import CoreError
from .fact_checking import RUN_PYTHON, SEARCH_DOCS, RunPython, SearchDocs
from .language import (
    MAX_QUESTION_WORDS,
    has_vietnamese_diacritics,
    has_vietnamese_prose,
)
from .llm import Budget
from .memory_guard import iso_from_timestamp
from .ports import SANDBOX_BUSY
from .privacy import Redactor
from .prompt_guard import wrap_candidate_response
from .prompting import prompt, structured
from .quotes import closest_words, locate_in_any, locate_quote
from .sources import has_protected_attribute_question

MAX_ACTIVE = 2
SOLVED_SCORE = 4.0
IMPROVED_BY = 0.5
# Compared with when the candidate named the weakness and no answer was ever graded.
ASSUMED_BASELINE = 2.5
MAX_STEPS = 14
MAX_QUOTE = 500
# After this many reviews the coach's wording is accepted as it is.
MAX_REVIEWS = 4
DEFAULT_DAYS = 3
TIMEOUT_S = 240
PAST_SESSIONS = 3

APPROACHES: dict[str, str] = {
    'foundations': 'go back to the simpler idea underneath that is missing',
    'worked_example': 'study one complete, explained solution, then redo a variation alone',
    'contrast': 'put it side by side with what the candidate confuses it with',
    'hands_on': 'write and run Python or SQL that shows the behaviour',
    'scenario': 'decide what to do in a concrete failure or design situation',
    'teach_back': 'explain it to a beginner in their own words, with an example',
}
assert set(APPROACHES) == set(get_args(CoachApproach))

_THIRD_PERSON = re.compile(r'\b(?:ứng viên|the candidate)\b', re.IGNORECASE)
_INTERNAL = re.compile(r'\b(?:teach[_-]back|hands_on|worked_example|foundations|sandbox|focus_id|recheck)\b', re.IGNORECASE)
_LABEL = re.compile(rf"\s*\((?:{'|'.join(APPROACHES)})\)", re.IGNORECASE)

# A point has to be the fact itself: the checker looks for it in an answer, and the graders score with it.
_INSTRUCTION = re.compile(
    r'^\s*(?:(?:nêu|giải thích|hiểu|xác định|phân biệt|chỉ ra|đưa ra|trình bày|nhận diện|nhận ra|nhận biết|biết|đề xuất|xác nhận|'
    r'mô tả|đề cập|nhắc|cho biết|so sánh|nói|làm rõ|khẳng định|nhấn mạnh)(?: được| rõ| đúng| ra| tới| đến| cách)*'
    r'|explains?|states?|identif(?:y|ies)|understands?|knows?|describes?|mentions?|names?|distinguish(?:es)?|recogni[sz]es?|'
    r'compares?|gives?|shows?|proposes?|clarif(?:y|ies))\b', re.IGNORECASE)
_THAT = re.compile(r'\s+(?:that|rằng)\s+(?=\S)', re.IGNORECASE)
# "Nêu rõ PATCH là phương thức ..." is the fact as well, unlike "Nêu rõ cơ chế của PATCH".
_SAID = re.compile(
    r'\s*(?:nêu|giải thích|chỉ ra|trình bày|xác định|nói|khẳng định|nhấn mạnh)(?: được| rõ| đúng| ra)*\s+'
    r'(?!(?:được|rõ|đúng|ra|cơ chế|cách|vì sao|tại sao|lý do|sự|vai trò|ảnh hưởng|nguyên nhân|khái niệm|các|những|\S+ nào)\b)'
    r'(?=\S.*\s(?:là|không|phải|dẫn đến|giúp|làm|sẽ|cần|do)\s)', re.IGNORECASE)
# "Why is X a problem?" already says that X is one. Light models write such questions again and again and their own review
# misses them, so the common wordings are caught by rule.
_TELLS = re.compile(
    r'\b(?:tại sao|vì sao|lý do)\b(?=[^.?!]*\w)[^.?!]*?\b(?:lại|không an toàn|không nên|nguy hiểm|rủi ro|sai|lỗi|quan trọng|tốt hơn|'
    r'kém hơn|chậm hơn|nhanh hơn)\b'
    r'|\b(?:rủi ro tiềm ẩn|nguy hiểm|quan niệm|lầm tưởng|hiểu lầm|ngộ nhận)\b'
    r'|\bwhy\b[^.?!]*?\b(?:wrong|bad|unsafe|dangerous|risky|important|better|worse|slower|faster|not safe|should not|shouldn.t|'
    r'problematic|critical(?! section)|a (?:problem|mistake|risk))\b|\b(?:misconception|common mistake|contrary to)\b', re.IGNORECASE)
# A question about what happens or whether something is so is not an answer, although the reviewer often quotes one.
_NEUTRAL = re.compile(
    r'\b(?:điều gì|chuyện gì|what (?:happens|will happen|would happen)|whether|(?:đúng|chính xác) hay sai)\b'
    r'|\bcó\b.*\b(?:không|chưa)\b\s*(?:\?|$|và)|(?-i:^(?:Is|Are|Do|Does|Did|Can|Will|Would)\b)', re.IGNORECASE)
# What an edited text has to keep: code between backticks. The tests of a code exercise also call functions by name.
_CODE = re.compile(r'```.*?```|`[^`]+`', re.DOTALL)
_CALLED = re.compile(r'\b\w+(?=\()')
_TIMING = re.compile(r'\b(?:perf_counter|timeit|time\.time|monotonic|process_time)\b')

# Loads an earlier interview of this candidate, or None when it no longer exists.
LoadSession = Callable[[str], Awaitable[SessionState | None]]


class _ReadHistory(BaseModel):
    competency_id: str


class _Exercise(BaseModel):
    kind: Literal['explain', 'code']
    task: str = Field(min_length=20, max_length=1_500, description='Complete instructions for the candidate.')
    minutes: int = Field(ge=3, le=45)
    solution: str = Field(min_length=20, max_length=3_000, description=(
        'explain: a model answer. code: only the working code, without tests.'))
    checklist: list[str] = Field(default_factory=list, max_length=4, description=(
        'explain: the 2 to 4 facts a good answer must contain, one each, written as the fact itself ("Every index has to be '
        'updated on each insert"), not as an instruction ("Explain the cost of an index"). code: leave empty.'))
    starter_code: str = Field(default='', max_length=2_000, description='code: what the candidate starts from.')
    tests: str = Field(default='', max_length=2_000, description=(
        "code: assert statements with messages, run directly below the candidate's code."))

    @model_validator(mode='after')
    def clean(self):
        """Models sometimes escape text twice, which turns its line breaks into letters."""
        self.checklist = [_as_fact(point) for point in self.checklist]
        if self.kind == 'code':
            self.checklist = []
        for name in ('task', 'solution', 'starter_code', 'tests'):
            code = getattr(self, name)
            # A task may well be about the characters \n, but not about two of them in a row.
            if '\n' not in code and ('\\n\\n' if name == 'task' else '\\n') in code:
                setattr(self, name, code.replace('\\n', '\n').replace('\\"', '"').replace("\\'", "'"))
        return self


class _WeakPoint(BaseModel):
    focus_id: str | None = Field(default=None, description=(
        'Copied from open_weak_points, or from solved_before when that weak point is back. Null for a new one.'))
    competency_id: str
    weak_point: str = Field(min_length=10, max_length=400, description=(
        'The single idea that is missing or wrong. Two ideas are two weak points.'))
    quote: str = Field(max_length=MAX_QUOTE, description=(
        'New weak point: copied verbatim from the answer that shows it. Empty when nothing was answered on it.'))
    about: Literal['python', 'sql', 'other'] = Field(description=(
        'What the weak point is about. python: Python itself, or an algorithm. sql: databases, queries, indexes, transactions. '
        'other: another language, framework or system, such as C#, Java, React or Docker, and everything that is not code; '
        'show a few lines of the real thing in an exercise when it has code.'))
    approach: CoachApproach
    reason: str = Field(min_length=10, max_length=500, description='To the candidate: why this way, and what changed.')
    reading: list[str] = Field(default_factory=list, max_length=2, description='passage_id values from search_docs.')
    exercises: list[_Exercise] = Field(min_length=1, max_length=3, description=(
        'Usually two: the first is quick and easy to start, the next one uses the idea in a real case.'))
    recheck_question: str = Field(min_length=15, max_length=500, description=(
        'One new interview question that only someone who has understood the weak point answers well.'))
    recheck_points: list[str] = Field(min_length=2, max_length=4, description=(
        'The facts and decisions a good answer to it contains, each written as the fact itself.'))

    @model_validator(mode='before')
    @classmethod
    def shorten(cls, data):
        """A quote that is too long is still what was said. Light models leave out what the schema calls optional, so it is
        not; whether one is needed is decided later."""
        if isinstance(data, dict):
            data = {'quote': '', **data}
            if isinstance(quote := data['quote'], str) and len(quote) > MAX_QUOTE:
                data['quote'] = quote[:MAX_QUOTE].rsplit(maxsplit=1)[0]
        return data

    @model_validator(mode='after')
    def clean(self):
        self.recheck_points = [_as_fact(point) for point in self.recheck_points]
        for part, name in ((self, 'weak_point'), (self, 'reason'), (self, 'recheck_question'), *((e, 'task') for e in self.exercises)):
            setattr(part, name, _LABEL.sub('', getattr(part, name)))
        return self


def _parts_of(model: type[BaseModel], name: str, **own) -> type[BaseModel]:
    """The fields of ``model`` again, all optional, next to those in ``own``."""
    return create_model(name, **own, **{
        key: (field.annotation | None, Field(default=None, description=field.description))
        for key, field in model.model_fields.items() if key not in own})


_ExerciseCorrection = _parts_of(_Exercise, '_ExerciseCorrection', number=(int | None, Field(
    default=None, ge=1, le=3, description='The exercise to change. The next free number adds one, which then needs every part.')))
_Correction = _parts_of(
    _WeakPoint, '_Correction', draft=(str, Field(description='The name save_weak_point gave it, such as draft-1.')),
    exercises=(list[_ExerciseCorrection], Field(default_factory=list, description=(
        'Only the exercises that change, each with its number and the parts that change.'))))


class _Wording(BaseModel):
    id: str
    wrong_answer: str = Field(max_length=400, description='What someone who still has the weak point would answer, in one sentence.')
    told: str | None = Field(default=None, max_length=400, description=(
        'Copied verbatim from the text: the words that say or take for granted that wrong_answer is wrong. Null if there are none.'))


class _Review(BaseModel):
    several_ideas: bool
    wordings: list[_Wording]
    off_target: bool
    fair_points: list[int]
    quiz_exercises: list[int]
    useful_passages: list[str]
    advice: str = Field(default='', max_length=300)


class _Fault(NamedTuple):
    """A text that needs other words."""
    place: str
    code: str  # For the trace.
    problem: str


class _EditedText(BaseModel):
    id: str
    text: str = Field(min_length=5, max_length=1_500)


class _Edited(BaseModel):
    texts: list[_EditedText]


class _Queued(BaseModel):
    competency_id: str
    reason: str = Field(min_length=5, max_length=300)


class _Finish(BaseModel):
    summary: str = Field(min_length=20, max_length=900, description=(
        'To the candidate, in three to five sentences: where they stand, what they work on now and why, what changed '
        'since last time.'))
    queue: list[_Queued] = Field(default_factory=list, max_length=6, description='Weak competencies for later, in order.')
    next_interview_in_days: int = Field(ge=1, le=21)


_READ_HISTORY = declare_tool('read_history', 'Earlier questions, answers and scores of one competency.', _ReadHistory)
_SAVE_WEAK_POINT = declare_tool('save_weak_point', (
    'Save one weak point with its exercises and the question for the next interview. Call it once per weak point.'), _WeakPoint)
_CORRECT_WEAK_POINT = declare_tool('correct_weak_point', (
    'Correct a weak point that was not saved. Send only the parts that change; everything else is kept.'), _Correction)
_FINISH_PLAN = declare_tool('finish_plan', 'End the work after every weak point is saved.', _Finish)


# -- what an interview showed ------------------------------------------------------------------

def question_score(report, question_id: str) -> float | None:
    """The graders' score of one answer, from 1 to 5; None when it was not answered or not graded."""
    item = next((e for e in report.question_evaluations if e.question_id == question_id), None)
    return round(fmean((item.accuracy, item.completeness, item.explanation)), 2) if item and item.status == 'scored' else None


def answers_of(state: SessionState, question_id: str) -> list[str]:
    return [turn.text for turn in state.transcript if turn.question_id == question_id and answers_question(turn)
            and turn.text.strip() and not is_skip_turn(turn)]


def apply_rechecks(plan: CoachPlan, state: SessionState, memory: CandidateMemory) -> None:
    """Record what this interview says about each open weak point. The coach has no part in this."""
    levels = {item.competency_id: item.score for item in state.report.competencies if item.status == 'scored'}
    for focus in plan.active:
        question = next((q for q in state.questions if q.recheck == focus.focus_id), None)
        score = question_score(state.report, question.question_id) if question else None
        if score is None:
            if levels.get(focus.competency_id, 0) >= SOLVED_SCORE:
                focus.status = 'solved'
            continue
        # A weak point that came back starts over from the answer that showed it.
        before = focus.rechecks[-1].score if focus.rechecks and focus.rechecks[-1].outcome != 'solved' else focus.baseline
        focus.rechecks.append(RecheckResult(
            session_id=state.session_id, at=plan.updated_at, question=question.text, score=score, approach=focus.approach,
            outcome='solved' if score >= SOLVED_SCORE else 'improved' if score - before >= IMPROVED_BY else 'stuck'))
        if score >= SOLVED_SCORE:
            focus.status = 'solved'
    for focus in plan.active:  # The candidate took it off the list, or the whole competency is fine by now.
        if focus.competency_id not in memory.weak_competencies:
            focus.status = 'closed'


def evidence(state: SessionState, competency_ids: set[str]) -> list[dict]:
    """Questions, answers and what the graders said about them."""
    practice = state.report.practice_feedback
    missing = {item.question_id: [point.expected_signal for point in item.missing_points]
               for item in (practice.question_feedbacks if practice else [])}
    comments = {item.question_id: item.comment for item in state.report.question_evaluations}
    asked = {turn.question_id for turn in state.transcript}
    return [{
        'question_id': q.question_id, 'competency_id': q.competency_id, 'question': q.text,
        'answer': [wrap_candidate_response(text) for text in answers_of(state, q.question_id)] or 'no answer',
        'score': question_score(state.report, q.question_id), 'comment': comments.get(q.question_id),
        'missing': missing.get(q.question_id, []),
        'verified': [{'statement': check.claim, 'verdict': check.verdict, 'explanation': check.explanation}
                     for check in state.report.fact_checks if check.question_id == q.question_id],
    } for q in state.questions if q.competency_id in competency_ids and q.question_id in asked]


def may_use(focus: CoachFocus) -> set[str]:
    """Ways still open for a weak point. One that was practised and did not help is not repeated."""
    everything = set(APPROACHES)
    if not focus.rechecks or focus.rechecks[-1].outcome != 'stuck' or not any(e.attempts for e in focus.exercises):
        return everything
    return everything - {result.approach for result in focus.rechecks} or everything - {focus.approach}


# -- the agent ---------------------------------------------------------------------------------

class Coach:
    def __init__(self, plan: CoachPlan, state: SessionState, memory: CandidateMemory, ctx, settings, budget, dependencies, *,
                 load: LoadSession, doc_sources: list[str]):
        self.plan, self.state, self.memory, self.ctx, self.d = plan, state, memory, ctx, dependencies
        self.settings, self.budget = settings, budget
        self.load, self.doc_sources = load, doc_sources
        self.sandbox = getattr(dependencies, 'coding_sandbox', None)
        self.topics = state.scenario_topics
        self.weak = set(memory.weak_competencies) & set(self.topics)
        # A weak point on a topic that this interview did not have waits as it is: there is nothing new to go by.
        self.open = {focus.focus_id: focus for focus in plan.active if focus.competency_id in self.weak}
        # When it had none of them, one more is taken in: a topic from another job description may never come back.
        self.room = max(MAX_ACTIVE - len(plan.active), 0 if self.open else 1)
        self.read = [state]  # The interviews the agent has seen; its quotes come from these.
        self.passages: dict[str, ReferencePassage] = {}
        self.saved: dict[str, CoachFocus] = {}
        self.drafts: dict[str, CoachFocus] = {}  # Usable, but the review still wanted better wording.
        self.unsaved: str | None = None  # The weak point whose last version was rejected.
        self.rejected: dict[str, dict] = {}  # Kept for the agent to correct, by the name it was given.
        # What was checked and found good stays good: exercises, and texts the reviewer had nothing to say about.
        self.passed: set[str] = set()
        self.fine: set[str] = set()
        self.ending: _Finish | None = None
        self.reviews = 0
        # Calls of one response run together, but the end of the work has to see what was saved before it.
        self.saving = asyncio.Lock()

    @property
    def earlier(self) -> list[str]:
        return [item.session_id for item in self.memory.sessions
                if (item.role, item.level) == (self.plan.role, self.plan.level)
                and item.kind == 'technical' and item.session_id != self.state.session_id][-PAST_SESSIONS:]

    @property
    def tools(self) -> list:
        return [*([_READ_HISTORY] if self.earlier else []), *([SEARCH_DOCS] if self.doc_sources else []),
                *([RUN_PYTHON] if self.sandbox else []), _SAVE_WEAK_POINT, _CORRECT_WEAK_POINT, _FINISH_PLAN]

    @property
    def write_in(self) -> str:
        return 'Vietnamese with full diacritics' if self.plan.language == 'vi' else 'English'

    def brief(self) -> dict:
        return {
            'language': self.plan.language, 'role': self.plan.role, 'level': self.plan.level,
            'approaches': APPROACHES, 'documentation': self.doc_sources,
            'weak_competencies': [{
                'competency_id': key, 'about': self.topics[key],
                'scores_so_far': [item.scores[key] for item in self.memory.sessions if key in item.scores],
            } for key in self.memory.weak_competencies if key in self.weak],
            'latest_interview': evidence(self.state, self.weak),
            'open_weak_points': [{
                'focus_id': focus.focus_id, 'competency_id': focus.competency_id, 'weak_point': focus.weak_point,
                'approach': focus.approach, 'allowed_approaches': sorted(may_use(focus)),
                'practice': [{'task': e.task, 'done': e.passed, 'attempts': len(e.attempts),
                              'still_missing': e.attempts[-1].missing if e.attempts and not e.passed else []}
                             for e in focus.exercises],
                'rechecks': [r.model_dump(include={'question', 'score', 'outcome', 'approach'}) for r in focus.rechecks]
                            or 'not asked again yet',
            } for focus in self.open.values()],
            'solved_before': [focus.model_dump(include={'focus_id', 'competency_id', 'weak_point'})
                              for focus in self.plan.focuses if focus.status == 'solved'],
            'new_weak_points_you_can_add': self.room,
            # Named last: a mere "language" further up let light models answer in the other one.
            'write_in': self.write_in,
        }

    async def use(self, name: str, args: dict) -> tuple[Any, bool]:
        if name == 'read_history':
            return await self._read_history(_ReadHistory.model_validate(args).competency_id), False
        if name == 'search_docs':
            return await self._search(SearchDocs.model_validate(args)), False
        if name == 'run_python':
            return {'output': await self.sandbox.run_script(self.ctx, RunPython.model_validate(args).code)}, False
        async with self.saving:
            if name == 'save_weak_point':
                return await self._save(_with_code(args), f'draft-{len(self.rejected) + 1}'), False
            if name == 'correct_weak_point':
                return await self._correct(_Correction.model_validate(_with_code(args))), False
            self._finish(_Finish.model_validate(args))
            return {'saved': True}, True

    async def _read_history(self, competency_id: str) -> dict:
        if competency_id not in self.weak:
            raise InvalidToolUse(f'Choose a weak competency: {", ".join(sorted(self.weak))}.')
        loaded = {state.session_id for state in self.read}
        for session_id in self.earlier:
            if session_id not in loaded and (state := await self.load(session_id)) and state.report:
                self.read.append(state)
        return {'interviews': [evidence(state, {competency_id}) for state in self.read if state is not self.state]}

    async def _search(self, args: SearchDocs) -> dict:
        if args.source and args.source not in self.doc_sources:
            raise InvalidToolUse(f'Unknown source. Choose from: {", ".join(self.doc_sources)}, or null.')
        found = []
        for passage in await self.d.reference.search(self.ctx, args.keywords, args.source, 4):
            passage_id = f'p{len(self.passages) + 1}'
            self.passages[passage_id] = passage
            found.append({'passage_id': passage_id, 'source': passage.source, 'title': passage.title, 'text': passage.text})
        return {'passages': found}

    # -- saving one weak point -----------------------------------------------------------------

    async def _correct(self, args: _Correction) -> dict:
        item = self.rejected.get(args.draft)
        if item is None:
            raise InvalidToolUse(f'There is no {args.draft}. Choose from: {", ".join(self.rejected) or "none"}.', ['draft'])
        # Light models fill what they do not want to change with "" or [].
        changed = {name: value for name, value in args.model_dump(exclude={'draft', 'exercises'}).items() if value}
        exercises = dict(enumerate((e for e in item.get('exercises') or [] if isinstance(e, dict)), 1))
        for place, new in enumerate(args.exercises, 1):
            number = new.number or place
            parts = {name: value for name, value in new.model_dump(exclude={'number'}).items() if value}
            kept = exercises.get(number, {})
            if parts.get('kind', kept.get('kind')) != kept.get('kind'):
                # The solution of a code exercise does not explain anything.
                kept = {name: value for name, value in kept.items() if name == 'minutes'}
            exercises[number] = kept | parts
        return await self._save({**item, **changed, 'exercises': [
            exercise for _, exercise in sorted(exercises.items())]}, args.draft)

    def _reject(self, draft: str, item: dict, problems: list[tuple[str, str]]) -> InvalidToolUse:
        self.rejected[draft] = item
        return InvalidToolUse(
            f'Not saved, but kept as {draft}. Call correct_weak_point with only the parts that have to change. '
            + ' '.join(text for _, text in problems), [code for code, _ in problems])

    async def _save(self, args: dict, draft: str) -> dict:
        args, unfit = _fitting_exercises(args)
        try:
            item = _WeakPoint.model_validate(args)
        except ValidationError as exc:
            raise self._reject(draft, args, [
                (f'{".".join(map(str, error["loc"]))}:{error["type"]}', f'{_place(error["loc"])}: {error["msg"]}.')
                for error in exc.errors(include_url=False, include_input=False)]) from None
        old = self.open.get(item.focus_id)
        if item.competency_id not in self.weak or (old and item.competency_id != old.competency_id):
            raise self._reject(draft, args, [(
                'competency', f'Wrong competency_id for this weak point. Choose from: {old.competency_id if old else ", ".join(sorted(self.weak))}.')])
        # Saving a new weak point again corrects it.
        again = next((focus for focus in self.saved.values() if focus.focus_id == item.focus_id or (
            not old and focus.focus_id not in self.open and _repeats(item.weak_point, [focus.weak_point]))), None)
        new = [key for key in self.saved if key not in self.open]
        if not old and not again and len(new) >= self.room:
            raise InvalidToolUse(f'At most {MAX_ACTIVE} weak points are open at a time. Work on these first: '
                                 f'{", ".join([*self.open, *new])}. Put the competency in the queue.', ['too_many'])
        # A weak point that was solved and is back keeps its history.
        before = old or next((focus for focus in self.plan.focuses if focus.focus_id not in self.open
                              and focus.competency_id == item.competency_id
                              and (focus.focus_id == item.focus_id or _repeats(item.weak_point, [focus.weak_point]))), None)
        past = [*before.past_tasks, *(e.task for e in before.exercises)] if before else []
        shown = (old.quote, old.baseline) if old else self._shown_by(item)
        self.unsaved = item.weak_point
        whole = item
        faults = await self._edit(item, self._faults(item))
        if self.reviews >= MAX_REVIEWS:
            faults = [fault for fault in faults if fault.code == 'too_long']
        rejected = {n: problem for n, e in enumerate(item.exercises, 1) if (problem := await self._exercise_problem(e, past, item.about))}
        good = [e for n, e in enumerate(item.exercises, 1) if n not in rejected]
        if good:  # One exercise that works is enough; the agent is told about the others.
            item = item.model_copy(update={'exercises': good})
        problems = [problem for problem in (
            *self._not_for_candidate({
                'weak_point': item.weak_point, 'reason': item.reason, 'recheck_question': item.recheck_question,
                **{f'the task of exercise {number}': e.task for number, e in enumerate(whole.exercises, 1)}}),
            *self._text_problems(item, before, past), None if shown else
            ('quote', 'quote must be copied verbatim from an answer that you were shown.'
             if item.quote.strip() else 'quote is empty. Copy the words of the answer that show the weak point.'),
            None if good else ('no_exercise', 'An explain exercise is fine too.')) if problem]
        if problems:
            raise self._reject(draft, whole.model_dump(), [
                *unfit, *((code, f'Exercise {n}: {text}') for n, (code, text) in rejected.items()), *problems, *(fault[1:] for fault in faults)])
        if faults:
            self.reviews += 1
            wording = [fault[1:] for fault in faults]
        else:  # A question that was put into other words may repeat a known one.
            wording = await self._review(item) or [problem for problem in self._text_problems(item, before, past) if problem]
        focus = CoachFocus(
            focus_id=known.focus_id if (known := before or again) else f'focus-{uuid4().hex[:8]}',
            competency_id=item.competency_id, title=self.topics[item.competency_id], weak_point=item.weak_point,
            quote=shown[0], baseline=shown[1], approach=item.approach, reason=item.reason,
            reading=[ReadingLink(title=f'{found.source} · {re.sub(r" #(?= |$)", "", found.title)}', url=found.url)
                     for found in {self.passages[key].url: self.passages[key] for key in item.reading}.values()],
            exercises=[CoachExercise(exercise_id=f'ex-{uuid4().hex[:8]}', **e.model_dump()) for e in item.exercises],
            recheck_question=item.recheck_question, recheck_points=item.recheck_points,
            rechecks=before.rechecks if before else [], past_tasks=past)
        if wording:
            self.drafts[item.focus_id if old else item.competency_id] = focus
            raise self._reject(draft, item.model_dump(), wording)
        self.drafts.pop(item.focus_id if old else item.competency_id, None)
        self.saved[focus.focus_id], self.unsaved = focus, None
        return {'saved': True, 'focus_id': focus.focus_id, 'exercises_left_out': [text for _, text in (*unfit, *rejected.values())],
                'still_to_save': sorted(self.open.keys() - self.saved.keys()), 'write_in': self.write_in}

    def _text_problems(self, item: _WeakPoint, old: CoachFocus | None, past: list[str]) -> Iterator[tuple[str, str] | None]:
        if old and item.approach not in may_use(old):
            yield 'approach', f'"{item.approach}" was practised and did not help. Choose from: {", ".join(sorted(may_use(old)))}.'
        if unknown := [key for key in item.reading if key not in self.passages]:
            yield 'reading', f'Unknown passage_id: {", ".join(unknown)}. Only use results of search_docs.'
        if item.approach == 'hands_on' and item.about == 'other':
            yield 'approach', 'hands_on is only for Python and SQL. Choose another approach for this weak point.'
        elif item.approach == 'hands_on' and self.sandbox and all(e.kind != 'code' for e in item.exercises):
            yield 'needs_code', 'hands_on needs at least one code exercise.'
        if has_protected_attribute_question(item.recheck_question):
            yield 'protected', 'recheck_question must not touch a protected personal attribute.'
        known = [*(q.text for q in self.state.questions), *(e.task for e in item.exercises), *past,
                 *([old.recheck_question, *(r.question for r in old.rechecks)] if old else [])]
        if _repeats(item.recheck_question, known):
            yield 'repeats', ('recheck_question repeats a question or exercise the candidate already knows. '
                              'Ask about the same idea in a new situation.')

    def _not_for_candidate(self, texts: dict[str, str]) -> Iterator[tuple[str, str]]:
        for name, text in texts.items():
            if _THIRD_PERSON.search(text):
                yield 'third_person', f'{name}: speak to the candidate directly, not about them.'
            if found := _INTERNAL.search(text):
                yield 'internal_word', (
                    f'{name}: leave out "{found.group()}", the candidate does not know this word. Say it in plain language.')
            vi = self.plan.language == 'vi'
            if not has_vietnamese_diacritics(text) if vi else has_vietnamese_prose(text):
                yield 'language', f'{name}: write it in {self.write_in}.'

    def _shown_by(self, item: _WeakPoint) -> tuple[str, float] | None:
        """The candidate's own words behind a new weak point, and the score that answer got.

        A mistake may also show in the answer to a question on another weak competency."""
        graded = [(question.competency_id != item.competency_id, answers, score)
                  for state in self.read for question in state.questions
                  if question.competency_id in self.weak and (answers := answers_of(state, question.question_id))
                  and (score := question_score(state.report, question.question_id)) is not None]
        graded.sort(key=lambda found: found[0])
        for find in (locate_in_any, closest_words):
            for _, answers, score in graded:
                if words := find(item.quote, answers):
                    return words, score
        answered = any(not elsewhere for elsewhere, *_ in graded)
        return None if answered or item.quote.strip() else ('', ASSUMED_BASELINE)

    async def _exercise_problem(self, exercise: _Exercise, past: list[str], about: str) -> tuple[str, str] | None:
        if _repeats(exercise.task, past):
            return 'given_before', 'It was given before. Write a different one.'
        if exercise.kind == 'code' and about == 'other':  # Told not to, the model still rebuilt a C# service in Python.
            return 'imitation', ('Only Python and SQL run here, and this weak point is about something else. Give an explain '
                                 'exercise with a few lines of the real thing.')
        if exercise.model_dump_json() in self.passed:
            return None
        problem = await (self._solution_problem(exercise) if exercise.kind == 'explain' else self._code_problem(exercise))
        if problem is None:
            self.passed.add(exercise.model_dump_json())
        return problem

    async def _code_problem(self, exercise: _Exercise) -> tuple[str, str] | None:
        """An exercise is only given when its solution passes its tests and the starting point does not."""
        if self.sandbox is None:
            return 'no_sandbox', 'Code cannot be run here. Give an explain exercise.'
        if len(re.findall(r'\bassert\b', exercise.tests)) < 2:
            return 'few_tests', 'A code exercise needs at least two assert statements, so that a fixed answer cannot pass.'
        if _TIMING.search(exercise.solution + exercise.tests):
            return 'timing', ('Measured times differ from run to run. Check something that is always the same, such as results, '
                              'EXPLAIN QUERY PLAN or the number of steps.')
        passed, output = await run_tests(self.sandbox, self.ctx, exercise.solution, exercise.tests)
        if output == SANDBOX_BUSY:
            return 'no_sandbox', 'The code could not be run. Give an explain exercise instead.'
        if not passed:
            return 'fails_tests', f'Your own solution fails your tests: {output[-400:]}'
        passed, _ = await run_tests(self.sandbox, self.ctx, exercise.starter_code, exercise.tests)
        return ('starter_passes', 'The starter code already passes the tests, so there is nothing to do.') if passed else None

    async def _solution_problem(self, exercise: _Exercise) -> tuple[str, str] | None:
        """The model answer has to pass the same check as the candidate's, or nobody could pass it."""
        if len(exercise.checklist) < 2:
            return 'checklist', 'An explain exercise needs a checklist of 2 to 4 facts.'
        try:
            _, missing = await check_points(exercise.task, exercise.checklist, exercise.solution, self.plan.language,
                                            self.settings, self.budget, self.d)
        except CoreError:
            return None
        stated = [point for number, point in enumerate(exercise.checklist) if number not in missing]
        if len(stated) >= 2:  # Nobody is asked for more than the model answer gives.
            exercise.checklist = stated
            return None
        points = '; '.join(f'"{exercise.checklist[number]}"' for number in missing)
        return 'solution', (f'The solution of "{exercise.task[:60]}" does not say: {points}. Ask for it in the task and answer '
                            'it in the solution, or leave that point out.')

    @staticmethod
    def _wordings(item: _WeakPoint) -> dict[str, str]:
        """The texts that must not tell the answer. A worked example is meant to show it; its task asks for a variation."""
        return {'question': item.recheck_question} | ({} if item.approach == 'worked_example' else {
            f'exercise {number}': e.task for number, e in enumerate(item.exercises, 1)})

    def _faults(self, item: _WeakPoint) -> list[_Fault]:
        """What a rule can say about the wording."""
        found, most = [], MAX_QUESTION_WORDS[self.plan.language]
        if (words := len(item.recheck_question.split())) > 1.1 * most:  # Two words too many do not matter.
            found.append(_Fault('question', 'too_long', (
                f'recheck_question is read aloud and has {words} words. Describe the situation and ask one thing in at most '
                f'{most} words.')))
        found += [_told(name, words.group()) for name, text in self._wordings(item).items() if (words := _TELLS.search(text))]
        return found + [_Fault(place, 'not_a_fact', (
            f'Write {place} as the fact a good answer states, not as an instruction or a skill: "{points[number]}".'))
            for place, (points, number) in _points(item).items() if _INSTRUCTION.match(points[number])]

    async def _edit(self, item: _WeakPoint, faults: list[_Fault]) -> list[_Fault]:
        """Puts faulty texts into other words, in ``item`` itself, and returns the faults that are left for the agent.

        The agent wrote almost every first version with such a text, and needed three rounds to get them right."""
        if not faults:
            return []
        tasks, points = {f'exercise {number}': e for number, e in enumerate(item.exercises, 1)}, _points(item)
        old = self._wordings(item) | {place: where[number] for place, (where, number) in points.items()}
        kept = {place: [code.strip('`') for code in _CODE.findall(text)] for place, text in old.items()}
        for place, exercise in tasks.items():
            if exercise.kind == 'code':
                kept[place] = [*kept.get(place, []), *_CALLED.findall(exercise.task)]
        changing = {fault.place for fault in faults}
        try:
            edited = await structured(self.d.model, 'coach_edit', {
                'weak_point': item.weak_point, 'question': item.recheck_question,
                'other_texts': [text for place, text in self._wordings(item).items() if place not in changing],
                'texts': [{
                    'id': place, 'text': old[place], 'faults': [fault.problem for fault in faults if fault.place == place],
                    'good_answer': tasks[owner].solution if (owner := place.partition(',')[0]) in tasks else item.recheck_points,
                } for place in dict.fromkeys(fault.place for fault in faults)],
                'write_in': self.write_in}, _Edited, self.settings, self.budget, Redactor(self.d.privacy))
        except CoreError:
            return faults
        done = set()
        for place, text in ((entry.id, entry.text) for entry in edited.texts):
            if place not in changing or any(self._not_for_candidate({place: text})) or any(code not in text for code in kept[place]):
                continue
            done.add(place)
            if place in points:
                where, number = points[place]
                where[number] = text
            elif place in tasks:
                tasks[place].task = text
            else:
                item.recheck_question = text
        for facts in (item.recheck_points, *(e.checklist for e in item.exercises)):
            if len(stated := [point for point in facts if not _INSTRUCTION.match(point)]) >= 2:
                facts[:] = stated  # Two facts are enough for an exercise.
        return list(dict.fromkeys([*(f for f in faults if f.code == 'told' and f.place not in done), *self._faults(item)]))

    async def _review(self, item: _WeakPoint) -> list[tuple[str, str]]:
        """A second look at what rules cannot judge. Returns what to correct, and drops from ``item`` the reading that
        does not help and the points its question does not ask for."""
        if self.reviews >= MAX_REVIEWS:
            return []
        texts = self._wordings(item)
        self.reviews += 1
        try:
            review = await structured(self.d.model, 'coach_review', {
                'weak_point': item.weak_point, 'wordings': [{'id': key, 'text': text} for key, text in texts.items()],
                'points': [{'number': number, 'point': point} for number, point in enumerate(item.recheck_points)],
                'exercises': [{'number': number, 'kind': e.kind, 'task': e.task, 'solution': e.solution}
                              for number, e in enumerate(item.exercises)],
                'passages': [{'id': key, 'title': self.passages[key].title, 'text': self.passages[key].text}
                             for key in item.reading],
            }, _Review, self.settings, self.budget, Redactor(self.d.privacy))
        except CoreError:
            return []  # The plan is worth more than this extra check.
        item.reading = [key for key in item.reading if key in review.useful_passages]
        quizzes = [n for n in review.quiz_exercises if n in range(len(item.exercises)) and item.exercises[n].kind == 'code']
        fair = [point for number, point in enumerate(item.recheck_points) if number in review.fair_points]
        item.recheck_points = fair or item.recheck_points
        parts = {**texts, 'weak_point': item.weak_point,
                 'aim': '\n'.join((item.weak_point, item.recheck_question, *item.recheck_points)),
                 'code': '\n'.join(e.solution for e in item.exercises if e.kind == 'code')}
        found = {wording.id: _told(wording.id, quote) for wording in review.wordings
                 if wording.id in texts and (quote := locate_quote(wording.told, texts[wording.id]))
                 and not _NEUTRAL.search(quote)}
        if review.several_ideas:
            found['weak_point'] = 'several_ideas', (
                'weak_point joins several ideas. Keep the most harmful one and save the other separately.')
        if review.off_target or not fair:
            found['aim'] = 'off_target', 'recheck_question and recheck_points do not show whether this weak point is gone.'
        if quizzes:
            found['code'] = 'quiz', (
                'A code exercise only returns a memorised answer. Let it do the thing, or use an explain exercise.')
        # The reviewer judges a little differently each time: a part it accepted once is not sent back later.
        new = {part: problem for part, problem in found.items() if parts[part] not in self.fine}
        self.fine |= {text for part, text in parts.items() if part not in found}
        problems = [problem for part, problem in new.items() if part not in texts]
        if problems and review.advice:
            problems.append(('advice', review.advice))
        return problems + [fault[1:] for fault in await self._edit(item, [new[part] for part in texts if part in new])]

    # -- the whole plan ------------------------------------------------------------------------

    def _finish(self, ending: _Finish) -> None:
        missing = sorted(self.open.keys() - self.saved.keys())
        if missing:
            raise InvalidToolUse(f'Not solved yet, so save new work for: {", ".join(missing)}.')
        if not self.saved:
            raise InvalidToolUse('Save at least one weak point first.')
        if self.unsaved:
            rejected, self.unsaved = self.unsaved, None
            raise InvalidToolUse(f'"{rejected}" is not saved. Correct it, with an explain exercise if code does not work '
                                 'out, or call finish_plan again to leave it out.', ['unsaved'])
        if problems := [*self._not_for_candidate({'summary': ending.summary, **{
                f'reason of {item.competency_id}': item.reason for item in ending.queue}})]:
            raise InvalidToolUse(' '.join(text for _, text in problems), [code for code, _ in problems])
        self.ending = ending

    def result(self) -> CoachPlan | None:
        """The plan with everything that was saved, even when the agent ran out of time before finishing."""
        # A draft whose wording could be better helps more than no plan at all.
        saved = {focus.focus_id: focus for focus in self.drafts.values() if focus.focus_id in self.open} | self.saved
        if not saved:
            new = list(self.drafts.values())[:self.room]
            saved = {focus.focus_id: focus for focus in new}
        if not saved:
            return None
        focuses = [saved.pop(focus.focus_id, focus) for focus in self.plan.focuses] + list(saved.values())
        busy = {focus.competency_id for focus in focuses if focus.status == 'active'}
        queue = {item.competency_id: QueuedTopic(
            competency_id=item.competency_id, title=self.topics[item.competency_id], reason=item.reason)
            for item in (self.ending.queue if self.ending else []) if item.competency_id in self.weak - busy}
        return self.plan.model_copy(update={
            'focuses': focuses, 'queue': list(queue.values()), 'summary': self.ending.summary if self.ending else '',
            'next_interview_in_days': self.ending.next_interview_in_days if self.ending else DEFAULT_DAYS})


def _told(name: str, words: str) -> _Fault:
    return _Fault(name, 'told', f'The wording of {name} already tells the answer: "{words}". Describe a concrete situation without its '
                  'outcome and ask what happens or what the candidate would do.')


def _with_code(args: dict) -> dict:
    """Light models write tests as a list of lines."""
    exercises = args.get('exercises')
    if not isinstance(exercises, list):
        return args
    return {**args, 'exercises': [exercise if not isinstance(exercise, dict) else {
        name: '\n'.join(map(str, value)) if name in ('solution', 'starter_code', 'tests') and isinstance(value, list) else value
        for name, value in exercise.items()} for exercise in exercises]}


def _fitting_exercises(args: dict) -> tuple[dict, list[tuple[str, str]]]:
    """Without the exercises that miss a part, when another one is complete, and what was wrong with them. In 9 runs a
    second exercise without its task was sent back 28 times."""
    good, unfit = [], []
    for number, exercise in enumerate(args.get('exercises') or [], 1):
        try:
            _Exercise.model_validate(exercise)
            good.append(exercise)
        except ValidationError as exc:
            unfit.append(('unfit_exercise', f'Exercise {number} was left out: ' + '; '.join(
                f'{_place(error["loc"])}: {error["msg"]}' for error in exc.errors(include_url=False, include_input=False)) + '.'))
    return ({**args, 'exercises': good}, unfit) if good else (args, [])


def _place(loc: tuple) -> str:
    """('exercises', 0, 'task') -> 'exercise 1, task': the numbers that corrections use."""
    if loc[:1] == ('exercises',) and len(loc) > 1:
        return ', '.join([f'exercise {loc[1] + 1}', *map(str, loc[2:])])
    return ', '.join(map(str, loc))


def _points(item: _WeakPoint) -> dict[str, tuple[list[str], int]]:
    """Every point of the question and of the exercises, by a name that says where it is."""
    return {f'{owner}, point {number + 1}': (points, number) for owner, points in (
        ('question', item.recheck_points), *((f'exercise {n}', e.checklist) for n, e in enumerate(item.exercises, 1)))
        for number in range(len(points))}


def _as_fact(point: str) -> str:
    """ "Explains that writes get slower" -> "Writes get slower"."""
    verb = _INSTRUCTION.match(point)
    said = verb and (_THAT.match(point, verb.end()) or _SAID.match(point))
    if not said:
        return point
    fact = point[said.end():]
    return fact[0].upper() + fact[1:]


def _repeats(text: str, others: list[str]) -> bool:
    key = ' '.join(text.casefold().split())
    return any(SequenceMatcher(None, key, ' '.join(other.casefold().split()), autojunk=False).ratio() > 0.85
               for other in others)


async def run_tests(sandbox, ctx, code: str, tests: str) -> tuple[bool, str]:
    """Run tests below the code. The random last line only appears when every assertion held."""
    done = secrets.token_hex(8)
    output = await sandbox.run_script(ctx, f'{code}\n\n{tests}\n\nprint({done!r})')
    return output.rstrip().endswith(done), output.replace(done, '').strip()


async def review(plan: CoachPlan, states: list[SessionState], memory: CandidateMemory, ctx, settings, dependencies, *,
                 load: LoadSession) -> CoachPlan:
    """Learn from finished interviews (oldest first) and return the plan for the time until the next one."""
    plan = plan.model_copy(deep=True)
    plan.updated_at = iso_from_timestamp(dependencies.clock.now())
    for state in states:
        apply_rechecks(plan, state, memory)
        plan.reviewed.append(state.session_id)
    state = states[-1]
    plan.language = state.config.language
    budget = Budget(max_requests=3 * MAX_STEPS, max_tools=40, timeout=TIMEOUT_S, request_timeout=60)
    reference = getattr(dependencies, 'reference', None)
    coach = Coach(plan, state, memory, ctx, settings, budget, dependencies, load=load,
                  doc_sources=await reference.sources(ctx) if reference else [])
    if not coach.weak:
        plan.queue, plan.next_interview_in_days, plan.summary = [], None, ''
        return plan
    redact = dependencies.privacy.redact_text
    messages = prompt('coach', json.loads(await redact(json.dumps(coach.brief(), ensure_ascii=False))))
    failure = CoreError('COACH_PLAN_INVALID', status=502, retryable=True)
    try:
        async with asyncio.timeout(TIMEOUT_S):
            for _ in range(2):
                await run_agent(dependencies.model, messages, coach.tools, coach.use, budget=budget, redact=redact,
                                max_steps=MAX_STEPS)
                if coach.ending:
                    break
                # Some models write the plan as text instead of submitting it.
                messages.append(HumanMessage(content='The plan is not finished. Use the tools to save the weak points '
                                                     'and then call finish_plan.'))
    except (CoreError, TimeoutError) as exc:
        failure = exc
    result = coach.result()
    if result is None:
        raise failure
    return result


# -- exercises ---------------------------------------------------------------------------------

class _Point(BaseModel):
    number: int
    quote: str | None = Field(default=None, description=(
        'Copied verbatim from the answer where it makes this point correctly; null if it does not.'))
    hint: str = Field(default='', max_length=300, description=(
        'When missing: a short question that leads there without giving it away.'))


class _Checked(BaseModel):
    points: list[_Point]
    feedback: str = Field(min_length=1, max_length=600)


async def check_points(task: str, points: list[str], answer: str, language: str, settings, budget,
                       dependencies) -> tuple[_Checked, dict[int, str]]:
    """Which points an answer does not make, each with a hint. A point counts only with a quote from the answer."""
    reply = await structured(dependencies.model, 'exercise_check', {
        'language': language, 'task': task, 'points': [{'number': number, 'point': point} for number, point in enumerate(points)],
        'answer': wrap_candidate_response(answer)}, _Checked, settings, budget, Redactor(dependencies.privacy))
    found = {point.number: point for point in reply.points}
    return reply, {number: (found[number].hint if number in found else '') or point for number, point in enumerate(points)
                   if number not in found or not locate_quote(found[number].quote, answer)}


async def check_answer(exercise: CoachExercise, answer: str, language: str, ctx, settings, dependencies) -> ExerciseAttempt:
    """Check one attempt: code by running it, an explanation point by point with quotes from it."""
    at = iso_from_timestamp(dependencies.clock.now())
    if exercise.kind == 'code':
        passed, output = await run_tests(dependencies.coding_sandbox, ctx, answer, exercise.tests)
        if output == SANDBOX_BUSY:
            raise CoreError('SANDBOX_BUSY', status=503, retryable=True)
        return ExerciseAttempt(at=at, answer=answer, passed=passed, feedback=output[-1_500:])
    answer = await dependencies.privacy.redact_text(answer)
    reply, missing = await check_points(exercise.task, exercise.checklist, answer, language, settings,
                                        Budget(max_requests=3, timeout=45, request_timeout=20), dependencies)
    return ExerciseAttempt(at=at, answer=answer, passed=not missing, feedback=reply.feedback, missing=list(missing.values()))
