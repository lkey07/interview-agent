"""Preparing a system design interview: which problem to give, and which lines of the job description it covers."""

import hashlib

from .contracts import DesignState, Question, Scenario, Section
from .design import opening
from .design_problems import ARCHITECTURE, DESIGN_PROBLEMS, DESIGN_SIDES, DesignProblem
from .live_planning import LEVEL_WORD, read_requirements
from .live_problems import DIFFICULTIES

# Roles whose design rounds ask for other systems than a web backend.
_GROUPS = {'AI Engineer': 'ai', 'Data Science': 'ai', 'Data Engineer': 'data', 'Frontend Engineer': 'frontend',
           'DevOps Engineer': 'devops'}


def role_group(role: str) -> str:
    return _GROUPS.get(role, 'backend')


def choose_problem(role: str, level: str, *, done: list[str], seed: str) -> DesignProblem:
    """A problem of the level for this role, new ones first and then the one done longest ago."""
    group = role_group(role)
    last = {problem_id: position for position, problem_id in enumerate(done, 1)}
    allowed = [problem for problem in DESIGN_PROBLEMS if problem.difficulty in DIFFICULTIES[level]
               and (not problem.groups or group in problem.groups)]
    return min(allowed, key=lambda item: (
        last.get(item.problem_id, 0), hashlib.sha256(f'{seed}/{item.problem_id}'.encode()).hexdigest()))


async def plan_design(state, bundle, memory, budget, settings, dependencies, redactor, earlier) -> list[str]:
    """Fill the profile, scenario and problem of a system design session; returns the warnings."""
    config, language = state.config, state.config.language
    state.profile, warnings = await read_requirements(
        config, bundle, 'design_requirements',
        {'topic_id': ARCHITECTURE, 'covers': 'designing systems, architecture, scalability and reliability'},
        settings, budget, dependencies, redactor)
    done = [problem_id for session in (memory.sessions if memory else []) for problem_id in session.problems]
    # Also the problems of interviews that were left before the end; the latest one comes last.
    done += [question.question_id for question in reversed(earlier)]
    problem = choose_problem(config.role, config.level, done=done, seed=state.session_id)
    word = 'Bài thiết kế' if language == 'vi' else 'Design problem'
    state.scenario = Scenario(role=config.role, level=config.level, duration_min=config.duration_min, sections=[
        # The problem itself stays a surprise, as in a real interview.
        Section(competency_id=ARCHITECTURE, title=f'{word} ({LEVEL_WORD[language][problem.difficulty]})',
                time_budget_min=config.duration_min,
                questions=[Question(question_id=problem.problem_id, competency_id=ARCHITECTURE,
                                    source='generated', text=opening(problem, language))])])
    state.scenario_topics = {side.side_id: side.titles[language] for side in DESIGN_SIDES}
    state.design = DesignState(problem_id=problem.problem_id)
    return warnings
