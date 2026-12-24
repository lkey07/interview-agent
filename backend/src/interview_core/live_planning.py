"""Preparing a live-coding interview: which problems to give, and which lines of the job description it covers."""

import hashlib

from .contracts import CompetencyProfile, Question, Scenario, Section
from .errors import CoreError
from .live_code import new_live_state, opening
from .live_problems import DIFFICULTIES, LIVE_PROBLEMS, LIVE_SIDES, LiveProblem
from .prompting import structured
from .story_planning import RequirementLines, requirement_profile
from .telemetry import record_error

# From this length on there is time for a second problem.
TWO_PROBLEMS_MIN = 60
LEVEL_WORD = {'vi': {'easy': 'dễ', 'medium': 'vừa', 'hard': 'khó'},
               'en': {'easy': 'easy', 'medium': 'medium', 'hard': 'hard'}}


def choose_problems(level: str, count: int, *, done: list[str], seed: str) -> list[LiveProblem]:
    """Problems of the level, new ones first and then those done longest ago; the easier one comes first."""
    def shuffled(problem: LiveProblem) -> str:
        return hashlib.sha256(f'{seed}/{problem.problem_id}'.encode()).hexdigest()

    last = {problem_id: position for position, problem_id in enumerate(done, 1)}
    allowed = [problem for problem in LIVE_PROBLEMS if problem.difficulty in DIFFICULTIES[level]]
    chosen = sorted(allowed, key=lambda item: (last.get(item.problem_id, 0), shuffled(item)))[:count]
    order = ('easy', 'medium', 'hard')
    return sorted(chosen, key=lambda item: order.index(item.difficulty))


async def read_requirements(config, bundle, phase: str, topic: dict, settings, budget, dependencies,
                            redactor) -> tuple[CompetencyProfile, list[str]]:
    """The job description's lines, with those about the one topic of this interview; and the warnings."""
    jd = [chunk for document in bundle.documents if document.source.kind == 'jd' for chunk in document.chunks]
    lines, warnings = [], []
    try:
        found = await structured(dependencies.model, phase, {
            'topics': [topic], 'job_description': [chunk.text for chunk in jd]}, RequirementLines, settings, budget, redactor)
        lines = found.lines
    except CoreError as exc:
        if exc.code == 'DEADLINE_EXCEEDED':
            raise
        # Without the lines the readiness map cannot show them after this interview.
        warnings.append('JOB_REQUIREMENTS_UNREAD')
        record_error(phase, exc)
    return requirement_profile(lines, jd, {topic['topic_id']}, config), warnings


async def plan_live_code(state, bundle, memory, budget, settings, dependencies, redactor, earlier) -> list[str]:
    """Fill the profile, scenario and problems of a live-coding session; returns the warnings."""
    config, language = state.config, state.config.language
    state.profile, warnings = await read_requirements(
        config, bundle, 'live_requirements',
        {'topic_id': LIVE_SIDES[0].side_id, 'covers': 'algorithms, data structures and problem solving in code'},
        settings, budget, dependencies, redactor)

    done = [problem_id for session in (memory.sessions if memory else []) for problem_id in session.problems]
    # Also the problems of interviews that were left before the end; the latest one comes last.
    done += [question.question_id for question in reversed(earlier)]
    problems = choose_problems(config.level, 2 if config.duration_min >= TWO_PROBLEMS_MIN else 1,
                               done=done, seed=state.session_id)
    word = 'Bài' if language == 'vi' else 'Problem'
    state.scenario = Scenario(role=config.role, level=config.level, duration_min=config.duration_min, sections=[
        Section(competency_id=LIVE_SIDES[0].side_id, title=f'{word} {number} ({LEVEL_WORD[language][problem.difficulty]})',
                time_budget_min=config.duration_min / len(problems),
                questions=[Question(question_id=problem.problem_id, competency_id=LIVE_SIDES[0].side_id,
                                    source='generated', text=opening(problem, language))])
        for number, problem in enumerate(problems, 1)])
    state.scenario_topics = {side.side_id: side.titles[language] for side in LIVE_SIDES}
    state.live = new_live_state(problems)
    return warnings
