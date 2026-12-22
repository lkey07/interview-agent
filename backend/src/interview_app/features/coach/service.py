"""Runs the coach after an interview, in the background, and checks practice answers."""

import asyncio
from contextlib import contextmanager
from uuid import uuid4

from interview_app.utils.logging_config import get_logger
from interview_core.coaching import check_answer, review
from interview_core.contracts import CallContext, CandidateMemory, CoachPlan
from interview_core.errors import CoreError
from interview_core.ports import MemoryPort, SessionStore
from interview_core.service import CoreDependencies
from interview_core.telemetry import record_event, start_trace_scope, stop_trace_scope

from .store import CoachStore, find_exercise

logger = get_logger(__name__)

MAX_ATTEMPTS = 5
MAX_ANSWER_CHARS = 8_000


class CoachService:
    """One review at a time per candidate. A review missed by a restart runs when the plan is next opened."""

    def __init__(self, store: CoachStore, sessions: SessionStore, memory: MemoryPort, settings,
                 dependencies: CoreDependencies):
        self.store, self.sessions, self.memory = store, sessions, memory
        self.settings, self.d = settings, dependencies
        self._reviews: dict[str, asyncio.Task] = {}
        self._failed: set[str] = set()
        self._checking: set[str] = set()

    @contextmanager
    def _trace(self, owner_id: str, session_id: str):
        run_id = f"coach-{uuid4()}"
        token = start_trace_scope(user_id=owner_id, session_id=session_id, run_id=run_id)
        try:
            yield CallContext(owner_id=owner_id, session_id=session_id, run_id=run_id, operation_id=run_id)
        finally:
            stop_trace_scope(token)

    # -- reviews -------------------------------------------------------------------------------

    def start(self, owner_id: str) -> None:
        """Let the coach catch up with the interviews it has not seen."""
        if owner_id not in self._reviews:
            self._failed.discard(owner_id)
            task = self._reviews[owner_id] = asyncio.create_task(self._catch_up(owner_id))
            task.add_done_callback(lambda _task: self._reviews.pop(owner_id, None))

    async def _catch_up(self, owner_id: str) -> None:
        try:
            # An interview can finish while the coach is still busy with the one before.
            while (memory := await self.memory.memory_read(owner_id)) and await self._review(owner_id, memory):
                pass
        except Exception as exc:
            self._failed.add(owner_id)
            logger.warning("The coach could not update a plan", exc_info=True)
            await record_event("error", "coach_review", session_id="coach", run_id="coach", status="error",
                               error=getattr(exc, "code", None) or type(exc).__name__, sink=self.d.trace)

    async def _review(self, owner_id: str, memory: CandidateMemory) -> bool:
        """Learn from the unseen interviews; False when there are none."""
        plan = await self._plan(owner_id, memory)
        unseen = self._unseen(plan, memory)
        if not unseen:
            return False
        states = [state for session_id in unseen if (state := await self._load(owner_id, session_id)) and state.report]
        if states:
            with self._trace(owner_id, states[-1].session_id) as ctx:
                plan = await review(plan, states, memory, ctx, self.settings, self.d,
                                    load=lambda session_id: self._load(owner_id, session_id))
        plan.reviewed = list(dict.fromkeys([*plan.reviewed, *unseen]))
        await self.store.save(owner_id, plan)
        return True

    async def _plan(self, owner_id: str, memory: CandidateMemory) -> CoachPlan:
        return (await self.store.load(owner_id, memory.target_role, memory.target_level)
                or CoachPlan(role=memory.target_role, level=memory.target_level))

    @staticmethod
    def _unseen(plan: CoachPlan, memory: CandidateMemory) -> list[str]:
        # The coach teaches technical points; a story is practised by telling it again.
        return [item.session_id for item in memory.sessions
                if (item.role, item.level) == (plan.role, plan.level) and item.kind == 'technical'
                and item.session_id not in plan.reviewed]

    async def _load(self, owner_id: str, session_id: str):
        try:
            return await self.sessions.get_owned(session_id, owner_id)
        except CoreError:
            return None  # Interviews are deleted before long-term memory is.

    # -- what the candidate does ---------------------------------------------------------------

    async def current(self, owner_id: str) -> tuple[str, CoachPlan | None]:
        """The state of the coach ('empty', 'working', 'failed' or 'ready') and the plan so far."""
        memory = await self.memory.memory_read(owner_id)
        if memory is None or not memory.target_role:
            return "empty", None
        plan = await self._plan(owner_id, memory)
        if self._unseen(plan, memory) and owner_id not in self._failed:
            self.start(owner_id)
        status = ("working" if owner_id in self._reviews else "failed" if owner_id in self._failed
                  else "ready" if plan.reviewed else "empty")
        return status, plan

    async def attempt(self, owner_id: str, exercise_id: str, answer: str) -> CoachPlan:
        status, plan = await self.current(owner_id)
        if status == "working":
            raise CoreError("COACH_WORKING", status=409, retryable=True)
        exercise = plan and find_exercise(plan, exercise_id)
        if not exercise:
            raise CoreError("EXERCISE_NOT_FOUND", status=404)
        if exercise.passed or len(exercise.attempts) >= MAX_ATTEMPTS or exercise_id in self._checking:
            raise CoreError("EXERCISE_CLOSED", status=409)
        self._checking.add(exercise_id)
        try:
            # The sandbox queue belongs to an interview, so practice code runs under the latest one.
            with self._trace(owner_id, plan.reviewed[-1]) as ctx:
                result = await check_answer(exercise, answer, plan.language, ctx, self.settings, self.d)
            saved = await self.store.add_attempt(owner_id, plan.role, plan.level, exercise_id, result)
        finally:
            self._checking.discard(exercise_id)
        if saved is None:
            raise CoreError("EXERCISE_NOT_FOUND", status=404)
        return saved
