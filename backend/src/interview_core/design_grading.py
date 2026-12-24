"""Grading a system design interview: one call reads the whole of it.

Four sides count the same. As in live coding, the application sets upper limits that no wording can talk its way
past: nothing asked before designing, a design that the interviewer had to draw out, and wrong statements.
"""

from typing import Literal, get_args

from pydantic import BaseModel, Field

from .contracts import (
    DesignMistake,
    DesignReport,
    DesignTopicReport,
    Evidence,
    LiveSide,
    PublicScore,
)
from .design import problem_of
from .design_problems import DESIGN_SIDES
from .errors import CoreError
from .live_grading import GradedSide, Grading, best_and_weakest, in_language
from .privacy import Redactor
from .prompt_guard import wrap_candidate_response
from .prompting import structured
from .quotes import locate_quote
from .telemetry import record_error

RUBRIC_VERSION = 'system-design-rubric-v1'
NO_QUESTIONS_LIMIT = 3  # designed without asking for anything the design depends on
PROMPTED_LIMIT = 3  # more than half of what any design has to answer came only when asked
NOT_REACHED_LIMIT = 2  # the interview ended before any part was gone into
MISTAKE_LIMIT = {0: 5, 1: 4}
MANY_MISTAKES_LIMIT = 3
MAX_MISTAKES = 4


_SideName = Literal['requirements', 'architecture', 'depth', 'communication']
SIDE_NAMES = get_args(_SideName)


class _Mistake(BaseModel):
    quote: str = Field(description='The wrong statement, copied literally from one candidate turn.')
    correction: str = Field(min_length=1)


class _Covered(BaseModel):
    id: str
    words: str | None = Field(description='The words of one candidate turn that settle it, copied literally, or null.')


class _DesignGrade(BaseModel):
    mistakes: list[_Mistake]
    covered: list[_Covered] = Field(description='One entry for the id of every question and point.')
    requirements: GradedSide
    architecture: GradedSide
    depth: GradedSide
    communication: GradedSide
    strength_side: _SideName
    strength: str = Field(min_length=1)
    improvement_side: _SideName
    improvement: str = Field(min_length=1)
    practise: str = Field(min_length=1)


def limits(design, mistakes: int) -> dict[str, tuple[int, str]]:
    """Side -> the highest score it can get, and why."""
    problem, found = problem_of(design), {}
    if not any(fact.needed and fact.fact_id in design.facts_asked for fact in problem.facts):
        found['requirements'] = NO_QUESTIONS_LIMIT, 'no_questions'
    if len(design.needs_asked) * 2 > len(problem.needs):
        found['architecture'] = PROMPTED_LIMIT, 'prompted'
    if not design.deeps_asked:
        found['depth'] = NOT_REACHED_LIMIT, 'not_reached'
    elif mistakes:
        found['depth'] = MISTAKE_LIMIT.get(mistakes, MANY_MISTAKES_LIMIT), 'mistakes'
    return found


def _report(state, settled: set[str], mistakes: list[DesignMistake]) -> DesignReport:
    design, language = state.design, state.config.language
    problem = problem_of(design)
    topics = []
    for deep in problem.deeps:
        if deep.deep_id in design.deeps_asked:
            points = [(point_id in settled, point[language])
                      for point_id, point in zip(deep.point_ids(), deep.points, strict=True)]
            topics.append(DesignTopicReport(question=deep.ask[language], said=[text for said, text in points if said],
                                            missing=[text for said, text in points if not said]))
    return DesignReport(
        sides=[], title=problem.title[language], statement=problem.statement[language], seconds=design.seconds,
        facts_asked=[fact.answer[language] for fact in problem.facts if fact.fact_id in design.facts_asked],
        facts_missed=[fact.answer[language] for fact in problem.facts
                      if fact.needed and fact.fact_id not in design.facts_asked],
        open_needs=[need.what[language] for need in problem.needs if need.need_id not in settled],
        topics=topics, mistakes=mistakes, parts=design.parts, links=design.links, good=problem.good[language])


def _data(state) -> dict:
    design, language = state.design, state.config.language
    problem = problem_of(design)
    return {
        'config': {'language': language}, 'role': state.config.role, 'level': state.config.level,
        'problem': problem.statement[language],
        'left_out_of_the_statement': [{'fact': fact.answer['en'], 'matters': fact.needed,
                                       'asked': fact.fact_id in design.facts_asked} for fact in problem.facts],
        'questions_any_design_answers': [{'id': need.need_id, 'question': need.what['en'],
                                          'interviewer_had_to_ask': need.need_id in design.needs_asked}
                                         for need in problem.needs],
        'parts_gone_into': [{'question': deep.ask['en'],
                             'points': [{'id': point_id, 'point': point['en']}
                                        for point_id, point in zip(deep.point_ids(), deep.points, strict=True)]}
                            for deep in problem.deeps if deep.deep_id in design.deeps_asked],
        'one_reasonable_design': problem.good['en'],
        'minutes': {step: round(seconds / 60, 1) for step, seconds in design.seconds.items()},
        'hints_given': [hint.text for hint in state.hints],
        'conversation': [{'who': 'interviewer' if turn.role == 'assistant' else 'candidate',
                          'text': turn.text if turn.role == 'assistant' else wrap_candidate_response(turn.text)}
                         for turn in state.transcript],
        'write_in': 'Vietnamese' if language == 'vi' else 'English',
    }


async def grade_design(state, ctx, settings, budget, dependencies) -> Grading:
    design, language = state.design, state.config.language
    said = [turn for turn in state.transcript if turn.role == 'user' and turn.text.strip()]

    def without_scores(status: str, *warnings: str) -> Grading:
        return Grading(status, [PublicScore(competency_id=side.side_id, status=status, score=None, evidence=[])
                                for side in DESIGN_SIDES], _report(state, set(design.settled), []), warnings=[*warnings])

    if not said:
        return without_scores('insufficient_evidence')
    try:
        for _ in range(2):
            grade = await structured(dependencies.model, 'design_grade', _data(state), _DesignGrade, settings, budget,
                                     Redactor(dependencies.privacy))
            sides = [getattr(grade, name) for name in SIDE_NAMES]
            if in_language(' '.join([*(side.comment for side in sides), grade.strength, grade.improvement, grade.practise]),
                           language):
                break
    except CoreError as exc:
        if exc.retryable or exc.code == 'DEADLINE_EXCEEDED':
            raise
        record_error('design_grade', exc)
        return without_scores('unavailable', 'GRADING_UNAVAILABLE')

    def located(quote: str | None) -> Evidence | None:
        return next((Evidence(turn_id=turn.turn_id, quote=exact) for turn in said
                     if (exact := locate_quote(quote, turn.text))), None)

    # A mistake that nobody said is none.
    mistakes = [DesignMistake(quote=found.quote, turn_id=found.turn_id, correction=item.correction.strip())
                for item in grade.mistakes[:MAX_MISTAKES] if (found := located(item.quote))]
    highest = limits(design, len(mistakes))
    # Words that are wrong settle nothing. What the grader forgot to look at stays as it was read in the interview.
    wrong = [item.quote for item in mistakes]
    settled = set(design.settled) - {item.id for item in grade.covered}
    settled |= {item.id for item in grade.covered if (found := located(item.words))
                and not any(quote in found.quote or found.quote in quote for quote in wrong)}
    report = _report(state, settled, mistakes)
    report.practise = grade.practise.strip()
    competencies = []
    for side, name, given in zip(DESIGN_SIDES, SIDE_NAMES, sides, strict=True):
        limit, why = highest.get(name, (5, None))
        score = min(given.score, limit)
        report.sides.append(LiveSide(competency_id=side.side_id, comment=given.comment.strip(),
                                     limit=why if score < given.score else None))
        competencies.append(PublicScore(
            competency_id=side.side_id, status='scored', score=score, rubric_version=RUBRIC_VERSION,
            evidence=[found for quote in given.quotes[:2] if (found := located(quote))]))
    named = dict(zip(SIDE_NAMES, competencies, strict=True))
    return Grading('scored', competencies, report, best_and_weakest(grade, named))
