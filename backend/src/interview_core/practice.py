"""Practice mode: hints while answering, each costing a little of that question's score, and taking
back the last answer to give it again. The real mode has neither."""

from pydantic import BaseModel, Field

from .answers import answers_question
from .contracts import SessionState
from .privacy import Redactor
from .prompt_guard import wrap_candidate_response
from .prompting import structured

MAX_HINTS = 2
HINT_PENALTY = 0.5
# What taking back an answer leaves as it is: the documents, the clock, the use of AI, practice data.
_KEPT = frozenset({
    'session_id', 'owner_id', 'config', 'revision', 'status', 'source_scope', 'chunks', 'profile',
    'scenario', 'scenario_topics', 'approved_scenario_digest', 'memory_weak_competencies',
    'active_since', 'elapsed_seconds', 'api_call_count', 'total_input_tokens', 'total_output_tokens',
    'api_logs', 'coding_paused', 'coding_deadline', 'coding_paused_at', 'grading_job_id',
    'grading_operation_id', 'report', 'fact_checks', 'part_coverage', 'retries', 'speech_timings',
    'hints', 'redo_point',
})


class _Hint(BaseModel):
    hint: str = Field(min_length=1, max_length=300, description=(
        'One or two short sentences that point where to look, without giving the answer.'))


def hints_for(state, question_id: str) -> list[str]:
    return [hint.text for hint in state.hints if hint.question_id == question_id]


async def make_hint(state, settings, budget, dependencies) -> str:
    """A hint for what is being asked now, taking the earlier hints and answers into account."""
    question = state.current_question
    asked = [t.text for t in state.transcript if t.role == 'assistant' and t.question_id == question.question_id]
    said = [wrap_candidate_response(t.text) for t in state.transcript
            if t.question_id == question.question_id and answers_question(t)]
    reply = await structured(dependencies.model, 'hint', {
        'language': state.config.language, 'level': state.config.level,
        'type': question.type, 'question': question.text, 'asked_now': asked[-1] if asked else question.text,
        'answers_so_far': said, 'earlier_hints': hints_for(state, question.question_id),
    }, _Hint, settings, budget, Redactor(dependencies.privacy))
    return reply.hint.strip()


def hint_penalty(state) -> float:
    """What the hints take from the interview's average: each takes HINT_PENALTY from the score of
    its question, and the average is over the graded questions."""
    report = state.report
    graded = [item.question_id for item in (report.question_evaluations if report else [])
              if item.status == 'scored']
    if not graded:
        return 0.0
    used = sum(len(hints_for(state, question_id)) for question_id in graded)
    return round(HINT_PENALTY * used / len(graded), 2)


def with_hint_penalty(conclusion, state):
    """The conclusion with the hints taken from its average."""
    penalty = hint_penalty(state)
    if not conclusion or conclusion.average_score is None or not penalty:
        return conclusion
    return conclusion.model_copy(update={'average_score': max(1.0, round(conclusion.average_score - penalty, 2))})


def redo_point(state: SessionState) -> dict:
    """What an answer may change, as it is before the answer."""
    return state.model_dump(mode='json', exclude=set(_KEPT))


def take_back(state: SessionState) -> None:
    """Back to before the last answer: the question is asked again as it was."""
    point, state.redo_point = state.redo_point, None
    restored = SessionState.model_validate({**state.model_dump(mode='json'), **point})
    for name in point:
        setattr(state, name, getattr(restored, name))
