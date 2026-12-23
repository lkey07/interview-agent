"""One candidate turn: guard, context, the agent's tool loop, and the final decision."""

import asyncio
import inspect
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TypedDict
from uuid import uuid4

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from .agent_tools import (
    REVISE_PLAN_TOOL,
    SUBMIT_DECISION_TOOL,
    build_interview_tools,
    execute_action_tool,
)
from .answer_check import asks_about, doubtful_words, result_of
from .answers import (
    answer_kind,
    ends_question,
    find_self_claim,
    is_clarification_request,
    is_skip_answer,
)
from .compactor import count_tokens, generate_compaction_checkpoint, should_compact
from .config import CompactorSettings
from .context import FullHistoryContext, profile_documents
from .contracts import AnswerAssessment, ClaimRequest, Turn, TurnDecision
from .decisions import (
    ANSWER_KIND_TASK,
    CLAIM_FOLLOW_UP_TASK,
    FOLLOW_UP_TASK,
    advance,
    allowed_actions,
    answer_signals,
    apply_decision,
    claim_follow_up,
    clarification_fallback,
    contradicted_claim,
    section_budget_seconds,
    time_expired_decision,
    validate_decision,
)
from .errors import MODEL_AWAY, CoreError
from .language import too_long_to_hear
from .llm import external
from .plan import PLAN_TASK, plan_view
from .privacy import Redactor
from .prompt_guard import blocked_user_message
from .prompting import ensure_budget
from .sessions import elapsed
from .stories import next_story_step
from .telemetry import record_event, span
from .verification import verify_claim

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GuardBlockResult:
    blocked: bool
    reason: str
    message: str
    malicious_score: float | None = None
    threshold: float | None = None
    model_id: str | None = None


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


class TurnLoop:
    """Runs one candidate message through the agent graph and applies the resulting decision."""

    def __init__(self, settings, dependencies, state, answer, ctx, budget, *, user_turn: Turn | None = None):
        self.settings, self.d = settings, dependencies
        self.state, self.answer, self.ctx, self.budget = state, answer, ctx, budget
        self.behavioral = state.config.kind == 'behavioral'
        self.user_turn = user_turn
        self.redactor = Redactor(self.d.privacy)
        self.holder: dict = {}
        self.cfg = getattr(self.settings, 'compactor', CompactorSettings())
        self.context = self.d.context or FullHistoryContext(keep_last_n_turns=self.cfg.keep_last_n_turns)
        self.trace = getattr(self.d, 'trace', None)
        self.appended = False
        self.bank_question_ids: set[str] = set()  # Found this turn; a new question may be based on them.
        self.check: asyncio.Task | None = None  # The separate reading of the answer, until it is used.
        self.latest_user = user_turn or (
            state.transcript[-1] if state.transcript and state.transcript[-1].role == 'user' else None)
        self.tools = build_interview_tools(state, self.d, self.latest_user, answer)
        self.max_steps = max(1, int(getattr(self.settings, 'max_agent_steps', 4)))
        self.max_context_tokens = max(1000, self.settings.input_tokens - self.settings.output_reserve)

    async def run(self) -> GuardBlockResult | None:
        graph = StateGraph(InterviewPayload)
        graph.add_node('guard', self.traced('guard', self.guard_node))
        graph.add_node('read_story', self.traced('read_story', self.story_node))
        graph.add_node('compact_context', self.traced('compact_context', self.compact_node))
        graph.add_node('agent_reason', self.traced('agent_reason', self.agent_reason))
        graph.add_node('agent_tools', self.traced('agent_tools', self.agent_tools))
        graph.add_node('fallback_decide', self.traced('fallback_decide', self.fallback_decide))
        graph.add_node('finalize', self.traced('finalize', self.finalize_node))

        graph.add_edge(START, 'guard')
        graph.add_conditional_edges(
            'guard',
            lambda p: p['next_route'],
            {'blocked': END, 'finalize': 'finalize', 'compact_context': 'compact_context', 'read_story': 'read_story'},
        )
        graph.add_edge('read_story', 'finalize')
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

        try:
            await graph.compile().ainvoke(
                {'decision': None, 'steps': 0, 'tools_used': []},
                config={'recursion_limit': max(25, self.max_steps * 4 + 10)},
            )
        finally:
            if self.check:
                self.check.cancel()
        if self.holder.get('blocked') is not None:
            return self.holder['blocked']
        decision = self.holder['decision']
        latest = self.state.transcript[-1] if self.state.transcript and self.state.transcript[-1].role == 'user' else None
        if self.behavioral and latest:
            latest.kind = self.holder.get('answer_kind', latest.kind)
        elif latest and is_clarification_request(self.answer):
            # The candidate asked about the question; that message is not an answer to grade.
            latest.kind = 'clarification_request'
        elif latest and self.holder.get('answer_kind') in ('skip', 'dont_know'):
            latest.kind = self.holder['answer_kind']
        self.record_assessment(latest)
        apply_decision(self.state, decision, self.d.clock.now())
        return None

    async def record_submitted_assessment(self, submit: dict) -> None:
        """The plan is checked against the belief sent with it, not the one from the previous answer."""
        try:
            raw = await self.redactor.structure((submit.get('args') or {}).get('assessment') or {})
            assessment = AnswerAssessment.model_validate(raw)
        except ValidationError:
            return  # submit_decision reports the invalid arguments itself.
        self.state.assessments[self.state.current_question.competency_id] = assessment

    def record_assessment(self, latest: Turn | None) -> None:
        """Remember what this answer showed about the competency, before moving to the next question."""
        assessment = self.holder.get('assessment')
        if latest is not None and latest.kind == 'dont_know':
            assessment = AnswerAssessment(level='weak', confidence='medium',
                                          evidence='Said they do not know the answer.')
        if assessment is not None and latest is not None and latest.kind in ('answer', 'dont_know'):
            self.state.assessments[self.state.current_question.competency_id] = assessment

    def append_user_turn(self) -> None:
        if self.user_turn is not None and not self.appended:
            self.state.transcript.append(self.user_turn)
            self.appended = True

    async def build_messages(self, *, essential=False, reuse_chunks=False):
        snapshot = self.state.model_copy(deep=True)
        if essential:
            operation = FullHistoryContext(keep_last_n_turns=self.cfg.keep_last_n_turns).build(
                snapshot, self.ctx, self.budget, include_chunks=False,
            )
        elif reuse_chunks:
            operation = FullHistoryContext(keep_last_n_turns=self.cfg.keep_last_n_turns).build(
                snapshot, self.ctx, self.budget, include_chunks=True,
            )
        elif 'keep_last_n_turns' in inspect.signature(self.context.build).parameters:
            operation = self.context.build(snapshot, self.ctx, self.budget, keep_last_n_turns=self.cfg.keep_last_n_turns)
        else:
            operation = self.context.build(snapshot, self.ctx, self.budget)
        retrieving = (not essential and not reuse_chunks and self.d.context is not None
                      and not profile_documents(self.state))
        async with span('tool_call' if retrieving else 'step',
                        'retrieve_context' if retrieving else 'build_context'):
            messages = await external(operation, self.budget)
        for message in messages:
            if isinstance(message.content, str):
                message.content = await self.d.privacy.redact_text(message.content)
        return messages

    async def fit_messages(self, messages, schema, *instructions):
        candidate = [*messages, *instructions]
        try:
            await ensure_budget(self.d.model, candidate, schema, self.settings, self.budget)
        except CoreError as exc:
            if exc.code != 'CONTEXT_BUDGET_EXCEEDED':
                raise
            candidate = [*(await self.build_messages(essential=True)), *instructions]
            await ensure_budget(self.d.model, candidate, schema, self.settings, self.budget)
        return candidate

    async def guard_node(self, payload):
        now = self.d.clock.now()
        spent = elapsed(self.state, now)
        signals = answer_signals(self.answer, question_text=self.state.current_question.text if self.state.current_question else '')
        self.holder['signals'] = signals

        async def emit_guard(flag_name=None, *, blocked=False, extra_details: dict | None = None):
            details = {
                "question_id": self.state.current_question.question_id,
                "question": await self.d.privacy.redact_text(self.state.current_question.text),
                "answer": await self.d.privacy.redact_text(self.answer),
                "flag": flag_name,
                "blocked": blocked,
                "signals": signals,
                "remaining_seconds": max(0, int(self.state.config.duration_min * 60 - spent)),
                "section_remaining_seconds": max(
                    0, int(section_budget_seconds(self.state) - (spent - self.state.section_started_seconds))
                ),
            }
            if extra_details:
                details.update(extra_details)
            await record_event(
                "step",
                "guard",
                session_id=self.ctx.session_id,
                run_id=self.ctx.run_id,
                details=details,
                sink=self.trace,
            )

        if spent >= self.state.config.duration_min * 60:
            self.append_user_turn()
            await emit_guard('time_expired')
            self.holder['decision'] = time_expired_decision(self.state)
            return {'decision': self.holder['decision'], 'guard_route': 'time_expired', 'next_route': 'finalize'}
        if spent - self.state.section_started_seconds >= section_budget_seconds(self.state):
            self.append_user_turn()
            await emit_guard('section_time_expired')
            self.holder['decision'] = advance(self.state, section=True)
            return {'decision': self.holder['decision'], 'guard_route': 'section_time_expired', 'next_route': 'finalize'}

        if not self.answer.strip():
            msg = blocked_user_message('empty_answer', self.state.config.language)
            detected_at = datetime.now(UTC).isoformat()
            await emit_guard(
                'empty_answer',
                blocked=True,
                extra_details={
                    'reason': 'empty_answer',
                    'user_id': self.ctx.owner_id,
                    'session_id': self.ctx.session_id,
                    'detected_at': detected_at,
                    'blocked_text': '',
                },
            )
            self.holder['blocked'] = GuardBlockResult(blocked=True, reason='empty_answer', message=msg)
            return {'decision': None, 'blocked': True, 'next_route': 'blocked'}

        prompt_guard = getattr(self.d, 'prompt_guard', None)
        if prompt_guard is not None:
            verdict = await prompt_guard.check(self.answer)
            score_val = round(float(verdict.malicious_score), 4)
            if verdict.blocked:
                redacted_answer = await self.d.privacy.redact_text(self.answer)
                detected_at = datetime.now(UTC).isoformat()
                reason = verdict.reason or 'prompt_injection'
                msg = blocked_user_message(reason, self.state.config.language)
                logger.warning(
                    'Prompt injection blocked',
                    extra={
                        'session_id': self.ctx.session_id,
                        'user_id': self.ctx.owner_id,
                        'question_id': self.state.current_question.question_id,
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
                        'user_id': self.ctx.owner_id,
                        'session_id': self.ctx.session_id,
                        'detected_at': detected_at,
                        'blocked_text': redacted_answer,
                        'answer': redacted_answer,
                    },
                )
                self.holder['blocked'] = GuardBlockResult(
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
                    'user_id': self.ctx.owner_id,
                    'session_id': self.ctx.session_id,
                    'detected_at': datetime.now(UTC).isoformat(),
                },
            )
        else:
            await emit_guard(None, blocked=False)

        self.append_user_turn()
        # A candidate without a story for this question is asked for a similar one first.
        if is_skip_answer(self.answer) if self.behavioral else ends_question(self.answer):
            kind = answer_kind(self.answer)
            self.holder['answer_kind'] = kind
            self.holder['decision'] = advance(self.state)
            return {'decision': self.holder['decision'], 'guard_route': kind, 'next_route': 'finalize'}
        return {'decision': None, 'next_route': 'read_story' if self.behavioral else 'compact_context'}

    async def story_node(self, payload):
        if not self.d.model:
            raise CoreError('MODEL_UNAVAILABLE', status=503, retryable=True)
        decision, kind = await next_story_step(self.state, self.answer, self.ctx, self.settings, self.budget, self.d)
        self.holder['decision'], self.holder['answer_kind'] = decision, kind
        return {'decision': decision}

    async def compact_node(self, payload):
        if not self.d.model:
            raise CoreError('MODEL_UNAVAILABLE', status=503, retryable=True)

        user_turns = [t for t in self.state.transcript if t.role == 'user']
        current_turn = len(user_turns)
        cfg = getattr(self.settings, 'compactor', CompactorSettings())

        safe_budget = min(cfg.context_budget, max(1000, self.settings.input_tokens - self.settings.output_reserve))
        full_messages = await self.build_messages()
        tokens = count_tokens(full_messages)
        self.state.current_context_tokens = tokens

        curr_comp = self.state.current_question.competency_id if self.state.current_question else None
        prev_comp = self.state.previous_competency_id

        if 0 < self.state.last_compacted_turn <= len(user_turns):
            last_compacted_id = user_turns[self.state.last_compacted_turn - 1].turn_id
            cut_idx = next(
                (i + 1 for i, t in enumerate(self.state.transcript) if t.turn_id == last_compacted_id),
                0,
            )
            uncompacted_transcript = self.state.transcript[cut_idx:]
        else:
            uncompacted_transcript = self.state.transcript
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
            last_compacted_turn=self.state.last_compacted_turn,
            bloat_messages=uncompacted_messages,
            current_competency_id=curr_comp,
            previous_competency_id=prev_comp,
            settings=cfg,
        ):
            chat_messages: list[BaseMessage] = [
                HumanMessage(content=t.text) if t.role == 'user' else AIMessage(content=t.text)
                for t in self.state.transcript
            ]
            now = self.d.clock.now()
            current_qid = self.state.current_question.question_id if self.state.current_question else None
            prior_completed = [
                t.question_id for t in self.state.transcript
                if t.question_id and t.question_id != current_qid
            ]
            hard_state = {
                'goal': f"Technical Interview: {self.state.config.role} ({self.state.config.level})",
                'completed_questions': prior_completed,
                'do_not_repeat': (self.state.checkpoint.do_not_repeat if self.state.checkpoint else []) + prior_completed,
                'turn_counter': current_turn,
                'time_left_s': max(0, int(self.state.config.duration_min * 60 - elapsed(self.state, now))),
                'language': self.state.config.language,
                'current_question_id': current_qid,
                'current_competency_id': curr_comp,
                'follow_ups_used': self.state.followup_count,
                'pending_risks': [{'type': w, 'turn_id': current_turn} for w in self.state.warnings],
            }
            async with span('step', 'compaction'):
                new_cp = await generate_compaction_checkpoint(
                    model=self.d.model,
                    messages_to_compact=uncompacted_messages or chat_messages,
                    previous_checkpoint=self.state.checkpoint,
                    hard_state=hard_state,
                    settings=cfg,
                    budget=self.budget,
                )
            self.state.checkpoint = new_cp
            self.state.last_compacted_turn = current_turn
            full_messages = await self.build_messages(reuse_chunks=True)
            self.state.current_context_tokens = count_tokens(full_messages)
            compacted = True

        self.state.previous_competency_id = curr_comp
        await record_event(
            "step",
            "compact_context",
            session_id=self.ctx.session_id,
            run_id=self.ctx.run_id,
            details={
                "compacted": compacted,
                "checkpoint_version": self.state.checkpoint.meta.version if self.state.checkpoint and self.state.checkpoint.meta else 0,
                "context_tokens": self.state.current_context_tokens,
            },
            sink=self.trace,
        )
        return {'messages': full_messages}

    async def run_claim_check(self, claim_text: str, query_text: str) -> None:
        if self.latest_user is None:
            return
        if any(c.turn_id == self.latest_user.turn_id and c.claim == claim_text for c in self.state.claim_checks):
            return
        try:
            check = await verify_claim(
                ClaimRequest(claim=claim_text, turn_id=self.latest_user.turn_id, query=query_text),
                self.state, self.ctx, self.budget, self.settings, self.d,
            )
            self.state.claim_checks.append(check)
        except CoreError as err:
            if err.code not in (*MODEL_AWAY, 'INVALID_CLAIM', 'INVALID_CLAIM_EVIDENCE', 'CONTEXT_BUDGET_EXCEEDED',
                                'TOOL_BUDGET_EXCEEDED', 'MODEL_BUDGET_EXCEEDED'):
                raise

    async def ensure_turn_claim_checked(self) -> None:
        if self.latest_user is None or is_clarification_request(self.answer):
            return
        if any(c.turn_id == self.latest_user.turn_id for c in self.state.claim_checks):
            return
        claim = find_self_claim(self.latest_user.text)
        if (claim and self.budget.tools < self.budget.max_tools
                and self.budget.requests + 2 <= self.budget.max_requests and self.budget.remaining > 8):
            await self.run_claim_check(claim, claim[:300])

    async def build_decision_instructions(self):
        actions = allowed_actions(self.state, self.answer)
        asks_clarification = 'clarify' in actions and is_clarification_request(self.answer)
        # A background claim the CV contradicts is asked about before moving on.
        contradicted = None if asks_clarification or 'follow_up' not in actions else contradicted_claim(self.state)
        instructions = [
            HumanMessage(content='Allowed actions: ' + ', '.join(sorted(actions))),
            HumanMessage(content=ANSWER_KIND_TASK),
        ]
        if not asks_clarification:
            remaining = self.state.config.duration_min * 60 - elapsed(self.state, self.d.clock.now())
            instructions.append(HumanMessage(content=await self.d.privacy.redact_text(
                'Interview plan: ' + json.dumps(plan_view(self.state, remaining), ensure_ascii=False))))
            vietnamese = self.state.config.language == 'vi'
            instructions.append(HumanMessage(content=PLAN_TASK.format(
                language='Vietnamese' if vietnamese else 'English', you='bạn' if vietnamese else 'you')))
        if 'too_short' in self.holder.get('signals', ()) and 'follow_up' in actions:
            instructions.append(HumanMessage(content=(
                'The latest candidate answer is brief (too_short). Unless it already explains the core '
                'mechanism and reasoning clearly for the target level, prefer follow_up on a verbatim '
                'referenced_answer_span to probe how it works, concrete steps, or trade-offs. Only follow up '
                'when the message attempts to answer the question; if the candidate is asking about or '
                'commenting on the question itself, choose clarify instead.'
            )))
        if 'off_topic' in self.holder.get('signals', ()):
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
        if 'follow_up' in actions and not asks_clarification and not contradicted:
            instructions.append(HumanMessage(content=FOLLOW_UP_TASK))
        if contradicted:
            instructions.append(HumanMessage(content=await self.d.privacy.redact_text(
                CLAIM_FOLLOW_UP_TASK.format(claim=contradicted.claim))))
        return actions, asks_clarification, contradicted, instructions

    def deterministic_fallback_decision(self):
        actions = allowed_actions(self.state, self.answer)
        asks_clarification = 'clarify' in actions and is_clarification_request(self.answer)
        contradicted = None if asks_clarification or 'follow_up' not in actions else contradicted_claim(self.state)
        self.holder['answer_kind'] = answer_kind(self.answer)
        return (
            clarification_fallback(self.state) if asks_clarification else
            (contradicted and self.holder['answer_kind'] == 'answer'
             and claim_follow_up(self.state, self.answer, contradicted.claim))
            or advance(self.state)
        )

    async def finalize_decision(self, raw_decision: TurnDecision, *, allow_claim_safety_net: bool) -> TurnDecision:
        actions = allowed_actions(self.state, self.answer)
        asks_clarification = 'clarify' in actions and is_clarification_request(self.answer)
        if allow_claim_safety_net and not asks_clarification:
            await self.ensure_turn_claim_checked()
        contradicted = None if asks_clarification or 'follow_up' not in actions else contradicted_claim(self.state)
        decision = TurnDecision.model_validate(await self.redactor.structure(raw_decision.model_dump()))
        self.holder['answer_kind'] = kind = answer_kind(self.answer, decision.answer_kind)
        # Kept on the session, not on the decision that clients can see.
        self.holder['assessment'], decision.assessment = decision.assessment, None
        try:
            if decision.action not in actions:
                final = advance(self.state)
            else:
                final = validate_decision(decision, self.state, self.answer)
        except CoreError as exc:
            if exc.code not in {
                'INVALID_DECISION_SPAN', 'INVALID_DECISION_SOURCE',
                'INVALID_DECISION_LANGUAGE', 'INVALID_DECISION_REPEAT',
            }:
                raise
            # Keep the accepted answer if a follow-up lacks valid grounding or repeats a prior prompt.
            final = advance(self.state)
        if asks_clarification and final.action != 'clarify':
            # Never move on (and grade the question) while the candidate is still asking what it means.
            final = clarification_fallback(self.state)
        elif kind != 'answer' and final.action in ('follow_up', 'clarify'):
            # Nothing to probe in a skip or an "I don't know".
            final = advance(self.state)
        elif contradicted and kind == 'answer' and final.action not in ('follow_up', 'clarify'):
            final = claim_follow_up(self.state, self.answer, contradicted.claim) or final
        self.holder['decision'] = final
        return final

    async def decision_details(self, final: TurnDecision, payload=None) -> dict:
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

    def traced(self, name, node):
        async def run(payload):
            async with span('step', name):
                return await node(payload)
        return run

    async def agent_reason(self, payload):
        steps = payload.get('steps', 0)
        loop_messages = list(payload.get('loop_messages') or [])
        if not hasattr(self.d.model, 'invoke_tools'):
            await record_event(
                "step", "agent_reason", session_id=self.ctx.session_id, run_id=self.ctx.run_id,
                details={'step': steps, 'route': 'fallback_decide', 'reason': 'no_tool_binding'}, sink=self.trace,
            )
            return {'loop_messages': loop_messages, 'steps': steps, 'next_route': 'fallback_decide'}
        if not loop_messages:
            _, _, _, instructions = await self.build_decision_instructions()
            loop_messages = await self.fit_messages(payload['messages'], TurnDecision, *instructions)
        if (steps >= self.max_steps or self.budget.requests >= self.budget.max_requests - 1
                or self.budget.remaining < 8 or count_tokens(loop_messages) >= self.max_context_tokens):
            await record_event(
                "step", "agent_reason", session_id=self.ctx.session_id, run_id=self.ctx.run_id,
                details={'step': steps, 'route': 'fallback_decide', 'reason': 'loop_bound'}, sink=self.trace,
            )
            if steps >= self.max_steps or self.budget.requests >= self.budget.max_requests - 1:
                await record_event(
                    "step", "budget_guardrail_triggered", session_id=self.ctx.session_id, run_id=self.ctx.run_id,
                    details={
                        'steps': steps, 'max_steps': self.max_steps,
                        'requests': self.budget.requests, 'max_requests': self.budget.max_requests,
                    },
                    sink=self.trace,
                )
            return {'loop_messages': loop_messages, 'steps': steps, 'next_route': 'fallback_decide'}

        if steps == 0 and self.state.followup_count == 0 and 'follow_up' in allowed_actions(self.state, self.answer):
            self.check = asyncio.create_task(
                doubtful_words(self.state, self.answer, self.ctx, self.settings, self.d))
        try:
            ai_msg = await external(self.d.model.invoke_tools(loop_messages, self.tools, self.budget), self.budget)
        except CoreError as exc:
            if exc.code not in MODEL_AWAY:
                raise
            # The interview does not stop at a busy model: it goes on as planned, and the answer is graded
            # with the others.
            await record_event("error", "agent_reason", session_id=self.ctx.session_id, run_id=self.ctx.run_id,
                               status="error", error=exc.code, sink=self.trace)
            self.holder['decision'] = self.deterministic_fallback_decision()
            return {'loop_messages': loop_messages, 'steps': steps, 'next_route': 'finalize'}
        loop_messages = [*loop_messages, ai_msg]
        steps += 1
        tool_calls = list(getattr(ai_msg, 'tool_calls', None) or [])

        if not tool_calls:
            await record_event(
                "step", "agent_reason", session_id=self.ctx.session_id, run_id=self.ctx.run_id,
                details={'step': steps, 'route': 'fallback_decide', 'reason': 'no_tool_calls'}, sink=self.trace,
            )
            return {'loop_messages': loop_messages, 'steps': steps, 'next_route': 'fallback_decide'}

        tools_used = list(payload.get('tools_used') or [])
        names = [tc.get('name', '') for tc in tool_calls]
        if names.count(SUBMIT_DECISION_TOOL) == 1 and len(names) > 1 and self.budget.tools < self.budget.max_tools and (
                set(names) == {SUBMIT_DECISION_TOOL, REVISE_PLAN_TOOL}):
            # Changing the plan needs no reading of results: run it now and take the decision from
            # the same response, which saves the candidate one model call of waiting.
            submit = next(tc for tc in tool_calls if tc.get('name') == SUBMIT_DECISION_TOOL)
            revisions = [tc for tc in tool_calls if tc is not submit]
            await self.record_submitted_assessment(submit)
            before = len(self.state.plan_changes)
            for tc in revisions:
                loop_messages.append(await self.run_tool(tc))
                tools_used.append(REVISE_PLAN_TOOL)
            wanted_new = any((tc.get('args') or {}).get('add_question') for tc in revisions)
            if len(self.state.plan_changes) > before or not wanted_new:
                # A refused drop or move changes nothing about this turn: the plan simply stays as it was.
                tool_calls = [submit]
            else:
                loop_messages.append(self.deferred_submit(submit))
                await record_event(
                    "step", "agent_reason", session_id=self.ctx.session_id, run_id=self.ctx.run_id,
                    details={'step': steps, 'route': 'agent_reason', 'tool_calls': names}, sink=self.trace,
                )
                return {'loop_messages': loop_messages, 'steps': steps, 'tools_used': tools_used,
                        'next_route': 'agent_reason'}

        if len(tool_calls) == 1 and tool_calls[0].get('name') == SUBMIT_DECISION_TOOL:
            tc_id = tool_calls[0].get('id') or str(uuid4())
            tc_args = tool_calls[0].get('args') or {}
            can_retry = steps < self.max_steps and self.budget.requests < self.budget.max_requests - 1 and self.budget.remaining >= 8
            raw_decision = doubtful = sent_back = None
            try:
                raw_decision = TurnDecision.model_validate(tc_args)
                redacted_copy = TurnDecision.model_validate(await self.redactor.structure(raw_decision.model_dump()))
                actions = allowed_actions(self.state, self.answer)
                moves_on = {'next_question', 'next_section', *(['end'] if REVISE_PLAN_TOOL in tools_used else [])}
                if redacted_copy.action in moves_on - actions:
                    # The scenario (or the plan just revised) decides which way forward is valid; the
                    # intent is still "move on".
                    raw_decision = advance(self.state).model_copy(update={
                        'reason': raw_decision.reason, 'assessment': raw_decision.assessment,
                        'answer_kind': raw_decision.answer_kind})
                    redacted_copy = raw_decision.model_copy(deep=True)
                if redacted_copy.action not in actions:
                    raise CoreError('INVALID_DECISION')
                validate_decision(redacted_copy, self.state, self.answer)
                if (redacted_copy.action == 'follow_up' and can_retry and not self.holder.get('shortened')
                        and too_long_to_hear(redacted_copy.utterance)):
                    self.holder['shortened'] = True  # Once: a long question is still better than none.
                    raise CoreError('FOLLOW_UP_TOO_LONG')
                if (self.check and can_retry and 'follow_up' in actions and redacted_copy.action != 'clarify'
                        and answer_kind(self.answer, redacted_copy.answer_kind) == 'answer'):
                    check, self.check = self.check, None  # Once: then the interviewer's decision stands.
                    doubtful = await result_of(check)
                    if redacted_copy.action == 'follow_up':
                        # Its own question is fine unless it leaves a false statement for something else.
                        false = [doubt for doubt in doubtful if doubt.false]
                        span = redacted_copy.referenced_answer_span
                        if contradicted_claim(self.state) or any(
                                asks_about(span, doubt.words, self.answer) for doubt in false):
                            false = []
                        doubtful = false
                    if doubtful:
                        raise CoreError('ANSWER_NOT_SETTLED')
            except (ValidationError, CoreError) as exc:
                err_code = exc.code if isinstance(exc, CoreError) else 'INVALID_DECISION_SCHEMA'
                detail = str(exc)[:300]
                if err_code == 'ANSWER_NOT_SETTLED':
                    detail = (f'These words of the answer look wrong or unproven: "{doubtful[0].words[:300]}". '
                              'Call submit_decision again with action follow_up and these words as '
                              'referenced_answer_span, and ask about them neutrally. Move on only if you are sure '
                              'they are fine.')
                if err_code not in {
                    'INVALID_DECISION_SCHEMA', 'INVALID_DECISION', 'INVALID_DECISION_SPAN',
                    'INVALID_DECISION_SOURCE', 'INVALID_DECISION_LANGUAGE', 'INVALID_DECISION_REPEAT',
                    'FOLLOW_UP_TOO_LONG', 'ANSWER_NOT_SETTLED',
                }:
                    raise
                if can_retry:
                    loop_messages.append(ToolMessage(
                        tool_call_id=tc_id,
                        content=json.dumps({
                            'error': err_code,
                            'detail': detail,
                            'allowed_actions': sorted(allowed_actions(self.state, self.answer)),
                        }, ensure_ascii=False),
                    ))
                    route, sent_back = 'agent_reason', err_code
                elif raw_decision is not None:
                    self.holder['raw_decision'] = raw_decision
                    route = 'finalize'
                else:
                    route = 'fallback_decide'
            else:
                self.holder['raw_decision'] = raw_decision
                route = 'finalize'
            await record_event(
                "step", "agent_reason", session_id=self.ctx.session_id, run_id=self.ctx.run_id,
                details={'step': steps, 'route': route, 'tool_calls': names,
                         **({'sent_back': sent_back} if sent_back else {})}, sink=self.trace,
            )
            return {'loop_messages': loop_messages, 'steps': steps, 'tools_used': tools_used, 'next_route': route}

        if self.budget.tools >= self.budget.max_tools:
            await record_event(
                "step", "agent_reason", session_id=self.ctx.session_id, run_id=self.ctx.run_id,
                details={'step': steps, 'route': 'fallback_decide', 'reason': 'tool_budget_exhausted'}, sink=self.trace,
            )
            return {'loop_messages': loop_messages, 'steps': steps, 'next_route': 'fallback_decide'}

        await record_event(
            "step", "agent_reason", session_id=self.ctx.session_id, run_id=self.ctx.run_id,
            details={'step': steps, 'route': 'agent_tools', 'tool_calls': names}, sink=self.trace,
        )
        return {
            'loop_messages': loop_messages,
            'steps': steps,
            'pending_tool_calls': tool_calls,
            'next_route': 'agent_tools',
        }

    async def run_tool(self, call: dict) -> ToolMessage:
        content = await execute_action_tool(
            call.get('name', ''), call.get('args') or {}, state=self.state, ctx=self.ctx, budget=self.budget,
            settings=self.settings, dependencies=self.d, latest_user_turn=self.latest_user,
            answer=self.answer, trace=self.trace, bank_question_ids=self.bank_question_ids,
        )
        return ToolMessage(tool_call_id=call.get('id') or str(uuid4()), content=content)

    @staticmethod
    def deferred_submit(call: dict) -> ToolMessage:
        return ToolMessage(
            tool_call_id=call.get('id') or str(uuid4()),
            content='{"error": "DEFER_SUBMIT_DECISION", "message": "Read tool outputs first, then call submit_decision."}',
        )

    async def agent_tools(self, payload):
        loop_messages = list(payload['loop_messages'])
        tools_used = list(payload.get('tools_used') or [])
        hit_budget = False
        for tc in payload.get('pending_tool_calls') or []:
            if tc.get('name') == SUBMIT_DECISION_TOOL:
                loop_messages.append(self.deferred_submit(tc))
                continue
            try:
                message = await self.run_tool(tc)
            except CoreError as exc:
                if exc.code in (*MODEL_AWAY, 'TOOL_BUDGET_EXCEEDED', 'MODEL_BUDGET_EXCEEDED'):
                    hit_budget = True
                    break
                raise
            tools_used.append(tc.get('name', ''))
            loop_messages.append(message)

        await record_event(
            "step", "agent_tools", session_id=self.ctx.session_id, run_id=self.ctx.run_id,
            details={'tools': tools_used, 'budget_exhausted': hit_budget}, sink=self.trace,
        )
        return {
            'loop_messages': loop_messages,
            'tools_used': tools_used,
            'pending_tool_calls': [],
            'next_route': 'fallback_decide' if hit_budget else 'agent_reason',
        }

    async def fallback_decide(self, payload):
        await record_event("step", "fallback_decide", session_id=self.ctx.session_id, run_id=self.ctx.run_id, sink=self.trace)
        if self.budget.requests < self.budget.max_requests and self.budget.remaining > 3:
            await self.ensure_turn_claim_checked()
            _, _, _, instructions = await self.build_decision_instructions()
            try:
                messages = await self.fit_messages(payload['messages'], TurnDecision, *instructions)
                self.holder['raw_decision'] = await external(self.d.model.structured(messages, TurnDecision, self.budget), self.budget)
                return {}
            except CoreError as exc:
                if exc.code not in (*MODEL_AWAY, 'INVALID_MODEL_OUTPUT', 'MODEL_BUDGET_EXCEEDED',
                                    'TOOL_BUDGET_EXCEEDED', 'CONTEXT_BUDGET_EXCEEDED'):
                    raise
                await record_event("error", "decide_fallback", session_id=self.ctx.session_id, run_id=self.ctx.run_id,
                                   status="error", error=exc.code, sink=self.trace)
        self.holder['raw_decision'] = self.deterministic_fallback_decision()
        return {}

    async def finalize_node(self, payload):
        if self.holder.get('decision') is not None:
            final = self.holder['decision']
        else:
            final = await self.finalize_decision(self.holder['raw_decision'], allow_claim_safety_net=True)
        # Include model latency in the final time-limit and section-budget checks so trace matches applied state.
        now = self.d.clock.now()
        spent = elapsed(self.state, now)
        if spent >= self.state.config.duration_min * 60 and final.action != 'end':
            final = time_expired_decision(self.state)
        elif final.action != 'end' and spent - self.state.section_started_seconds >= section_budget_seconds(self.state):
            final = advance(self.state, section=True)
        self.holder['decision'] = final
        await record_event(
            "step", "finalize", session_id=self.ctx.session_id, run_id=self.ctx.run_id,
            details=await self.decision_details(final, payload), sink=self.trace,
        )
        return {'decision': final}
