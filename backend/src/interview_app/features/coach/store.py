"""Coach plans in PostgreSQL."""

import asyncio

from sqlalchemy import text
from sqlalchemy.engine import Engine

from interview_core.contracts import CoachPlan, ExerciseAttempt


class CoachStore:
    def __init__(self, engine: Engine):
        self.engine = engine

    async def load(self, owner_id: str, role: str, level: str) -> CoachPlan | None:
        def read():
            with self.engine.connect() as db:
                return db.execute(text("SELECT data FROM coach_plans WHERE candidate_id = :owner AND role = :role "
                                       "AND level = :level"), {"owner": owner_id, "role": role, "level": level}).scalar()

        data = await asyncio.to_thread(read)
        return CoachPlan.model_validate(data) if data else None

    async def save(self, owner_id: str, plan: CoachPlan) -> None:
        def write():
            with self.engine.begin() as db:
                db.execute(text("""
                    INSERT INTO coach_plans (candidate_id, role, level, data)
                    VALUES (:owner, :role, :level, CAST(:data AS jsonb))
                    ON CONFLICT (candidate_id, role, level)
                    DO UPDATE SET data = EXCLUDED.data, updated_at = CURRENT_TIMESTAMP
                """), {"owner": owner_id, "role": plan.role, "level": plan.level, "data": plan.model_dump_json()})

        await asyncio.to_thread(write)

    async def add_attempt(self, owner_id: str, role: str, level: str, exercise_id: str,
                          attempt: ExerciseAttempt) -> CoachPlan | None:
        """Add one attempt to the stored plan; None when the exercise is no longer part of it."""
        def write():
            key = {"owner": owner_id, "role": role, "level": level}
            with self.engine.begin() as db:
                data = db.execute(text("SELECT data FROM coach_plans WHERE candidate_id = :owner AND role = :role "
                                       "AND level = :level FOR UPDATE"), key).scalar()
                plan = CoachPlan.model_validate(data) if data else None
                exercise = plan and find_exercise(plan, exercise_id)
                if not exercise:
                    return None
                exercise.attempts.append(attempt)
                db.execute(text("UPDATE coach_plans SET data = CAST(:data AS jsonb), updated_at = CURRENT_TIMESTAMP "
                                "WHERE candidate_id = :owner AND role = :role AND level = :level"),
                           {**key, "data": plan.model_dump_json()})
                return plan

        return await asyncio.to_thread(write)


def find_exercise(plan: CoachPlan, exercise_id: str):
    return next((exercise for focus in plan.active for exercise in focus.exercises
                 if exercise.exercise_id == exercise_id), None)
