"""The live interview plan: what the interviewer may change in the approved scenario, and the limits.

The approved scenario is never edited. ``SessionState.plan`` holds the order the agent actually
follows; the agent revises it through the ``revise_plan`` tool and the rules here keep every
approved competency covered.
"""

import math
import re

from pydantic import BaseModel, Field

from .contracts import PlanChange, Question
from .decisions import is_exact_repeated_question
from .language import (
    MAX_QUESTION_WORDS,
    has_vietnamese_diacritics,
    has_vietnamese_prose,
    too_long_to_hear,
)
from .sources import has_protected_attribute_question

MAX_ADDED_QUESTIONS = 3
MIN_SECONDS_TO_ADD = 120
# The questions written for this CV and JD come last, so they are the ones an eager interviewer drops.
MAX_DROPPED_QUESTIONS = 2
SECONDS_PER_QUESTION = 240

PLAN_TASK = (
    'Most answers need no change of plan. '
    '(1) Drop an upcoming question only when the candidate has already answered that very question, correctly '
    'and with the mechanism; the same topic or a good answer to another question is no reason. '
    '(2) You are about to leave this competency, time is left, and your belief is not settled: add one '
    'question that would settle it. Make it harder if the candidate did well (a failure case, scale, a '
    'trade-off they did not mention), or more basic if they struggled (the single idea underneath), and '
    'never about something they have just explained. '
    '(3) Otherwise leave the plan alone. When you change it, call revise_plan and submit_decision '
    'together. Write the revise_plan reason in {language}, speaking to the candidate as "{you}" '
    'and without judging them: they read it after the interview.'
)


class PlanRejected(Exception):
    """The revision breaks a limit; the message tells the model how to correct it."""


class RevisePlanArgs(BaseModel):
    reason: str = Field(min_length=1, description=(
        'One short sentence, in the session language, on what in the answers led to this change.'))
    drop_question_ids: list[str] = Field(default_factory=list, description=(
        'Upcoming question_ids that would tell you nothing new.'))
    ask_next_question_id: str | None = Field(default=None, description='Upcoming question_id to move to the front.')
    add_question: str | None = Field(default=None, max_length=600, description=(
        'A new question on the current competency, asked next. One aspect only, in the session language.'))
    based_on: str | None = Field(default=None, description=(
        'question_id returned by search_question_bank this turn when add_question tests the same thing.'))
    code_chunk_id: str | None = Field(default=None, description=(
        'code_chunk_id from unused_code when add_question is about that code; it is shown to the candidate.'))


def upcoming(state):
    return state.questions[state.question_index + 1:]


def unused_code(state):
    """Passages the investigator found for the current competency that no question shows yet."""
    shown = {ref.chunk_id for q in state.questions for ref in q.source_refs}
    return [chunk for chunk in state.chunks if chunk.ref.chunk_id not in shown
            and (finding := state.code_findings.get(chunk.ref.chunk_id))
            and finding.competency_id == state.current_question.competency_id]


def plan_view(state, remaining_seconds: float) -> dict:
    """What the interviewer needs to know to decide whether the plan still fits."""
    return {
        'time_left_s': max(0, int(remaining_seconds)),
        'current_competency_id': state.current_question.competency_id,
        'upcoming': [{'question_id': q.question_id, 'competency_id': q.competency_id, 'text': q.text[:300]}
                     for q in upcoming(state)],
        'your_assessments': {key: value.model_dump() for key, value in state.assessments.items()},
        'questions_you_can_still_add': MAX_ADDED_QUESTIONS - len(state.added_questions),
        'unused_code': [{'code_chunk_id': chunk.ref.chunk_id, 'label': chunk.label, 'code': chunk.text,
                         **state.code_findings[chunk.ref.chunk_id].model_dump(include={'observation', 'question_angle'})}
                        for chunk in unused_code(state)],
    }


def _new_question(state, args, remaining_seconds, bank_question_ids) -> Question:
    text = args.add_question.strip()
    if len(state.added_questions) >= MAX_ADDED_QUESTIONS:
        raise PlanRejected(f'You already added {MAX_ADDED_QUESTIONS} questions, the maximum.')
    if remaining_seconds < MIN_SECONDS_TO_ADD:
        raise PlanRejected('Not enough time left to add a question.')
    if args.based_on and args.based_on not in bank_question_ids:
        raise PlanRejected('based_on must be a question_id returned by search_question_bank this turn, or null.')
    vietnamese = state.config.language == 'vi'
    if (vietnamese and not has_vietnamese_diacritics(text)) or (not vietnamese and has_vietnamese_prose(text)):
        raise PlanRejected(f'add_question must be written in the session language ({state.config.language}).')
    if has_protected_attribute_question(text):
        raise PlanRejected('add_question must not touch a protected personal attribute.')
    if too_long_to_hear(text):
        raise PlanRejected(f'add_question is read aloud: ask for one thing in at most '
                           f'{MAX_QUESTION_WORDS[state.config.language]} words.')
    planned = {' '.join(q.text.casefold().split()) for q in state.questions}
    if ' '.join(text.casefold().split()) in planned or is_exact_repeated_question(text, state):
        raise PlanRejected('add_question repeats a question that is already planned or asked.')
    code = next((chunk for chunk in unused_code(state) if chunk.ref.chunk_id == args.code_chunk_id), None)
    if args.code_chunk_id and code is None:
        raise PlanRejected('code_chunk_id must be one of unused_code in the interview plan, or null.')
    current = state.current_question
    return Question(question_id=f'added-{len(state.added_questions) + 1}', competency_id=current.competency_id,
                    type=current.type, source='generated', based_on=args.based_on, text=text,
                    source_refs=[code.ref] if code else [])


# The reason is shown to the candidate after the interview.
_ABOUT_CANDIDATE = re.compile(r'\b(?:ứng viên|the candidate|candidate)\b', re.IGNORECASE)


def reason_problem(state, reason: str) -> str | None:
    """Why the candidate could not read this reason as it is, if they could not."""
    if _ABOUT_CANDIDATE.search(reason):
        return 'Write the reason to the candidate ("bạn" / "you"), not about them.'
    ids = {*(q.question_id for q in state.questions), *(q.competency_id for q in state.questions)}
    if named := sorted(key for key in ids if re.search(rf'(?<![\w-]){re.escape(key)}(?![\w-])', reason)):
        return f'The candidate does not know internal IDs ({", ".join(named)}). Name the topic in words.'
    vietnamese = state.config.language == 'vi'
    if (vietnamese and not has_vietnamese_diacritics(reason)) or (not vietnamese and has_vietnamese_prose(reason)):
        return f'Write the reason in the session language ({state.config.language}).'
    return None


def revise_plan(state, args: RevisePlanArgs, *, remaining_seconds: float, bank_question_ids=frozenset()) -> None:
    """Apply one revision completely, or raise PlanRejected and leave the plan as it was."""
    if state.config.language == 'vi':  # "Ứng viên đã nêu…" says the same to the candidate as "Bạn đã nêu…".
        args.reason = re.sub(r'(?i)\bứng viên\b', lambda m: 'Bạn' if m[0][0].isupper() else 'bạn', args.reason)
    if problem := reason_problem(state, args.reason):
        raise PlanRejected(problem)
    later = upcoming(state)
    by_id = {q.question_id: q for q in later}
    dropped = set(args.drop_question_ids)
    unknown = sorted((dropped | {args.ask_next_question_id} - {None}) - by_id.keys())
    if unknown:
        raise PlanRejected(f'Not upcoming questions: {", ".join(unknown)}. Choose from: {", ".join(by_id) or "none"}.')
    if args.ask_next_question_id in dropped:
        raise PlanRejected('A question cannot be dropped and asked next.')

    kept = [q for q in later if q.question_id not in dropped]
    changes = [('drop', by_id[key]) for key in dict.fromkeys(args.drop_question_ids)]
    if args.ask_next_question_id and kept[0].question_id != args.ask_next_question_id:
        moved = by_id[args.ask_next_question_id]
        kept = [moved, *(q for q in kept if q is not moved)]
        changes.append(('move', moved))
    added = None
    if args.add_question and args.add_question.strip():
        added = _new_question(state, args, remaining_seconds, bank_question_ids)
        kept = [added, *kept]
        changes.append(('add', added))
    if not changes:
        raise PlanRejected('Nothing to change. Call submit_decision instead.')

    if any(by_id[key].recheck for key in dropped):
        raise PlanRejected('A question that checks an earlier weak point again has to be asked.')
    if dropped:
        heard = {state.current_question.competency_id, *state.assessments}
        unheard = sorted({by_id[key].competency_id for key in dropped} - heard)
        if unheard:
            raise PlanRejected('Nothing was heard yet about: ' + ', '.join(unheard) + '. Keep its questions.')
        time_for_all = remaining_seconds >= SECONDS_PER_QUESTION * len(later)
        unproven = sorted({by_id[key].competency_id for key in dropped
                           if (belief := state.assessments.get(by_id[key].competency_id))
                           and (belief.level == 'weak'
                                or (time_for_all and belief.level != 'strong'))})
        if unproven:
            raise PlanRejected('You do not rate the candidate strong on: ' + ', '.join(unproven) + '. A question can '
                               'only be dropped when its answer is already known; keep it as another chance.')
        already = sum(change.kind == 'drop' for change in state.plan_changes)
        if time_for_all and already + len(dropped) > MAX_DROPPED_QUESTIONS:
            raise PlanRejected(f'There is time for every question left, and at most {MAX_DROPPED_QUESTIONS} may be '
                               'dropped in one interview.')
        asked_ids = {t.question_id for t in state.transcript if t.role == 'assistant'}
        asked = [q for q in state.questions if q.question_id in asked_ids]
        uncovered = ({q.competency_id for q in later}
                     - {q.competency_id for q in asked} - {q.competency_id for q in kept})
        if uncovered:
            raise PlanRejected('Every approved competency needs at least one question. Keep one for: '
                               f'{", ".join(sorted(uncovered))}.')
        minimum = math.ceil(len(state.scenario.questions) / 2)
        if len(asked) + len(kept) < minimum:
            raise PlanRejected(f'The interview must keep at least {minimum} questions.')

    done = state.questions[:state.question_index + 1]
    if added:
        state.added_questions.append(added)
    state.plan = [q.question_id for q in [*done, *kept]]
    state.plan_changes.extend(
        PlanChange(after_question_id=state.current_question.question_id, kind=kind,
                   question_text=question.text, reason=args.reason[:300])
        for kind, question in changes)
