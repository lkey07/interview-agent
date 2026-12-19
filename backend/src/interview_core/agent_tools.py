"""Tool definitions and safe execution for the UC-03 interview agent loop."""

from __future__ import annotations

import json
import time
from typing import Any, Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field, ValidationError

from .answers import is_clarification_request, looks_like_self_claim
from .config import CompactorSettings
from .context import profile_documents
from .contracts import (
    BankQuestion,
    ClaimRequest,
    QuestionType,
    SandboxRunRequest,
    SandboxRunResult,
    TurnDecision,
)
from .decisions import allowed_actions
from .errors import CoreError
from .language import has_vietnamese_diacritics
from .llm import external
from .plan import PlanRejected, RevisePlanArgs, revise_plan, upcoming
from .privacy import Redactor
from .quotes import locate_quote
from .sessions import elapsed
from .sources import validate_bank
from .telemetry import record_event, span
from .verification import retrieve_scoped_chunks, verify_claim

SUBMIT_DECISION_TOOL = 'submit_decision'
REVISE_PLAN_TOOL = 'revise_plan'
RUN_CODE_IN_SANDBOX_TOOL = 'run_code_in_sandbox'
_TRACED_TOOLS = frozenset({
    'verify_claim',
    'search_cv_jd',
    'search_question_bank',
    'read_candidate_memory',
    REVISE_PLAN_TOOL,
    RUN_CODE_IN_SANDBOX_TOOL,
})
_FATAL_ERRORS = frozenset({
    'DEADLINE_EXCEEDED',
    'MODEL_BUDGET_EXCEEDED',
    'TOOL_BUDGET_EXCEEDED',
    'MODEL_UNAVAILABLE',
    'DEPENDENCY_UNAVAILABLE',
})


class _VerifyClaimArgs(BaseModel):
    claim: str = Field(min_length=1, description='Exact verbatim substring of the candidate background claim.')
    query: str = Field(min_length=1, max_length=300, description='Short search query for the CV/JD.')


class _SearchCvJdArgs(BaseModel):
    query: str = Field(min_length=1, max_length=300, description='Search keywords for CV/JD passages.')


class _SearchQuestionBankArgs(BaseModel):
    focus_query: str = Field(min_length=1, max_length=400, description='Topic or gap to search in the question bank.')
    difficulty: Literal['easy', 'medium', 'hard'] | None = None
    question_type: QuestionType | None = None


class _ReadMemoryArgs(BaseModel):
    pass


class _RunCodeInSandboxArgs(BaseModel):
    problem_id: str = Field(
        min_length=1,
        max_length=80,
        description='Slug of the assigned coding problem (e.g. "two-sum", "binary-search").',
    )
    source: str = Field(
        min_length=1,
        max_length=24000,
        description='Candidate Python 3.12 solution containing `class Solution:`.',
    )
    mode: Literal['run', 'submit'] = Field(
        default='submit',
        description="'run' executes public/custom test cases; 'submit' grades all public + hidden tests.",
    )
    custom_cases: list[dict[str, Any]] | None = Field(
        default=None,
        max_length=8,
        description='Optional custom test cases for mode="run" (max 8).',
    )
    attempt_id: str | None = Field(
        default=None,
        max_length=64,
        description='Optional existing submission UUID to retrieve sanitized sandbox results idempotently.',
    )


def sanitize_sandbox_result(raw: SandboxRunResult | dict[str, Any]) -> SandboxRunResult:
    """Strip all private/hidden test fields and enforce the UC-04 sandbox tool output schema."""
    try:
        return SandboxRunResult.from_raw(raw)
    except ValueError as exc:
        raise CoreError('INVALID_SANDBOX_RESULT') from exc


def build_coding_sandbox_tool() -> StructuredTool:
    """Build the registered LangChain StructuredTool for `run_code_in_sandbox` (UC-04)."""
    return StructuredTool.from_function(
        func=_noop,
        name=RUN_CODE_IN_SANDBOX_TOOL,
        description=(
            'Execute candidate Python code in the isolated WASI/Docker sandbox against public and hidden tests. '
            'Returns sanitized {verdict, passed, failed, errors, timeout, stdout_truncated, runtime_ms} '
            'without exposing hidden test inputs or expected outputs.'
        ),
        args_schema=_RunCodeInSandboxArgs,
    )


def _noop(**_kwargs: Any) -> str:
    return ''


def build_interview_tools(state, dependencies, latest_user_turn, answer: str) -> list[StructuredTool]:
    """Assemble the scoped toolset available to the interviewer agent for this turn."""
    tools: list[StructuredTool] = []
    if latest_user_turn is not None and not is_clarification_request(answer):
        tools.append(StructuredTool.from_function(
            func=_noop,
            name='verify_claim',
            description=(
                'Verify a candidate self-claim about role, ownership, scale, years, employers, projects, '
                'or real-world tool use against CV/JD evidence.'
            ),
            args_schema=_VerifyClaimArgs,
        ))
    if (getattr(dependencies, 'search', None) is not None and state.source_scope.sources
            and not profile_documents(state)):  # Otherwise the agent already has both documents.
        tools.append(StructuredTool.from_function(
            func=_noop,
            name='search_cv_jd',
            description='Search scoped CV and JD passages for additional context or source references.',
            args_schema=_SearchCvJdArgs,
        ))
    if getattr(dependencies, 'knowledge', None) is not None and state.current_question is not None:
        tools.append(StructuredTool.from_function(
            func=_noop,
            name='search_question_bank',
            description='Search question bank prompts for the current competency and target level (prompts only).',
            args_schema=_SearchQuestionBankArgs,
        ))
    if getattr(dependencies, 'memory', None) is not None:
        tools.append(StructuredTool.from_function(
            func=_noop,
            name='read_candidate_memory',
            description='Read non-PII long-term practice summary (target role, weak competencies, plan).',
            args_schema=_ReadMemoryArgs,
        ))
    if getattr(dependencies, 'coding_sandbox', None) is not None and (
        (state.current_question is not None and state.current_question.type == 'code')
        or getattr(state, 'coding_deadline', None) is not None
    ):
        tools.append(build_coding_sandbox_tool())
    if latest_user_turn is not None and not is_clarification_request(answer):
        tools.append(StructuredTool.from_function(
            func=_noop,
            name=REVISE_PLAN_TOOL,
            description=(
                'Change the questions still to be asked: add one, drop some, or ask one earlier. '
                'Call it together with submit_decision in the same response when you need no other tool.'
            ),
            args_schema=RevisePlanArgs,
        ))
    tools.append(StructuredTool.from_function(
        func=_noop,
        name=SUBMIT_DECISION_TOOL,
        description='Submit the final TurnDecision for this candidate turn.',
        args_schema=TurnDecision,
    ))
    return tools


async def execute_action_tool(
    name: str,
    args: dict[str, Any],
    *,
    state,
    ctx,
    budget,
    settings,
    dependencies,
    latest_user_turn,
    answer: str,
    trace=None,
    bank_question_ids: set[str] | None = None,
) -> str:
    """Execute one action tool under budget, scope, PII redaction, truncation, and telemetry."""
    # The name comes from the model, so the turn trace only repeats names of known tools.
    async with span('tool_call', name if name in _TRACED_TOOLS else 'unknown_tool') as handle:
        return await _run_action_tool(
            name, args, handle=handle, state=state, ctx=ctx, budget=budget, settings=settings,
            dependencies=dependencies, latest_user_turn=latest_user_turn, answer=answer, trace=trace,
            bank_question_ids=bank_question_ids if bank_question_ids is not None else set(),
        )


async def _run_action_tool(name, args, *, handle, state, ctx, budget, settings, dependencies,
                           latest_user_turn, answer, trace, bank_question_ids) -> str:
    started = time.monotonic()
    status = 'ok'
    error_text: str | None = None
    redactor = Redactor(dependencies.privacy)
    max_chars = getattr(getattr(settings, 'compactor', CompactorSettings()), 'max_tool_output_chars', 2000)

    try:
        budget.tool_execution()
        if name == 'verify_claim':
            if latest_user_turn is None or is_clarification_request(answer):
                payload: Any = {'error': 'NO_CLAIM_TO_VERIFY'}
            else:
                parsed = _VerifyClaimArgs.model_validate(args)
                exact_claim = (
                    parsed.claim if parsed.claim in latest_user_turn.text
                    else locate_quote(parsed.claim, latest_user_turn.text)
                )
                is_claim = exact_claim is not None and (
                    looks_like_self_claim(exact_claim)
                    or (not has_vietnamese_diacritics(exact_claim) and len(exact_claim.split()) >= 3)
                )
                if not is_claim:
                    payload = {
                        'error': 'INVALID_CLAIM',
                        'message': (
                            'Claim must be a verbatim self-claim from the latest candidate answer. '
                            'Do not retry verify_claim if no exact claim exists; call submit_decision instead.'
                        ),
                    }
                else:
                    existing = next(
                        (c for c in state.claim_checks if c.turn_id == latest_user_turn.turn_id and c.claim == exact_claim),
                        None,
                    )
                    if existing is None:
                        existing = await verify_claim(
                            ClaimRequest(claim=exact_claim, turn_id=latest_user_turn.turn_id, query=parsed.query),
                            state,
                            ctx,
                            budget,
                            settings,
                            dependencies,
                            consume_tool_budget=False,
                        )
                        state.claim_checks.append(existing)
                    payload = existing.model_dump(mode='json')
        elif name == 'search_cv_jd':
            parsed = _SearchCvJdArgs.model_validate(args)
            if not parsed.query.strip() or not state.source_scope.sources:
                payload = {'chunks': []}
            else:
                chunks = await retrieve_scoped_chunks(
                    parsed.query, state, ctx, budget, dependencies, limit=5, consume_tool_budget=False,
                )
                payload = {
                    'chunks': [
                        {
                            'source_id': c.ref.source_id,
                            'version': c.ref.version,
                            'chunk_id': c.ref.chunk_id,
                            'quote': c.ref.quote,
                            'text': c.text,
                        }
                        for c in chunks
                    ]
                }
        elif name == 'search_question_bank':
            if getattr(dependencies, 'knowledge', None) is None or state.current_question is None:
                payload = {'questions': []}
            else:
                parsed = _SearchQuestionBankArgs.model_validate(args)
                cid = state.current_question.competency_id
                rows = []
                # The bank is mostly English; the agent only borrows the idea and writes its own wording.
                for language in (state.config.language, 'en' if state.config.language == 'vi' else 'vi'):
                    found = await external(
                        dependencies.knowledge.search_questions(
                            ctx,
                            [cid],
                            state.config.level,
                            language,
                            5 - len(rows),
                            difficulty=parsed.difficulty,
                            question_type=parsed.question_type,
                            focus={cid: parsed.focus_query},
                        ),
                        budget,
                    )
                    if not isinstance(found, list):
                        raise CoreError('INVALID_QUESTION_BANK')
                    rows += found
                    if len(rows) >= 3:
                        break
                questions = [
                    BankQuestion.model_validate(
                        q.model_dump(include=set(BankQuestion.model_fields)) if isinstance(q, BankQuestion) else q
                    )
                    for q in rows
                ]
                validate_bank(questions, state.config, [cid])
                bank_question_ids.update(q.question_id for q in questions)
                payload = {
                    'questions': [
                        q.model_dump(include={'question_id', 'competency_id', 'type', 'text'})
                        for q in questions
                    ]
                }
        elif name == 'read_candidate_memory':
            if getattr(dependencies, 'memory', None) is None:
                payload = {'memory': None}
            else:
                memory = await external(dependencies.memory.memory_read(ctx.owner_id), budget)
                payload = (
                    {'memory': None}
                    if memory is None
                    else {
                        'target_role': memory.target_role,
                        'weak_competencies': list(memory.weak_competencies),
                        'improvement_plan': memory.improvement_plan,
                        'session_count': len(memory.sessions),
                    }
                )
        elif name == REVISE_PLAN_TOOL:
            parsed = RevisePlanArgs.model_validate(await redactor.structure(args))
            remaining = state.config.duration_min * 60 - elapsed(state, dependencies.clock.now())
            try:
                revise_plan(state, parsed, remaining_seconds=remaining, bank_question_ids=bank_question_ids)
                payload = {'ok': True, 'upcoming_question_ids': [q.question_id for q in upcoming(state)],
                           'allowed_actions': sorted(allowed_actions(state, answer))}
            except PlanRejected as exc:
                payload = {'error': 'PLAN_REJECTED', 'message': str(exc)}
        elif name == RUN_CODE_IN_SANDBOX_TOOL:
            if getattr(dependencies, 'coding_sandbox', None) is None:
                payload = {'error': 'CODING_SANDBOX_UNAVAILABLE'}
            else:
                parsed = _RunCodeInSandboxArgs.model_validate(args)
                req = SandboxRunRequest(
                    problem_id=parsed.problem_id,
                    source=parsed.source,
                    mode=parsed.mode,
                    custom_cases=parsed.custom_cases,
                    attempt_id=parsed.attempt_id,
                )
                raw_result = await external(
                    dependencies.coding_sandbox.run_code_in_sandbox(ctx, req),
                    budget,
                )
                sanitized = sanitize_sandbox_result(raw_result)
                payload = sanitized.model_dump(mode='json')
        else:
            status = 'error'
            error_text = 'UNKNOWN_TOOL'
            handle.fail(error_text)
            payload = {'error': 'UNKNOWN_TOOL', 'tool': name}

        redacted = await redactor.structure(payload)
        serialized = json.dumps(redacted, ensure_ascii=False)
        if len(serialized) > max_chars:
            serialized = serialized[: max(0, max_chars - 3)] + '...'
        return serialized
    except CoreError as exc:
        status = 'error'
        error_text = exc.code
        if exc.code in _FATAL_ERRORS:
            raise
        # Reported to the model as a result, so the turn trace has to be told it failed.
        handle.fail(exc.code)
        return json.dumps({'error': exc.code}, ensure_ascii=False)
    except ValidationError as exc:
        status = 'error'
        error_text = 'INVALID_TOOL_ARGS'
        handle.fail(error_text)
        return json.dumps({'error': 'INVALID_TOOL_ARGS', 'detail': str(exc)[:300]}, ensure_ascii=False)
    finally:
        await record_event(
            'tool_call',
            name,
            session_id=ctx.session_id,
            run_id=ctx.run_id,
            status=status,
            duration_ms=(time.monotonic() - started) * 1000,
            error=error_text,
            sink=trace,
        )
