"""One candidate turn: guard, context, the agent's tool loop, and the final decision."""

import asyncio
import json
from contextlib import nullcontext
from dataclasses import dataclass
from typing import TypedDict
from uuid import uuid4

from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from .agent_tools import (
    REVISE_PLAN_TOOL,
    SUBMIT_DECISION_TOOL,
    build_interview_tools,
    execute_action_tool,
)
from .answer_check import Doubt, asks_about, doubtful_words, keep_doubts, result_of
from .answers import (
    answer_kind,
    answers_question,
    ends_question,
    is_clarification_request,
    is_skip_answer,
)
from .context import FullHistoryContext, profile_documents
from .contracts import AnswerAssessment, Turn, TurnDecision
from .decisions import (
    ANSWER_KIND_TASK,
    FOLLOW_UP_TASK,
    advance,
    allowed_actions,
    answer_signals,
    apply_decision,
    clarification_fallback,
    section_budget_seconds,
    time_expired_decision,
    validate_decision,
)
from .design import next_design_step
from .errors import MODEL_AWAY, CoreError
from .language import too_long_to_hear
from .llm import external, misfit
from .plan import PLAN_TASK, plan_view
from .privacy import Redactor
from .prompt_guard import blocked_user_message
from .prompting import ensure_budget
from .sessions import elapsed
from .stories import next_story_step
from .telemetry import span

# How long a decision that was sent back may take to come again; then the first one stands.
SECOND_LOOK_S = 8


@dataclass(frozen=True)
class GuardBlockResult:
    """An answer that was refused: ``message`` is for the candidate, the rest for the monitoring page."""
    reason: str
    message: str
    text: str = ''
    score: float | None = None
    threshold: float | None = None


class InterviewPayload(TypedDict, total=False):
    decision: TurnDecision | None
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
        # The other kinds of interview taken in turns lead the candidate themselves; no agent is involved.
        self.guided = {'behavioral': next_story_step, 'system_design': next_design_step}.get(state.config.kind)
        self.user_turn = user_turn
        self.redactor = Redactor(self.d.privacy)
        self.holder: dict = {}
        self.context = self.d.context or FullHistoryContext()
        self.appended = False
        self.bank_question_ids: set[str] = set()  # Found this turn; a new question may be based on them.
        self.check: asyncio.Task | None = None  # The separate reading of the answer, until it is used.
        self.doubts: list[Doubt] = []  # What it found.
        self.latest_user = user_turn or (
            state.transcript[-1] if state.transcript and state.transcript[-1].role == 'user' else None)
        self.tools = build_interview_tools(state, self.d, self.latest_user, answer)
        self.max_steps = max(1, int(getattr(self.settings, 'max_agent_steps', 4)))

    async def run(self) -> GuardBlockResult | None:
        """The guard reads the answer while the interviewer does. What the interviewer did counts only when the
        guard lets the answer through; otherwise the interview stays as it was before the answer."""
        before = self.state.model_copy(deep=True)
        self.holder['decision'] = self.out_of_time()
        guard, work = asyncio.create_task(self.guard()), asyncio.create_task(self.decide())
        try:
            refused = await guard
            if refused is None:
                await work
        finally:
            guard.cancel()
            work.cancel()
            await asyncio.gather(guard, work, return_exceptions=True)
        if refused is not None:
            for name in type(self.state).model_fields:
                setattr(self.state, name, getattr(before, name))
            return refused
        decision = self.holder['decision']
        latest = self.state.transcript[-1] if self.state.transcript and self.state.transcript[-1].role == 'user' else None
        if self.guided and latest:
            latest.kind = self.holder.get('answer_kind', latest.kind)
        elif latest and is_clarification_request(self.answer):
            # The candidate asked about the question; that message is not an answer to grade.
            latest.kind = 'clarification_request'
        elif latest and self.holder.get('answer_kind') in ('skip', 'dont_know'):
            latest.kind = self.holder['answer_kind']
        self.record_assessment(latest)
        if latest and answers_question(latest):
            keep_doubts(self.state, latest, self.doubts)
        apply_decision(self.state, decision, self.d.clock.now())
        return None

    async def decide(self) -> None:
        """Read the answer and choose what to say next."""
        graph = StateGraph(InterviewPayload)
        reads = 'read_story' if self.state.config.kind == 'behavioral' else 'read_design'
        graph.add_node('read_answer', self.traced(reads, self.guided_node))
        graph.add_node('build_context', self.traced('build_context', self.context_node))
        graph.add_node('agent_reason', self.traced('agent_reason', self.agent_reason))
        graph.add_node('agent_tools', self.traced('agent_tools', self.agent_tools))
        graph.add_node('fallback_decide', self.traced('fallback_decide', self.fallback_decide))
        graph.add_node('finalize', self.traced('finalize', self.finalize_node))

        graph.add_conditional_edges(
            START, self.first_step,
            {'finalize': 'finalize', 'build_context': 'build_context', 'read_answer': 'read_answer'},
        )
        graph.add_edge('read_answer', 'finalize')
        graph.add_edge('build_context', 'agent_reason')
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
            if self.check and self.state.followup_count:
                self.doubts = await result_of(self.check, follow_up=True)
        finally:
            if self.check:
                if self.check.done():
                    self.doubts = self.check.result()
                self.check.cancel()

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

    async def build_messages(self, *, essential=False):
        """The prompt of this turn. ``essential``: only what was said about the current question."""
        snapshot = self.state.model_copy(deep=True)
        if essential:
            operation = FullHistoryContext().build(snapshot, self.ctx, self.budget, include_chunks=False)
        else:
            operation = self.context.build(snapshot, self.ctx, self.budget)
        retrieving = not essential and self.d.context is not None and not profile_documents(self.state)
        async with span('tool_call', 'retrieve_context') if retrieving else nullcontext():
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

    def out_of_time(self) -> TurnDecision | None:
        spent = elapsed(self.state, self.d.clock.now())
        if spent >= self.state.config.duration_min * 60:
            return time_expired_decision(self.state)
        if spent - self.state.section_started_seconds >= section_budget_seconds(self.state):
            return advance(self.state, section=True)
        return None

    async def guard(self) -> GuardBlockResult | None:
        """Why this answer is refused, or None."""
        if self.holder['decision'] is not None:
            return None
        async with span('step', 'guard'):
            if not self.answer.strip():
                return self.block('empty_answer')
            prompt_guard = getattr(self.d, 'prompt_guard', None)
            if prompt_guard is not None and (verdict := await prompt_guard.check(self.answer)).blocked:
                return self.block(verdict.reason or 'prompt_injection', verdict)
        return None

    def first_step(self, payload) -> str:
        self.append_user_turn()
        if self.holder['decision'] is not None:
            return 'finalize'
        self.holder['signals'] = answer_signals(self.answer)
        # A candidate without a story for this question is asked for a similar one first. A system design interview
        # is a single question, so skipping only passes over the part being asked about.
        session = self.state.config.kind
        if session != 'system_design' and (is_skip_answer if session == 'behavioral' else ends_question)(self.answer):
            kind = answer_kind(self.answer)
            self.holder['answer_kind'] = kind
            self.holder['decision'] = advance(self.state)
            return 'finalize'
        return 'read_answer' if self.guided else 'build_context'

    def block(self, reason: str, verdict=None) -> GuardBlockResult:
        return GuardBlockResult(
            reason=reason, message=blocked_user_message(reason, self.state.config.language), text=self.answer,
            **({'score': verdict.malicious_score, 'threshold': verdict.threshold} if verdict else {}))

    async def guided_node(self, payload):
        if not self.d.model:
            raise CoreError('MODEL_UNAVAILABLE', status=503, retryable=True)
        decision, kind = await self.guided(self.state, self.answer, self.settings, self.budget, self.d)
        self.holder['decision'], self.holder['answer_kind'] = decision, kind
        return {'decision': decision}

    async def context_node(self, payload):
        if not self.d.model:
            raise CoreError('MODEL_UNAVAILABLE', status=503, retryable=True)
        return {'messages': await self.build_messages()}

    async def decision_instructions(self) -> list[HumanMessage]:
        actions = allowed_actions(self.state, self.answer)
        asks_clarification = 'clarify' in actions and is_clarification_request(self.answer)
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
        if asks_clarification:
            instructions.append(HumanMessage(content=(
                'The latest candidate message asks what the current question means instead of answering '
                'it. Choose clarify: restate the same question more concretely, resolve the ambiguity the '
                'candidate raised, and keep the same question_id and competency_id. Do not give hints '
                'toward the answer.')))
        if 'follow_up' in actions and not asks_clarification:
            instructions.append(HumanMessage(content=FOLLOW_UP_TASK))
        return instructions

    def deterministic_fallback_decision(self):
        self.holder['answer_kind'] = answer_kind(self.answer)
        if 'clarify' in allowed_actions(self.state, self.answer) and is_clarification_request(self.answer):
            return clarification_fallback(self.state)
        return advance(self.state)

    async def finalize_decision(self, raw_decision: TurnDecision) -> TurnDecision:
        actions = allowed_actions(self.state, self.answer)
        asks_clarification = 'clarify' in actions and is_clarification_request(self.answer)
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
                'INVALID_DECISION_SPAN', 'INVALID_DECISION_LANGUAGE', 'INVALID_DECISION_REPEAT',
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
        self.holder['decision'] = final
        return final

    def traced(self, name, node):
        async def run(payload):
            async with span('step', name) as self.step:
                result = await node(payload)
                if 'next_route' in result:
                    self.step.details['route'] = result['next_route']
                return result
        return run

    async def agent_reason(self, payload):
        steps = payload.get('steps', 0)
        loop_messages = list(payload.get('loop_messages') or [])
        if not hasattr(self.d.model, 'invoke_tools'):
            self.step.details['reason'] = 'no_tool_binding'
            return {'loop_messages': loop_messages, 'steps': steps, 'next_route': 'fallback_decide'}
        if not loop_messages:
            loop_messages = await self.fit_messages(
                payload['messages'], TurnDecision, *await self.decision_instructions())
        if (steps >= self.max_steps or self.budget.requests >= self.budget.max_requests - 1
                or self.budget.remaining < 8):
            self.step.details['reason'] = 'loop_bound'
            return {'loop_messages': loop_messages, 'steps': steps, 'next_route': 'fallback_decide'}

        if steps == 0 and not is_clarification_request(self.answer):
            self.check = asyncio.create_task(
                doubtful_words(self.state, self.answer, self.settings, self.d))
        first = self.holder.get('raw_decision')
        try:
            async with asyncio.timeout(SECOND_LOOK_S if first else None):
                ai_msg = await external(self.d.model.invoke_tools(loop_messages, self.tools, self.budget), self.budget)
        except (CoreError, TimeoutError) as exc:
            code = exc.code if isinstance(exc, CoreError) else 'DEADLINE_EXCEEDED'
            if code not in MODEL_AWAY:
                raise
            # The interview does not stop at a busy model: it goes on with the decision that was only sent back
            # for a second look, or else as planned, and the answer is graded with the others.
            self.step.error = code
            if not first:
                self.holder['decision'] = self.deterministic_fallback_decision()
            return {'loop_messages': loop_messages, 'steps': steps, 'next_route': 'finalize'}
        loop_messages = [*loop_messages, ai_msg]
        steps += 1
        tool_calls = list(getattr(ai_msg, 'tool_calls', None) or [])

        if not tool_calls:
            self.step.details['reason'] = 'no_tool_calls'
            return {'loop_messages': loop_messages, 'steps': steps, 'next_route': 'fallback_decide'}

        tools_used = list(payload.get('tools_used') or [])
        names = self.step.details['tools'] = [tc.get('name', '') for tc in tool_calls]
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
                return {'loop_messages': loop_messages, 'steps': steps, 'tools_used': tools_used,
                        'next_route': 'agent_reason'}

        if len(tool_calls) == 1 and tool_calls[0].get('name') == SUBMIT_DECISION_TOOL:
            tc_id = tool_calls[0].get('id') or str(uuid4())
            tc_args = tool_calls[0].get('args') or {}
            can_retry = steps < self.max_steps and self.budget.requests < self.budget.max_requests - 1 and self.budget.remaining >= 8
            raw_decision = doubtful = None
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
                # What is false in the answer to a follow-up is only kept: asking on and on wears the candidate out.
                if (self.check and can_retry and self.state.followup_count == 0
                        and 'follow_up' in actions and redacted_copy.action != 'clarify'
                        and answer_kind(self.answer, redacted_copy.answer_kind) == 'answer'):
                    check, self.check = self.check, None  # Once: then the interviewer's decision stands.
                    doubtful = self.doubts = await result_of(check)
                    if redacted_copy.action == 'follow_up':
                        # Its own question is fine unless it leaves a false statement for something else.
                        false = [doubt for doubt in doubtful if doubt.false]
                        span = redacted_copy.referenced_answer_span
                        doubtful = [] if any(asks_about(span, doubt.words, self.answer) for doubt in false) else false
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
                    'INVALID_DECISION_LANGUAGE', 'INVALID_DECISION_REPEAT',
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
                    route = 'agent_reason'
                    self.step.details['sent_back'] = err_code
                    if err_code in ('FOLLOW_UP_TOO_LONG', 'ANSWER_NOT_SETTLED'):
                        self.holder['raw_decision'] = raw_decision  # Fine as it is, only not the best one.
                    if isinstance(exc, ValidationError):
                        self.step.details['misfit'] = misfit(exc)
                elif raw_decision is not None:
                    self.holder['raw_decision'] = raw_decision
                    route = 'finalize'
                else:
                    route = 'fallback_decide'
            else:
                self.holder['raw_decision'] = raw_decision
                route = 'finalize'
            return {'loop_messages': loop_messages, 'steps': steps, 'tools_used': tools_used, 'next_route': route}

        if self.budget.tools >= self.budget.max_tools:
            self.step.details['reason'] = 'tool_budget_exhausted'
            return {'loop_messages': loop_messages, 'steps': steps, 'next_route': 'fallback_decide'}

        return {
            'loop_messages': loop_messages,
            'steps': steps,
            'pending_tool_calls': tool_calls,
            'next_route': 'agent_tools',
        }

    async def run_tool(self, call: dict) -> ToolMessage:
        content = await execute_action_tool(
            call.get('name', ''), call.get('args') or {}, state=self.state, ctx=self.ctx, budget=self.budget,
            dependencies=self.d, answer=self.answer, bank_question_ids=self.bank_question_ids,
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

        return {
            'loop_messages': loop_messages,
            'tools_used': tools_used,
            'pending_tool_calls': [],
            'next_route': 'fallback_decide' if hit_budget else 'agent_reason',
        }

    async def fallback_decide(self, payload):
        if self.holder.get('raw_decision'):
            return {}  # The one that was only sent back for a second look.
        if self.budget.requests < self.budget.max_requests and self.budget.remaining > 3:
            instructions = await self.decision_instructions()
            try:
                messages = await self.fit_messages(payload['messages'], TurnDecision, *instructions)
                self.holder['raw_decision'] = await external(self.d.model.structured(messages, TurnDecision, self.budget), self.budget)
                return {}
            except CoreError as exc:
                if exc.code not in (*MODEL_AWAY, 'INVALID_MODEL_OUTPUT', 'MODEL_BUDGET_EXCEEDED',
                                    'TOOL_BUDGET_EXCEEDED', 'CONTEXT_BUDGET_EXCEEDED'):
                    raise
                self.step.error = exc.code
        self.holder['raw_decision'] = self.deterministic_fallback_decision()
        return {}

    async def finalize_node(self, payload):
        if self.holder.get('decision') is not None:
            final = self.holder['decision']
        else:
            final = await self.finalize_decision(self.holder['raw_decision'])
        # Include model latency in the final time-limit and section-budget checks so trace matches applied state.
        now = self.d.clock.now()
        spent = elapsed(self.state, now)
        if spent >= self.state.config.duration_min * 60 and final.action != 'end':
            final = time_expired_decision(self.state)
        elif final.action != 'end' and spent - self.state.section_started_seconds >= section_budget_seconds(self.state):
            final = advance(self.state, section=True)
        self.holder['decision'] = final
        self.step.details['action'] = final.action
        return {'decision': final}
