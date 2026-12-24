"""Pure rules of the interview: which actions are allowed, and how a decision changes the session."""

import re
from uuid import uuid4

from .answers import (
    ends_question,
    is_clarification_request,
)
from .contracts import Turn, TurnDecision
from .errors import CoreError
from .language import has_vietnamese_diacritics, has_vietnamese_prose
from .quotes import locate_quote
from .sessions import elapsed, stop_clock
from .sources import valid_ref

MAX_CLARIFICATIONS = 2


def time_expired_decision(state):
    return TurnDecision(
        action='end', reason='Time elapsed',
        utterance=('Thời gian phỏng vấn đã hết. Cảm ơn bạn đã tham gia.'
                   if state.config.language == 'vi' else
                   'The interview time is up. Thank you for participating.'),
    )


def section_budget_seconds(state) -> float:
    """Time for the current run of consecutive questions of one competency.

    With bank-first order a competency's questions come in two runs (bank questions, later the
    personalized ones). Each run gets its share of the section budget, so the total still holds.
    """
    questions = state.questions
    competency_id = state.current_question.competency_id
    start = end = state.question_index
    while start > 0 and questions[start - 1].competency_id == competency_id:
        start -= 1
    while end + 1 < len(questions) and questions[end + 1].competency_id == competency_id:
        end += 1
    section = next(s for s in state.scenario.sections if s.competency_id == competency_id)
    run = end - start + 1
    other_runs = sum(q.competency_id == competency_id for q in questions) - run
    # A question the agent dropped leaves its time to the ones that stay.
    shares = max(run, len(section.questions) - other_runs)
    return section.time_budget_min * 60 * shares / len(section.questions)


_OFF_TOPIC_MARKERS = re.compile(
    r'\b(?:'
    r'daily\s+standup|sprint\s+planning|jira|notion|slack|confluence|'
    r'tailwind(?:\s+css)?|dark\s+mode|uống\s+cà\s+phê|không\s+khí\s+team|'
    r'giao\s+diện\s+(?:react|mobile|frontend)|team\s+building'
    r')\b',
    re.IGNORECASE,
)
_TECH_MECHANISM_TERMS = re.compile(
    r'\b(?:'
    r'redis|setnx|redlock|idempotency(?:_key|-key)?|request_id|request_hash|'
    r'postgres(?:ql)?|mysql|sqlite|sql|index|b-tree|explain\s+analyze|cursor|'
    r'transaction|deadlock|race\s+condition|for\s+update|unique\s+constraint|'
    r'ttl|cache|invalidate|invalidation|stampede|jwt|hmac|circuit\s+breaker|'
    r'rate\s+limit(?:ing)?|retry|queue|kafka|docker|kubernetes|microservice'
    r')\b',
    re.IGNORECASE,
)


def answer_signals(answer: str, *, question_text: str = '') -> list[str]:
    """Non-blocking hints about answer brevity or off-topic tangents for guidance and trace."""
    stripped = answer.strip()
    if not stripped or ends_question(answer) or is_clarification_request(answer):
        return []
    words = stripped.split()
    if len(words) <= 15:
        return ['too_short']
    if len(words) >= 18 and _OFF_TOPIC_MARKERS.search(stripped) and not _TECH_MECHANISM_TERMS.search(stripped):
        # Also ignore when the answer shares >= 2 long domain tokens (>= 5 chars) with the question.
        q_tokens = {tok for tok in re.findall(r'[a-z0-9_]{5,}', question_text.casefold())}
        a_tokens = {tok for tok in re.findall(r'[a-z0-9_]{5,}', stripped.casefold())}
        if len(q_tokens & a_tokens) < 2:
            return ['off_topic']
    return []


def next_index(state, section=False):
    index = state.question_index + 1
    while section and index < len(state.questions) and state.questions[index].competency_id == state.current_question.competency_id:
        index += 1
    return index


def allowed_actions(state, answer):
    following = next_index(state)
    questions = state.questions
    if following == len(questions):
        actions = {'end'}
    elif questions[following].competency_id != state.current_question.competency_id:
        actions = {'next_section'}
    else:
        actions = {'next_question'}
    if (answer.strip() and not ends_question(answer) and not is_clarification_request(answer)
            and state.followup_count < 2 and state.extra_prompts < 3):
        actions.add('follow_up')
    if answer.strip() and state.clarifications < MAX_CLARIFICATIONS and state.extra_prompts < 3:
        actions.add('clarify')
    return actions


def _normalized_question(text: str) -> str:
    return ' '.join(text.casefold().split())


def is_exact_repeated_question(utterance: str, state) -> bool:
    """True when a follow-up repeats a prior assistant prompt or current main question."""
    candidate = _normalized_question(utterance)
    if not candidate:
        return False
    prior = {
        _normalized_question(t.text)
        for t in state.transcript
        if t.role == 'assistant' and t.text
    }
    if state.current_question and state.current_question.text:
        prior.add(_normalized_question(state.current_question.text))
    return candidate in prior


def clarification_fallback(state):
    """Restate the current question when the model could not write a clarification."""
    q = state.current_question
    utterance = (
        f'Mình nói rõ hơn nhé: câu hỏi là “{q.text}”. Bạn có thể trả lời theo cách bạn hiểu, '
        'và nêu rõ giả định của mình nếu cần.'
        if state.config.language == 'vi' else
        f'To clarify, the question is: “{q.text}”. Answer it the way you understand it, '
        'and state any assumptions you make.'
    )
    return TurnDecision(action='clarify', reason='Candidate asked to clarify the question',
                        utterance=utterance[:3000], question_id=q.question_id, competency_id=q.competency_id)


ANSWER_KIND_TASK = (
    'Set answer_kind for the latest candidate message. dont_know: the candidate says they do not know, '
    'cannot answer or have never worked with the topic, and makes no attempt at the question; reasons '
    'and background ("my projects were all batch jobs", "I have heard the term but do not know how it '
    'works") are not an attempt. skip: they ask to move on without answering, in any wording. answer: '
    'anything else, including a partial attempt or a guess.'
)
# Next to the decision, because small models overlook it in the system prompt.
FOLLOW_UP_TASK = (
    'If you choose follow_up, the candidate hears the utterance once: one sentence, one thing asked, at most 30 words. '
    'They must not be able to tell from it whether their answer was right, and it must not help them. So never suggest '
    'a problem, limit, risk or trade-off, never ask how their choice "affects" something, and never bring up a '
    'condition, consequence or concept they did not mention. Ask what they would do next, what they would see in a '
    'concrete case, or how one step of theirs works.\n'
    'Answer: "I tune on the test set until the score is best." Wrong: "How does tuning on the test set affect the '
    'reliability of the evaluation?" Right: "And how do you then find out how well the model will do on new data?"\n'
    'Answer: "Em chọn accuracy vì nó luôn đúng." Wrong: "Accuracy có hạn chế gì khi dữ liệu mất cân bằng?" Right: '
    '"Bạn đọc con số accuracy đó như thế nào để quyết định đưa mô hình vào dùng?"'
)
CLAIM_FOLLOW_UP_TASK = (
    'The candidate claim "{claim}" in the latest answer is contradicted by their CV. Choose follow_up: '
    'copy a verbatim part of that claim into referenced_answer_span and ask neutrally what their actual '
    'role, scope and personal contribution were. Do not accuse the candidate or mention the CV check.'
)


def contradicted_claim(state):
    """The CV-contradicted claim check for the latest candidate turn, if any."""
    latest = state.transcript[-1] if state.transcript and state.transcript[-1].role == 'user' else None
    if latest is None:
        return None
    return next((check for check in reversed(state.claim_checks)
                 if check.turn_id == latest.turn_id and check.status == 'contradicted'), None)


def claim_follow_up(state, latest_answer, claim):
    """A follow-up on a contradicted background claim, or None if the claim is not in the answer."""
    match = re.search(r'\s+'.join(map(re.escape, claim.split())), latest_answer, flags=re.IGNORECASE)
    if match is None:
        return None
    span = match.group(0)
    utterance = (
        f'Bạn vừa nhắc đến “{span}”. Bạn có thể nói cụ thể hơn về vai trò thực tế của mình, phạm vi '
        'công việc và phần việc bạn trực tiếp làm không?'
        if state.config.language == 'vi' else
        f'You mentioned “{span}”. Could you describe your actual role, the scope of the work and the '
        'part you did yourself?'
    )
    if len(utterance) > 3000:
        return None
    q = state.current_question
    return TurnDecision(action='follow_up', reason='Contradicted background claim', utterance=utterance,
                        question_id=q.question_id, competency_id=q.competency_id,
                        referenced_answer_span=span)


def words_meant(span: str | None, answer: str) -> str | None:
    """The words of the answer that the model copied. It copies loosely ("tôi sẽ…" for "em sẽ…"), and a good
    question is worth more than an exact copy: then the sentence that has nearly all of its words."""
    if exact := locate_quote(span, answer):
        return exact
    copied = set(re.findall(r'\w+', (span or '').casefold()))
    sentences = [part.strip() for part in re.split(r'(?<=[.!?])\s+|\n+', answer) if part.strip()]
    if not copied or not sentences:
        return None
    shared = lambda sentence: len(copied & set(re.findall(r'\w+', sentence.casefold())))
    best = max(sentences, key=shared)
    return best if shared(best) >= 0.8 * len(copied) else None


def validate_decision(decision, state, latest_answer):
    if decision.action not in allowed_actions(state, latest_answer):
        raise CoreError('INVALID_DECISION')
    if decision.action == 'end':
        decision.source_refs = []
        return decision
    index = next_index(state, decision.action == 'next_section') if decision.action.startswith('next_') else state.question_index
    if not 0 <= index < len(state.questions):
        raise CoreError('INVALID_DECISION')
    q = state.questions[index]
    if decision.action.startswith('next_'):
        # The next question comes from the already validated scenario, not from
        # the model's optional citations on this routing decision.
        decision.source_refs = []
        decision.utterance = q.text
        decision.question_id = q.question_id
        decision.competency_id = q.competency_id
        return decision
    if decision.action == 'clarify':
        # A clarification restates the current question; it cites nothing and keeps its identity.
        decision.question_id, decision.competency_id = q.question_id, q.competency_id
        decision.referenced_answer_span, decision.source_refs = None, []
        if ((state.config.language == 'vi' and not has_vietnamese_diacritics(decision.utterance))
                or (state.config.language == 'en' and has_vietnamese_prose(decision.utterance))):
            return clarification_fallback(state)
        return decision
    if any(not valid_ref(ref, state.chunks) for ref in decision.source_refs):
        raise CoreError('INVALID_DECISION_SOURCE')
    # A follow-up always belongs to the current question, whatever IDs the model wrote.
    decision.question_id, decision.competency_id = q.question_id, q.competency_id
    if decision.action == 'follow_up':
        span = words_meant(decision.referenced_answer_span, latest_answer)
        if not span:
            raise CoreError('INVALID_DECISION_SPAN')
        decision.referenced_answer_span = span
        if ((state.config.language == 'vi' and not has_vietnamese_diacritics(decision.utterance))
                or (state.config.language == 'en'
                    and has_vietnamese_prose(decision.utterance, excluded_spans=(span,)))):
            raise CoreError('INVALID_DECISION_LANGUAGE')
        if is_exact_repeated_question(decision.utterance, state):
            raise CoreError('INVALID_DECISION_REPEAT')
    return decision


def advance(state, *, section=False):
    index = next_index(state, section)
    if index >= len(state.questions):
        return TurnDecision(action='end', reason='Scenario complete', utterance='Phiên luyện đã kết thúc.' if state.config.language == 'vi' else 'Practice completed.')
    q = state.questions[index]
    crossed_section = section or q.competency_id != state.current_question.competency_id
    return TurnDecision(action='next_section' if crossed_section else 'next_question', reason='Continue scenario',
                        utterance=q.text, question_id=q.question_id, competency_id=q.competency_id)


def apply_decision(state, decision, now):
    if decision.action.startswith('next_'):
        old = state.current_question.competency_id
        state.question_index = next_index(state, decision.action == 'next_section')
        if state.current_question.competency_id != old:
            state.section_started_seconds = elapsed(state, now)
        state.followup_count = state.clarifications = state.extra_prompts = 0
        state.asked_story_parts = []
    elif decision.action == 'follow_up':
        state.followup_count += 1
        state.extra_prompts += 1
    elif decision.action == 'clarify':
        state.clarifications += 1
        state.extra_prompts += 1
    else:
        stop_clock(state, now)
        state.status = 'FINISHING'
    state.last_decision = decision
    state.pending_question = decision.utterance if decision.action != 'end' else None
    # The closing message belongs to no question: it carries no question ID or source.
    question_id = '' if decision.action == 'end' else (decision.question_id or state.current_question.question_id)
    state.transcript.append(Turn(turn_id=str(uuid4()), role='assistant',
        question_id=question_id, text=decision.utterance))
