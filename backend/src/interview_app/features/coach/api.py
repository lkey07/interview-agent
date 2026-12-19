"""REST endpoints of the coach page."""

from fastapi import FastAPI, Request
from pydantic import BaseModel, Field

from interview_core.contracts import CoachExercise, CoachFocus, CoachPlan, Principal
from interview_core.errors import CoreError

from .service import MAX_ANSWER_CHARS, MAX_ATTEMPTS, CoachService

# The solution is shown after this many failed attempts.
REVEAL_AFTER = 2


class AttemptInput(BaseModel):
    answer: str = Field(min_length=1, max_length=MAX_ANSWER_CHARS)


def _exercise_view(exercise: CoachExercise) -> dict:
    view = exercise.model_dump(mode="json", exclude={"checklist", "solution"})
    solution_shown = exercise.passed or len(exercise.attempts) >= REVEAL_AFTER
    return {**view, "passed": exercise.passed, "attempts_left": MAX_ATTEMPTS - len(exercise.attempts),
            "solution": exercise.solution if solution_shown else None}


def _focus_view(focus: CoachFocus) -> dict:
    # The candidate knows that the weak point is checked again, not with which question.
    view = focus.model_dump(mode="json", exclude={"recheck_question", "recheck_points", "past_tasks", "exercises"})
    return {**view, "exercises": [_exercise_view(exercise) for exercise in focus.exercises]}


def coach_view(status: str, plan: CoachPlan | None) -> dict:
    if plan is None or not plan.reviewed:
        return {"status": status, "plan": None}
    view = plan.model_dump(mode="json", exclude={"focuses", "reviewed"})
    return {"status": status, "plan": {**view, "interviews": len(plan.reviewed),
                                       "focuses": [_focus_view(focus) for focus in plan.focuses]}}


def register_coach_routes(app: FastAPI, *, coach: CoachService, identity) -> None:
    async def owner(request: Request) -> str:
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            raise CoreError("UNAUTHORIZED", status=401)
        principal: Principal = await identity.resolve(authorization[7:])
        return principal.owner_id

    @app.get("/api/v1/coach")
    async def get_plan(request: Request):
        return coach_view(*await coach.current(await owner(request)))

    @app.post("/api/v1/coach/review", status_code=202)
    async def retry_review(request: Request):
        """Try again after a review failed. Without an unseen interview this does nothing."""
        owner_id = await owner(request)
        coach.start(owner_id)
        return coach_view(*await coach.current(owner_id))

    @app.post("/api/v1/coach/exercises/{exercise_id}/attempts")
    async def attempt_exercise(exercise_id: str, body: AttemptInput, request: Request):
        return coach_view("ready", await coach.attempt(await owner(request), exercise_id, body.answer))
