"""The interview workflow: approving the scenario and answering candidate turns."""

from typing import TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph

from .contracts import Turn
from .decisions import (
    allowed_actions,
    answer_signals,
    apply_decision,
    time_expired_decision,
    validate_decision,
)
from .errors import CoreError
from .sessions import fingerprint
from .telemetry import trace_scope
from .turn_loop import GuardBlockResult, TurnLoop

__all__ = [
    'GuardBlockResult', 'InterviewWorkflow', 'allowed_actions', 'answer_signals', 'apply_decision',
    'time_expired_decision', 'validate_decision',
]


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
            return await TurnLoop(self.settings, self.d, state, answer, ctx, budget, user_turn=user_turn).run()
