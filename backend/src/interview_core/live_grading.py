"""Grading a live-coding interview: one call reads the whole of it, the hidden tests say what the code does.

Four sides count the same, as in the coding rounds of large companies. The application sets upper limits that no
wording can talk its way past: hints, failed tests, untested code and silence.
"""

import asyncio
from dataclasses import dataclass, field
from typing import Literal, get_args

from pydantic import BaseModel, Field

from .contracts import (
    DesignReport,
    Evidence,
    LiveReport,
    LiveSide,
    LiveTaskReport,
    PublicFeedbackItem,
    PublicScore,
)
from .errors import CoreError
from .language import has_vietnamese_diacritics, has_vietnamese_prose
from .live_code import has_code, judged_tests, numbered, problem_of
from .live_problems import LIVE_SIDES
from .privacy import Redactor
from .prompt_guard import wrap_candidate_response
from .prompting import structured
from .quotes import locate_quote
from .telemetry import record_error

RUBRIC_VERSION = 'live-code-rubric-v1'
JUDGE_WAIT_S = 60
POLL_S = 0.5
# The best score for the approach after so many hints about it.
APPROACH_LIMIT = {0: 5, 1: 4, 2: 3, 3: 2}
NOTHING_ASKED_LIMIT = 4  # never asked about anything the statement leaves out
CODING_LIMIT = 2  # under half of the hidden tests pass
TESTING_LIMIT = 2  # neither ran the code nor named a case on their own
SILENT_LIMIT = 3  # wrote code for minutes without a word
SILENT_AFTER_S = 180
# Where a quote from the code is said to be; quotes from speech carry their turn.
CODE_TURN = 'code'


_SideName = Literal['understanding', 'coding', 'testing', 'communication']


class GradedSide(BaseModel):
    score: int = Field(ge=1, le=5)
    quotes: list[str]
    comment: str = Field(min_length=1)


class _LiveGrade(BaseModel):
    understanding: GradedSide
    coding: GradedSide
    testing: GradedSide
    communication: GradedSide
    strength_side: _SideName
    strength: str = Field(min_length=1)
    improvement_side: _SideName
    improvement: str = Field(min_length=1)
    practise: str = Field(min_length=1)


@dataclass
class Grading:
    status: str  # scored, insufficient_evidence, unavailable
    competencies: list[PublicScore]
    report: LiveReport | DesignReport
    feedback: list[PublicFeedbackItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


async def run_final_tests(state, ctx, dependencies) -> None:
    """The hidden tests on the code as it was at the end."""
    sandbox = getattr(dependencies, 'coding_sandbox', None)

    async def run(task) -> None:
        if sandbox is None or not has_code(task, state.config.language) or (task.tests and task.tests.code == task.code):
            return
        job = await sandbox.start_judging(ctx, task.problem_id, task.code)
        result = None
        for _ in range(int(JUDGE_WAIT_S / POLL_S)):
            result = await sandbox.judged(ctx, job)
            if result is not None:
                break
            await asyncio.sleep(POLL_S)
        task.tests = judged_tests(result, task.code)

    await asyncio.gather(*(run(task) for task in state.live.tasks))


def limits(state) -> dict[str, tuple[int, str]]:
    """Side -> the highest score it can get, and why."""
    tasks, found = state.live.tasks, {}
    approach = round(sum(APPROACH_LIMIT[task.hint_level] for task in tasks) / len(tasks))
    if approach < 5:
        found['understanding'] = approach, 'hints'
    elif not any(task.facts_asked for task in tasks):
        found['understanding'] = NOTHING_ASKED_LIMIT, 'not_asked'
    written = [task for task in tasks if has_code(task, state.config.language)]
    tests = [task.tests for task in written if task.tests]
    if len(tests) == len(written) and sum(item.passed for item in tests) * 2 < sum(item.total for item in tests):
        found['coding'] = CODING_LIMIT, 'tests'
    if not any(task.runs or task.edges_named for task in tasks):
        found['testing'] = TESTING_LIMIT, 'not_tested'
    if (sum(task.seconds.get('code', 0) for task in tasks) >= SILENT_AFTER_S
            and not any(turn.kind == 'thinking' for turn in state.transcript)):
        found['communication'] = SILENT_LIMIT, 'silent'
    return found


def _task_data(state, task) -> dict:
    problem, language = problem_of(task), state.config.language
    return {
        'problem_id': task.problem_id, 'statement': problem.statement[language],
        'approaches': [{'about': item.about, 'cost': item.cost, 'good': item.good} for item in problem.approaches],
        'left_out_of_the_statement': [{'fact': fact.about, 'asked': fact.fact_id in task.facts_asked}
                                      for fact in problem.facts],
        'edge_cases': [{'case': edge.about, 'named_on_their_own': edge.edge_id in task.edges_named,
                        'asked_by_interviewer': edge.edge_id in task.edges_asked} for edge in problem.edges],
        'hints_about_the_approach': task.hint_level, 'hints_about_the_code': task.code_hints,
        'runs_of_their_code': task.runs, 'minutes': {step: round(sec / 60, 1) for step, sec in task.seconds.items()},
        'final_code': numbered(task.code) if has_code(task, language) else '(nothing was written)',
        'hidden_tests': ({group: f'{passed} of {total} passed' for group, (passed, total) in task.tests.groups.items()}
                         if task.tests else 'did not run'),
    }


def _task_report(state, task) -> LiveTaskReport:
    problem, language = problem_of(task), state.config.language
    large = task.tests.groups.get('large') if task.tests else None
    return LiveTaskReport(
        problem_id=task.problem_id, title=problem.title[language], statement=problem.statement[language],
        code=task.code if has_code(task, language) else '',
        tests_passed=task.tests.passed if task.tests else None, tests_total=task.tests.total if task.tests else None,
        large_passed=large[0] == large[1] if large else None, seconds=task.seconds,
        facts_asked=[fact.answer[language] for fact in problem.facts if fact.fact_id in task.facts_asked],
        facts_missed=[fact.answer[language] for fact in problem.facts
                      if fact.needed and fact.fact_id not in task.facts_asked],
        hints=task.hint_level + task.code_hints, runs=task.runs, better=problem.better[language])


def in_language(written: str, language: str) -> bool:
    return has_vietnamese_diacritics(written) if language == 'vi' else not has_vietnamese_prose(written)


def best_and_weakest(grade, named: dict[str, PublicScore]) -> list[PublicFeedbackItem]:
    """The conclusion shows the strength of the best side and the improvement of the weakest; among equals, the side
    that the sentence is about."""
    best = max(named.values(), key=lambda item: (item.score, item is named.get(grade.strength_side)))
    weakest = min(named.values(), key=lambda item: (item.score, item is not named.get(grade.improvement_side)))
    return [PublicFeedbackItem(competency_id=item.competency_id, text=text.strip(), evidence=item.evidence,
                               basis='answer_evidence', kind=kind)
            for item, text, kind in ((best, grade.strength, 'strength'), (weakest, grade.improvement, 'improvement'))]


async def grade_live(state, ctx, settings, budget, dependencies) -> Grading:
    language, live = state.config.language, state.live
    said = [turn for turn in state.transcript if turn.role == 'user' and turn.text.strip()]
    written = any(has_code(task, language) for task in live.tasks)
    await run_final_tests(state, ctx, dependencies)
    tasks = [_task_report(state, task) for task in live.tasks]
    warnings = ['CODE_NOT_TESTED'] if any(task.code and task.tests_total is None for task in tasks) else []

    def without_scores(status: str, *more: str) -> Grading:
        return Grading(status, [PublicScore(competency_id=side.side_id, status=status, score=None, evidence=[])
                                for side in LIVE_SIDES], LiveReport(sides=[], tasks=tasks), warnings=[*warnings, *more])

    if not said and not written:
        return without_scores('insufficient_evidence')
    # A second problem that was never reached says nothing.
    reached = live.tasks[:live.index + 1]
    data = {
        'config': {'language': language}, 'role': state.config.role, 'level': state.config.level,
        'problems': [_task_data(state, task) for task in reached],
        'conversation': [{'problem_id': turn.question_id, 'who': 'interviewer' if turn.role == 'assistant' else 'candidate',
                          **({'thinking': True} if turn.kind == 'thinking' else {}),
                          'text': turn.text if turn.role == 'assistant' else wrap_candidate_response(turn.text)}
                         for turn in state.transcript],
        'write_in': 'Vietnamese' if language == 'vi' else 'English',
    }
    try:
        for _ in range(2):
            grade = await structured(dependencies.model, 'live_grade', data, _LiveGrade, settings, budget,
                                     Redactor(dependencies.privacy))
            sides = (grade.understanding, grade.coding, grade.testing, grade.communication)
            if in_language(' '.join([*(side.comment for side in sides), grade.strength, grade.improvement, grade.practise]),
                           language):
                break
    except CoreError as exc:
        if exc.retryable or exc.code == 'DEADLINE_EXCEEDED':
            raise
        record_error('live_grade', exc)
        return without_scores('unavailable', 'GRADING_UNAVAILABLE')

    places = [*((turn.turn_id, turn.text) for turn in said), *((CODE_TURN, task.code) for task in live.tasks if task.code)]

    def evidence(quotes: list[str]) -> list[Evidence]:
        found = []
        for quote in quotes[:2]:
            for turn_id, text in places:
                if exact := locate_quote(quote, text):
                    found.append(Evidence(turn_id=turn_id, quote=exact))
                    break
        return found

    highest = limits(state)
    sides, competencies = [], []
    for side, name in zip(LIVE_SIDES, get_args(_SideName), strict=True):
        given = getattr(grade, name)
        limit, why = highest.get(name, (5, None))
        score = min(given.score, limit)
        if name == 'coding' and not written:
            score, why = 1, None
        sides.append(LiveSide(competency_id=side.side_id, comment=given.comment.strip(),
                              limit=why if score < given.score else None))
        competencies.append(PublicScore(competency_id=side.side_id, status='scored', score=score,
                                        evidence=evidence(given.quotes), rubric_version=RUBRIC_VERSION))

    named = dict(zip(get_args(_SideName), competencies, strict=True))
    return Grading('scored', competencies, LiveReport(sides=sides, tasks=tasks, practise=grade.practise.strip()),
                   best_and_weakest(grade, named), warnings)
