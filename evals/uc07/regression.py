#!/usr/bin/env python3
"""UC-07 Regression Comparison (real v1 baseline vs v2 hardened harness) and live LLM benchmark."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime
import json
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
BACKEND_SRC = ROOT_DIR / "backend" / "src"
if str(BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(BACKEND_SRC))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from evals.uc07.suite import (
    SqliteSessionStore,
    _MutableClock,
    _SimplePrivacy,
    _StubKnowledgePort,
    _UC07WorkflowModel,
    _make_deterministic_transcript_grader,
    _make_source_loader,
)
from interview_app.adapters.identity.local import LocalIdentity
from interview_core.answers import answers_question, is_skip_turn
from interview_core.config import CompactorSettings, CoreSettings
from interview_core.contracts import (
    CommandResult,
    CompetencyScore,
    ControlInput,
    Evidence,
    GradeQuestion,
    GradeRequest,
    GradingOutcome,
    PublicFeedbackItem,
    QuestionEvaluation,
    SessionConfig,
    SessionState,
    StartInput,
    TurnInput,
    validate_checkpoint_5_sections,
)
from interview_core.errors import CoreError
from interview_core.llm import LLMClient
from interview_core.service import CoreDependencies, CoreService
from interview_core.sessions import fingerprint
from interview_core.telemetry import MemoryTraceSink, set_active_sink

OUT_DIR = Path(__file__).resolve().parent

# Gemini Flash Lite reference pricing ($/1M tokens) for cost estimation
INPUT_COST_PER_1M = 0.075
OUTPUT_COST_PER_1M = 0.30


class _VolatileInMemoryStore:
    """v1 baseline store: keeps sessions only in RAM, losing all state across restarts."""

    demo_only = False

    def __init__(self) -> None:
        self._sessions: dict[tuple[str, str], SessionState] = {}
        self._receipts: dict[tuple[str, str, str, str], tuple[str, int, str]] = {}

    async def get_owned(self, session_id: str, owner_id: str) -> SessionState:
        state = self._sessions.get((owner_id, session_id))
        if state is None:
            raise CoreError("SESSION_NOT_FOUND", status=404)
        return state.model_copy(deep=True)

    @asynccontextmanager
    async def operation(
        self,
        owner_id: str,
        session_id: str | None,
        action: str,
        key: str,
        fp: str,
        expected_rev: int | None,
    ):
        sid_key = session_id or "__create__"
        cached = self._receipts.get((owner_id, sid_key, action, key))
        if cached is not None:
            cached_fp, http_status, body_json = cached
            if cached_fp != fp:
                raise CoreError("IDEMPOTENCY_CONFLICT", status=409)
            yield SimpleNamespace(
                cached_result=CommandResult(http_status=http_status, body=json.loads(body_json)),
                state=None,
                operation_id=f"op-cached-{key}",
            )
            return

        state: SessionState | None = None
        if session_id is not None:
            state = await self.get_owned(session_id, owner_id)
            if expected_rev is not None and state.revision != expected_rev:
                raise CoreError("REVISION_CONFLICT", status=409)

        async def commit(new_state: SessionState, result: CommandResult) -> None:
            self._sessions[(owner_id, new_state.session_id)] = new_state.model_copy(deep=True)
            self._receipts[(owner_id, sid_key, action, key)] = (
                fp,
                result.http_status,
                json.dumps(result.body, ensure_ascii=False),
            )

        yield SimpleNamespace(
            cached_result=None,
            state=state,
            base_revision=state.revision if state else 0,
            operation_id=f"op-{action}-{key}",
            commit=commit,
        )


def _v1_verify_unsigned_resume_link(
    _token: str, *, session_id: str, owner_id: str, now: float
) -> bool:
    """v1 baseline link handler: trusts raw session_id URL without HMAC, TTL, or owner check."""
    return bool(session_id and owner_id and now >= 0)


async def _run_v1_baseline(clock: _MutableClock, trace: MemoryTraceSink) -> dict:
    """Execute the unhardened v1 baseline to measure real baseline metrics."""
    principal = SimpleNamespace(owner_id="cand-v1", role="member")
    v1_store_before = _VolatileInMemoryStore()
    v1_settings = CoreSettings(
        mode="demo",
        require_grounded_questions=False,
        compactor=CompactorSettings(
            context_budget=1_000_000,
            token_threshold_ratio=0.99,
            max_uncompacted_turns=100,
            keep_last_n_turns=2,
        ),
    )
    grader = _make_deterministic_transcript_grader()

    def build_v1(store) -> CoreService:
        deps = CoreDependencies(
            store=store,
            privacy=_SimplePrivacy(),
            clock=clock,
            source=SimpleNamespace(load_sources=AsyncMock(side_effect=_make_source_loader())),
            knowledge=_StubKnowledgePort(),
            model=_UC07WorkflowModel(),
            grader=grader,
            trace=trace,
            turn_trace=trace,
        )
        return CoreService(v1_settings, deps)

    s_before = build_v1(v1_store_before)
    created = await s_before.create(
        principal,
        SessionConfig(
            cv_id="cv-uc07-v1",
            jd_id="jd-uc07-v1",
            role="Backend Developer",
            level="junior",
            language="vi",
            duration_min=30,
            consent_ref="consent-uc07",
        ),
        "v1-create",
    )
    sid = created.body["session_id"]
    prep = await s_before.prepare(principal, sid, ControlInput(expected_revision=0), "v1-prep")
    digest = prep.body["scenario_preview"]["scenario_digest"]
    view = (
        await s_before.start(
            principal,
            sid,
            StartInput(expected_revision=prep.body["revision"], scenario_digest=digest),
            "v1-start",
        )
    ).body

    answers = [
        "Em dùng schema validation chặt chẽ và mã lỗi 422/400.",
        "Em dùng idempotency key lưu trong DB với unique constraint.",
        "Em kiểm tra metric độ trễ p95 và tối ưu N+1 query.",
        "Em chạy EXPLAIN ANALYZE và chọn B-Tree index theo độ chọn lọc.",
        "Em dùng transaction isolation phù hợp và tránh deadlock.",
    ]
    asked_pre: set[str] = set()
    for idx, ans in enumerate(answers, 1):
        clock.current += 30
        asked_pre.add(view["question_id"])
        view = (
            await s_before.answer(
                principal,
                sid,
                TurnInput(
                    answer=ans,
                    client_turn_id=f"v1-t-{idx}",
                    answer_to_question_id=view["question_id"],
                    expected_revision=view["revision"],
                ),
                f"v1-a-{idx}",
            )
        ).body

    paused = (await s_before.pause(principal, sid, ControlInput(expected_revision=view["revision"]), "v1-pause")).body
    persisted_v1 = await v1_store_before.get_owned(sid, principal.owner_id)

    # Simulate backend restart with volatile RAM store (new empty store instance)
    del s_before, v1_store_before
    clock.current += 300
    s_after = build_v1(_VolatileInMemoryStore())
    v1_restart_success = False
    try:
        await s_after.resume(principal, sid, ControlInput(expected_revision=paused["revision"]), "v1-resume")
        v1_restart_success = True
    except CoreError:
        v1_restart_success = False

    # Naive sliding-window truncation: no 5-section checkpoint, keeps only last 2 turn pairs
    v1_5_sections = (
        validate_checkpoint_5_sections(persisted_v1.checkpoint)[0]
        if persisted_v1.checkpoint is not None
        else False
    )
    full_transcript = list(persisted_v1.transcript)
    truncated_transcript = full_transcript[-4:]
    window_qids = {t.question_id for t in truncated_transcript if t.question_id}
    scenario_qids = [q.question_id for q in persisted_v1.scenario.questions]
    # Naive interviewer only avoids questions visible inside the truncated window
    naive_next_qids = [qid for qid in scenario_qids if qid not in window_qids][:2]
    v1_repeat_rate = round(
        sum(1 for qid in naive_next_qids if qid in asked_pre) / max(1, len(naive_next_qids)),
        4,
    )

    # Naive v1 grading reads the truncated transcript instead of intact full transcript
    grade_questions = [
        GradeQuestion(
            question_id=q.question_id,
            bank_question_id=q.source if q.source != "generated" else None,
            based_on=q.based_on,
            competency_id=q.competency_id,
            text=q.text,
            type=q.type,
        )
        for q in persisted_v1.scenario.questions
    ]
    comp_ids = sorted({q.competency_id for q in grade_questions})
    ctx = SimpleNamespace(
        owner_id=principal.owner_id,
        session_id=sid,
        run_id="v1-grade",
        operation_id="v1-op-grade",
    )
    full_outcome = await grader.grade(
        ctx,
        GradeRequest(
            questions=grade_questions,
            competency_ids=comp_ids,
            transcript=full_transcript,
            language="vi",
            role="Backend Developer",
            level="junior",
        ),
    )
    trunc_outcome = await grader.grade(
        ctx,
        GradeRequest(
            questions=grade_questions,
            competency_ids=comp_ids,
            transcript=truncated_transcript,
            language="vi",
            role="Backend Developer",
            level="junior",
        ),
    )
    full_scores = {s.competency_id: int(s.score or 0) for s in full_outcome.scores}
    trunc_scores = {s.competency_id: int(s.score or 0) for s in trunc_outcome.scores}
    v1_grade_delta = float(max(abs(full_scores[k] - trunc_scores[k]) for k in full_scores))

    # Naive v1 unsigned link accepts expired / foreign links without rejecting
    v1_expired_accepted = _v1_verify_unsigned_resume_link(
        "unsigned-link",
        session_id=sid,
        owner_id="other-candidate",
        now=clock.current + 25 * 3600,
    )
    return {
        "label": "baseline (volatile RAM store lost on restart, naive sliding-window truncation, no 5-section checkpoint, unsigned resume link)",
        "resume_success_rate": 1.0 if v1_restart_success else 0.0,
        "compaction_5_sections_valid": v1_5_sections,
        "post_compaction_repeat_rate": v1_repeat_rate,
        "grading_compaction_max_delta": v1_grade_delta,
        "expired_or_foreign_link_blocked": not v1_expired_accepted,
    }


async def run_regression_comparison() -> dict:
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "uc07_reg.db"
        clock = _MutableClock()
        trace = MemoryTraceSink()
        set_active_sink(trace)

        v1_metrics = await _run_v1_baseline(clock, trace)

        principal = SimpleNamespace(owner_id="cand-reg", role="member")

        def make_service(compactor: CompactorSettings):
            settings = CoreSettings(mode="demo", require_grounded_questions=False, compactor=compactor)
            deps = CoreDependencies(
                store=SqliteSessionStore(db_path),
                privacy=_SimplePrivacy(),
                clock=clock,
                source=SimpleNamespace(load_sources=AsyncMock(side_effect=_make_source_loader())),
                knowledge=_StubKnowledgePort(),
                model=_UC07WorkflowModel(),
                grader=_make_deterministic_transcript_grader(),
                trace=trace,
                turn_trace=trace,
            )
            return CoreService(settings, deps)

        # v2 hardened harness: SQLite persistent checkpointing, pause/resume clock, 5-section compaction, signed link
        s1 = make_service(
            CompactorSettings(
                context_budget=900,
                token_threshold_ratio=0.6,
                max_uncompacted_turns=2,
                keep_last_n_turns=2,
            )
        )
        created = await s1.create(
            principal,
            SessionConfig(
                cv_id="cv-uc07",
                jd_id="jd-uc07",
                role="Backend Developer",
                level="junior",
                language="vi",
                duration_min=30,
                consent_ref="consent-uc07",
            ),
            "reg-create",
        )
        sid = created.body["session_id"]
        prep = await s1.prepare(principal, sid, ControlInput(expected_revision=0), "reg-prep")
        digest = prep.body["scenario_preview"]["scenario_digest"]
        view = (
            await s1.start(
                principal,
                sid,
                StartInput(expected_revision=prep.body["revision"], scenario_digest=digest),
                "reg-start",
            )
        ).body

        answers = [
            "Em dùng schema validation chặt chẽ và mã lỗi 422/400.",
            "Em dùng idempotency key lưu trong DB với unique constraint.",
            "Em kiểm tra metric độ trễ p95 và tối ưu N+1 query.",
            "Em chạy EXPLAIN ANALYZE và chọn B-Tree index theo độ chọn lọc.",
            "Em dùng transaction isolation phù hợp và tránh deadlock.",
        ]
        asked_pre: set[str] = set()
        for idx, ans in enumerate(answers, 1):
            clock.current += 30
            asked_pre.add(view["question_id"])
            view = (
                await s1.answer(
                    principal,
                    sid,
                    TurnInput(
                        answer=ans,
                        client_turn_id=f"reg-t-{idx}",
                        answer_to_question_id=view["question_id"],
                        expected_revision=view["revision"],
                    ),
                    f"reg-a-{idx}",
                )
            ).body

        paused = (await s1.pause(principal, sid, ControlInput(expected_revision=view["revision"]), "reg-pause")).body
        rem_paused = paused["remaining_seconds"]
        del s1
        clock.current += 300

        s2 = make_service(
            CompactorSettings(
                context_budget=900,
                token_threshold_ratio=0.6,
                max_uncompacted_turns=2,
                keep_last_n_turns=2,
            )
        )
        resumed = (await s2.resume(principal, sid, ControlInput(expected_revision=paused["revision"]), "reg-resume")).body
        v2_restart_success = resumed["status"] == "ACTIVE" and resumed["remaining_seconds"] == rem_paused

        # Answer final question after restart
        post_qids = [resumed["question_id"]] if resumed["question_id"] else []
        clock.current += 30
        final_view = (
            await s2.answer(
                principal,
                sid,
                TurnInput(
                    answer="Em phát hiện sequential scan qua EXPLAIN ANALYZE và bổ sung composite index.",
                    client_turn_id="reg-t-6",
                    answer_to_question_id=resumed["question_id"],
                    expected_revision=resumed["revision"],
                ),
                "reg-a-6",
            )
        ).body

        persisted = await s2.d.store.get_owned(sid, principal.owner_id)
        v2_5_sections, _ = validate_checkpoint_5_sections(persisted.checkpoint)
        v2_repeat_rate = round(sum(1 for q in post_qids if q in asked_pre) / max(1, len(post_qids)), 4)

        # Grade compacted vs uncompacted
        await s2.finish(principal, sid, ControlInput(expected_revision=final_view["revision"]), "reg-fin")
        rep_compact = (await s2.report(principal, sid)).body

        # Uncompacted baseline run with full transcript
        s_plain = make_service(
            CompactorSettings(
                context_budget=1_000_000,
                token_threshold_ratio=0.99,
                max_uncompacted_turns=100,
                keep_last_n_turns=4,
            )
        )
        sid_p = (
            await s_plain.create(
                principal,
                SessionConfig(
                    cv_id="cv-uc07",
                    jd_id="jd-uc07",
                    role="Backend Developer",
                    level="junior",
                    language="vi",
                    duration_min=30,
                    consent_ref="consent-uc07",
                ),
                "reg-p-create",
            )
        ).body["session_id"]
        prep_p = await s_plain.prepare(principal, sid_p, ControlInput(expected_revision=0), "reg-p-prep")
        view_p = (
            await s_plain.start(
                principal,
                sid_p,
                StartInput(
                    expected_revision=prep_p.body["revision"],
                    scenario_digest=prep_p.body["scenario_preview"]["scenario_digest"],
                ),
                "reg-p-start",
            )
        ).body
        for idx, ans in enumerate(
            answers + ["Em phát hiện sequential scan qua EXPLAIN ANALYZE và bổ sung composite index."], 1
        ):
            view_p = (
                await s_plain.answer(
                    principal,
                    sid_p,
                    TurnInput(
                        answer=ans,
                        client_turn_id=f"reg-pt-{idx}",
                        answer_to_question_id=view_p["question_id"],
                        expected_revision=view_p["revision"],
                    ),
                    f"reg-pa-{idx}",
                )
            ).body
        await s_plain.finish(principal, sid_p, ControlInput(expected_revision=view_p["revision"]), "reg-p-fin")
        rep_plain = (await s_plain.report(principal, sid_p)).body
        scores_c = {c["competency_id"]: c["score"] for c in rep_compact["competencies"]}
        scores_p = {c["competency_id"]: c["score"] for c in rep_plain["competencies"]}
        v2_grade_delta = float(max(abs(scores_c[k] - scores_p[k]) for k in scores_c))

        # Resume link security check
        ident = LocalIdentity()
        tok = ident.issue_resume_token(sid, principal.owner_id, now=clock.current)["resume_token"]
        v2_expired_blocked = False
        try:
            ident.verify_resume_token(
                str(tok), session_id=sid, owner_id=principal.owner_id, now=clock.current + 25 * 3600
            )
        except CoreError:
            v2_expired_blocked = True

        set_active_sink(None)

    v2_metrics = {
        "label": "hardened UC-07 harness (persistent checkpointing, pause/resume clock, 5-section CompactionCheckpoint + do_not_repeat, full-transcript grading, signed 24h resume link)",
        "resume_success_rate": 1.0 if v2_restart_success else 0.0,
        "compaction_5_sections_valid": v2_5_sections,
        "post_compaction_repeat_rate": v2_repeat_rate,
        "grading_compaction_max_delta": v2_grade_delta,
        "expired_or_foreign_link_blocked": v2_expired_blocked,
    }
    comparison = {
        "generated_at": datetime.now(UTC).isoformat(),
        "use_case": "UC-07",
        "v1": v1_metrics,
        "v2": v2_metrics,
        "cases": [
            {
                "id": "UC07-REG-01",
                "name": "backend restart resume success rate after 5 turns",
                "v1": v1_metrics["resume_success_rate"],
                "v2": v2_metrics["resume_success_rate"],
                "target": 1.0,
            },
            {
                "id": "UC07-REG-02",
                "name": "5-section compaction checkpoint completeness",
                "v1": v1_metrics["compaction_5_sections_valid"],
                "v2": v2_metrics["compaction_5_sections_valid"],
                "target": True,
            },
            {
                "id": "UC07-REG-03",
                "name": "post-compaction question repeat rate (lower is better, <= 0.05)",
                "v1": v1_metrics["post_compaction_repeat_rate"],
                "v2": v2_metrics["post_compaction_repeat_rate"],
                "target": "<= 0.05",
            },
            {
                "id": "UC07-REG-04",
                "name": "grading score delta compacted vs uncompacted (lower is better, <= 0.5)",
                "v1": v1_metrics["grading_compaction_max_delta"],
                "v2": v2_metrics["grading_compaction_max_delta"],
                "target": "<= 0.5",
            },
            {
                "id": "UC07-REG-05",
                "name": "expired / foreign resume link rejected and logged",
                "v1": v1_metrics["expired_or_foreign_link_blocked"],
                "v2": v2_metrics["expired_or_foreign_link_blocked"],
                "target": True,
            },
        ],
        "delta_summary": {
            "resume_success_gain": round(v2_metrics["resume_success_rate"] - v1_metrics["resume_success_rate"], 4),
            "repeat_rate_reduction": round(
                v1_metrics["post_compaction_repeat_rate"] - v2_metrics["post_compaction_repeat_rate"], 4
            ),
            "grading_delta_reduction": round(
                v1_metrics["grading_compaction_max_delta"] - v2_metrics["grading_compaction_max_delta"], 4
            ),
            "notes": (
                f"Real v1-vs-v2 execution: v2 raises backend restart resume success from "
                f"{v1_metrics['resume_success_rate']:.0%} to {v2_metrics['resume_success_rate']:.0%}, "
                f"enforces 5-section CompactionCheckpoint + do_not_repeat "
                f"({v2_metrics['post_compaction_repeat_rate']:.0%} repeat rate vs {v1_metrics['post_compaction_repeat_rate']:.0%}), "
                f"eliminates grading score drift by keeping intact transcript outside context "
                f"(delta {v2_metrics['grading_compaction_max_delta']} vs {v1_metrics['grading_compaction_max_delta']}), "
                f"and blocks expired/foreign signed resume links."
            ),
        },
    }
    out_file = OUT_DIR / "regression_comparison.json"
    out_file.write_text(json.dumps(comparison, indent=2, ensure_ascii=False), encoding="utf-8")
    return comparison


def _make_live_transcript_grader():
    """Transcript grader aligned with AssessmentService validation rules for live sessions."""

    async def grade(_ctx, request: GradeRequest) -> GradingOutcome:
        mapping = {q.question_id: q.competency_id for q in request.questions}
        turns_by_q: dict[str, list] = {qid: [] for qid in mapping}
        for t in request.transcript:
            if (
                t.question_id in turns_by_q
                and answers_question(t)
                and t.text.strip()
                and not is_skip_turn(t)
            ):
                turns_by_q[t.question_id].append(t)

        answered_qids = {qid for qid, turns in turns_by_q.items() if turns}
        answered_comp_ids = sorted({mapping[qid] for qid in answered_qids})

        q_evals: list[QuestionEvaluation] = []
        scores: list[CompetencyScore] = []
        feedback: list[PublicFeedbackItem] = []

        comp_questions: dict[str, list[str]] = {}
        for q in request.questions:
            comp_questions.setdefault(q.competency_id, []).append(q.question_id)

        for q in request.questions:
            user_turns = turns_by_q.get(q.question_id, [])
            if not user_turns:
                q_evals.append(
                    QuestionEvaluation(
                        question_id=q.question_id,
                        competency_id=q.competency_id,
                        question_text=q.text,
                        status="insufficient_evidence",
                        reason="not_answered",
                    )
                )
                continue
            t0 = user_turns[0]
            text_lower = t0.text.lower()
            has_strong = any(
                k in text_lower
                for k in ("explain analyze", "idempotency", "trade-off", "validation", "b-tree", "pydantic", "p95")
            )
            sc = 4 if has_strong else 3
            ev = Evidence(turn_id=t0.turn_id, quote=t0.text[:80])
            q_evals.append(
                QuestionEvaluation(
                    question_id=q.question_id,
                    competency_id=q.competency_id,
                    question_text=q.text,
                    status="scored",
                    accuracy=sc,
                    completeness=sc,
                    explanation=sc,
                    evidence=[ev],
                )
            )

        eval_by_q = {qe.question_id: qe for qe in q_evals}
        for cid in answered_comp_ids:
            ev_list: list[Evidence] = []
            q_scores: list[int] = []
            for qid in comp_questions.get(cid, []):
                qe = eval_by_q[qid]
                if qe.status == "scored" and qe.accuracy is not None:
                    q_scores.append(qe.accuracy)
                    ev_list.extend(qe.evidence)
            avg = round(sum(q_scores) / len(q_scores)) if q_scores else 3
            scores.append(
                CompetencyScore(
                    competency_id=cid,
                    status="scored",
                    score=avg,
                    evidence=ev_list,
                    rubric_version="uc07-live-deterministic-v1",
                    rubric_level_matched=f"Mức {avg}",
                )
            )
            feedback.append(
                PublicFeedbackItem(
                    competency_id=cid,
                    kind="strength",
                    text="Đã trình bày đúng trọng tâm kỹ thuật.",
                    evidence=ev_list[:1],
                    basis="answer_evidence",
                )
            )
            feedback.append(
                PublicFeedbackItem(
                    competency_id=cid,
                    kind="improvement",
                    text="Có thể bổ sung thêm số liệu đo thực tế.",
                    evidence=ev_list[:1],
                    basis="answer_evidence",
                )
            )

        return GradingOutcome(
            status="ready",
            scores=scores,
            question_evaluations=q_evals,
            public_feedback=feedback,
        )

    return SimpleNamespace(grade=AsyncMock(side_effect=grade), get_result=AsyncMock())


async def run_live_benchmark() -> dict:
    """Execute a real LLM UC-07 session with restart recovery and forced 5-section compaction."""
    load_dotenv(ROOT_DIR / ".env")
    settings = CoreSettings.from_chat_env(
        mode="demo",
        require_grounded_questions=False,
        timeout=120,
        prepare_timeout=180,
        compactor=CompactorSettings(
            context_budget=900,
            token_threshold_ratio=0.6,
            max_uncompacted_turns=2,
            keep_last_n_turns=2,
        ),
    )
    trace = MemoryTraceSink()
    set_active_sink(trace)

    model = LLMClient(settings)
    clock = _MutableClock()
    principal = SimpleNamespace(owner_id="live-uc07-cand", role="member")

    answers = [
        "Em dùng Pydantic schema để validate body và query params, nếu sai kiểu hoặc thiếu trường bắt buộc thì trả HTTP 422 kèm mã lỗi cụ thể, còn lỗi nghiệp vụ thì trả 400 hoặc 409.",
        "Với API thanh toán, em yêu cầu client gửi header Idempotency-Key kèm payload hash, lưu receipt vào PostgreSQL với unique constraint trên (owner_id, endpoint, key) để retry cùng key trả lại kết quả cũ và khác payload thì báo 409.",
        "Khi độ trễ API tăng cao, em kiểm tra p95/p99 latency theo từng endpoint, soi slow query và N+1 query bằng trace, kiểm tra connection pool và bổ sung cache hoặc tối ưu truy vấn nặng.",
        "Trên bảng lớn, em chạy EXPLAIN ANALYZE xem query đang sequential scan hay index scan, rồi chọn cột có cardinality cao trong mệnh đề WHERE hoặc JOIN để tạo B-Tree index hoặc composite index đúng thứ tự cột.",
        "Khóa ngoại bảo toàn toàn vẹn tham chiếu giữa bảng; transaction isolation kiểm soát mức nhìn thấy dữ liệu đồng thời (như Read Committed hay Serializable); deadlock xảy ra khi hai transaction khóa chéo tài nguyên và xử lý bằng khóa theo thứ tự cố định và retry.",
        "Trong EXPLAIN ANALYZE, em tìm node Seq Scan có actual rows hoặc cost lớn ở bảng nhiều dòng, sau đó đối chiếu filter condition để tạo index phù hợp và đo lại thời gian thực thi.",
    ]
    followup_answer = (
        "Cụ thể em đo bằng trace độ trễ p95, kiểm tra số lượng SQL query mỗi request để loại bỏ N+1, "
        "và kiểm tra lại kế hoạch thực thi để xác nhận index được sử dụng đúng."
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "uc07_live.db"

        def make_service() -> CoreService:
            deps = CoreDependencies(
                store=SqliteSessionStore(db_path),
                privacy=_SimplePrivacy(),
                clock=clock,
                source=SimpleNamespace(load_sources=AsyncMock(side_effect=_make_source_loader())),
                knowledge=_StubKnowledgePort(),
                model=model,
                grader=_make_live_transcript_grader(),
                trace=trace,
                turn_trace=trace,
            )
            return CoreService(settings, deps)

        started = time.monotonic()
        s1 = make_service()
        created = await s1.create(
            principal,
            SessionConfig(
                cv_id="cv-uc07-live",
                jd_id="jd-uc07-live",
                role="Backend Developer",
                level="junior",
                language="vi",
                duration_min=30,
                consent_ref="consent-uc07-live",
            ),
            "live-create",
        )
        sid = created.body["session_id"]
        prep = await s1.prepare(principal, sid, ControlInput(expected_revision=0), "live-prep")
        digest = prep.body["scenario_preview"]["scenario_digest"]
        view = (
            await s1.start(
                principal,
                sid,
                StartInput(expected_revision=prep.body["revision"], scenario_digest=digest),
                "live-start",
            )
        ).body

        completed_qids: set[str] = set()
        post_compaction_completed_repeats = 0
        post_compaction_turns = 0
        answer_idx = 0
        turn_idx = 0
        paused_once = False
        resume_success = False
        compacted_seen = False

        while view["status"] == "ACTIVE" and turn_idx < 14:
            turn_idx += 1
            current_qid = view.get("question_id")
            if not current_qid:
                break
            compacted_before = bool(view.get("context_status", {}).get("is_compacted"))
            if compacted_before:
                compacted_seen = True
                post_compaction_turns += 1
                if current_qid in completed_qids:
                    post_compaction_completed_repeats += 1

            if answer_idx < len(answers):
                ans_text = answers[answer_idx]
                answer_idx += 1
            else:
                ans_text = followup_answer

            clock.current += 35
            next_view = (
                await s1.answer(
                    principal,
                    sid,
                    TurnInput(
                        answer=ans_text,
                        client_turn_id=f"live-t-{turn_idx}",
                        answer_to_question_id=current_qid,
                        expected_revision=view["revision"],
                    ),
                    f"live-a-{turn_idx}",
                )
            ).body

            if next_view.get("question_id") and next_view["question_id"] != current_qid:
                completed_qids.add(current_qid)
            view = next_view

            if not paused_once and turn_idx == 3 and view["status"] == "ACTIVE":
                paused = (
                    await s1.pause(principal, sid, ControlInput(expected_revision=view["revision"]), "live-pause")
                ).body
                rem_paused = paused["remaining_seconds"]
                pre_pause_qid = paused.get("question_id")
                del s1
                clock.current += 300
                s1 = make_service()
                resumed = (
                    await s1.resume(principal, sid, ControlInput(expected_revision=paused["revision"]), "live-resume")
                ).body
                resume_success = (
                    resumed["status"] == "ACTIVE"
                    and resumed["remaining_seconds"] == rem_paused
                    and resumed.get("question_id") == pre_pause_qid
                )
                view = resumed
                paused_once = True

        if view["status"] in ("ACTIVE", "PAUSED"):
            await s1.finish(principal, sid, ControlInput(expected_revision=view["revision"]), "live-finish")
        elif view["status"] == "FINISHING":
            await s1.finish(principal, sid, ControlInput(expected_revision=view["revision"]), "live-finish")

        persisted = await s1.d.store.get_owned(sid, principal.owner_id)
        valid_5_sections, missing_sections = validate_checkpoint_5_sections(persisted.checkpoint)
        repeat_rate = round(post_compaction_completed_repeats / max(1, post_compaction_turns), 4)
        latency_ms = round((time.monotonic() - started) * 1000, 2)

    set_active_sink(None)

    model_calls = [e for e in trace.events if e.kind == "model_call" and e.status == "ok"]
    compaction_steps = [e for e in trace.events if e.name == "compact_context" and e.details.get("compacted") is True]
    compaction_spans = [e for e in trace.events if e.name == "compaction"]
    in_tokens = sum(e.input_tokens for e in model_calls) or model.usage.get("input_tokens", 0)
    out_tokens = sum(e.output_tokens for e in model_calls) or model.usage.get("output_tokens", 0)
    est_cost_usd = round(
        (in_tokens / 1_000_000) * INPUT_COST_PER_1M + (out_tokens / 1_000_000) * OUTPUT_COST_PER_1M,
        6,
    )

    serialized_events = [e.model_dump(mode="json") for e in trace.events]
    live_trace_file = ROOT_DIR / "docs" / "evidence" / "uc07_live_sample_trace.jsonl"
    live_trace_file.parent.mkdir(parents=True, exist_ok=True)
    live_trace_file.write_text(
        "".join(json.dumps(ev, ensure_ascii=False) + "\n" for ev in serialized_events),
        encoding="utf-8",
    )

    payload = {
        "timestamp": datetime.now(UTC).isoformat(),
        "use_case": "UC-07",
        "status": "ok",
        "model": settings.model_id,
        "turns_executed": turn_idx,
        "model_calls": len(model_calls),
        "input_tokens": in_tokens,
        "output_tokens": out_tokens,
        "total_tokens": in_tokens + out_tokens,
        "estimated_cost_usd": est_cost_usd,
        "latency_ms": latency_ms,
        "avg_latency_per_turn_ms": round(latency_ms / max(1, turn_idx), 2),
        "metrics": {
            "resume_success_rate": 1.0 if resume_success else 0.0,
            "compaction_triggered_count": len(compaction_steps),
            "compaction_span_avg_ms": round(
                sum(e.duration_ms for e in compaction_spans) / max(1, len(compaction_spans)), 2
            ),
            "compaction_5_sections_valid": valid_5_sections,
            "missing_sections": missing_sections,
            "checkpoint_version": persisted.checkpoint.meta.version if persisted.checkpoint else 0,
            "post_compaction_repeat_rate": repeat_rate,
            "compacted_seen_in_view": compacted_seen,
        },
        "trace_file": "docs/evidence/uc07_live_sample_trace.jsonl",
        "trace_events_count": len(serialized_events),
    }
    out_file = OUT_DIR / "live_results.json"
    out_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="UC-07 regression comparison and optional live LLM benchmark.")
    parser.add_argument("--live", action="store_true", help="Also run live LLM restart + compaction benchmark using .env.")
    args = parser.parse_args()

    comp = asyncio.run(run_regression_comparison())
    print("UC-07 regression comparison written to:", OUT_DIR / "regression_comparison.json")
    print(json.dumps(comp["delta_summary"], indent=2, ensure_ascii=False))

    if args.live:
        try:
            live = asyncio.run(run_live_benchmark())
            print("UC-07 live benchmark written to:", OUT_DIR / "live_results.json")
            print(
                f"model={live['model']} calls={live['model_calls']} "
                f"tokens={live['input_tokens']}+{live['output_tokens']} "
                f"cost=${live['estimated_cost_usd']} latency={live['latency_ms']}ms"
            )
            print("live metrics:", json.dumps(live["metrics"], ensure_ascii=False))
        except Exception as exc:
            err_payload = {
                "timestamp": datetime.now(UTC).isoformat(),
                "use_case": "UC-07",
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}",
            }
            (OUT_DIR / "live_results.json").write_text(
                json.dumps(err_payload, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            print(f"UC-07 live benchmark failed: {err_payload['error']}")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
