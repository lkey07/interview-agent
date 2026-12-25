"""Stories of a behavioural interview: which STAR parts an answer told, and what to ask next.

One small call reads the story and writes the follow-up; the application decides. Somebody who only spoke
in general is asked for one occasion first; otherwise it asks for the candidate's own action, then for the
result, then for the situation, and when all that is told, for what they took from it, which is part of
the grade. Each is asked once, and then the interview goes on.
The same reading is used for the grade, so the interviewer and the report agree on what was told.
"""

import asyncio
import re
from typing import Literal

from pydantic import BaseModel, Field

from .answer_parts import REQUEST_S
from .answers import (
    answer_kind,
    answers_question,
    could_not_answer,
    is_clarification_request,
    is_skip_turn,
)
from .contracts import PartCoverage, StarSampleAnswer, StoryParts, TurnDecision
from .decisions import (
    MAX_CLARIFICATIONS,
    advance,
    clarification_fallback,
    is_exact_repeated_question,
)
from .errors import MODEL_AWAY, CoreError
from .language import has_vietnamese_diacritics, has_vietnamese_prose, too_long_to_hear
from .llm import Budget
from .privacy import Redactor
from .prompt_guard import wrap_candidate_response
from .prompting import structured
from .quotes import locate_in_any
from .sources import has_protected_attribute_question
from .story_topics import INTRO
from .telemetry import record_error, span

MAX_STORY_FOLLOW_UPS = 2
# An introduction that already says why they want the job is not asked for it.
_MOTIVATION = re.compile(
    r'(?=.*(?:ứng tuyển|vị trí|công việc này|công ty|\b(?:role|position|job|company|apply|applied)\b))'
    r'(?=.*(?:\bvì\b|\bbởi\b|lý do|mong muốn|\bbecause\b|\breason\b|\bwant(?:ed)? to\b))', re.IGNORECASE | re.DOTALL)
CHECK_TIMEOUT_S = 25
PARALLEL_CHECKS = 3
# The order to ask in. The task is seldom told apart from the situation, so it is never missed.
ASKED_PARTS = ('action', 'result', 'situation')
LESSON = 'lesson'
STAR = ('situation', 'task', 'action', 'result')

_ASK = {
    'vi': {'action': 'Trong chuyện đó, chính bạn đã làm những gì?',
           'result': 'Cuối cùng chuyện đó kết thúc thế nào?',
           'situation': 'Lúc đó hoàn cảnh cụ thể như thế nào?',
           'lesson': 'Nhìn lại chuyện đó, bạn rút ra điều gì?',
           'occasion': 'Bạn kể một lần cụ thể nhé: lúc đó chuyện gì đã xảy ra?',
           'motivation': 'Vì sao bạn muốn làm công việc {role} này?',
           'other': 'Không sao. Bạn thử nhớ một chuyện gần giống vậy, ở trường, trong dự án cá nhân hay ở nơi khác: '
                    'lúc đó bạn đã làm gì?'},
    'en': {'action': 'What did you yourself do in that situation?',
           'result': 'How did it turn out in the end?',
           'situation': 'What exactly was going on at the time?',
           'lesson': 'Looking back, what did you take from it?',
           'occasion': 'Could you pick one specific time? What was going on then?',
           'motivation': 'Why do you want this {role} job?',
           'other': 'That is fine. Think of something similar at school, in a personal project or anywhere else: '
                    'what did you do then?'},
}
_MISSING = {'vi': {'action': 'việc chính bạn đã làm', 'result': 'kết quả', 'situation': 'bối cảnh'},
            'en': {'action': 'what you did yourself', 'result': 'the result', 'situation': 'the situation'}}
# Shown in the sample answer for a part the candidate did not tell: only they know what happened.
_ADD = {'vi': {'situation': '[Thêm bối cảnh: chuyện xảy ra ở đâu, lúc nào, cùng với ai?]',
               'task': '[Thêm nhiệm vụ: bạn phải lo việc gì?]',
               'action': '[Thêm việc chính bạn đã làm, từng bước, và vì sao làm vậy.]',
               'result': '[Thêm kết quả: cuối cùng ra sao, bạn rút ra điều gì?]'},
        'en': {'situation': '[Add the situation: where and when was it, and who was involved?]',
               'task': '[Add the task: what were you responsible for?]',
               'action': '[Add what you did yourself, step by step, and why.]',
               'result': '[Add the result: how did it end, and what did you take from it?]'}}


_GROUP = re.compile(r"\b(?:(?:bọn|tụi|chúng|nhóm|team) (?:em|mình|tôi|tớ|ta|con)|nhóm|team|we(?:['’]\w+)?|our|us)\b", re.IGNORECASE)
_SELF = re.compile(r"\b(?:em|mình|tôi|tớ|con|I(?:['’]\w+)?|my|me|myself)\b", re.IGNORECASE)


def _of_the_group(action: str) -> bool:
    """Whether these words only say what a group did. The prompt rules them out as the candidate's own action, and light
    models still take them: a story told only with "we" got 5 of 5 without a question about the candidate's part."""
    return bool(_GROUP.search(action)) and not _SELF.search(_GROUP.sub(' ', action))


class _StoryTurn(BaseModel):
    kind: Literal['story', 'no_experience', 'question_back']
    situation: str | None = Field(description='Verbatim span of an answer, or null.')
    task: str | None = Field(description='Verbatim span of an answer, or null.')
    action: str | None = Field(description='Verbatim span about what the candidate did themselves, or null.')
    result: str | None = Field(description='Verbatim span of an answer, or null.')
    lesson: str | None = Field(description='Verbatim span of an answer, or null.')
    asks_about: Literal['action', 'result', 'situation', 'lesson'] | None
    say: str | None = Field(description='The next thing the interviewer says, or null.')

    def told(self, answers: list[str]) -> list[str]:
        """The parts whose quote really is in an answer."""
        return [part for part in STAR if self.quotes(part, answers)]

    def quotes(self, part: str, answers: list[str]) -> bool:
        quote = locate_in_any(getattr(self, part), answers)
        return bool(quote) and not (part == 'action' and _of_the_group(quote))


def story_answers(transcript, question_id: str) -> list:
    """The answers to a question, without skips and requests to explain the question."""
    return [turn for turn in transcript if turn.question_id == question_id and answers_question(turn)
            and turn.text.strip() and not is_skip_turn(turn)]


async def read_story(question, answers: list[str], follow_ups: list[str], already_asked: list[str], language: str,
                     settings, budget, dependencies) -> _StoryTurn:
    return await structured(dependencies.model, 'story_turn', {
        'language': language, 'question': question.text, 'follow_ups': follow_ups, 'already_asked': already_asked,
        'answers': [wrap_candidate_response(text) for text in answers],
    }, _StoryTurn, settings, budget, Redactor(dependencies.privacy))


def speakable(text: str | None, state) -> bool:
    text = (text or '').strip()
    if not text or too_long_to_hear(text) or has_protected_attribute_question(text):
        return False
    right_language = has_vietnamese_diacritics(text) if state.config.language == 'vi' else not has_vietnamese_prose(text)
    return right_language and not is_exact_repeated_question(text, state)


def _ask(state, part: str, text: str | None) -> TurnDecision:
    """Ask for one part of the story, in the model's words when they hold."""
    question = state.current_question
    state.asked_story_parts.append('situation' if part == 'occasion' else part)
    return TurnDecision(action='follow_up', reason=f'Story part not told: {part}',
                        utterance=text.strip() if speakable(text, state) else _ASK[state.config.language][part],
                        question_id=question.question_id, competency_id=question.competency_id)


def _after_introduction(state, answer: str) -> tuple[TurnDecision, str]:
    """No story to read here: why they want the job is asked once, unless they said it."""
    if is_clarification_request(answer) and not state.clarifications and not state.followup_count:
        return clarification_fallback(state), 'clarification_request'
    kind = answer_kind(answer, None)
    if state.followup_count or _MOTIVATION.search(answer):
        return advance(state), kind
    question = state.current_question
    return TurnDecision(
        action='follow_up', reason='Introduction without the reason for applying',
        utterance=_ASK[state.config.language]['motivation'].format(role=state.config.role),
        question_id=question.question_id, competency_id=question.competency_id), kind


async def next_story_step(state, answer: str, settings, budget, dependencies) -> tuple[TurnDecision, str]:
    """The interviewer's reaction to an answer, and how that answer counts (see answers.answer_kind).

    The answer is already in the transcript; a skip never gets here.
    """
    question = state.current_question
    if question.competency_id == INTRO.topic_id:
        return _after_introduction(state, answer)
    answers = [turn.text for turn in story_answers(state.transcript, question.question_id)]
    prompts = [t.text for t in state.transcript if t.role == 'assistant' and t.question_id == question.question_id]
    reading = None
    try:
        reading = await read_story(question, answers, prompts[1:], state.asked_story_parts, state.config.language,
                                   settings, budget, dependencies)
    except CoreError as exc:
        if exc.code not in (*MODEL_AWAY, 'INVALID_MODEL_OUTPUT', 'MODEL_BUDGET_EXCEEDED', 'CONTEXT_BUDGET_EXCEEDED'):
            raise
        record_error('read_story', exc)
    told = reading.told(answers) if reading else []
    may_ask = state.extra_prompts < 3
    # Only the reading tells "em hỏi lại khách hàng" in a story from a question to the interviewer.
    if (reading.kind == 'question_back' and not told) if reading else is_clarification_request(answer):
        if not may_ask or state.clarifications >= MAX_CLARIFICATIONS:
            return advance(state), 'clarification_request'
        decision = clarification_fallback(state)
        if reading and speakable(reading.say, state):
            decision.utterance = reading.say.strip()
        return decision, 'clarification_request'

    kind = answer_kind(answer, 'dont_know' if reading and reading.kind == 'no_experience' else None)
    may_ask = may_ask and state.followup_count < MAX_STORY_FOLLOW_UPS
    if reading:
        state.story_parts[question.question_id] = StoryParts(answers=len(answers), told=told)
    if not told and (kind == 'dont_know' or (reading and reading.kind == 'no_experience')):
        # Hardly anybody has a story ready for every question: ask once for one that comes close.
        if may_ask and not state.asked_story_parts:
            return _ask(state, 'other', None), kind
        return advance(state), kind
    missing = next((part for part in ASKED_PARTS if part not in told and part not in state.asked_story_parts), None)
    if not {'situation', 'action'} & set(told) and 'situation' not in state.asked_story_parts:
        missing = 'occasion'  # "What did you do then?" makes no sense before there is a "then".
    if reading and not missing and LESSON not in state.asked_story_parts and not reading.quotes(LESSON, answers):
        missing = LESSON
    if reading and missing and may_ask:
        wanted = 'situation' if missing == 'occasion' else missing
        return _ask(state, missing, reading.say if reading.asks_about == wanted else None), 'answer'
    return advance(state), 'answer'


def own_story(sample: StarSampleAnswer, told: list[str], language: str) -> StarSampleAnswer:
    """The sample answer with a note, instead of something made up, for every part the candidate left out."""
    notes = _ADD[language]
    # The task is seldom said apart, so the sample may say it, unless there is no story at all.
    left_out = [part for part in ASKED_PARTS if part not in told] if told else list(STAR)
    return sample.model_copy(update={
        part: notes[part] for part in left_out if not (told and getattr(sample, part).lstrip().startswith('['))})


def story_coverage(question_id: str, told: list[str], language: str) -> PartCoverage:
    """What the graders are told is missing from a story."""
    return PartCoverage(question_id=question_id, parts=len(ASKED_PARTS), unanswered=[
        _MISSING[language][part] for part in ('situation', 'action', 'result') if part not in told])


async def check_stories(state, questions, settings, dependencies) -> list[PartCoverage]:
    """The missing parts of every story told, reading again only what the interviewer has not read."""
    running = asyncio.Semaphore(PARALLEL_CHECKS)
    language = state.config.language

    async def check(question) -> PartCoverage | None:
        turns = story_answers(state.transcript, question.question_id)
        if not turns or could_not_answer(turns):
            return None
        answers = [turn.text for turn in turns]
        known = state.story_parts.get(question.question_id)
        if known is None or known.answers != len(answers):
            try:
                async with running, asyncio.timeout(CHECK_TIMEOUT_S):
                    reading = await read_story(question, answers, [], [*ASKED_PARTS, LESSON], language, settings,
                                               Budget(max_requests=3, timeout=CHECK_TIMEOUT_S, request_timeout=REQUEST_S),
                                               dependencies)
            except Exception as exc:
                record_error('check_stories', exc)
                state.story_parts.pop(question.question_id, None)  # Read before the last answer: it would deny what was told since.
                return None
            known = state.story_parts[question.question_id] = StoryParts(answers=len(answers), told=reading.told(answers))
        return story_coverage(question.question_id, known.told, language)

    async with span('step', 'check_stories'):
        stories = [question for question in questions if question.competency_id != INTRO.topic_id]
        return [found for found in await asyncio.gather(*map(check, stories)) if found]
