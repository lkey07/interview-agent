import inspect
import json
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TypedDict
from uuid import uuid4

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from .agent_tools import (
    SUBMIT_DECISION_TOOL,
    build_interview_tools,
    execute_action_tool,
)
from .answers import (
    answer_kind,
    ends_question,
    find_self_claim,
    is_clarification_request,
)
from .compactor import count_tokens, generate_compaction_checkpoint, should_compact
from .config import CompactorSettings
from .context import FullHistoryContext
from .contracts import ClaimRequest, Turn, TurnDecision
from .errors import CoreError
from .language import has_vietnamese_diacritics, has_vietnamese_prose
from .llm import external
from .privacy import Redactor
from .prompt_guard import blocked_user_message
from .prompting import ensure_budget
from .sessions import elapsed, fingerprint, stop_clock
from .sources import valid_ref
from .telemetry import record_event, span, trace_scope
from .verification import verify_claim

logger = logging.getLogger(__name__)

MAX_CLARIFICATIONS = 2


@dataclass(frozen=True)
class GuardBlockResult:
    blocked: bool
    reason: str
    message: str
    malicious_score: float | None = None
    threshold: float | None = None
    model_id: str | None = None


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
    questions = state.scenario.questions
    competency_id = state.current_question.competency_id
    start = end = state.question_index
    while start > 0 and questions[start - 1].competency_id == competency_id:
        start -= 1
    while end + 1 < len(questions) and questions[end + 1].competency_id == competency_id:
        end += 1
    section = next(s for s in state.scenario.sections if s.competency_id == competency_id)
    return section.time_budget_min * 60 * (end - start + 1) / len(section.questions)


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
    while section and index < len(state.scenario.questions) and state.scenario.questions[index].competency_id == state.current_question.competency_id:
        index += 1
    return index


def allowed_actions(state, answer):
    following = next_index(state)
    questions = state.scenario.questions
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


def validate_decision(decision, state, latest_answer):
    if decision.action not in allowed_actions(state, latest_answer):
        raise CoreError('INVALID_DECISION')
    if decision.action == 'end':
        decision.source_refs = []
        return decision
    index = next_index(state, decision.action == 'next_section') if decision.action.startswith('next_') else state.question_index
    if not 0 <= index < len(state.scenario.questions):
        raise CoreError('INVALID_DECISION')
    q = state.scenario.questions[index]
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
        span = (decision.referenced_answer_span or '').strip()
        if not span:
            raise CoreError('INVALID_DECISION_SPAN')
        if span not in latest_answer:
            # Preserve the actual substring when the model changed spacing or case.
            match = re.search(r'\s+'.join(map(re.escape, span.split())), latest_answer, flags=re.IGNORECASE)
            if match is None:
                raise CoreError('INVALID_DECISION_SPAN')
            span = match.group(0)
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
    if index >= len(state.scenario.questions):
        return TurnDecision(action='end', reason='Scenario complete', utterance='Phiên luyện đã kết thúc.' if state.config.language == 'vi' else 'Practice completed.')
    q = state.scenario.questions[index]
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


class InterviewPayload(TypedDict, total=False):
    decision: TurnDecision | None
    blocked: bool
    guard_route: str | None
    messages: list[BaseMessage] | None
    loop_messages: list[BaseMessage] | None
    steps: int
    pending_tool_calls: list[dict]
    next_route: str
    tools_used: list[str]


class ApprovalPayload(TypedDict):
    scenario_digest: str | None


class InterviewWorkflow:
    def __init__(self, settings, dependencies):
        self.settings, self.d = settings, dependencies

    async def start(self, state, scenario_digest: str | None):
        def approve(payload: ApprovalPayload):
            if state.status != 'READY' or not state.scenario:
                raise CoreError('INVALID_TRANSITION', status=409)
            digest = fingerprint(state.scenario)
            if payload['scenario_digest'] is not None and digest != payload['scenario_digest']:
                raise CoreError('SCENARIO_CONFLICT', status=409)
            state.approved_scenario_digest = digest
            return {}

        def ask_first(_payload: ApprovalPayload):
            state.status, state.question_index = 'ACTIVE', 0
            state.active_since = self.d.clock.now()
            state.pending_question = state.current_question.text
            state.transcript.append(Turn(
                turn_id=str(uuid4()), role='assistant', question_id=state.current_question.question_id,
                text=state.pending_question,
            ))
            return {}

        graph = StateGraph(ApprovalPayload)
        graph.add_node('approve', approve)
        graph.add_node('ask_first', ask_first)
        graph.add_edge(START, 'approve')
        graph.add_edge('approve', 'ask_first')
        graph.add_edge('ask_first', END)
        await graph.compile().ainvoke({'scenario_digest': scenario_digest})

    async def answer(self, state, answer, ctx, budget, *, user_turn: Turn | None = None) -> GuardBlockResult | None:
        # The service already opened a turn-trace scope; direct callers get one on the same sink.
        with trace_scope(ctx, getattr(self.d, 'turn_trace', None), reuse=True):
            return await self._answer(state, answer, ctx, budget, user_turn=user_turn)

    async def _answer(self, state, answer, ctx, budget, *, user_turn: Turn | None = None) -> GuardBlockResult | None:
        redactor = Redactor(self.d.privacy)
        holder: dict = {}
        cfg = getattr(self.settings, 'compactor', CompactorSettings())
        context = self.d.context or FullHistoryContext(keep_last_n_turns=cfg.keep_last_n_turns)
        trace = getattr(self.d, 'trace', None)
        appended = False

        def append_user_turn() -> None:
            nonlocal appended
            if user_turn is not None and not appended:
                state.transcript.append(user_turn)
                appended = True

        async def build_messages(*, essential=False, reuse_chunks=False):
            snapshot = state.model_copy(deep=True)
            if essential:
                operation = FullHistoryContext(keep_last_n_turns=cfg.keep_last_n_turns).build(
                    snapshot, ctx, budget, include_chunks=False,
                )
            elif reuse_chunks:
                operation = FullHistoryContext(keep_last_n_turns=cfg.keep_last_n_turns).build(
                    snapshot, ctx, budget, include_chunks=True,
                )
            elif 'keep_last_n_turns' in inspect.signature(context.build).parameters:
                operation = context.build(snapshot, ctx, budget, keep_last_n_turns=cfg.keep_last_n_turns)
            else:
                operation = context.build(snapshot, ctx, budget)
            retrieving = not essential and not reuse_chunks and self.d.context is not None
            async with span('tool_call' if retrieving else 'step',
                            'retrieve_context' if retrieving else 'build_context'):
                messages = await external(operation, budget)
            for message in messages:
                if isinstance(message.content, str):
                    message.content = await self.d.privacy.redact_text(message.content)
            return messages

        async def fit_messages(messages, schema, *instructions):
            candidate = [*messages, *instructions]
            try:
                await ensure_budget(self.d.model, candidate, schema, self.settings, budget)
            except CoreError as exc:
                if exc.code != 'CONTEXT_BUDGET_EXCEEDED':
                    raise
                candidate = [*(await build_messages(essential=True)), *instructions]
                await ensure_budget(self.d.model, candidate, schema, self.settings, budget)
            return candidate

        async def guard_node(payload):
            now = self.d.clock.now()
            spent = elapsed(state, now)
            signals = answer_signals(answer, question_text=state.current_question.text if state.current_question else '')
            holder['signals'] = signals

            async def emit_guard(flag_name=None, *, blocked=False, extra_details: dict | None = None):
                details = {
                    "question_id": state.current_question.question_id,
                    "question": await self.d.privacy.redact_text(state.current_question.text),
                    "answer": await self.d.privacy.redact_text(answer),
                    "flag": flag_name,
                    "blocked": blocked,
                    "signals": signals,
                    "remaining_seconds": max(0, int(state.config.duration_min * 60 - spent)),
                    "section_remaining_seconds": max(
                        0, int(section_budget_seconds(state) - (spent - state.section_started_seconds))
                    ),
                }
                if extra_details:
                    details.update(extra_details)
                await record_event(
                    "step",
                    "guard",
                    session_id=ctx.session_id,
                    run_id=ctx.run_id,
                    details=details,
                    sink=trace,
                )

            if spent >= state.config.duration_min * 60:
                append_user_turn()
                await emit_guard('time_expired')
                holder['decision'] = time_expired_decision(state)
                return {'decision': holder['decision'], 'guard_route': 'time_expired', 'next_route': 'finalize'}
            if spent - state.section_started_seconds >= section_budget_seconds(state):
                append_user_turn()
                await emit_guard('section_time_expired')
                holder['decision'] = advance(state, section=True)
                return {'decision': holder['decision'], 'guard_route': 'section_time_expired', 'next_route': 'finalize'}

            if not answer.strip():
                msg = blocked_user_message('empty_answer', state.config.language)
                detected_at = datetime.now(UTC).isoformat()
                await emit_guard(
                    'empty_answer',
                    blocked=True,
                    extra_details={
                        'reason': 'empty_answer',
                        'user_id': ctx.owner_id,
                        'session_id': ctx.session_id,
                        'detected_at': detected_at,
                        'blocked_text': '',
                    },
                )
                holder['blocked'] = GuardBlockResult(blocked=True, reason='empty_answer', message=msg)
                return {'decision': None, 'blocked': True, 'next_route': 'blocked'}

            prompt_guard = getattr(self.d, 'prompt_guard', None)
            if prompt_guard is not None:
                verdict = await prompt_guard.check(answer)
                score_val = round(float(verdict.malicious_score), 4)
                if verdict.blocked:
                    redacted_answer = await self.d.privacy.redact_text(answer)
                    detected_at = datetime.now(UTC).isoformat()
                    reason = verdict.reason or 'prompt_injection'
                    msg = blocked_user_message(reason, state.config.language)
                    logger.warning(
                        'Prompt injection blocked',
                        extra={
                            'session_id': ctx.session_id,
                            'user_id': ctx.owner_id,
                            'question_id': state.current_question.question_id,
                            'malicious_score': score_val,
                            'threshold': verdict.threshold,
                            'reason': reason,
                            'model_id': verdict.model_id,
                            'detected_at': detected_at,
                        },
                    )
                    await emit_guard(
                        reason,
                        blocked=True,
                        extra_details={
                            'reason': reason,
                            'malicious_score': score_val,
                            'threshold': verdict.threshold,
                            'model_id': verdict.model_id,
                            'user_id': ctx.owner_id,
                            'session_id': ctx.session_id,
                            'detected_at': detected_at,
                            'blocked_text': redacted_answer,
                            'answer': redacted_answer,
                        },
                    )
                    holder['blocked'] = GuardBlockResult(
                        blocked=True,
                        reason=reason,
                        message=msg,
                        malicious_score=score_val,
                        threshold=verdict.threshold,
                        model_id=verdict.model_id,
                    )
                    return {'decision': None, 'blocked': True, 'next_route': 'blocked'}
                await emit_guard(
                    None,
                    blocked=False,
                    extra_details={
                        'malicious_score': score_val,
                        'threshold': verdict.threshold,
                        'model_id': verdict.model_id,
                        'user_id': ctx.owner_id,
                        'session_id': ctx.session_id,
                        'detected_at': datetime.now(UTC).isoformat(),
                    },
                )
            else:
                await emit_guard(None, blocked=False)

            append_user_turn()
            if ends_question(answer):
                kind = answer_kind(answer)
                holder['answer_kind'] = kind
                holder['decision'] = advance(state)
                return {'decision': holder['decision'], 'guard_route': kind, 'next_route': 'finalize'}
            return {'decision': None, 'next_route': 'compact_context'}

        async def compact_node(payload):
            if not self.d.model:
                raise CoreError('MODEL_UNAVAILABLE', status=503, retryable=True)

            user_turns = [t for t in state.transcript if t.role == 'user']
            current_turn = len(user_turns)
            cfg = getattr(self.settings, 'compactor', CompactorSettings())

            safe_budget = min(cfg.context_budget, max(1000, self.settings.input_tokens - self.settings.output_reserve))
            full_messages = await build_messages()
            tokens = count_tokens(full_messages)
            state.current_context_tokens = tokens

            curr_comp = state.current_question.competency_id if state.current_question else None
            prev_comp = state.previous_competency_id

            if 0 < state.last_compacted_turn <= len(user_turns):
                last_compacted_id = user_turns[state.last_compacted_turn - 1].turn_id
                cut_idx = next(
                    (i + 1 for i, t in enumerate(state.transcript) if t.turn_id == last_compacted_id),
                    0,
                )
                uncompacted_transcript = state.transcript[cut_idx:]
            else:
                uncompacted_transcript = state.transcript
            uncompacted_messages: list[BaseMessage] = [
                HumanMessage(content=t.text) if t.role == 'user' else AIMessage(content=t.text)
                for t in uncompacted_transcript
            ]

            compacted = False
            if should_compact(
                full_messages,
                context_budget=safe_budget,
                threshold=cfg.token_threshold_ratio,
                max_uncompacted_turns=cfg.max_uncompacted_turns,
                current_turn=current_turn,
                last_compacted_turn=state.last_compacted_turn,
                bloat_messages=uncompacted_messages,
                current_competency_id=curr_comp,
                previous_competency_id=prev_comp,
                settings=cfg,
            ):
                chat_messages: list[BaseMessage] = [
                    HumanMessage(content=t.text) if t.role == 'user' else AIMessage(content=t.text)
                    for t in state.transcript
                ]
                now = self.d.clock.now()
                current_qid = state.current_question.question_id if state.current_question else None
                prior_completed = [
                    t.question_id for t in state.transcript
                    if t.question_id and t.question_id != current_qid
                ]
                hard_state = {
                    'goal': f"Technical Interview: {state.config.role} ({state.config.level})",
                    'completed_questions': prior_completed,
                    'do_not_repeat': (state.checkpoint.do_not_repeat if state.checkpoint else []) + prior_completed,
                    'turn_counter': current_turn,
                    'time_left_s': max(0, int(state.config.duration_min * 60 - elapsed(state, now))),
                    'language': state.config.language,
                    'current_question_id': current_qid,
                    'current_competency_id': curr_comp,
                    'follow_ups_used': state.followup_count,
                    'pending_risks': [{'type': w, 'turn_id': current_turn} for w in state.warnings],
                }
                async with span('step', 'compaction'):
                    new_cp = await generate_compaction_checkpoint(
                        model=self.d.model,
                        messages_to_compact=uncompacted_messages or chat_messages,
                        previous_checkpoint=state.checkpoint,
                        hard_state=hard_state,
                        settings=cfg,
                        budget=budget,
                    )
                state.checkpoint = new_cp
                state.last_compacted_turn = current_turn
                full_messages = await build_messages(reuse_chunks=True)
                state.current_context_tokens = count_tokens(full_messages)
                compacted = True

            state.previous_competency_id = curr_comp
            await record_event(
                "step",
                "compact_context",
                session_id=ctx.session_id,
                run_id=ctx.run_id,
                details={
                    "compacted": compacted,
                    "checkpoint_version": state.checkpoint.meta.version if state.checkpoint and state.checkpoint.meta else 0,
                    "context_tokens": state.current_context_tokens,
                },
                sink=trace,
            )
            return {'messages': full_messages}

        latest_user = user_turn or (state.transcript[-1] if state.transcript and state.transcript[-1].role == 'user' else None)

        async def run_claim_check(claim_text: str, query_text: str) -> None:
            if latest_user is None:
                return
            if any(c.turn_id == latest_user.turn_id and c.claim == claim_text for c in state.claim_checks):
                return
            try:
                check = await verify_claim(
                    ClaimRequest(claim=claim_text, turn_id=latest_user.turn_id, query=query_text),
                    state, ctx, budget, self.settings, self.d,
                )
                state.claim_checks.append(check)
            except CoreError as err:
                if err.code not in ('INVALID_CLAIM', 'INVALID_CLAIM_EVIDENCE', 'CONTEXT_BUDGET_EXCEEDED',
                                    'TOOL_BUDGET_EXCEEDED', 'MODEL_BUDGET_EXCEEDED'):
                    raise

        async def ensure_turn_claim_checked() -> None:
            if latest_user is None or is_clarification_request(answer):
                return
            if any(c.turn_id == latest_user.turn_id for c in state.claim_checks):
                return
            claim = find_self_claim(latest_user.text)
            if (claim and budget.tools < budget.max_tools
                    and budget.requests + 2 <= budget.max_requests and budget.remaining > 8):
                await run_claim_check(claim, claim[:300])

        async def build_decision_instructions():
            actions = allowed_actions(state, answer)
            asks_clarification = 'clarify' in actions and is_clarification_request(answer)
            # A background claim the CV contradicts is asked about before moving on.
            contradicted = None if asks_clarification or 'follow_up' not in actions else contradicted_claim(state)
            instructions = [
                HumanMessage(content='Allowed actions: ' + ', '.join(sorted(actions))),
                HumanMessage(content=ANSWER_KIND_TASK),
            ]
            if 'too_short' in holder.get('signals', ()) and 'follow_up' in actions:
                instructions.append(HumanMessage(content=(
                    'The latest candidate answer is brief (too_short). Unless it already explains the core '
                    'mechanism and reasoning clearly for the target level, prefer follow_up on a verbatim '
                    'referenced_answer_span to probe how it works, concrete steps, or trade-offs. Only follow up '
                    'when the message attempts to answer the question; if the candidate is asking about or '
                    'commenting on the question itself, choose clarify instead.'
                )))
            if 'off_topic' in holder.get('signals', ()):
                instructions.append(HumanMessage(content=(
                    'The latest candidate answer appears off-topic (rambling tangent). Do not chase the '
                    'tangent; use clarify or a focused follow_up to steer back to the current question.'
                )))
            if asks_clarification:
                instructions.append(HumanMessage(content=(
                    'The latest candidate message asks what the current question means instead of answering '
                    'it. Choose clarify: restate the same question more concretely, resolve the ambiguity the '
                    'candidate raised, and keep the same question_id and competency_id. Do not give hints '
                    'toward the answer.')))
            if contradicted:
                instructions.append(HumanMessage(content=await self.d.privacy.redact_text(
                    CLAIM_FOLLOW_UP_TASK.format(claim=contradicted.claim))))
            return actions, asks_clarification, contradicted, instructions

        def deterministic_fallback_decision():
            actions = allowed_actions(state, answer)
            asks_clarification = 'clarify' in actions and is_clarification_request(answer)
            contradicted = None if asks_clarification or 'follow_up' not in actions else contradicted_claim(state)
            holder['answer_kind'] = answer_kind(answer)
            return (
                clarification_fallback(state) if asks_clarification else
                (contradicted and holder['answer_kind'] == 'answer'
                 and claim_follow_up(state, answer, contradicted.claim))
                or advance(state)
            )

        async def finalize_decision(raw_decision: TurnDecision, *, allow_claim_safety_net: bool) -> TurnDecision:
            actions = allowed_actions(state, answer)
            asks_clarification = 'clarify' in actions and is_clarification_request(answer)
            if allow_claim_safety_net and not asks_clarification:
                await ensure_turn_claim_checked()
            contradicted = None if asks_clarification or 'follow_up' not in actions else contradicted_claim(state)
            decision = TurnDecision.model_validate(await redactor.structure(raw_decision.model_dump()))
            holder['answer_kind'] = kind = answer_kind(answer, decision.answer_kind)
            try:
                if decision.action not in actions:
                    final = advance(state)
                else:
                    final = validate_decision(decision, state, answer)
            except CoreError as exc:
                if exc.code not in {
                    'INVALID_DECISION_SPAN', 'INVALID_DECISION_SOURCE',
                    'INVALID_DECISION_LANGUAGE', 'INVALID_DECISION_REPEAT',
                }:
                    raise
                # Keep the accepted answer if a follow-up lacks valid grounding or repeats a prior prompt.
                final = advance(state)
            if asks_clarification and final.action != 'clarify':
                # Never move on (and grade the question) while the candidate is still asking what it means.
                final = clarification_fallback(state)
            elif kind != 'answer' and final.action in ('follow_up', 'clarify'):
                # Nothing to probe in a skip or an "I don't know".
                final = advance(state)
            elif contradicted and kind == 'answer' and final.action not in ('follow_up', 'clarify'):
                final = claim_follow_up(state, answer, contradicted.claim) or final
            holder['decision'] = final
            return final

        async def decision_details(final: TurnDecision, payload=None) -> dict:
            details = {
                'action': final.action,
                'reason': await self.d.privacy.redact_text(final.reason),
                'referenced_answer_span': (
                    await self.d.privacy.redact_text(final.referenced_answer_span)
                    if final.referenced_answer_span else None
                ),
                'utterance': await self.d.privacy.redact_text(final.utterance),
            }
            if payload is not None:
                details['agent_steps'] = payload.get('steps', 0)
                details['tools_used'] = list(payload.get('tools_used') or [])
                if payload.get('guard_route'):
                    details['guard_route'] = payload['guard_route']
            return details

        def traced(name, node):
            async def run(payload):
                async with span('step', name):
                    return await node(payload)
            return run

        tools = build_interview_tools(state, self.d, latest_user, answer)
        max_steps = max(1, int(getattr(self.settings, 'max_agent_steps', 4)))
        max_context_tokens = max(1000, self.settings.input_tokens - self.settings.output_reserve)

        async def agent_reason(payload):
            steps = payload.get('steps', 0)
            loop_messages = list(payload.get('loop_messages') or [])
            if not hasattr(self.d.model, 'invoke_tools'):
                await record_event(
                    "step", "agent_reason", session_id=ctx.session_id, run_id=ctx.run_id,
                    details={'step': steps, 'route': 'fallback_decide', 'reason': 'no_tool_binding'}, sink=trace,
                )
                return {'loop_messages': loop_messages, 'steps': steps, 'next_route': 'fallback_decide'}
            if not loop_messages:
                _, _, _, instructions = await build_decision_instructions()
                loop_messages = await fit_messages(payload['messages'], TurnDecision, *instructions)
            if (steps >= max_steps or budget.requests >= budget.max_requests - 1
                    or budget.remaining < 8 or count_tokens(loop_messages) >= max_context_tokens):
                await record_event(
                    "step", "agent_reason", session_id=ctx.session_id, run_id=ctx.run_id,
                    details={'step': steps, 'route': 'fallback_decide', 'reason': 'loop_bound'}, sink=trace,
                )
                if steps >= max_steps or budget.requests >= budget.max_requests - 1:
                    await record_event(
                        "step", "budget_guardrail_triggered", session_id=ctx.session_id, run_id=ctx.run_id,
                        details={
                            'steps': steps, 'max_steps': max_steps,
                            'requests': budget.requests, 'max_requests': budget.max_requests,
                        },
                        sink=trace,
                    )
                return {'loop_messages': loop_messages, 'steps': steps, 'next_route': 'fallback_decide'}

            ai_msg = await external(self.d.model.invoke_tools(loop_messages, tools, budget), budget)
            loop_messages = [*loop_messages, ai_msg]
            steps += 1
            tool_calls = list(getattr(ai_msg, 'tool_calls', None) or [])

            if not tool_calls:
                await record_event(
                    "step", "agent_reason", session_id=ctx.session_id, run_id=ctx.run_id,
                    details={'step': steps, 'route': 'fallback_decide', 'reason': 'no_tool_calls'}, sink=trace,
                )
                return {'loop_messages': loop_messages, 'steps': steps, 'next_route': 'fallback_decide'}

            if len(tool_calls) == 1 and tool_calls[0].get('name') == SUBMIT_DECISION_TOOL:
                tc_id = tool_calls[0].get('id') or str(uuid4())
                tc_args = tool_calls[0].get('args') or {}
                can_retry = steps < max_steps and budget.requests < budget.max_requests - 1 and budget.remaining >= 8
                raw_decision = None
                try:
                    raw_decision = TurnDecision.model_validate(tc_args)
                    redacted_copy = TurnDecision.model_validate(await redactor.structure(raw_decision.model_dump()))
                    actions = allowed_actions(state, answer)
                    if redacted_copy.action not in actions:
                        raise CoreError('INVALID_DECISION')
                    validate_decision(redacted_copy, state, answer)
                except (ValidationError, CoreError) as exc:
                    err_code = exc.code if isinstance(exc, CoreError) else 'INVALID_DECISION_SCHEMA'
                    if err_code not in {
                        'INVALID_DECISION_SCHEMA', 'INVALID_DECISION', 'INVALID_DECISION_SPAN',
                        'INVALID_DECISION_SOURCE', 'INVALID_DECISION_LANGUAGE', 'INVALID_DECISION_REPEAT',
                    }:
                        raise
                    if can_retry:
                        loop_messages.append(ToolMessage(
                            tool_call_id=tc_id,
                            content=json.dumps({
                                'error': err_code,
                                'detail': str(exc)[:300],
                                'allowed_actions': sorted(allowed_actions(state, answer)),
                            }, ensure_ascii=False),
                        ))
                        route = 'agent_reason'
                    elif raw_decision is not None:
                        holder['raw_decision'] = raw_decision
                        route = 'finalize'
                    else:
                        route = 'fallback_decide'
                else:
                    holder['raw_decision'] = raw_decision
                    route = 'finalize'
                await record_event(
                    "step", "agent_reason", session_id=ctx.session_id, run_id=ctx.run_id,
                    details={'step': steps, 'route': route, 'tool_calls': [SUBMIT_DECISION_TOOL]}, sink=trace,
                )
                return {'loop_messages': loop_messages, 'steps': steps, 'next_route': route}

            if budget.tools >= budget.max_tools:
                await record_event(
                    "step", "agent_reason", session_id=ctx.session_id, run_id=ctx.run_id,
                    details={'step': steps, 'route': 'fallback_decide', 'reason': 'tool_budget_exhausted'}, sink=trace,
                )
                return {'loop_messages': loop_messages, 'steps': steps, 'next_route': 'fallback_decide'}

            names = [tc.get('name', '') for tc in tool_calls]
            await record_event(
                "step", "agent_reason", session_id=ctx.session_id, run_id=ctx.run_id,
                details={'step': steps, 'route': 'agent_tools', 'tool_calls': names}, sink=trace,
            )
            return {
                'loop_messages': loop_messages,
                'steps': steps,
                'pending_tool_calls': tool_calls,
                'next_route': 'agent_tools',
            }

        async def agent_tools(payload):
            loop_messages = list(payload['loop_messages'])
            tools_used = list(payload.get('tools_used') or [])
            hit_budget = False
            for tc in payload.get('pending_tool_calls') or []:
                tc_id = tc.get('id') or str(uuid4())
                tc_name = tc.get('name', '')
                tc_args = tc.get('args') or {}
                if tc_name == SUBMIT_DECISION_TOOL:
                    loop_messages.append(ToolMessage(
                        tool_call_id=tc_id,
                        content='{"error": "DEFER_SUBMIT_DECISION", "message": "Read tool outputs first, then call submit_decision."}',
                    ))
                    continue
                try:
                    out = await execute_action_tool(
                        tc_name, tc_args, state=state, ctx=ctx, budget=budget,
                        settings=self.settings, dependencies=self.d,
                        latest_user_turn=latest_user, answer=answer, trace=trace,
                    )
                except CoreError as exc:
                    if exc.code in ('TOOL_BUDGET_EXCEEDED', 'MODEL_BUDGET_EXCEEDED', 'DEADLINE_EXCEEDED'):
                        hit_budget = True
                        break
                    raise
                tools_used.append(tc_name)
                loop_messages.append(ToolMessage(tool_call_id=tc_id, content=out))

            await record_event(
                "step", "agent_tools", session_id=ctx.session_id, run_id=ctx.run_id,
                details={'tools': tools_used, 'budget_exhausted': hit_budget}, sink=trace,
            )
            return {
                'loop_messages': loop_messages,
                'tools_used': tools_used,
                'pending_tool_calls': [],
                'next_route': 'fallback_decide' if hit_budget else 'agent_reason',
            }

        async def fallback_decide(payload):
            await record_event("step", "fallback_decide", session_id=ctx.session_id, run_id=ctx.run_id, sink=trace)
            if budget.requests < budget.max_requests and budget.remaining > 3:
                await ensure_turn_claim_checked()
                _, _, _, instructions = await build_decision_instructions()
                try:
                    messages = await fit_messages(payload['messages'], TurnDecision, *instructions)
                    holder['raw_decision'] = await external(self.d.model.structured(messages, TurnDecision, budget), budget)
                    return {}
                except CoreError as exc:
                    if exc.code not in ('INVALID_MODEL_OUTPUT', 'MODEL_BUDGET_EXCEEDED',
                                        'TOOL_BUDGET_EXCEEDED', 'DEADLINE_EXCEEDED', 'CONTEXT_BUDGET_EXCEEDED'):
                        raise
                    await record_event("error", "decide_fallback", session_id=ctx.session_id, run_id=ctx.run_id,
                                       status="error", error=exc.code, sink=trace)
            holder['raw_decision'] = deterministic_fallback_decision()
            return {}

        async def finalize_node(payload):
            if holder.get('decision') is not None:
                final = holder['decision']
            else:
                final = await finalize_decision(holder['raw_decision'], allow_claim_safety_net=True)
            # Include model latency in the final time-limit and section-budget checks so trace matches applied state.
            now = self.d.clock.now()
            spent = elapsed(state, now)
            if spent >= state.config.duration_min * 60 and final.action != 'end':
                final = time_expired_decision(state)
            elif final.action != 'end' and spent - state.section_started_seconds >= section_budget_seconds(state):
                final = advance(state, section=True)
            holder['decision'] = final
            await record_event(
                "step", "finalize", session_id=ctx.session_id, run_id=ctx.run_id,
                details=await decision_details(final, payload), sink=trace,
            )
            return {'decision': final}

        graph = StateGraph(InterviewPayload)
        graph.add_node('guard', traced('guard', guard_node))
        graph.add_node('compact_context', traced('compact_context', compact_node))
        graph.add_node('agent_reason', traced('agent_reason', agent_reason))
        graph.add_node('agent_tools', traced('agent_tools', agent_tools))
        graph.add_node('fallback_decide', traced('fallback_decide', fallback_decide))
        graph.add_node('finalize', traced('finalize', finalize_node))

        graph.add_edge(START, 'guard')
        graph.add_conditional_edges(
            'guard',
            lambda p: p['next_route'],
            {'blocked': END, 'finalize': 'finalize', 'compact_context': 'compact_context'},
        )
        graph.add_edge('compact_context', 'agent_reason')
        graph.add_conditional_edges(
            'agent_reason',
            lambda p: p['next_route'],
            {
                'agent_reason': 'agent_reason',
                'agent_tools': 'agent_tools',
                'fallback_decide': 'fallback_decide',
                'finalize': 'finalize',
            },
        )
        graph.add_conditional_edges(
            'agent_tools',
            lambda p: p['next_route'],
            {'agent_reason': 'agent_reason', 'fallback_decide': 'fallback_decide'},
        )
        graph.add_edge('fallback_decide', 'finalize')
        graph.add_edge('finalize', END)

        await graph.compile().ainvoke(
            {'decision': None, 'steps': 0, 'tools_used': []},
            config={'recursion_limit': max(25, max_steps * 4 + 10)},
        )
        if holder.get('blocked') is not None:
            return holder['blocked']
        decision = holder['decision']
        latest = state.transcript[-1] if state.transcript and state.transcript[-1].role == 'user' else None
        if latest and is_clarification_request(answer):
            # The candidate asked about the question; that message is not an answer to grade.
            latest.kind = 'clarification_request'
        elif latest and holder.get('answer_kind') in ('skip', 'dont_know'):
            latest.kind = holder['answer_kind']
        apply_decision(state, decision, self.d.clock.now())
        return None
