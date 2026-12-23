"""The tools of the interviewer agent, and their safe execution."""

from __future__ import annotations

import json
import time
from typing import Any, Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field, ValidationError

from .answers import is_clarification_request
from .contracts import BankQuestion, QuestionType, TurnDecision
from .decisions import allowed_actions
from .errors import CoreError
from .job_lines import is_job_line
from .llm import external
from .plan import PlanRejected, RevisePlanArgs, revise_plan, upcoming
from .privacy import Redactor
from .sessions import elapsed
from .sources import validate_bank
from .telemetry import record_event, span

SUBMIT_DECISION_TOOL = 'submit_decision'
REVISE_PLAN_TOOL = 'revise_plan'
_TRACED_TOOLS = frozenset({'search_question_bank', REVISE_PLAN_TOOL})
MAX_OUTPUT_CHARS = 2000
_FATAL_ERRORS = frozenset({
    'DEADLINE_EXCEEDED',
    'MODEL_BUDGET_EXCEEDED',
    'TOOL_BUDGET_EXCEEDED',
    'MODEL_UNAVAILABLE',
    'DEPENDENCY_UNAVAILABLE',
})


class _SearchQuestionBankArgs(BaseModel):
    focus_query: str = Field(min_length=1, max_length=400, description='Topic or gap to search in the question bank.')
    difficulty: Literal['easy', 'medium', 'hard'] | None = None
    question_type: QuestionType | None = None


def _noop(**_kwargs: Any) -> str:
    return ''


def build_interview_tools(state, dependencies, latest_user_turn, answer: str) -> list[StructuredTool]:
    """Assemble the scoped toolset available to the interviewer agent for this turn."""
    tools: list[StructuredTool] = []
    if getattr(dependencies, 'knowledge', None) is not None and state.current_question is not None:
        tools.append(StructuredTool.from_function(
            func=_noop,
            name='search_question_bank',
            description='Search question bank prompts for the current competency and target level (prompts only).',
            args_schema=_SearchQuestionBankArgs,
        ))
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
    dependencies,
    answer: str,
    trace=None,
    bank_question_ids: set[str] | None = None,
) -> str:
    """Execute one action tool under budget, scope, PII redaction, truncation, and telemetry."""
    # The name comes from the model, so the turn trace only repeats names of known tools.
    async with span('tool_call', name if name in _TRACED_TOOLS else 'unknown_tool') as handle:
        return await _run_action_tool(
            name, args, handle=handle, state=state, ctx=ctx, budget=budget,
            dependencies=dependencies, answer=answer, trace=trace,
            bank_question_ids=bank_question_ids if bank_question_ids is not None else set(),
        )


async def _run_action_tool(name, args, *, handle, state, ctx, budget, dependencies, answer, trace,
                           bank_question_ids) -> str:
    started = time.monotonic()
    status = 'ok'
    error_text: str | None = None
    redactor = Redactor(dependencies.privacy)

    try:
        budget.tool_execution()
        if name == 'search_question_bank':
            if (getattr(dependencies, 'knowledge', None) is None or state.current_question is None
                    or is_job_line(state.current_question.competency_id)):
                payload: Any = {'questions': []}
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
                questions = [q for q in questions if q.type != 'behavioral']
                bank_question_ids.update(q.question_id for q in questions)
                payload = {
                    'questions': [
                        q.model_dump(include={'question_id', 'competency_id', 'type', 'text'})
                        for q in questions
                    ]
                }
        elif name == REVISE_PLAN_TOOL:
            parsed = RevisePlanArgs.model_validate(await redactor.structure(args))
            remaining = state.config.duration_min * 60 - elapsed(state, dependencies.clock.now())
            try:
                revise_plan(state, parsed, remaining_seconds=remaining, bank_question_ids=bank_question_ids)
                payload = {'ok': True, 'upcoming_question_ids': [q.question_id for q in upcoming(state)],
                           'allowed_actions': sorted(allowed_actions(state, answer))}
            except PlanRejected as exc:
                status, error_text = 'error', 'PLAN_REJECTED'
                handle.fail(error_text)
                payload = {'error': 'PLAN_REJECTED', 'message': str(exc)}
        else:
            status = 'error'
            error_text = 'UNKNOWN_TOOL'
            handle.fail(error_text)
            payload = {'error': 'UNKNOWN_TOOL', 'tool': name}

        redacted = await redactor.structure(payload)
        serialized = json.dumps(redacted, ensure_ascii=False)
        if len(serialized) > MAX_OUTPUT_CHARS:
            serialized = serialized[:MAX_OUTPUT_CHARS - 3] + '...'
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
