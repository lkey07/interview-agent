import asyncio
import logging
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from uuid import NAMESPACE_URL, uuid4, uuid5

from .answers import answers_question
from .config import CoreSettings
from .contracts import (
    ApiLogEntry,
    CallContext,
    Citation,
    CommandResult,
    ContextStatusView,
    ControlInput,
    ScenarioPreview,
    ScenarioPreviewSection,
    SessionState,
    SessionView,
)
from .errors import CoreError
from .fact_checking import TIMEOUT_S as FACT_CHECK_TIMEOUT_S
from .live_code import live_view
from .observability import RUN_ACTIONS, RunMeasurement
from .ports import (
    NOTHING_PRINTED,
    SANDBOX_BUSY,
    Clock,
    CoachPort,
    CodePort,
    CodingSandboxPort,
    ContextPort,
    FeedbackPort,
    GradingPort,
    KnowledgePort,
    MemoryPort,
    ModelPort,
    PrivacyPort,
    ProfileSearchPort,
    PromptGuardPort,
    ReadmePort,
    ReferencePort,
    SessionStore,
    SourcePort,
    TraceSink,
    UsagePort,
)
from .sessions import elapsed, fingerprint, stop_clock
from .telemetry import (
    TraceView,
    span,
    start_event_collection,
    start_trace_scope,
    stop_event_collection,
    stop_trace_scope,
    trace_scope,
)

logger = logging.getLogger(__name__)

# Each question of a finished interview can be answered again this often.
MAX_RETRIES = 3


@dataclass
class CoreDependencies:
    store: SessionStore
    privacy: PrivacyPort
    clock: Clock
    source: SourcePort | None = None
    search: ProfileSearchPort | None = None
    knowledge: KnowledgePort | None = None
    grader: GradingPort | None = None
    model: ModelPort | None = None
    trace: TraceSink | None = None
    context: ContextPort | None = None
    memory: MemoryPort | None = None
    feedback: FeedbackPort | None = None
    coach: CoachPort | None = None
    # Called with the owner once an interview is graded, e.g. to let the coach learn from it.
    on_graded: Callable[[str], None] | None = None
    readme: ReadmePort | None = None
    code: CodePort | None = None
    reference: ReferencePort | None = None
    # Results of the coding exercises older interviews had, by session.
    past_coding: Callable[[str], list[dict]] | None = None
    coding_sandbox: CodingSandboxPort | None = None
    # Receives the live per-turn spans (and may offer ``read``, see ports.TraceReader). Separate
    # from ``trace``, which gets one event per operation for usage accounting.
    turn_trace: TraceSink | None = None
    prompt_guard: PromptGuardPort | None = None
    usage: UsagePort | None = None


# A turn's model call normally takes 1-3 s. One that hangs is abandoned for a fallback model
# while the candidate waits, instead of after the 30 s allowed for long outputs.
TURN_REQUEST_TIMEOUT_S = 12
# After this long without a decision the interview goes on as planned: 99 of 100 turns without a
# provider problem take less than 17 s.
TURN_TIMEOUT_S = 25


class CoreService:
    def __init__(self, settings: CoreSettings, dependencies: CoreDependencies):
        self.settings, self.d = settings, dependencies
        self._grading_locks: dict[str, asyncio.Lock] = {}

    @staticmethod
    def _append_telemetry_logs(state: SessionState, action: str, collected: list) -> None:
        turn_no = sum(1 for t in state.transcript if t.role == 'user')
        for ev in collected:
            if ev.kind == 'model_call':
                state.api_call_count += 1
                state.total_input_tokens += ev.input_tokens
                state.total_output_tokens += ev.output_tokens
            state.api_logs.append(ApiLogEntry(
                turn=turn_no,
                action=action,
                kind=ev.kind,
                name=ev.name or ev.node or action,
                status=ev.status,
                duration_ms=round(ev.duration_ms, 1),
                input_tokens=ev.input_tokens,
                output_tokens=ev.output_tokens,
                timestamp=ev.timestamp,
            ))
        if len(state.api_logs) > 100:
            state.api_logs = state.api_logs[-100:]

    @property
    def work_timeout(self):
        return self._work_timeout(self.settings.timeout)

    @staticmethod
    def _work_timeout(total):
        # Leave time to commit the receipt before the operation lease expires.
        return total - min(5, total / 4)

    def build_context_status(
        self, state: SessionState, *, include_admin_logs: bool = False,
    ) -> ContextStatusView:
        """Build context status summary; full API logs and checkpoint details are admin-only."""
        cfg = getattr(self.settings, 'compactor', None)
        context_budget = getattr(cfg, 'context_budget', 32000) if cfg else 32000
        safe_budget = min(context_budget, max(1000, self.settings.input_tokens - self.settings.output_reserve))
        tokens = getattr(state, 'current_context_tokens', 0)
        pct = round(min(100.0, (tokens / safe_budget) * 100), 1) if safe_budget > 0 else 0.0
        covered = [c.competency_id for c in state.checkpoint.covered] if state.checkpoint and state.checkpoint.covered else []
        if not include_admin_logs:
            return ContextStatusView(
                current_tokens=tokens,
                max_tokens=safe_budget,
                utilization_pct=pct,
                is_compacted=state.checkpoint is not None,
                checkpoint_version=state.checkpoint.meta.version if state.checkpoint and state.checkpoint.meta else 0,
                compacted_turn=state.last_compacted_turn,
                covered_competencies=covered,
            )
        ratio = getattr(cfg, 'token_threshold_ratio', 0.8) if cfg else 0.8
        max_uncompacted = getattr(cfg, 'max_uncompacted_turns', 20) if cfg else 20
        keep_last_n = getattr(cfg, 'keep_last_n_turns', 4) if cfg else 4
        user_turns = sum(1 for t in state.transcript if t.role == 'user')
        return ContextStatusView(
            current_tokens=tokens,
            max_tokens=safe_budget,
            utilization_pct=pct,
            is_compacted=state.checkpoint is not None,
            checkpoint_version=state.checkpoint.meta.version if state.checkpoint and state.checkpoint.meta else 0,
            compacted_turn=state.last_compacted_turn,
            covered_competencies=covered,
            threshold_tokens=int(safe_budget * ratio),
            uncompacted_turns=max(0, user_turns - state.last_compacted_turn),
            max_uncompacted_turns=max_uncompacted,
            keep_last_n_turns=keep_last_n,
            api_call_count=state.api_call_count,
            total_input_tokens=state.total_input_tokens,
            total_output_tokens=state.total_output_tokens,
            checkpoint=state.checkpoint,
            api_logs=state.api_logs,
        )

    def view(self, state, *, blocked: bool = False, block_reason: str | None = None,
             block_message: str | None = None):
        preview = None
        decision = state.last_decision
        utterance = state.pending_question
        if decision and decision.action == 'end' and decision.reason == 'Time elapsed':
            utterance = decision.utterance
        if state.status == 'READY' and state.scenario:
            preview = ScenarioPreview(
                language=state.config.language, scenario_digest=fingerprint(state.scenario), duration_min=state.scenario.duration_min,
                sections=[ScenarioPreviewSection(
                    competency_id=section.competency_id,
                    topic=section.title or state.scenario_topics.get(section.competency_id, section.competency_id),
                    question_count=len(section.questions),
                ) for section in state.scenario.sections],
                focused_weak_competencies=list(state.memory_weak_competencies),
                code_repositories=sorted({finding.repository for finding in state.code_findings.values()}),
            )
        context_status = self.build_context_status(state, include_admin_logs=False)
        kind_by_source = {source.source_id: source.kind for source in state.source_scope.sources}
        # Sources belong to the question being asked (including while paused); once the
        # session is finishing or completed there is no open question and nothing to cite.
        asking = (
            state.current_question
            if state.status in ('ACTIVE', 'PAUSED') and state.pending_question
            else None
        )
        chunks = {(c.ref.source_id, c.ref.version, c.ref.chunk_id): c for c in state.chunks}
        citations = []
        for ref in (asking.source_refs if asking else []):
            if ref.source_id not in kind_by_source:
                continue
            chunk = chunks.get((ref.source_id, ref.version, ref.chunk_id))
            citations.append(Citation(kind=kind_by_source[ref.source_id], quote=ref.quote,
                                      label=chunk.label if chunk else None, url=chunk.url if chunk else None,
                                      code=chunk.text if chunk and kind_by_source[ref.source_id] == 'code' else None))
        # A bank question asked as written shows its code; a personalized one shows its citations.
        as_written = asking and not asking.personalized and asking not in state.added_questions
        bank_question_id = asking.bank_question_id if as_written else None
        now = self.d.clock.now()
        return SessionView(session_id=state.session_id, revision=state.revision, status=state.status,
                           language=state.config.language,
                           remaining_seconds=max(0, state.config.duration_min * 60 - elapsed(state, now)),
                           question_id=state.current_question.question_id if state.current_question else None,
                           bank_question_id=bank_question_id,
                           utterance=utterance,
                           progress={'asked': max(0, state.question_index + 1),
                                     'total': len(state.questions)}, warnings=state.warnings,
                           action=state.last_decision.action if state.last_decision else None,
                           reason=state.last_decision.reason if state.last_decision else None, scenario_preview=preview,
                           context_status=context_status, citations=citations, transcript=state.transcript,
                           plan_change_count=len(state.plan_changes),
                           plan_changes=state.plan_changes if state.status == 'COMPLETED' else [],
                           blocked=blocked, block_reason=block_reason, block_message=block_message,
                           kind=state.config.kind, live=live_view(state, now),
                           **self._practice_view(state, asking))

    @staticmethod
    def _practice_view(state, asking) -> dict:
        from .practice import MAX_HINTS, hints_for
        if state.config.mode != 'practice':
            return {}
        if state.live:
            # Hints come with the problem (LiveView), and what was said while coding cannot be taken back.
            return {'mode': 'practice'}
        hints = hints_for(state, asking.question_id) if asking else []
        return {'mode': 'practice', 'hints': hints,
                'hints_left': MAX_HINTS - len(hints) if asking and state.status == 'ACTIVE' else 0,
                'can_redo': state.status == 'ACTIVE' and state.redo_point is not None}

    async def get(self, principal, session_id):
        return self.view(await self.d.store.get_owned(session_id, principal.owner_id))

    async def create(self, principal, config, key):
        async with self.d.store.operation(principal.owner_id, None, 'create', key, fingerprint(config), None) as op:
            if op.cached_result:
                return op.cached_result
            async with asyncio.timeout(self.work_timeout):
                if not await self.d.privacy.check_consent(principal, config.consent_ref):
                    raise CoreError('CONSENT_REQUIRED', status=403)
                if self.d.usage:
                    await self.d.usage.take(principal, 'interview')
                state = SessionState(session_id=str(uuid4()), owner_id=principal.owner_id, config=config)
                result = CommandResult(http_status=201, body=self.view(state).model_dump(mode='json'))
                await op.commit(state, result)
                return result

    async def _mutate(self, principal, sid, action, body, key, callback, *, timeout=None,
                      view_extra: dict | None = None, any_revision=False):
        expected = None if any_revision else body.expected_revision
        save_run = getattr(self.d.store, 'save_observability_run', None)
        measurement = None
        collected = []
        try:
            async with self.d.store.operation(principal.owner_id, sid, action, key, fingerprint(body), expected) as op:
                if op.cached_result:
                    return op.cached_result
                state = op.state
                before = state.model_copy(deep=True)
                started = time.monotonic()
                ctx = CallContext(owner_id=principal.owner_id, session_id=sid, run_id=str(uuid4()),
                                  operation_id=op.operation_id, turn_id=getattr(body, 'client_turn_id', None))
                if save_run and action in RUN_ACTIONS and not (
                    (action == 'finish' and state.status == 'COMPLETED')
                    or (action == 'prepare' and state.status != 'PREPARING')
                ):
                    # Preparation and grading are logical runs that can span several requests.
                    run_id = ctx.run_id if action in ('answer', 'live') else str(uuid5(NAMESPACE_URL, f'interview-agent/{action}/{sid}'))
                    measurement = RunMeasurement(
                        run_id, action, time.time(), token_budget=self.settings.token_budgets[action],
                    )
                    ctx = ctx.model_copy(update={'run_id': run_id})
                work_timeout = self._work_timeout(timeout) if timeout else self.work_timeout
                deadline = asyncio.get_running_loop().time() + work_timeout
                # Turn trace, beside the event collection below. Spans are only opened for work
                # that really runs: a replayed receipt returned above.
                with trace_scope(ctx, self.d.turn_trace, deadline=deadline):
                    async with span('step', action):
                        collected, collector_token = start_event_collection()
                        scope_token = start_trace_scope(user_id=principal.owner_id, session_id=sid, run_id=ctx.run_id)
                        try:
                            async with asyncio.timeout(work_timeout):
                                status = await callback(state, ctx)
                        except TimeoutError:
                            if action == 'finish' and before.status == 'FINISHING':
                                # Closing was already committed; return its revision even if the
                                # outer deadline fires before the provider's own timeout handler.
                                state = before
                                state.warnings = ['GRADING_PENDING']
                                status = 202
                            else:
                                raise CoreError('DEPENDENCY_TIMEOUT', status=503, retryable=True, run_id=ctx.run_id) from None
                        finally:
                            stop_trace_scope(scope_token)
                            stop_event_collection(collector_token)
                        self._append_telemetry_logs(state, action, collected)
                        if action == 'live' and not any(event.kind == 'model_call' for event in collected):
                            measurement = None  # A thought that was only written down is no run of the agent.
                        if measurement:
                            measurement.error_code = None
                            if status == 202:
                                measurement.status = 'pending'
                            elif any(event.name == 'guard' and event.details.get('blocked') for event in collected):
                                measurement.status = 'blocked'
                            elif action == 'finish' and 'GRADING_UNAVAILABLE' in state.warnings:
                                measurement.status, measurement.error_code = 'error', 'GRADING_UNAVAILABLE'
                            else:
                                measurement.status = 'success'
                        state.revision = op.base_revision + 1
                        result = CommandResult(
                            http_status=status or 200,
                            body=self.view(state, **(view_extra or {})).model_dump(mode='json'),
                        )
                        await op.commit(state, result)
                        if self.d.trace:
                            from .telemetry import TraceEvent
                            # Logging must not invalidate an already committed operation.
                            try:
                                await self.d.trace.emit(TraceEvent(user_id=principal.owner_id, session_id=sid, run_id=ctx.run_id, node=action,
                                                                  status='ok', duration_ms=(time.monotonic() - started) * 1000))
                            except Exception:
                                pass
                return result
        except asyncio.CancelledError:
            if measurement:
                measurement.status, measurement.error_code = 'error', 'REQUEST_CANCELLED'
            raise
        except CoreError as exc:
            if measurement:
                measurement.status, measurement.error_code = 'error', exc.code
            raise
        except Exception:
            if measurement:
                measurement.status, measurement.error_code = 'error', 'INTERNAL_ERROR'
            raise
        finally:
            if measurement:
                try:
                    ended_at = measurement.started_at + (time.monotonic() - started)
                    await save_run(principal.owner_id, sid, measurement.summarize(collected, ended_at))
                except Exception:
                    logger.warning('Could not persist observability run', exc_info=True)

    async def start(self, principal, sid, body, key):
        from .interviewing import InterviewWorkflow

        digest = getattr(body, 'scenario_digest', None)

        async def apply(state, ctx):
            await InterviewWorkflow(self.settings, self.d).start(state, digest)

        # Requests from existing callers retain the original receipt fingerprint.
        request = body if digest is not None else ControlInput(expected_revision=body.expected_revision)
        return await self._mutate(principal, sid, 'start', request, key, apply)

    async def pause(self, principal, sid, body, key):
        async def apply(state, ctx):
            if state.status != 'ACTIVE':
                raise CoreError('INVALID_TRANSITION', status=409)
            stop_clock(state, self.d.clock.now())
            state.status = 'PAUSED'
        return await self._mutate(principal, sid, 'pause', body, key, apply)

    async def resume(self, principal, sid, body, key):
        async def apply(state, ctx):
            if state.status != 'PAUSED':
                raise CoreError('INVALID_TRANSITION', status=409)
            state.status, state.active_since = 'ACTIVE', self.d.clock.now()
        return await self._mutate(principal, sid, 'resume', body, key, apply)

    def budget(self, timeout=None):
        from .llm import Budget
        return Budget(max_requests=self.settings.max_requests, max_tools=self.settings.max_tools,
                      timeout=timeout or self.settings.timeout)

    async def prepare(self, principal, sid, body, key):
        from .planning import PreparationWorkflow
        async def apply(state, ctx):
            if state.status != 'PREPARING':
                raise CoreError('INVALID_TRANSITION', status=409)
            if not self.d.source or not self.d.knowledge or not self.d.model:
                raise CoreError('ADAPTER_UNAVAILABLE', status=503, retryable=True)
            if self.d.usage:
                await self.d.usage.take(principal, 'prepare')
            status = await PreparationWorkflow(self.settings, self.d).prepare(state, ctx, self.budget(total))
            return 202 if status == 'pending' else 200
        total = self.settings.prepare_timeout or self.settings.timeout
        return await self._mutate(principal, sid, 'prepare', body, key, apply, timeout=total)

    async def answer(self, principal, sid, body, key):
        from .contracts import Turn
        from .interviewing import InterviewWorkflow
        from .practice import redo_point
        from .telemetry import span
        if body.input_mode == 'voice':
            # Speech input needs its own consent. Adapters that do not track it allow it.
            check = getattr(self.d.privacy, 'check_speech_consent', None)
            if check is not None and not await check(principal):
                raise CoreError('SPEECH_CONSENT_REQUIRED', status=403)
        view_extra: dict = {}

        async def apply(state, ctx):
            if state.status != 'ACTIVE' or not state.current_question or state.live:
                raise CoreError('INVALID_TRANSITION', status=409)
            if body.answer_to_question_id != state.current_question.question_id:
                raise CoreError('QUESTION_CONFLICT', status=409)
            if any(t.turn_id == body.client_turn_id for t in state.transcript):
                raise CoreError('TURN_ALREADY_RECORDED', status=409)
            answer = await self.d.privacy.redact_text(body.answer)
            if body.input_mode == 'voice':
                # The answer was transcribed before it was sent (by the browser, or by the speech
                # route, which traces its own provider call); the turn trace shows that step.
                async with span('tool_call', 'speech_to_text', details={'source': 'client_transcript'}):
                    pass
            user_turn = Turn(turn_id=body.client_turn_id, role='user',
                             question_id=body.answer_to_question_id, text=answer,
                             input_mode=body.input_mode)
            point = redo_point(state) if state.config.mode == 'practice' else None
            budget = self.budget(min(TURN_TIMEOUT_S, self.settings.timeout))
            budget.request_timeout = TURN_REQUEST_TIMEOUT_S
            block_result = await InterviewWorkflow(self.settings, self.d).answer(
                state, answer, ctx, budget, user_turn=user_turn,
            )
            if body.input_mode == 'voice' and body.timing and any(
                    t.turn_id == user_turn.turn_id for t in state.transcript):
                state.speech_timings[user_turn.turn_id] = body.timing
            if point is not None and any(t.turn_id == user_turn.turn_id for t in state.transcript):
                # Only the last answer can be taken back, and only while the interview goes on.
                state.redo_point = point if state.status == 'ACTIVE' else None
            if block_result is not None and block_result.blocked:
                view_extra['blocked'] = True
                view_extra['block_reason'] = block_result.reason
                view_extra['block_message'] = block_result.message
        return await self._mutate(principal, sid, 'answer', body, key, apply, view_extra=view_extra)

    async def live(self, principal, sid, body, key):
        """Something happened in a live-coding interview: speech, finished code, or a silence."""
        from .live_code import LiveCodeTurn
        check = getattr(self.d.privacy, 'check_speech_consent', None)
        if check is not None and not await check(principal):
            raise CoreError('SPEECH_CONSENT_REQUIRED', status=403)
        view_extra: dict = {}

        async def apply(state, ctx):
            if state.status != 'ACTIVE' or not state.live:
                raise CoreError('INVALID_TRANSITION', status=409)
            if any(t.turn_id == body.client_turn_id for t in state.transcript):
                raise CoreError('TURN_ALREADY_RECORDED', status=409)
            if not self.d.model:
                raise CoreError('MODEL_UNAVAILABLE', status=503, retryable=True)
            budget = self.budget()
            text = await self.d.privacy.redact_text(body.text)
            blocked = await LiveCodeTurn(self.settings, self.d, state, body, text, ctx, budget).run()
            if blocked is not None:
                view_extra.update(blocked=True, block_reason=blocked.reason, block_message=blocked.message)
        return await self._mutate(principal, sid, 'live', body, key, apply, any_revision=True, view_extra=view_extra)

    async def live_run(self, principal, sid, body, key):
        """Run the candidate's program. It takes seconds, so the interview goes on meanwhile."""
        state = await self.d.store.get_owned(sid, principal.owner_id)
        if state.status != 'ACTIVE' or not state.live:
            raise CoreError('INVALID_TRANSITION', status=409)
        if not self.d.coding_sandbox:
            raise CoreError('ADAPTER_UNAVAILABLE', status=503, retryable=True)
        ctx = CallContext(owner_id=principal.owner_id, session_id=sid, run_id=str(uuid4()), operation_id=str(uuid4()))
        output = await self.d.coding_sandbox.run_script(ctx, body.code)
        if output == SANDBOX_BUSY:
            raise CoreError('SANDBOX_BUSY', status=503, retryable=True)

        async def apply(state, ctx):
            if state.status not in ('ACTIVE', 'PAUSED') or not state.live:
                raise CoreError('INVALID_TRANSITION', status=409)
            if state.live.task.problem_id != body.problem_id:
                return  # The interview went on to the next problem meanwhile.
            state.live.output = '' if output == NOTHING_PRINTED else output
            state.live.task.code = body.code
            state.live.task.runs += 1
        return await self._mutate(principal, sid, 'live_run', body, key, apply, any_revision=True)

    async def hint(self, principal, sid, body, key):
        """Practice mode: a hint for the question being asked, at a small cost to its score."""
        from .contracts import Hint
        from .practice import MAX_HINTS, hints_for, make_hint

        async def apply(state, ctx):
            question = state.current_question
            if state.config.mode != 'practice' or state.status != 'ACTIVE' or not question or state.live:
                raise CoreError('INVALID_TRANSITION', status=409)
            if len(hints_for(state, question.question_id)) >= MAX_HINTS:
                raise CoreError('HINT_LIMIT_REACHED', status=429)
            if not self.d.model:
                raise CoreError('ADAPTER_UNAVAILABLE', status=503, retryable=True)
            if self.d.usage:
                await self.d.usage.take(principal, 'hint')
            text = await make_hint(state, self.settings, self.budget(), self.d)
            state.hints.append(Hint(question_id=question.question_id, text=text, created_at=self.d.clock.now()))
        return await self._mutate(principal, sid, 'hint', body, key, apply)

    async def redo(self, principal, sid, body, key):
        """Practice mode: take back the last answer; the question it answered is asked again."""
        from .practice import take_back

        async def apply(state, ctx):
            if state.config.mode != 'practice' or state.status != 'ACTIVE' or state.redo_point is None:
                raise CoreError('INVALID_TRANSITION', status=409)
            take_back(state)
        return await self._mutate(principal, sid, 'redo', body, key, apply)

    async def retry(self, principal, sid, body, key):
        """Answer one question of a finished interview again and grade only that answer."""
        from .assessment import grade_again
        from .contracts import AnswerRetry, Turn
        if body.input_mode == 'voice':
            check = getattr(self.d.privacy, 'check_speech_consent', None)
            if check is not None and not await check(principal):
                raise CoreError('SPEECH_CONSENT_REQUIRED', status=403)

        async def apply(state, ctx):
            asked = {t.question_id for t in state.transcript if t.role == 'assistant'}
            if state.status != 'COMPLETED' or not state.report or state.live:
                raise CoreError('INVALID_TRANSITION', status=409)
            if body.question_id not in asked or body.question_id not in {q.question_id for q in state.questions}:
                raise CoreError('QUESTION_CONFLICT', status=409)
            if sum(r.question_id == body.question_id for r in state.retries) >= MAX_RETRIES:
                raise CoreError('RETRY_LIMIT_REACHED', status=429)
            if not self.d.grader:
                raise CoreError('ADAPTER_UNAVAILABLE', status=503, retryable=True)
            answer = await self.d.privacy.redact_text(body.answer.strip())
            guard = getattr(self.d, 'prompt_guard', None)
            if guard is not None and (await guard.check(answer)).blocked:
                raise CoreError('ANSWER_BLOCKED', status=422)
            if self.d.usage:
                await self.d.usage.take(principal, 'retry')
            retry_id = str(uuid4())
            turn = Turn(turn_id=retry_id, role='user', question_id=body.question_id, text=answer,
                        input_mode=body.input_mode)
            evaluation = await grade_again(state, body.question_id, turn, ctx, self.budget(),
                                           self.settings, self.d)
            state.retries.append(AnswerRetry(retry_id=retry_id, question_id=body.question_id, answer=answer,
                                             input_mode=body.input_mode, created_at=self.d.clock.now(),
                                             evaluation=evaluation))
        return await self._mutate(principal, sid, 'retry', body, key, apply)

    async def finish(self, principal, sid, body, key):
        from .assessment import AssessmentService, grading_id
        from .interviewing import apply_decision, time_expired_decision

        async def close(state, ctx):
            if state.status not in {'ACTIVE', 'PAUSED', 'FINISHING', 'COMPLETED'}:
                raise CoreError('INVALID_TRANSITION', status=409)
            if state.status == 'COMPLETED' and 'GRADING_UNAVAILABLE' in state.warnings:
                # The graders failed last time; the answers are still there, so they can try again.
                state.status, state.report, state.warnings, state.grading_job_id = 'FINISHING', None, [], None
            if state.status != 'COMPLETED':
                now = self.d.clock.now()
                if state.status == 'ACTIVE' and elapsed(state, now) >= state.config.duration_min * 60:
                    apply_decision(state, time_expired_decision(state), now)
                else:
                    stop_clock(state, now)
                state.status, state.pending_question = 'FINISHING', None
                state.grading_operation_id = state.grading_operation_id or grading_id(state)
            return 202 if state.status == 'FINISHING' else 200

        await self._mutate(principal, sid, 'finish_close', body, key, close)

        fp = fingerprint(body)
        session_lock = self._grading_locks.setdefault(sid, asyncio.Lock())
        try:
            async with session_lock:
                async with self.d.store.operation(principal.owner_id, sid, 'finish', key, fp, None) as op:
                    if op.cached_result:
                        return op.cached_result
                    if op.state.status == 'COMPLETED':
                        state = op.state
                        state.revision = op.base_revision + 1
                        result = CommandResult(http_status=200, body=self.view(state).model_dump(mode='json'))
                        await op.commit(state, result)
                        return result
                    snapshot = op.state.model_copy(deep=True)
                    operation_id = op.operation_id

                # Run LLM grading outside the store/DB lock, so the session can be read meanwhile.
                save_run = getattr(self.d.store, 'save_observability_run', None)
                run_id = str(uuid5(NAMESPACE_URL, f'interview-agent/finish/{sid}'))
                ctx = CallContext(
                    owner_id=principal.owner_id,
                    session_id=sid,
                    run_id=run_id,
                    operation_id=operation_id,
                    turn_id=getattr(body, 'client_turn_id', None),
                )
                measurement = (
                    RunMeasurement(run_id, 'finish', time.time(), token_budget=self.settings.token_budgets['finish'])
                    if save_run else None
                )
                started = time.monotonic()
                collected = []
                # Facts are checked first, so grading keeps the time it had.
                total = self.settings.timeout + FACT_CHECK_TIMEOUT_S
                work_timeout = self._work_timeout(total)
                deadline = asyncio.get_running_loop().time() + work_timeout
                before = snapshot.model_copy(deep=True)
                try:
                    with trace_scope(ctx, self.d.turn_trace, deadline=deadline):
                        async with span('step', 'finish'):
                            collected, collector_token = start_event_collection()
                            scope_token = start_trace_scope(user_id=principal.owner_id, session_id=sid, run_id=run_id)
                            try:
                                async with asyncio.timeout(work_timeout):
                                    status = await AssessmentService(self.settings, self.d).finish(
                                        snapshot, ctx, self.budget(total),
                                    )
                            except TimeoutError:
                                before.fact_checks = snapshot.fact_checks
                                before.part_coverage = snapshot.part_coverage
                                snapshot = before
                                snapshot.warnings = ['GRADING_PENDING']
                                status = 202
                            finally:
                                stop_trace_scope(scope_token)
                                stop_event_collection(collector_token)

                    # Merge only grading outputs onto the latest committed state so other changes stay intact.
                    async with self.d.store.operation(principal.owner_id, sid, 'finish', key, fp, None) as op:
                        if op.cached_result:
                            return op.cached_result
                        state = op.state
                        if state.status != 'COMPLETED':
                            state.status = snapshot.status
                            state.report = snapshot.report
                            state.warnings = snapshot.warnings
                            state.grading_job_id = snapshot.grading_job_id
                            state.fact_checks = snapshot.fact_checks
                            state.part_coverage = snapshot.part_coverage
                            self._append_telemetry_logs(state, 'finish', collected)
                        else:
                            status = 200
                        if measurement:
                            measurement.error_code = None
                            if status == 202:
                                measurement.status = 'pending'
                            elif 'GRADING_UNAVAILABLE' in state.warnings:
                                measurement.status, measurement.error_code = 'error', 'GRADING_UNAVAILABLE'
                            else:
                                measurement.status = 'success'
                        state.revision = op.base_revision + 1
                        result = CommandResult(
                            http_status=status or 200,
                            body=self.view(state).model_dump(mode='json'),
                        )
                        await op.commit(state, result)

                    if state.status == 'COMPLETED' and self.d.on_graded:
                        self.d.on_graded(principal.owner_id)
                    if self.d.trace:
                        from .telemetry import TraceEvent
                        try:
                            await self.d.trace.emit(TraceEvent(
                                user_id=principal.owner_id, session_id=sid, run_id=run_id, node='finish',
                                status='ok', duration_ms=(time.monotonic() - started) * 1000,
                            ))
                        except Exception:
                            pass
                    return result
                except asyncio.CancelledError:
                    if measurement:
                        measurement.status, measurement.error_code = 'error', 'REQUEST_CANCELLED'
                    raise
                except CoreError as exc:
                    if measurement:
                        measurement.status, measurement.error_code = 'error', exc.code
                    raise
                except Exception:
                    if measurement:
                        measurement.status, measurement.error_code = 'error', 'INTERNAL_ERROR'
                    raise
                finally:
                    if measurement:
                        try:
                            ended_at = measurement.started_at + (time.monotonic() - started)
                            await save_run(principal.owner_id, sid, measurement.summarize(collected, ended_at))
                        except Exception:
                            logger.warning('Could not persist observability run', exc_info=True)
        finally:
            if not session_lock.locked() and self._grading_locks.get(sid) is session_lock:
                self._grading_locks.pop(sid, None)

    async def traces(self, principal, sid, turn_id, after, limit):
        """Trace events of one turn after ``after``, for the session's owner only."""
        # Ownership comes first: a missing and a foreign session are the same 404.
        owned = getattr(self.d.store, 'assert_owned', None)
        if owned:
            await owned(sid, principal.owner_id)
        else:
            await self.d.store.get_owned(sid, principal.owner_id)
        read = getattr(self.d.turn_trace, 'read', None)
        events = []
        if read:
            # Telemetry is best effort: an unreadable trace is an empty trace.
            with suppress(Exception):
                events = await read(principal.owner_id, sid, turn_id, after, limit)
        return TraceView(events=events, next_cursor=events[-1].seq if events else after,
                         has_more=len(events) >= limit)

    async def report(self, principal, sid):
        from .assessment import (
            backfill_competency_signals,
            build_final_conclusion,
            final_conclusion,
        )
        from .delivery import delivery
        from .practice import with_hint_penalty

        state = await self.d.store.get_owned(sid, principal.owner_id)
        if not state.report:
            return CommandResult(http_status=202, body={'status': state.status, 'report': None, 'revision': state.revision})
        competencies = backfill_competency_signals(state.report.competencies, state.report.council)
        graded = build_final_conclusion(competencies, state.report.feedback)
        conclusion = with_hint_penalty(graded, state)
        spoken_turn_ids = state.report.spoken_turn_ids or [
            turn.turn_id for turn in state.transcript
            if turn.role == 'user' and turn.input_mode == 'voice'
        ]
        report = state.report.model_copy(update={
            'summary': final_conclusion(conclusion, state.config.language),
            'conclusion': conclusion,
            'competencies': competencies,
            # Reports saved before titles/spoken turns were stored still read them from the session.
            'competency_titles': state.report.competency_titles or dict(state.scenario_topics),
            'spoken_turn_ids': spoken_turn_ids,
        })
        body = report.model_dump(mode='json')
        # The candidate's own words per question, with the follow-ups they answered, and what they
        # answered again after the interview.
        asked = set()
        body['answers'] = []
        for t in state.transcript:
            first = t.role == 'assistant' and t.question_id not in asked
            asked.add(t.question_id)
            if t.text.strip() and not first and (t.role == 'assistant' or answers_question(t)):
                body['answers'].append({'question_id': t.question_id, 'turn_id': t.turn_id, 'text': t.text,
                                        'input_mode': t.input_mode, 'role': t.role})
        # While coding, pauses and half sentences are part of the work.
        body['delivery'] = [] if state.live else delivery(state)
        body['mode'] = state.config.mode
        body['kind'] = state.config.kind
        body['hints'] = [hint.model_dump(mode='json') for hint in state.hints]
        # What the hints really took: an average cannot go below 1.
        body['hint_penalty'] = (round(graded.average_score - conclusion.average_score, 2)
                                if graded.average_score is not None else 0.0)
        body['retries'] = [item.model_dump(mode='json') for item in state.retries]
        body['max_retries'] = MAX_RETRIES
        past_coding = self.d.past_coding(sid) if self.d.past_coding else []
        if past_coding:
            body['coding'] = past_coding
        return CommandResult(body=body)
