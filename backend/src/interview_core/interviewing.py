"""The interview workflow: approving the scenario and answering candidate turns."""

from uuid import uuid4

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
from .turn_loop import GuardBlockResult, TurnLoop

__all__ = [
    'GuardBlockResult', 'InterviewWorkflow', 'allowed_actions', 'answer_signals', 'apply_decision',
    'time_expired_decision', 'validate_decision',
]


class InterviewWorkflow:
    def __init__(self, settings, dependencies):
        self.settings, self.d = settings, dependencies

    def start(self, state, scenario_digest: str | None):
        if state.status != 'READY' or not state.scenario:
            raise CoreError('INVALID_TRANSITION', status=409)
        digest = fingerprint(state.scenario)
        if scenario_digest is not None and digest != scenario_digest:
            raise CoreError('SCENARIO_CONFLICT', status=409)
        state.approved_scenario_digest = digest
        state.status, state.question_index = 'ACTIVE', 0
        state.active_since = self.d.clock.now()
        state.pending_question = state.current_question.text
        state.transcript.append(Turn(
            turn_id=str(uuid4()), role='assistant', question_id=state.current_question.question_id,
            text=state.pending_question,
        ))

    async def answer(self, state, answer, ctx, budget, *, user_turn: Turn | None = None) -> GuardBlockResult | None:
        return await TurnLoop(self.settings, self.d, state, answer, ctx, budget, user_turn=user_turn).run()
