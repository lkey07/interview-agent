"""REST endpoints for candidate long-term memory (view, update, delete) and progress dashboard."""

from __future__ import annotations

from fastapi import FastAPI, Request

from interview_app.features.feedback.schedule import (
    PracticeScheduleRequest,
    schedule_practice,
)
from interview_app.features.knowledge.catalog import load_catalog
from interview_core.contracts import (
    CandidateMemory,
    InterviewDateInput,
    MemoryUpdateInput,
    Principal,
)
from interview_core.design_problems import DESIGN_SIDES
from interview_core.errors import CoreError
from interview_core.job_lines import is_job_line
from interview_core.live_problems import LIVE_SIDES
from interview_core.memory_guard import (
    DEFAULT_RETENTION_DAYS,
    audit_memory_pii,
    build_progress_dashboard,
    iso_from_timestamp,
    sanitize_memory,
    weak_for_any_role,
)
from interview_core.ports import Clock, MemoryPort
from interview_core.story_topics import INTRO, STORY_TOPICS

_LEVEL_ORDER = {"intern": 0, "junior": 1, "middle": 2, "senior": 3}
# Asked in a behavioural interview, whatever the role.
_STORY_TOPICS = [{"competency_id": topic.topic_id, "titles": topic.titles, "levels": topic.levels}
                 for topic in (INTRO, *STORY_TOPICS)]
# What every live-coding and every system design interview is graded on.
_LIVE_TOPICS = [{"competency_id": side.side_id, "titles": side.titles} for side in (*LIVE_SIDES, *DESIGN_SIDES)]


def _list_available_competencies(catalog=None) -> list[dict]:
    active_catalog = catalog
    if active_catalog is None:
        try:
            active_catalog = load_catalog()
        except ValueError:
            return []
    competencies = getattr(active_catalog, "competencies", None)
    if not isinstance(competencies, dict):
        return []
    items = [
        {
            "competency_id": comp.competency_id,
            "title": (comp.title or "").strip() or comp.competency_id,
            "titles": comp.titles,
            "description": comp.description,
            "role": comp.role,
            "level": comp.level,
        }
        for comp in competencies.values()
    ]
    items.sort(key=lambda item: (item["role"], _LEVEL_ORDER.get(item["level"], 99), item["competency_id"]))
    return items


def register_memory_routes(
    app: FastAPI,
    *,
    memory_store: MemoryPort,
    identity,
    clock: Clock,
    catalog=None,
) -> None:
    async def resolve_principal(request: Request) -> Principal:
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            raise CoreError("UNAUTHORIZED", status=401)
        try:
            return await identity.resolve(authorization[7:])
        except (CoreError, ValueError, TypeError, KeyError, RuntimeError):
            raise CoreError("UNAUTHORIZED", status=401) from None

    @app.get("/api/v1/memory")
    async def get_memory(request: Request):
        principal = await resolve_principal(request)
        memory = await memory_store.memory_read(principal.owner_id)
        dashboard = build_progress_dashboard(memory, principal.owner_id)
        return {
            "exists": memory is not None,
            "memory": memory.model_dump(mode="json") if memory is not None else None,
            "dashboard": dashboard.model_dump(mode="json"),
            "available_competencies": _list_available_competencies(catalog),
            "story_topics": _STORY_TOPICS,
            "live_topics": _LIVE_TOPICS,
        }

    @app.put("/api/v1/memory")
    async def update_memory(body: MemoryUpdateInput, request: Request):
        principal = await resolve_principal(request)
        existing = await memory_store.memory_read(principal.owner_id)
        now_ts = clock.now()

        if existing is None:
            retention_days = body.retention_days or DEFAULT_RETENTION_DAYS
            draft = CandidateMemory(
                candidate_id=principal.owner_id,
                target_role=(body.target_role or "").strip(),
                target_level=body.target_level or "junior",
                weak_competencies=[
                    item.strip() for item in (body.weak_competencies or []) if item.strip()
                ],
                sessions=[],
                improvement_plan=(body.improvement_plan or "").strip(),
                candidate_note=(body.candidate_note or "").strip(),
                retention_days=retention_days,
                updated_at=iso_from_timestamp(now_ts),
                expires_at=iso_from_timestamp(now_ts + retention_days * 86400),
            )
        else:
            new_role = (
                body.target_role.strip()
                if body.target_role is not None
                else existing.target_role
            )
            role_changed = bool(
                body.target_role is not None
                and existing.target_role
                and new_role.casefold() != existing.target_role.strip().casefold()
            )
            if body.weak_competencies is not None:
                weak_competencies = list(
                    dict.fromkeys(item.strip() for item in body.weak_competencies if item.strip())
                )
            elif role_changed:
                weak_competencies = weak_for_any_role(existing.weak_competencies)
            else:
                weak_competencies = list(existing.weak_competencies)

            if body.improvement_plan is not None:
                improvement_plan = body.improvement_plan.strip()
            elif role_changed:
                improvement_plan = ""
            else:
                improvement_plan = existing.improvement_plan

            if body.candidate_note is not None:
                candidate_note = body.candidate_note.strip()
            elif role_changed:
                candidate_note = ""
            else:
                candidate_note = existing.candidate_note

            told = list(existing.told)
            if body.told is not None:
                wording = {item.note_id: item.text.strip() for item in body.told}
                told = [note.model_copy(update={"text": wording[note.note_id]})
                        for note in told if wording.get(note.note_id)]

            retention_days = (
                body.retention_days if body.retention_days is not None else existing.retention_days
            )
            draft = CandidateMemory(
                candidate_id=principal.owner_id,
                target_role=new_role,
                target_level=body.target_level or existing.target_level,
                weak_competencies=weak_competencies,
                sessions=list(existing.sessions),
                improvement_plan=improvement_plan,
                candidate_note=candidate_note,
                job_targets=list(existing.job_targets),
                told=told,
                retention_days=retention_days,
                updated_at=iso_from_timestamp(now_ts),
                expires_at=iso_from_timestamp(now_ts + retention_days * 86400),
            )

        clean_memory, sanitized_types = sanitize_memory(draft)
        violations = audit_memory_pii(clean_memory)
        if violations:
            raise CoreError("MEMORY_PII_DETECTED", status=422, detail={"violations": violations})
        saved = await memory_store.memory_write(principal.owner_id, clean_memory)
        dashboard = build_progress_dashboard(saved, principal.owner_id)
        return {
            "exists": True,
            "memory": saved.model_dump(mode="json"),
            "dashboard": dashboard.model_dump(mode="json"),
            "sanitized_pii_types": sanitized_types,
            "available_competencies": _list_available_competencies(catalog),
            "story_topics": _STORY_TOPICS,
            "live_topics": _LIVE_TOPICS,
        }

    @app.put("/api/v1/memory/job-targets/{jd_id}")
    async def set_interview_date(jd_id: str, body: InterviewDateInput, request: Request):
        principal = await resolve_principal(request)
        memory = await memory_store.memory_read(principal.owner_id)
        targets = memory.job_targets if memory is not None else []
        if not any(item.jd_id == jd_id for item in targets):
            raise CoreError("JOB_TARGET_NOT_FOUND", status=404)
        saved = await memory_store.memory_write(principal.owner_id, memory.model_copy(update={
            "job_targets": [
                item.model_copy(update={"interview_date": body.interview_date})
                if item.jd_id == jd_id else item
                for item in targets
            ],
        }))
        return build_progress_dashboard(saved, principal.owner_id).model_dump(mode="json")

    @app.delete("/api/v1/memory/job-targets/{jd_id}")
    async def forget_job_target(jd_id: str, request: Request):
        """Takes one job description off the readiness map; the interviews and scores stay."""
        principal = await resolve_principal(request)
        memory = await memory_store.memory_read(principal.owner_id)
        targets = memory.job_targets if memory is not None else []
        kept = [item for item in targets if item.jd_id != jd_id]
        if len(kept) == len(targets):
            raise CoreError("JOB_TARGET_NOT_FOUND", status=404)
        lines = {item.competency_id for target in kept for item in target.requirements}
        saved = await memory_store.memory_write(principal.owner_id, memory.model_copy(update={
            "job_targets": kept,
            "weak_competencies": [
                cid for cid in memory.weak_competencies if not is_job_line(cid) or cid in lines
            ],
        }))
        return build_progress_dashboard(saved, principal.owner_id).model_dump(mode="json")

    @app.delete("/api/v1/memory")
    async def delete_memory(request: Request):
        principal = await resolve_principal(request)
        deleted = await memory_store.memory_delete(principal.owner_id)
        return {"deleted": deleted, "candidate_id": principal.owner_id}

    @app.get("/api/v1/memory/progress")
    async def get_progress_dashboard(request: Request):
        principal = await resolve_principal(request)
        memory = await memory_store.memory_read(principal.owner_id)
        return build_progress_dashboard(memory, principal.owner_id).model_dump(mode="json")

    @app.post("/api/v1/memory/schedule-practice")
    async def create_practice_schedule(body: PracticeScheduleRequest, request: Request):
        principal = await resolve_principal(request)
        memory = await memory_store.memory_read(principal.owner_id)
        result = await schedule_practice(body, memory=memory, clock=clock)
        return result.model_dump(mode="json")
