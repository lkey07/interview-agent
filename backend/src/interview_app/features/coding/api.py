"""LeetCode-style Python coding sandbox tailored to each individual interview session."""

import asyncio
import hashlib
import json
import logging
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from interview_core.config import DEFAULT_TOKEN_BUDGETS
from interview_core.contracts import CallContext, SessionState
from interview_core.errors import CoreError
from interview_core.observability import RunMeasurement
from interview_core.prompt_guard import blocked_user_message
from interview_core.sessions import coding_remaining
from interview_core.telemetry import (
    record_event,
    start_event_collection,
    start_trace_scope,
    stop_event_collection,
    stop_trace_scope,
)

from .agent import CodingAssessmentAgent, PostgresCodingSandboxAdapter
from .bank import PROBLEMS, VERSION, validate_custom_input
from .bank_en import localize_problem
from .explanation import (
    assess_answer,
    generate_coding_review,
    unavailable_message,
)
from .review import asks_about_hidden_tests, candidate_attempt, hidden_help, make_review

logger = logging.getLogger(__name__)

CODING_QUEUE_LOCK = text("SELECT pg_advisory_xact_lock(70422158)")

DIFFICULTY_MATRIX: dict[str, dict[str, tuple[str, ...]]] = {
    "short": {
        "intern": ("easy",),
        "junior": ("easy",),
        "middle": ("medium",),
        "senior": ("medium",),
    },
    "standard": {
        "intern": ("easy", "easy"),
        "junior": ("easy", "medium"),
        "middle": ("medium", "medium"),
        "senior": ("medium", "hard"),
    },
    "extended": {
        "intern": ("easy", "easy", "medium"),
        "junior": ("easy", "medium", "medium"),
        "middle": ("medium", "medium", "hard"),
        "senior": ("medium", "hard", "hard"),
    },
}


def duration_bucket(minutes: int) -> str:
    if minutes >= 60:
        return "extended"
    if minutes >= 45:
        return "standard"
    return "short"


def difficulty_plan(level: str | None, minutes: int) -> list[str]:
    normalized_level = (level or "junior").lower()
    if normalized_level not in ("intern", "junior", "middle", "senior"):
        normalized_level = "middle" if normalized_level == "mid" else "junior"
    bucket = duration_bucket(minutes)
    return list(DIFFICULTY_MATRIX[bucket][normalized_level])


CODING_MINUTES_BY_DIFFICULTY = {"easy": 10, "medium": 20, "hard": 30}


def coding_duration_seconds(state: SessionState) -> int:
    grades = difficulty_plan(state.config.level, state.config.duration_min)
    return 60 * sum(CODING_MINUTES_BY_DIFFICULTY[grade] for grade in grades)


def assigned(
    session_id: str,
    level: str | None,
    minutes: int,
    role: str | None = None,
) -> list[dict[str, Any]]:
    """Deterministically select distinct problems tailored to one interview session.

    Selection depends on (level, duration_min) for count and difficulty progression,
    prefers problems matching the session's role, and uses session_id so every
    interview session receives its own stable, unique set of coding challenges.
    """
    grades = difficulty_plan(level, minutes)
    picked: list[dict[str, Any]] = []
    picked_ids: set[str] = set()
    role_key = (role or "").strip()

    for grade in grades:
        candidates = [
            p
            for p in PROBLEMS.values()
            if p["difficulty"] == grade and p["id"] not in picked_ids
        ]
        chosen = min(
            candidates,
            key=lambda p: (
                0 if role_key and role_key in p.get("roles", ()) else 1,
                hashlib.sha256(
                    f"{session_id}/{VERSION}/{role_key}/{grade}/{p['id']}".encode()
                ).digest(),
            ),
        )
        picked.append(chosen)
        picked_ids.add(chosen["id"])
    return picked


def bank_breakdown() -> dict[str, int]:
    counts = {"easy": 0, "medium": 0, "hard": 0}
    for problem in PROBLEMS.values():
        counts[problem["difficulty"]] += 1
    return counts


class Explanation(BaseModel):
    answer: str = Field(min_length=1, max_length=3000)


class Attempt(BaseModel):
    id: UUID
    problem_id: str = Field(max_length=80)
    mode: Literal["run", "submit"]
    source: str = Field(min_length=1, max_length=24000)
    custom_cases: list[dict[str, Any]] | None = Field(default=None, max_length=8)


PUBLIC_FIELDS = (
    "id",
    "leetcode_number",
    "title",
    "difficulty",
    "topics",
    "method_name",
    "params",
    "statement",
    "constraints",
    "hints",
    "starter",
    "public",
    "private_count",
    "total_count",
)


def accepted_problems(db, session_id):
    return set(db.scalars(text("""
        SELECT DISTINCT problem_id FROM coding_submissions
        WHERE session_id=:sid AND version=:version AND mode='submit'
          AND result->>'verdict'='Accepted'
    """), {"sid": session_id, "version": VERSION}))


def submitted_attempts(db, session_id, language: str = "vi"):
    # For pre-policy rows, keep the best graded submission, breaking ties by recency.
    rows = db.execute(text("""
        SELECT DISTINCT ON (problem_id) id::text AS id, problem_id, version, mode, result,
               review, CASE WHEN official THEN source END AS source, created_at
        FROM coding_submissions WHERE session_id=:sid AND version=:version AND mode='submit'
        ORDER BY problem_id, official DESC,
            CASE WHEN result->>'verdict'='Accepted' THEN 2
                 WHEN result IS NOT NULL AND result->>'verdict'<>'Judge Error' THEN 1 ELSE 0 END DESC,
            (result->>'passed')::int DESC NULLS LAST, created_at DESC, id DESC
    """), {"sid": session_id, "version": VERSION}).mappings()
    return {row["problem_id"]: candidate_attempt(row, language=language) for row in rows}


def coding_report(engine, clock, state: SessionState):
    problems = assigned(state.session_id, state.config.level, state.config.duration_min, state.config.role)
    with engine.connect() as db:
        current = coding_session(db, state.session_id, state.owner_id)
        expired = coding_remaining(current, clock.now()) == 0
        if expired:
            # Include all submissions whose enqueue passed the deadline check but has
            # not yet committed. Acquire locks in the same order as enqueue.
            db.execute(CODING_QUEUE_LOCK)
        rows = db.execute(
            text("""
                SELECT problem_id, result, review, id::text FROM coding_submissions
                WHERE session_id=:sid AND version=:version AND mode='submit'
                  AND problem_id = ANY(:problem_ids) ORDER BY created_at DESC, id DESC
            """),
            {"sid": state.session_id, "version": VERSION, "problem_ids": [p["id"] for p in problems]},
        ).all()

    totals = {p["id"]: p["total_count"] for p in problems}
    best: dict[str, int] = {}
    reviews = {}
    system_errors = set()
    pending = False
    for problem_id, result, review, attempt_id in rows:
        if result is None:
            pending = True
            continue
        if result.get("verdict") == "Judge Error":
            system_errors.add(problem_id)
            continue
        total = totals[problem_id]
        if result.get("verdict") == "Accepted":
            passed = total
        else:
            count = result.get("passed")
            passed = min(total, max(0, count)) if type(count) is int else 0
        if passed > best.get(problem_id, -1):
            best[problem_id] = passed
            reviews[problem_id] = {"review": review, "attempt_id": attempt_id, "runtime_ms": result.get("runtime_ms")}

    if pending or (not expired and len(set(best) | system_errors) != len(problems)):
        return None
    return [
        {
            "problem_id": p["id"],
            "title": p["title"],
            "tests_passed": best.get(p["id"], 0),
            "system_error": p["id"] in system_errors and p["id"] not in best,
            "tests_total": 0 if p["id"] in system_errors and p["id"] not in best else p["total_count"],
            **(reviews.get(p["id"]) or {}),
            "submitted": p["id"] in best,
        }
        for p in problems
    ]


def coding_session(db, session_id, owner):
    state = db.execute(
        text(
            """
            SELECT state->>'status' AS status,
                   (state->>'coding_paused')::boolean AS coding_paused,
                   (state->>'coding_deadline')::double precision AS coding_deadline,
                   (state->>'coding_paused_at')::double precision AS coding_paused_at,
                   state->'config'->>'role' AS role,
                   state->'config'->>'level' AS level,
                   COALESCE(state->'config'->>'language', 'vi') AS language,
                   (state->'config'->>'duration_min')::int AS minutes
            FROM interview_sessions WHERE id=:sid AND owner_id=:owner FOR SHARE
            """
        ),
        {"sid": session_id, "owner": owner},
    ).first()
    if state is None:
        raise CoreError("SESSION_NOT_FOUND", status=404)
    return state


def needs_review_enrichment(review: dict[str, Any] | None, language: str = "vi") -> bool:
    if not isinstance(review, dict) or review.get("answer"):
        return False
    source_type = review.get("source_type")
    return source_type in (None, "ast_pending") or (review.get("language") or "vi") != language


def coding_router(store, identity, clock, model=None, privacy=None, prompt_guard=None, coding_sandbox=None):
    engine = store.engine
    sandbox_port = coding_sandbox or PostgresCodingSandboxAdapter(engine, clock)
    with engine.begin() as db:
        db.exec_driver_sql(Path(__file__).with_name("schema.sql").read_text())
    router = APIRouter(prefix="/api/v1/coding/{session_id}")

    async def user(request):
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            raise CoreError("UNAUTHORIZED", status=401)
        return await identity.resolve(auth[7:])

    def session(db, session_id, owner):
        state = coding_session(db, session_id, owner)
        if state.status not in ("FINISHING", "COMPLETED"):
            raise CoreError("INTERVIEW_NOT_FINISHED", status=409)
        if state.coding_paused:
            raise CoreError("CODING_PAUSED", status=409)
        return state

    review_locks: dict[str, asyncio.Lock] = {}

    async def _enrich_review(
        session_id: str, owner_id: str, row: dict[str, Any], *, language: str = "vi"
    ) -> dict[str, Any]:
        """Generate a context-aware coding follow-up question once per official submission."""
        result = row.get("result")
        review = row.get("review")
        source = row.get("source")
        if (
            row.get("mode") != "submit"
            or not isinstance(result, dict)
            or result.get("verdict") == "Judge Error"
            or not source
            or not needs_review_enrichment(review, language)
        ):
            return row

        attempt_key = str(row["id"])
        lock = review_locks.setdefault(attempt_key, asyncio.Lock())
        try:
            async with lock:
                with engine.connect() as db:
                    fresh = db.execute(
                        text("""
                            SELECT review, problem_id FROM coding_submissions
                            WHERE id=:id AND session_id=:sid
                        """),
                        {"id": attempt_key, "sid": session_id},
                    ).first()
                    if not fresh or not needs_review_enrichment(fresh.review, language):
                        return {**row, "review": fresh.review if fresh else review}
                    used_rows = db.execute(
                        text("""
                            SELECT DISTINCT review->>'category'
                            FROM coding_submissions
                            WHERE session_id=:sid AND version=:version AND mode='submit'
                              AND id <> :id AND review IS NOT NULL AND review->>'category' IS NOT NULL
                        """),
                        {"sid": session_id, "version": VERSION, "id": attempt_key},
                    ).scalars().all()
                    used_categories = tuple(c for c in used_rows if c)

                problem = localize_problem(PROBLEMS.get(row["problem_id"], {}), language)
                verdict = str(result.get("verdict") or "")
                ast_fallback = make_review(
                    source, verdict, avoid_categories=used_categories, language=language
                )

                save_run = getattr(store, "save_observability_run", None)
                run_id = str(uuid5(NAMESPACE_URL, f"interview-agent/coding-question/{attempt_key}"))
                measurement = (
                    RunMeasurement(
                        run_id,
                        "coding_review",
                        time.time(),
                        token_budget=DEFAULT_TOKEN_BUDGETS["coding_review"],
                    )
                    if save_run
                    else None
                )
                started = time.monotonic()
                collected, collector_token = start_event_collection()
                scope_token = start_trace_scope(user_id=owner_id, session_id=session_id, run_id=run_id)
                enriched = {**ast_fallback, "source_type": "ast", "language": language}
                try:
                    await record_event(
                        "skill",
                        "coding-assessment",
                        session_id=session_id,
                        run_id=run_id,
                        details={
                            "stage": "question",
                            "skill_version": "3.0.0",
                            "problem_id": row["problem_id"],
                            "agent_tool_loop": bool(model is not None and hasattr(model, "invoke_tools")),
                        },
                    )
                    if model is not None and hasattr(model, "invoke_tools"):
                        agent = CodingAssessmentAgent(model, sandbox_port, privacy)
                        agent_ctx = CallContext(
                            owner_id=owner_id,
                            session_id=session_id,
                            run_id=run_id,
                            operation_id=f"coding_review:{attempt_key}",
                        )
                        enriched = await agent.generate_followup_question(
                            agent_ctx,
                            problem=problem,
                            source=source,
                            attempt_id=attempt_key,
                            verdict=verdict,
                            passed=result.get("passed"),
                            total=result.get("total"),
                            runtime_ms=result.get("runtime_ms"),
                            ast_review=ast_fallback,
                            used_categories=used_categories,
                            language=language,
                        )
                        tool_calls_used = enriched.pop("tool_calls_used", [])
                        enriched.pop("sandbox_result", None)
                        if "run_code_in_sandbox" not in tool_calls_used:
                            await record_event(
                                "tool_call",
                                "run_code_in_sandbox",
                                session_id=session_id,
                                run_id=run_id,
                                duration_ms=float(result.get("runtime_ms") or 0.0),
                                status="error" if verdict == "Judge Error" else "ok",
                                error="JUDGE_ERROR" if verdict == "Judge Error" else None,
                                details={
                                    "phase": "graded",
                                    "attempt_id": attempt_key,
                                    "problem_id": row["problem_id"],
                                    "mode": "submit",
                                    "verdict": verdict,
                                    "passed": result.get("passed"),
                                    "failed": result.get("failed"),
                                    "total": result.get("total"),
                                    "errors": result.get("errors"),
                                    "timeout": bool(result.get("timeout")),
                                    "stdout_truncated": bool(result.get("stdout_truncated")),
                                    "runtime_ms": result.get("runtime_ms"),
                                },
                            )
                    else:
                        await record_event(
                            "tool_call",
                            "run_code_in_sandbox",
                            session_id=session_id,
                            run_id=run_id,
                            duration_ms=float(result.get("runtime_ms") or 0.0),
                            status="error" if verdict == "Judge Error" else "ok",
                            error="JUDGE_ERROR" if verdict == "Judge Error" else None,
                            details={
                                "phase": "graded",
                                "attempt_id": attempt_key,
                                "problem_id": row["problem_id"],
                                "mode": "submit",
                                "verdict": verdict,
                                "passed": result.get("passed"),
                                "failed": result.get("failed"),
                                "total": result.get("total"),
                                "errors": result.get("errors"),
                                "timeout": bool(result.get("timeout")),
                                "stdout_truncated": bool(result.get("stdout_truncated")),
                                "runtime_ms": result.get("runtime_ms"),
                            },
                        )
                        enriched = await generate_coding_review(
                            model,
                            privacy,
                            problem=problem,
                            source=source,
                            verdict=verdict,
                            passed=result.get("passed"),
                            total=result.get("total"),
                            runtime_ms=result.get("runtime_ms"),
                            ast_review=ast_fallback,
                            used_categories=used_categories,
                            language=language,
                        )
                    enriched["language"] = language
                    await record_event(
                        "step",
                        "coding_question_generated",
                        session_id=session_id,
                        run_id=run_id,
                        details={
                            "stage": "question",
                            "problem_id": row["problem_id"],
                            "category": enriched.get("category"),
                            "source_type": enriched.get("source_type"),
                        },
                    )
                    if measurement:
                        measurement.status = "success"
                        measurement.error_code = None
                except Exception:
                    if measurement:
                        measurement.status = "error"
                        measurement.error_code = "CODING_QUESTION_FAILED"
                finally:
                    stop_trace_scope(scope_token)
                    stop_event_collection(collector_token)
                    if measurement and save_run:
                        try:
                            ended_at = measurement.started_at + (time.monotonic() - started)
                            await save_run(owner_id, session_id, measurement.summarize(collected, ended_at))
                        except Exception:
                            logger.warning("Could not persist coding question observability run", exc_info=True)

                with engine.begin() as db:
                    updated = db.execute(
                        text("""
                            UPDATE coding_submissions
                            SET review=CAST(:review AS jsonb)
                            WHERE id=:id AND session_id=:sid AND (review->>'answer') IS NULL
                            RETURNING review
                        """),
                        {"id": attempt_key, "sid": session_id, "review": json.dumps(enriched)},
                    ).scalar()
                return {**row, "review": updated if updated is not None else enriched}
        finally:
            if not lock.locked() and review_locks.get(attempt_key) is lock:
                review_locks.pop(attempt_key, None)

    @router.get("")
    async def exercises(session_id: str, request: Request):
        principal = await user(request)
        with engine.connect() as db:
            state = session(db, session_id, principal.owner_id)
            if state.coding_deadline is None:
                raise CoreError("CODING_NOT_STARTED", status=409)
            lang = getattr(state, "language", None) or "vi"
            problems = assigned(session_id, state.level, state.minutes, state.role)
            solved = accepted_problems(db, session_id)
            submissions = submitted_attempts(db, session_id, language=lang)
            rows = (
                db.execute(
                    text(
                        """
                        SELECT id::text AS id, problem_id, version, mode, result, review, created_at
                        FROM coding_submissions
                        WHERE session_id=:sid AND version=:version
                        ORDER BY created_at DESC LIMIT 30
                        """
                    ),
                    {"sid": session_id, "version": VERSION},
                )
                .mappings()
                .all()
            )
        # Ensure any completed official submission gets its enriched follow-up question once.
        enriched_by_id: dict[str, dict[str, Any]] = {}
        for pid, item in list(submissions.items()):
            if needs_review_enrichment(item.get("review"), lang):
                enriched_item = await _enrich_review(session_id, principal.owner_id, item, language=lang)
                submissions[pid] = candidate_attempt(enriched_item, language=lang)
                enriched_by_id[str(item["id"])] = enriched_item["review"]
        history = []
        for r in rows:
            item = dict(r)
            if str(item["id"]) in enriched_by_id:
                item["review"] = enriched_by_id[str(item["id"])]
            history.append(candidate_attempt(item, language=lang))
        return {
            "problems": [
                localize_problem({key: p[key] for key in PUBLIC_FIELDS}, lang)
                for p in problems
            ],
            "session_profile": {
                "role": state.role,
                "level": state.level,
                "language": lang,
                "duration_min": state.minutes,
                "difficulty_plan": difficulty_plan(state.level, state.minutes),
                "bank_size": len(PROBLEMS),
                "bank_breakdown": bank_breakdown(),
            },
            "version": VERSION,
            "solved_ids": sorted(solved),
            "submissions": submissions,
            "history": history,
        }

    @router.get("/{attempt_id}")
    async def progress(session_id: str, attempt_id: UUID, request: Request):
        principal = await user(request)
        with engine.connect() as db:
            state = session(db, session_id, principal.owner_id)
            lang = getattr(state, "language", None) or "vi"
            row = (
                db.execute(
                    text(
                        """
                        SELECT j.id::text AS id, j.problem_id, j.version, j.mode, j.result, j.review, CASE WHEN j.official THEN j.source END AS source, j.created_at
                        FROM coding_submissions j
                        JOIN interview_sessions s ON s.id=j.session_id
                        WHERE j.id=:id AND s.id=:sid AND s.owner_id=:owner
                        """
                    ),
                    {"id": attempt_id, "sid": session_id, "owner": principal.owner_id},
                )
                .mappings()
                .first()
            )
        if row is None:
            raise CoreError("SUBMISSION_NOT_FOUND", status=404)
        enriched = await _enrich_review(session_id, principal.owner_id, dict(row), language=lang)
        return candidate_attempt(enriched, language=lang)

    @router.post("/{attempt_id}/explanation")
    async def explain(session_id: str, attempt_id: UUID, body: Explanation, request: Request):
        principal = await user(request)
        answer = body.answer.strip()
        if not answer:
            raise CoreError("EMPTY_EXPLANATION", status=422)
        with engine.connect() as db:
            state = session(db, session_id, principal.owner_id)
            lang = getattr(state, "language", None) or "vi"
            preview = db.execute(text("""
                SELECT review, problem_id, source, official FROM coding_submissions WHERE id=:id AND session_id=:sid
                  AND mode='submit' AND result IS NOT NULL AND result->>'verdict' <> 'Judge Error'
            """), {"id": attempt_id, "sid": session_id}).first()
            if not preview or not preview.review:
                raise CoreError("SUBMISSION_NOT_FOUND", status=404)
            if not preview.official and submitted_attempts(db, session_id, language=lang)[preview.problem_id]["id"] != str(attempt_id):
                raise CoreError("SUBMISSION_NOT_FOUND", status=404)
            if preview.review.get("answer") == answer:
                return preview.review
            if preview.review.get("answer"):
                raise CoreError("EXPLANATION_ALREADY_SAVED", status=409)
            if asks_about_hidden_tests(answer):
                await record_event(
                    "step",
                    "coding_hidden_test_guard",
                    user_id=principal.owner_id,
                    session_id=session_id,
                    run_id=str(uuid5(NAMESPACE_URL, f"interview-agent/coding-guard/{attempt_id}")),
                    details={
                        "blocked": True,
                        "flag": "hidden_test_query",
                        "problem_id": preview.problem_id,
                        "language": lang,
                    },
                )
                return {**preview.review, "help": hidden_help(lang)}

        guard_verdict = None
        if prompt_guard is not None:
            verdict = await prompt_guard.check(answer)
            if verdict.blocked:
                redacted_answer = await privacy.redact_text(answer) if privacy is not None else answer
                detected_at = datetime.now(UTC).isoformat()
                score_val = round(float(verdict.malicious_score), 4)
                reason = verdict.reason or "prompt_injection"
                logger.warning(
                    "Prompt injection blocked in coding explanation",
                    extra={
                        "session_id": session_id,
                        "user_id": principal.owner_id,
                        "question_id": preview.problem_id,
                        "malicious_score": score_val,
                        "threshold": verdict.threshold,
                        "reason": reason,
                        "model_id": verdict.model_id,
                        "detected_at": detected_at,
                    },
                )
                save_run = getattr(store, "save_observability_run", None)
                run_id = str(uuid4())
                measurement = (
                    RunMeasurement(
                        run_id,
                        "coding_review",
                        time.time(),
                        token_budget=DEFAULT_TOKEN_BUDGETS["coding_review"],
                    )
                    if save_run
                    else None
                )
                started = time.monotonic()
                collected, collector_token = start_event_collection()
                scope_token = start_trace_scope(
                    user_id=principal.owner_id, session_id=session_id, run_id=run_id,
                )
                try:
                    await record_event(
                        "step",
                        "guard",
                        session_id=session_id,
                        run_id=run_id,
                        details={
                            "stage": "explanation",
                            "question_id": preview.problem_id,
                            "question": str(preview.review.get("question") or ""),
                            "answer": redacted_answer,
                            "blocked_text": redacted_answer,
                            "flag": reason,
                            "reason": reason,
                            "blocked": True,
                            "malicious_score": score_val,
                            "threshold": verdict.threshold,
                            "model_id": verdict.model_id,
                            "user_id": principal.owner_id,
                            "session_id": session_id,
                            "detected_at": detected_at,
                        },
                    )
                    if measurement:
                        measurement.status = "blocked"
                        measurement.error_code = None
                finally:
                    stop_trace_scope(scope_token)
                    stop_event_collection(collector_token)
                    if measurement and save_run:
                        try:
                            ended_at = measurement.started_at + (time.monotonic() - started)
                            await save_run(principal.owner_id, session_id, measurement.summarize(collected, ended_at))
                        except Exception:
                            logger.warning("Could not persist coding guard observability run", exc_info=True)
                return {
                    **preview.review,
                    "blocked": True,
                    "block_reason": reason,
                    "block_message": blocked_user_message(reason, lang),
                }
            guard_verdict = verdict

        unavailable = unavailable_message(lang)
        with engine.begin() as db:
            session(db, session_id, principal.owner_id)
            row = db.execute(text("""
                SELECT review, problem_id, source, official FROM coding_submissions WHERE id=:id AND session_id=:sid
                  AND mode='submit' AND result IS NOT NULL AND result->>'verdict' <> 'Judge Error'
                FOR UPDATE
            """), {"id": attempt_id, "sid": session_id}).first()
            if not row or not row.review:
                raise CoreError("SUBMISSION_NOT_FOUND", status=404)
            if not row.official and submitted_attempts(db, session_id, language=lang)[row.problem_id]["id"] != str(attempt_id):
                raise CoreError("SUBMISSION_NOT_FOUND", status=404)
            if row.review.get("answer") == answer:
                return row.review
            if row.review.get("answer"):
                raise CoreError("EXPLANATION_ALREADY_SAVED", status=409)
            if asks_about_hidden_tests(answer):
                await record_event(
                    "step",
                    "coding_hidden_test_guard",
                    user_id=principal.owner_id,
                    session_id=session_id,
                    run_id=str(uuid5(NAMESPACE_URL, f"interview-agent/coding-guard/{attempt_id}")),
                    details={
                        "blocked": True,
                        "flag": "hidden_test_query",
                        "problem_id": row.problem_id,
                        "language": lang,
                    },
                )
                return {**row.review, "help": hidden_help(lang)}
            review = dict(row.review, answer=answer, feedback=unavailable)
            db.execute(text("UPDATE coding_submissions SET review=CAST(:review AS jsonb) WHERE id=:id"),
                       {"id": attempt_id, "review": json.dumps(review)})
        # Persist the answer before contacting the model. No database lock spans the call.
        if model is not None:
            save_run = getattr(store, "save_observability_run", None)
            run_id = str(uuid5(NAMESPACE_URL, f"interview-agent/coding-explanation/{attempt_id}"))
            measurement = (
                RunMeasurement(
                    run_id,
                    "coding_review",
                    time.time(),
                    token_budget=DEFAULT_TOKEN_BUDGETS["coding_review"],
                )
                if save_run
                else None
            )
            started = time.monotonic()
            collected, collector_token = start_event_collection()
            scope_token = start_trace_scope(
                user_id=principal.owner_id, session_id=session_id, run_id=run_id,
            )
            try:
                await record_event(
                    "skill",
                    "coding-assessment",
                    session_id=session_id,
                    run_id=run_id,
                    details={
                        "stage": "explanation",
                        "skill_version": "3.0.0",
                        "problem_id": row.problem_id,
                    },
                )
                if guard_verdict is not None:
                    redacted_answer = await privacy.redact_text(answer) if privacy is not None else answer
                    await record_event(
                        "step",
                        "guard",
                        session_id=session_id,
                        run_id=run_id,
                        details={
                            "stage": "explanation",
                            "question_id": row.problem_id,
                            "question": str(review.get("question") or ""),
                            "answer": redacted_answer,
                            "flag": None,
                            "blocked": False,
                            "malicious_score": round(float(guard_verdict.malicious_score), 4),
                            "threshold": guard_verdict.threshold,
                            "model_id": guard_verdict.model_id,
                            "user_id": principal.owner_id,
                            "session_id": session_id,
                            "detected_at": datetime.now(UTC).isoformat(),
                        },
                    )
                feedback = await assess_answer(model, privacy, review, answer, row.source, language=lang)
                await record_event(
                    "step",
                    "coding_explanation_assessed",
                    session_id=session_id,
                    run_id=run_id,
                    details={
                        "stage": "explanation",
                        "problem_id": row.problem_id,
                        "category": review.get("category"),
                    },
                )
                if measurement:
                    if feedback == unavailable:
                        measurement.status = "error"
                        measurement.error_code = "EXPLANATION_ASSESSMENT_UNAVAILABLE"
                    else:
                        measurement.status = "success"
                        measurement.error_code = None
            except Exception:
                feedback = unavailable
                if measurement:
                    measurement.status = "error"
                    measurement.error_code = "INTERNAL_ERROR"
            finally:
                stop_trace_scope(scope_token)
                stop_event_collection(collector_token)
                if measurement and save_run:
                    try:
                        ended_at = measurement.started_at + (time.monotonic() - started)
                        await save_run(principal.owner_id, session_id, measurement.summarize(collected, ended_at))
                    except Exception:
                        logger.warning("Could not persist coding explanation observability run", exc_info=True)
            if feedback != review["feedback"]:
                review["feedback"] = feedback
                with engine.begin() as db:
                    db.execute(text("""
                        UPDATE coding_submissions SET review=CAST(:review AS jsonb)
                        WHERE id=:id AND session_id=:sid AND review->>'answer'=:answer
                    """), {"id": attempt_id, "sid": session_id, "answer": answer,
                           "review": json.dumps(review)})
        return review

    @router.post("", status_code=202, operation_id="run_code_in_sandbox")
    async def enqueue(session_id: str, attempt: Attempt, request: Request):
        principal = await user(request)
        if not attempt.source.strip():
            raise CoreError("EMPTY_CODING_SOURCE", status=422)
        if attempt.problem_id not in PROBLEMS:
            raise CoreError("UNKNOWN_CODING_PROBLEM", status=404)

        custom_cases_payload = None
        if attempt.mode == "run" and attempt.custom_cases:
            for idx, item in enumerate(attempt.custom_cases, start=1):
                err = validate_custom_input(attempt.problem_id, item)
                if err:
                    return JSONResponse(
                        {"code": "INVALID_TESTCASE", "message": f"Testcase #{idx}: {err}"},
                        status_code=400,
                    )
            custom_cases_payload = json.dumps(attempt.custom_cases, separators=(",", ":"))

        with engine.begin() as db:
            state = session(db, session_id, principal.owner_id)
            session_problems = assigned(session_id, state.level, state.minutes, state.role)
            if attempt.problem_id not in {p["id"] for p in session_problems}:
                raise CoreError("UNKNOWN_CODING_PROBLEM", status=404)
            db.execute(CODING_QUEUE_LOCK)
            params = {
                "id": attempt.id,
                "sid": session_id,
                "problem_id": attempt.problem_id,
                "version": VERSION,
                "mode": attempt.mode,
                "source": attempt.source,
                "custom_cases": custom_cases_payload,
                "official": attempt.mode == "submit",
            }
            existing = db.execute(text("""
                SELECT session_id, problem_id, mode, source, official FROM coding_submissions WHERE id=:id
            """), params).first()
            if (existing and existing.session_id == session_id and existing.problem_id == attempt.problem_id
                    and existing.mode == attempt.mode and (not existing.official or existing.source == attempt.source)):
                return {"id": attempt.id}
            if existing:
                raise CoreError("SUBMISSION_CONFLICT", status=409)
            remaining = coding_remaining(state, clock.now())
            if remaining is None:
                raise CoreError("CODING_NOT_STARTED", status=409)
            if remaining == 0:
                raise CoreError("CODING_TIME_EXPIRED", status=409)
            submitted = db.scalar(text("""
                SELECT id FROM coding_submissions WHERE session_id=:sid AND version=:version
                  AND problem_id=:problem_id AND mode='submit' LIMIT 1
            """), params)
            if submitted:
                raise CoreError("PROBLEM_ALREADY_SUBMITTED", status=409)
            busy = db.scalar(
                text(
                    """
                    SELECT EXISTS (SELECT 1 FROM coding_submissions WHERE session_id=:sid AND result IS NULL)
                        OR (SELECT count(*) FROM coding_submissions WHERE result IS NULL) >= 20
                        OR (SELECT count(*) FROM coding_submissions WHERE session_id=:sid
                            AND created_at > now() - interval '1 minute') >= 12
                    """
                ),
                params,
            )
            if busy:
                raise CoreError("CODING_QUEUE_BUSY", status=429)
            db.execute(
                text(
                    """
                    INSERT INTO coding_submissions(id, session_id, problem_id, version, mode, source, custom_cases, official)
                    VALUES (:id, :sid, :problem_id, :version, :mode, :source, CAST(:custom_cases AS jsonb), :official)
                    """
                ),
                params,
            )
        await record_event(
            "tool_call",
            "run_code_in_sandbox",
            user_id=principal.owner_id,
            session_id=session_id,
            run_id=str(uuid5(NAMESPACE_URL, f"interview-agent/coding-enqueue/{attempt.id}")),
            details={
                "phase": "enqueued",
                "attempt_id": str(attempt.id),
                "problem_id": attempt.problem_id,
                "mode": attempt.mode,
                "custom_cases_count": len(attempt.custom_cases) if attempt.custom_cases else 0,
            },
        )
        return {"id": attempt.id}

    return router
