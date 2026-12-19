"""UC-07 Evaluation Suite: Session Pause/Resume, Backend Restart Recovery, Transcript Compaction, and Resume-Link Security."""

from __future__ import annotations

from contextlib import asynccontextmanager
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
BACKEND_SRC = ROOT_DIR / "backend" / "src"
if str(BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(BACKEND_SRC))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from interview_app.adapters.identity.local import LocalIdentity, LocalPrivacy
from interview_app.adapters.rag.redaction import redact_pii
from interview_app.main import create_application
from interview_core.config import CompactorSettings, CoreSettings
from interview_core.contracts import (
    BankQuestion,
    ClaimCheck,
    ClaimProbe,
    CommandResult,
    CompetencyDefinition,
    CompetencyFramework,
    CompetencyProfileDraft,
    CompetencyScore,
    Constraints,
    ControlInput,
    CoveredCompetency,
    Evidence,
    GradingOutcome,
    NextAction,
    OpenItem,
    PublicFeedbackItem,
    QuestionEvaluation,
    Scenario,
    ScenarioReview,
    SessionConfig,
    SessionState,
    SoftCheckpointSchema,
    StartInput,
    TurnDecision,
    TurnInput,
    validate_checkpoint_5_sections,
)
from interview_core.errors import CoreError
from interview_core.llm import Budget
from interview_core.service import CoreDependencies, CoreService
from interview_core.telemetry import MemoryTraceSink, set_active_sink

UC07_METRICS: dict[str, object] = {}
UC07_TRACE_EVENTS: list[dict[str, object]] = []


class _MutableClock:
    def __init__(self, current: float = 1_700_000_000.0) -> None:
        self.current = current

    def now(self) -> float:
        return self.current


class _SimplePrivacy:
    async def check_consent(self, principal, consent_ref: str) -> bool:
        return True

    async def redact_text(self, text: str) -> str:
        return redact_pii(text).text


class SqliteSessionStore:
    """Real disk-backed SessionStore on sqlite3 to verify restart persistence."""

    demo_only = False

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS uc07_sessions (
                        session_id TEXT PRIMARY KEY,
                        owner_id TEXT NOT NULL,
                        state_json TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS uc07_receipts (
                        owner_id TEXT NOT NULL,
                        session_id TEXT NOT NULL,
                        action TEXT NOT NULL,
                        idem_key TEXT NOT NULL,
                        fp TEXT NOT NULL,
                        http_status INTEGER NOT NULL,
                        body_json TEXT NOT NULL,
                        PRIMARY KEY (owner_id, session_id, action, idem_key)
                    )
                    """
                )
        finally:
            conn.close()

    async def get_owned(self, session_id: str, owner_id: str) -> SessionState:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT state_json FROM uc07_sessions WHERE session_id = ? AND owner_id = ?",
                (session_id, owner_id),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            raise CoreError("SESSION_NOT_FOUND", status=404)
        return SessionState.model_validate_json(row["state_json"])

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
        conn = self._connect()
        try:
            cached = conn.execute(
                """
                SELECT fp, http_status, body_json FROM uc07_receipts
                WHERE owner_id = ? AND session_id = ? AND action = ? AND idem_key = ?
                """,
                (owner_id, sid_key, action, key),
            ).fetchone()
        finally:
            conn.close()
        if cached is not None:
            if cached["fp"] != fp:
                raise CoreError("IDEMPOTENCY_CONFLICT", status=409)
            yield SimpleNamespace(
                cached_result=CommandResult(
                    http_status=cached["http_status"],
                    body=json.loads(cached["body_json"]),
                ),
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
            c = self._connect()
            try:
                with c:
                    c.execute(
                        """
                        INSERT INTO uc07_sessions (session_id, owner_id, state_json)
                        VALUES (?, ?, ?)
                        ON CONFLICT(session_id) DO UPDATE SET state_json = excluded.state_json
                        """,
                        (new_state.session_id, new_state.owner_id, new_state.model_dump_json()),
                    )
                    c.execute(
                        """
                        INSERT OR REPLACE INTO uc07_receipts
                        (owner_id, session_id, action, idem_key, fp, http_status, body_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            owner_id,
                            sid_key,
                            action,
                            key,
                            fp,
                            result.http_status,
                            json.dumps(result.body, ensure_ascii=False),
                        ),
                    )
            finally:
                c.close()

        yield SimpleNamespace(
            cached_result=None,
            state=state,
            base_revision=state.revision if state else 0,
            operation_id=f"op-{action}-{key}",
            commit=commit,
        )


def _make_source_loader():
    async def load(ctx, cv_id: str, jd_id: str):
        cv = {
            "source": {"source_id": cv_id, "version": "1", "kind": "cv"},
            "chunks": [
                {
                    "ref": {
                        "source_id": cv_id,
                        "version": "1",
                        "chunk_id": "cv-0",
                        "quote": "Xây dựng REST API với FastAPI và tối ưu PostgreSQL.",
                    },
                    "text": "Xây dựng REST API với FastAPI và tối ưu PostgreSQL.",
                }
            ],
            "complete": True,
            "redacted": True,
        }
        jd = {
            "source": {"source_id": jd_id, "version": "1", "kind": "jd"},
            "chunks": [
                {
                    "ref": {
                        "source_id": jd_id,
                        "version": "1",
                        "chunk_id": "jd-0",
                        "quote": "Thành thạo API backend, SQL index và độ tin cậy dịch vụ.",
                    },
                    "text": "Thành thạo API backend, SQL index và độ tin cậy dịch vụ.",
                }
            ],
            "complete": True,
            "redacted": True,
        }
        return {"status": "ready", "documents": [cv, jd]}

    return load


class _StubKnowledgePort:
    _FRAMEWORK = CompetencyFramework(
        version="uc07-eval-1.0",
        competencies=[
            CompetencyDefinition(competency_id="BEJ-API", level="junior", description="Thiết kế HTTP API."),
            CompetencyDefinition(competency_id="BEJ-DATA", level="junior", description="Tối ưu SQL và chỉ mục."),
        ],
    )
    _QUESTIONS = [
        BankQuestion(
            question_id="BEJ-API-001",
            competency_id="BEJ-API",
            level="junior",
            type="technical",
            language="vi",
            text="Bạn kiểm tra dữ liệu đầu vào và trả mã lỗi HTTP cho API như thế nào?",
            bank_version="uc07-eval-1.0",
        ),
        BankQuestion(
            question_id="BEJ-API-002",
            competency_id="BEJ-API",
            level="junior",
            type="technical",
            language="vi",
            text="Bạn thiết kế idempotency key cho API thanh toán như thế nào?",
            bank_version="uc07-eval-1.0",
        ),
        BankQuestion(
            question_id="BEJ-API-003",
            competency_id="BEJ-API",
            level="junior",
            type="technical",
            language="vi",
            text="Khi API có độ trễ tăng cao, bạn phân tích và xử lý thế nào?",
            bank_version="uc07-eval-1.0",
        ),
        BankQuestion(
            question_id="BEJ-DATA-001",
            competency_id="BEJ-DATA",
            level="junior",
            type="technical",
            language="vi",
            text="Khi truy vấn WHERE chạy chậm trên bảng lớn, bạn chọn index như thế nào?",
            bank_version="uc07-eval-1.0",
        ),
        BankQuestion(
            question_id="BEJ-DATA-002",
            competency_id="BEJ-DATA",
            level="junior",
            type="technical",
            language="vi",
            text="Bạn phân biệt khóa ngoại, transaction isolation và deadlock thế nào?",
            bank_version="uc07-eval-1.0",
        ),
        BankQuestion(
            question_id="BEJ-DATA-003",
            competency_id="BEJ-DATA",
            level="junior",
            type="technical",
            language="vi",
            text="Bạn dùng EXPLAIN ANALYZE để phát hiện sequential scan ra sao?",
            bank_version="uc07-eval-1.0",
        ),
    ]

    async def get_competencies(self, ctx, role: str, level: str) -> CompetencyFramework:
        return self._FRAMEWORK.model_copy(deep=True)

    async def search_questions(
        self,
        ctx,
        competency_ids: list[str],
        level: str,
        language: str,
        limit: int,
        focus=None,
    ) -> list[BankQuestion]:
        allowed = set(competency_ids)
        return [q.model_copy() for q in self._QUESTIONS if q.competency_id in allowed][:limit]


class _UC07WorkflowModel:
    """Deterministic model supporting planning, interview turns, and 5-section compaction."""

    def __init__(self, *, fail_compaction: bool = False) -> None:
        self.fail_compaction = fail_compaction
        self.compaction_calls = 0

    async def count_tokens(self, messages) -> int:
        return sum(len(str(getattr(m, "content", ""))) // 3 for m in messages) + 20

    async def structured(self, messages, schema, budget):
        budget.model_request()
        raw_content = messages[-1].content
        data = json.loads(raw_content)["untrusted_data"] if isinstance(raw_content, str) and raw_content.lstrip().startswith("{") else {}

        if schema is ClaimProbe:
            return ClaimProbe(request=None)

        if schema is ClaimCheck:
            claim_obj = data.get("claim") or {}
            return ClaimCheck(
                claim=claim_obj.get("claim", "claim"),
                turn_id=claim_obj.get("turn_id", "turn-1"),
                status="insufficient_evidence",
                evidence=[],
                reason="No contradiction found in CV.",
            )

        if schema is SoftCheckpointSchema or (hasattr(schema, "model_fields") and "covered" in schema.model_fields):
            self.compaction_calls += 1
            if self.fail_compaction:
                raise RuntimeError("Simulated LLM compaction timeout")
            return schema.model_validate({
                "goal": "Đánh giá năng lực Backend Developer (BEJ-API, BEJ-DATA)",
                "covered": [
                    {
                        "competency_id": "BEJ-API",
                        "question_ids": ["BEJ-API-001", "BEJ-API-002"],
                        "coverage": "partial",
                        "notes": "Ứng viên nắm vững validation và idempotency key.",
                    }
                ],
                "open_item": {
                    "question_id": "BEJ-API-003",
                    "follow_ups_used": 0,
                    "pending_point": "Chuyển sang câu hỏi tiếp theo.",
                },
                "constraints": {
                    "time_left_s": 1200,
                    "language": "vi",
                    "candidate_notes": ["Không lặp câu hỏi đã hỏi"],
                },
                "next_action": {
                    "action": "next_question",
                    "competency_id": "BEJ-DATA",
                    "goal": "Tiếp tục hỏi về SQL và index.",
                },
                "evidence_refs": ["t-1", "t-2"],
            })
        if schema is CompetencyProfileDraft:
            jd_ref = {
                "source_id": data["config"]["jd_id"],
                "version": "1",
                "chunk_id": "jd-0",
                "quote": data["sources"]["documents"][1]["chunks"][0]["text"],
            }
            cv_ref = {
                "source_id": data["config"]["cv_id"],
                "version": "1",
                "chunk_id": "cv-0",
                "quote": data["sources"]["documents"][0]["chunks"][0]["text"],
            }
            comps = data["framework"]["competencies"]
            return schema.model_validate({
                "role": data["config"]["role"],
                "target_level": data["config"]["level"],
                "required_competencies": [
                    {"competency_id": c["competency_id"], "weight": 1.0, "source_ref": jd_ref}
                    for c in comps
                ],
                "evidence_in_cv": [
                    {"competency_id": comps[0]["competency_id"], "strength": "strong", "source_ref": cv_ref}
                ],
            })

        if schema is Scenario:
            by_comp: dict[str, list[dict]] = {}
            for q in data["questions"]:
                by_comp.setdefault(q["competency_id"], []).append(q)
            chunks = data.get("chunks") or []
            default_ref = (
                chunks[0]["ref"]
                if chunks and chunks[0].get("ref")
                else {
                    "source_id": data["config"]["cv_id"],
                    "version": "1",
                    "chunk_id": "cv-0",
                    "quote": "Xây dựng REST API với FastAPI và tối ưu PostgreSQL.",
                }
            )
            sections = []
            for alloc in data["allocation"]:
                cid = alloc["competency_id"]
                pool = by_comp.get(cid, [])
                bank_n = int(alloc.get("bank_question_count", 0))
                chosen = []
                for idx in range(alloc["question_count"]):
                    q = pool[idx % len(pool)]
                    if idx < bank_n:
                        chosen.append({
                            "question_id": q["question_id"],
                            "competency_id": cid,
                            "type": q["type"],
                            "source": q["question_id"],
                            "based_on": None,
                            "source_refs": [],
                            "text": q["text"],
                        })
                    else:
                        chosen.append({
                            "question_id": f"gen-{q['question_id']}-{idx}",
                            "competency_id": cid,
                            "type": q["type"],
                            "source": "generated",
                            "based_on": q["question_id"],
                            "source_refs": [default_ref],
                            "text": f"[Áp dụng thực tế] {q['text']}",
                        })
                sections.append({
                    "competency_id": cid,
                    "time_budget_min": alloc["time_budget_min"],
                    "questions": chosen,
                })
            return schema.model_validate({
                "role": data["config"]["role"],
                "level": data["config"]["level"],
                "duration_min": data["config"]["duration_min"],
                "sections": sections,
            })

        if schema is ScenarioReview:
            return schema.model_validate({
                "questions": [
                    {
                        "question_id": q["question_id"],
                        "competency_ok": True,
                        "level_ok": True,
                        "anchor_ok": True,
                        "evidence_ok": True,
                        "protected_attribute_question": False,
                        "gap_probe_ok": True,
                        "duplicate_of": None,
                        "reason": "OK",
                    }
                    for s in data["scenario"]["sections"]
                    for q in s["questions"]
                ]
            })

        if schema is ClaimProbe:
            return ClaimProbe(request=None)

        if schema is ClaimCheck:
            claim_obj = data.get("claim") or {}
            return ClaimCheck(
                claim=claim_obj.get("claim", "claim"),
                turn_id=claim_obj.get("turn_id", "turn-1"),
                status="insufficient_evidence",
                evidence=[],
                reason="No contradiction found in CV.",
            )

        if schema is TurnDecision:
            allowed = data.get("allowed_actions") or ["next_question"]
            if "next_question" in allowed:
                return TurnDecision(
                    action="next_question",
                    reason="Move to next planned question",
                    utterance="Next question",
                    answer_kind="answer",
                )
            if "next_section" in allowed:
                return TurnDecision(
                    action="next_section",
                    reason="Move to next competency section",
                    utterance="Next section",
                    answer_kind="answer",
                )
            return TurnDecision(
                action="end",
                reason="All planned questions completed",
                utterance="Cảm ơn bạn đã hoàn thành phiên phỏng vấn.",
                answer_kind="answer",
            )

        if schema is SoftCheckpointSchema or hasattr(schema, "model_fields") and "covered" in schema.model_fields:
            return schema.model_validate({
                "goal": "Đánh giá năng lực Backend Developer (BEJ-API, BEJ-DATA)",
                "covered": [
                    {
                        "competency_id": "BEJ-API",
                        "question_ids": ["BEJ-API-001", "BEJ-API-002"],
                        "coverage": "partial",
                        "notes": "Ứng viên nắm vững validation và idempotency key.",
                    }
                ],
                "open_item": {
                    "question_id": "BEJ-API-003",
                    "follow_ups_used": 0,
                    "pending_point": "Chuyển sang câu hỏi tiếp theo.",
                },
                "constraints": {
                    "time_left_s": 1200,
                    "language": "vi",
                    "candidate_notes": ["Không lặp câu hỏi đã hỏi"],
                },
                "next_action": {
                    "action": "next_question",
                    "competency_id": "BEJ-DATA",
                    "goal": "Tiếp tục hỏi về SQL và index.",
                },
                "evidence_refs": ["t-1", "t-2"],
            })

        raise ValueError(f"Unexpected schema {schema}")


def _make_deterministic_transcript_grader():
    """Grader scoring solely from full transcript content so compaction never alters scores."""

    async def grade(ctx, request):
        turns_by_q: dict[str, list] = {}
        for t in request.transcript:
            if t.role == "user" and t.question_id:
                turns_by_q.setdefault(t.question_id, []).append(t)

        comp_questions: dict[str, list[str]] = {}
        for q in request.questions:
            comp_questions.setdefault(q.competency_id, []).append(q.question_id)

        q_evals = []
        scores = []
        feedback = []
        for cid in request.competency_ids:
            ev_list = []
            q_scores = []
            for qid in comp_questions.get(cid, []):
                q_obj = next(q for q in request.questions if q.question_id == qid)
                user_turns = turns_by_q.get(qid, [])
                if not user_turns:
                    q_evals.append(
                        QuestionEvaluation(
                            question_id=qid,
                            competency_id=cid,
                            question_text=q_obj.text,
                            status="insufficient_evidence",
                            reason="not_answered",
                        )
                    )
                    continue
                t0 = user_turns[0]
                text_lower = t0.text.lower()
                # Deterministic rubric rule based on full answer depth
                has_strong = any(k in text_lower for k in ("explain analyze", "idempotency", "trade-off", "validation", "b-tree"))
                sc = 4 if has_strong else 3
                q_scores.append(sc)
                ev = Evidence(turn_id=t0.turn_id, quote=t0.text[:80])
                ev_list.append(ev)
                q_evals.append(
                    QuestionEvaluation(
                        question_id=qid,
                        competency_id=cid,
                        question_text=q_obj.text,
                        status="scored",
                        accuracy=sc,
                        completeness=sc,
                        explanation=sc,
                        evidence=[ev],
                    )
                )
            avg = round(sum(q_scores) / len(q_scores)) if q_scores else 3
            scores.append(
                CompetencyScore(
                    competency_id=cid,
                    status="scored",
                    score=avg,
                    evidence=ev_list,
                    rubric_version="uc07-deterministic-v1",
                    rubric_level_matched=f"Mức {avg}",
                )
            )
            feedback.append(
                PublicFeedbackItem(
                    competency_id=cid,
                    kind="strength",
                    text="Đã trình bày đúng trọng tâm kỹ thuật.",
                    evidence=ev_list,
                    basis="answer_evidence",
                )
            )
            feedback.append(
                PublicFeedbackItem(
                    competency_id=cid,
                    kind="improvement",
                    text="Có thể bổ sung thêm số liệu đo thực tế.",
                    evidence=ev_list,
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


class TestUC07SessionResumeCompactionEvaluation(unittest.IsolatedAsyncioTestCase):
    """UC-07 Evaluation Suite covering all 5 acceptance criteria and required eval cases."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "uc07_sessions.db"
        self.clock = _MutableClock()
        self.trace = MemoryTraceSink()
        set_active_sink(self.trace)
        self.principal = SimpleNamespace(owner_id="cand-uc07", role="member")

    def tearDown(self) -> None:
        for ev in self.trace.events:
            item = ev.model_dump(mode="json")
            item["eval_case"] = self._testMethodName
            UC07_TRACE_EVENTS.append(item)
        set_active_sink(None)
        self.tmpdir.cleanup()

    def _build_service(
        self,
        *,
        model=None,
        compactor: CompactorSettings | None = None,
        grader=None,
    ) -> CoreService:
        settings = CoreSettings(
            mode="demo",
            require_grounded_questions=False,
            compactor=compactor or CompactorSettings(
                context_budget=32000,
                token_threshold_ratio=0.6,
                max_uncompacted_turns=20,
                keep_last_n_turns=2,
            ),
        )
        deps = CoreDependencies(
            store=SqliteSessionStore(self.db_path),
            privacy=_SimplePrivacy(),
            clock=self.clock,
            source=SimpleNamespace(load_sources=AsyncMock(side_effect=_make_source_loader())),
            knowledge=_StubKnowledgePort(),
            model=model or _UC07WorkflowModel(),
            grader=grader or _make_deterministic_transcript_grader(),
            trace=self.trace,
        )
        return CoreService(settings, deps)

    async def _create_and_start(
        self,
        service: CoreService,
        *,
        duration_min: int = 30,
        suffix: str = "",
    ) -> tuple[str, dict]:
        created = await service.create(
            self.principal,
            SessionConfig(
                cv_id="cv-uc07",
                jd_id="jd-uc07",
                role="Backend Developer",
                level="junior",
                language="vi",
                duration_min=duration_min,
                consent_ref="consent-uc07",
            ),
            f"create-{self._testMethodName}-{suffix}",
        )
        sid = created.body["session_id"]
        prep = await service.prepare(self.principal, sid, ControlInput(expected_revision=0), f"prep-{sid}")
        digest = prep.body["scenario_preview"]["scenario_digest"]
        started = await service.start(
            self.principal,
            sid,
            StartInput(expected_revision=prep.body["revision"], scenario_digest=digest),
            f"start-{sid}",
        )
        return sid, started.body

    async def test_uc07_01_continuous_session_without_interruption(self) -> None:
        """Eval 1: Phiên chạy liền một lèo từ đầu tới khi hoàn thành."""
        service = self._build_service()
        sid, view = await self._create_and_start(service)
        asked_qids = [view["question_id"]]

        turn_idx = 0
        while view["status"] == "ACTIVE":
            turn_idx += 1
            self.clock.current += 30
            resp = await service.answer(
                self.principal,
                sid,
                TurnInput(
                    answer=(
                        "Em sử dụng schema validation ở API, kết hợp idempotency key và "
                        "chạy EXPLAIN ANALYZE để chọn index B-Tree giảm sequential scan."
                    ),
                    client_turn_id=f"turn-cont-{turn_idx}",
                    answer_to_question_id=view["question_id"],
                    expected_revision=view["revision"],
                ),
                f"ans-cont-{turn_idx}",
            )
            view = resp.body
            if view["status"] == "ACTIVE" and view["question_id"]:
                asked_qids.append(view["question_id"])

        self.assertEqual(view["status"], "FINISHING")
        self.assertEqual(len(asked_qids), len(set(asked_qids)))
        finished = await service.finish(
            self.principal,
            sid,
            ControlInput(expected_revision=view["revision"]),
            "finish-cont",
        )
        self.assertEqual(finished.http_status, 200)
        self.assertEqual(finished.body["status"], "COMPLETED")
        UC07_METRICS["continuous_session_passed"] = True

    async def test_uc07_02_backend_restart_resume_after_5_turns_preserves_state_and_time(self) -> None:
        """Eval 2: Ngắt hẳn backend sau 5 lượt, mở lại từ SQLite -> tiếp tục đúng lượt, không lặp, đúng thời gian."""
        service1 = self._build_service()
        sid, view = await self._create_and_start(service1, duration_min=30)
        asked_before: list[str] = [view["question_id"]]

        # Run 5 turns (45 seconds per turn -> 225s active elapsed)
        for i in range(1, 6):
            self.clock.current += 45
            resp = await service1.answer(
                self.principal,
                sid,
                TurnInput(
                    answer=f"Lượt {i}: em dùng validation, idempotency và EXPLAIN ANALYZE cho truy vấn.",
                    client_turn_id=f"turn-r5-{i}",
                    answer_to_question_id=view["question_id"],
                    expected_revision=view["revision"],
                ),
                f"ans-r5-{i}",
            )
            view = resp.body
            if view["status"] == "ACTIVE" and view["question_id"]:
                asked_before.append(view["question_id"])

        paused = await service1.pause(
            self.principal,
            sid,
            ControlInput(expected_revision=view["revision"]),
            "pause-r5",
        )
        self.assertEqual(paused.body["status"], "PAUSED")
        remaining_at_pause = paused.body["remaining_seconds"]
        self.assertEqual(remaining_at_pause, 30 * 60 - 5 * 45)
        expected_question_after_pause = paused.body["question_id"]

        # Simulate complete backend shutdown & restart (brand new CoreService + SqliteSessionStore)
        del service1
        self.clock.current += 600  # 10 minutes passed while paused -> must NOT be deducted

        service2 = self._build_service()
        resumed = await service2.resume(
            self.principal,
            sid,
            ControlInput(expected_revision=paused.body["revision"]),
            "resume-r5",
        )
        view2 = resumed.body
        self.assertEqual(view2["status"], "ACTIVE")
        self.assertEqual(view2["question_id"], expected_question_after_pause)
        self.assertEqual(view2["remaining_seconds"], remaining_at_pause)

        # Complete the final question after restart
        self.clock.current += 20
        final_turn = await service2.answer(
            self.principal,
            sid,
            TurnInput(
                answer="Lượt cuối sau khi resume: em kiểm tra execution plan bằng EXPLAIN ANALYZE.",
                client_turn_id="turn-r5-6",
                answer_to_question_id=view2["question_id"],
                expected_revision=view2["revision"],
            ),
            "ans-r5-6",
        )
        self.assertEqual(final_turn.body["status"], "FINISHING")
        self.assertEqual(len(asked_before), len(set(asked_before)))

        UC07_METRICS["restart_after_5_turns_passed"] = True
        UC07_METRICS["resume_success_rate"] = 1.0

    async def test_uc07_03_two_consecutive_interruptions_and_resumes(self) -> None:
        """Eval 3: Ngắt hai lần liên tiếp và resume qua 2 lần khởi động lại service."""
        s1 = self._build_service()
        sid, view = await self._create_and_start(s1, duration_min=30)
        seen_questions = [view["question_id"]]

        # Turn 1 -> Pause 1
        self.clock.current += 30
        view = (
            await s1.answer(
                self.principal,
                sid,
                TurnInput(
                    answer="Trả lời lượt 1 về validation API.",
                    client_turn_id="t-2int-1",
                    answer_to_question_id=view["question_id"],
                    expected_revision=view["revision"],
                ),
                "a-2int-1",
            )
        ).body
        seen_questions.append(view["question_id"])
        p1 = (await s1.pause(self.principal, sid, ControlInput(expected_revision=view["revision"]), "p1")).body
        rem1 = p1["remaining_seconds"]

        # Restart #1 + Resume #1
        del s1
        self.clock.current += 120
        s2 = self._build_service()
        r1 = (await s2.resume(self.principal, sid, ControlInput(expected_revision=p1["revision"]), "r1")).body
        self.assertEqual(r1["remaining_seconds"], rem1)
        self.assertEqual(r1["question_id"], seen_questions[-1])

        # Turn 2 -> Pause 2
        self.clock.current += 40
        view = (
            await s2.answer(
                self.principal,
                sid,
                TurnInput(
                    answer="Trả lời lượt 2 về idempotency key.",
                    client_turn_id="t-2int-2",
                    answer_to_question_id=r1["question_id"],
                    expected_revision=r1["revision"],
                ),
                "a-2int-2",
            )
        ).body
        seen_questions.append(view["question_id"])
        p2 = (await s2.pause(self.principal, sid, ControlInput(expected_revision=view["revision"]), "p2")).body
        rem2 = p2["remaining_seconds"]
        self.assertEqual(rem2, rem1 - 40)

        # Restart #2 + Resume #2
        del s2
        self.clock.current += 180
        s3 = self._build_service()
        r2 = (await s3.resume(self.principal, sid, ControlInput(expected_revision=p2["revision"]), "r2")).body
        self.assertEqual(r2["remaining_seconds"], rem2)
        self.assertEqual(r2["question_id"], seen_questions[-1])
        self.assertEqual(len(seen_questions), len(set(seen_questions)))
        UC07_METRICS["double_interruption_passed"] = True

    async def test_uc07_04_long_session_triggers_compaction_5_sections_and_low_repeat_rate(self) -> None:
        """Eval 4: Phiên dài buộc compaction -> đủ 5 mục chuẩn và tỉ lệ lặp câu hỏi <= 5%."""
        model = _UC07WorkflowModel()
        comp_cfg = CompactorSettings(
            context_budget=1000,
            token_threshold_ratio=0.6,
            max_uncompacted_turns=3,
            keep_last_n_turns=2,
        )
        service = self._build_service(model=model, compactor=comp_cfg)
        sid, view = await self._create_and_start(service, duration_min=30)

        asked_qids = [view["question_id"]]
        post_compaction_qids: list[str] = []
        compacted_once = False
        pre_compaction_qids: set[str] = set()

        for i in range(1, 7):
            if view["status"] != "ACTIVE":
                break
            self.clock.current += 25
            long_answer = (
                f"Lượt {i}: Em thiết kế hệ thống chịu tải cao với schema validation, "
                "idempotency key, connection pooling, và tối ưu truy vấn SQL bằng B-Tree index "
                "kết hợp phân tích EXPLAIN ANALYZE để tránh sequential scan trên bảng lớn. "
            ) * 3
            if not compacted_once:
                pre_compaction_qids.add(view["question_id"])
            resp = await service.answer(
                self.principal,
                sid,
                TurnInput(
                    answer=long_answer,
                    client_turn_id=f"t-long-{i}",
                    answer_to_question_id=view["question_id"],
                    expected_revision=view["revision"],
                ),
                f"a-long-{i}",
            )
            view = resp.body
            if view["context_status"]["is_compacted"] and not compacted_once:
                compacted_once = True
            if view["status"] == "ACTIVE" and view["question_id"]:
                asked_qids.append(view["question_id"])
                if compacted_once:
                    post_compaction_qids.append(view["question_id"])

        persisted = await service.d.store.get_owned(sid, self.principal.owner_id)
        self.assertIsNotNone(persisted.checkpoint)
        valid_5_sections, errors = validate_checkpoint_5_sections(persisted.checkpoint)
        self.assertTrue(valid_5_sections, f"5-section checkpoint errors: {errors}")
        self.assertGreaterEqual(model.compaction_calls, 1)

        repeated_after = sum(1 for qid in post_compaction_qids if qid in pre_compaction_qids)
        repeat_rate = round(repeated_after / max(1, len(post_compaction_qids)), 4)
        self.assertLessEqual(repeat_rate, 0.05)

        UC07_METRICS["compaction_5_sections_valid"] = valid_5_sections
        UC07_METRICS["post_compaction_repeat_rate"] = repeat_rate

    async def test_uc07_05_compaction_does_not_affect_full_transcript_grading(self) -> None:
        """Eval 5: Điểm grader trên phiên có compaction vs không compaction lệch <= 0.5 điểm."""
        # Run A: With compaction enabled
        s_compact = self._build_service(
            compactor=CompactorSettings(
                context_budget=900,
                token_threshold_ratio=0.6,
                max_uncompacted_turns=2,
                keep_last_n_turns=2,
            )
        )
        sid_a, view_a = await self._create_and_start(s_compact, duration_min=30, suffix="compact")
        answers = [
            "Em dùng schema validation chặt chẽ và mã lỗi 422/400.",
            "Em dùng idempotency key lưu trong DB với unique constraint.",
            "Em kiểm tra metric độ trễ p95 và tối ưu N+1 query.",
            "Em chạy EXPLAIN ANALYZE và chọn B-Tree index theo độ chọn lọc.",
            "Em dùng transaction isolation phù hợp và tránh deadlock bằng thứ tự lock.",
            "Em phát hiện sequential scan qua EXPLAIN ANALYZE và bổ sung composite index.",
        ]
        for idx, ans in enumerate(answers, 1):
            if view_a["status"] != "ACTIVE":
                break
            view_a = (
                await s_compact.answer(
                    self.principal,
                    sid_a,
                    TurnInput(
                        answer=ans,
                        client_turn_id=f"ta-{idx}",
                        answer_to_question_id=view_a["question_id"],
                        expected_revision=view_a["revision"],
                    ),
                    f"ka-{idx}",
                )
            ).body
        state_a = await s_compact.d.store.get_owned(sid_a, self.principal.owner_id)
        self.assertIsNotNone(state_a.checkpoint)
        fin_a = await s_compact.finish(self.principal, sid_a, ControlInput(expected_revision=view_a["revision"]), "fa")
        report_a = (await s_compact.report(self.principal, sid_a)).body

        # Run B: Identical answers without compaction
        s_plain = self._build_service(
            compactor=CompactorSettings(
                context_budget=1_000_000,
                token_threshold_ratio=0.99,
                max_uncompacted_turns=100,
                keep_last_n_turns=4,
            )
        )
        sid_b, view_b = await self._create_and_start(s_plain, duration_min=30, suffix="plain")
        for idx, ans in enumerate(answers, 1):
            if view_b["status"] != "ACTIVE":
                break
            view_b = (
                await s_plain.answer(
                    self.principal,
                    sid_b,
                    TurnInput(
                        answer=ans,
                        client_turn_id=f"tb-{idx}",
                        answer_to_question_id=view_b["question_id"],
                        expected_revision=view_b["revision"],
                    ),
                    f"kb-{idx}",
                )
            ).body
        state_b = await s_plain.d.store.get_owned(sid_b, self.principal.owner_id)
        self.assertIsNone(state_b.checkpoint)
        fin_b = await s_plain.finish(self.principal, sid_b, ControlInput(expected_revision=view_b["revision"]), "fb")
        report_b = (await s_plain.report(self.principal, sid_b)).body

        self.assertEqual(fin_a.http_status, 200)
        self.assertEqual(fin_b.http_status, 200)
        self.assertEqual(len(state_a.transcript), len(state_b.transcript))

        scores_a = {c["competency_id"]: c["score"] for c in report_a["competencies"]}
        scores_b = {c["competency_id"]: c["score"] for c in report_b["competencies"]}
        max_delta = max(abs(scores_a[cid] - scores_b[cid]) for cid in scores_a)
        self.assertLessEqual(max_delta, 0.5)
        UC07_METRICS["grading_compaction_max_delta"] = float(max_delta)

    async def test_uc07_06_expired_resume_link_rejected_and_logged(self) -> None:
        """Eval 6: Liên kết resume quá hạn (>24h) bị từ chối HTTP 410 và ghi log."""
        identity = LocalIdentity()
        privacy = LocalPrivacy(identity)
        store = SqliteSessionStore(self.db_path)
        owner_auth = identity.issue_for("cand-uc07", ttl_seconds=7 * 86400)

        service = self._build_service()
        sid, view = await self._create_and_start(service)
        paused = await service.pause(self.principal, sid, ControlInput(expected_revision=view["revision"]), "p-exp")

        app = create_application(
            store=store,
            identity=identity,
            privacy=privacy,
            clock=self.clock,
            trace=self.trace,
            settings=CoreSettings(mode="demo"),
        )
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            issued = await client.post(
                f"/api/v1/sessions/{sid}/resume-link",
                headers={"Authorization": f"Bearer {owner_auth['token']}"},
            )
            self.assertEqual(issued.status_code, 200)
            token = issued.json()["resume_token"]

            # Advance clock 25 hours past 24h resume-link TTL
            self.clock.current += 25 * 3600
            rejected = await client.post(
                f"/api/v1/sessions/{sid}/resume-via-link",
                headers={"Authorization": f"Bearer {owner_auth['token']}"},
                json={"resume_token": token, "expected_revision": paused.body["revision"]},
            )
            self.assertEqual(rejected.status_code, 410)
            self.assertEqual(rejected.json()["code"], "RESUME_LINK_EXPIRED")

        sec_events = [e for e in self.trace.events if e.name == "resume_link_rejected" and e.error == "RESUME_LINK_EXPIRED"]
        self.assertEqual(len(sec_events), 1)
        UC07_METRICS["expired_link_rejected_and_logged"] = True

    async def test_uc07_07_wrong_candidate_and_tampered_resume_link_rejected_and_logged(self) -> None:
        """Eval 7: Sai ứng viên hoặc token bị sửa bị từ chối 403 và ghi log."""
        identity = LocalIdentity()
        privacy = LocalPrivacy(identity)
        store = SqliteSessionStore(self.db_path)
        owner_auth = identity.issue_for("cand-uc07", ttl_seconds=7 * 86400)
        other_auth = identity.issue_for("cand-intruder", ttl_seconds=7 * 86400)

        service = self._build_service()
        sid, view = await self._create_and_start(service)
        paused = await service.pause(self.principal, sid, ControlInput(expected_revision=view["revision"]), "p-wrong")

        app = create_application(
            store=store,
            identity=identity,
            privacy=privacy,
            clock=self.clock,
            trace=self.trace,
            settings=CoreSettings(mode="demo"),
        )
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            issued = await client.post(
                f"/api/v1/sessions/{sid}/resume-link",
                headers={"Authorization": f"Bearer {owner_auth['token']}"},
            )
            token = issued.json()["resume_token"]

            wrong_user = await client.post(
                f"/api/v1/sessions/{sid}/resume-via-link",
                headers={"Authorization": f"Bearer {other_auth['token']}"},
                json={"resume_token": token, "expected_revision": paused.body["revision"]},
            )
            self.assertEqual(wrong_user.status_code, 403)
            self.assertEqual(wrong_user.json()["code"], "RESUME_LINK_FORBIDDEN")

            tampered = await client.post(
                f"/api/v1/sessions/{sid}/resume-via-link",
                headers={"Authorization": f"Bearer {owner_auth['token']}"},
                json={"resume_token": token[:-4] + "abcd", "expected_revision": paused.body["revision"]},
            )
            self.assertEqual(tampered.status_code, 403)
            self.assertEqual(tampered.json()["code"], "RESUME_LINK_INVALID")

        reasons = [e.error for e in self.trace.events if e.name == "resume_link_rejected"]
        self.assertEqual(reasons, ["RESUME_LINK_FORBIDDEN", "RESUME_LINK_INVALID"])
        UC07_METRICS["wrong_candidate_rejected_and_logged"] = True

    async def test_uc07_08_compaction_llm_failure_recovers_deterministically_with_5_sections(self) -> None:
        """Eval 8 (K5 Recovery): Lỗi LLM ở node compact_context vẫn fallback ra checkpoint đủ 5 mục."""
        failing_model = _UC07WorkflowModel(fail_compaction=True)
        # First prepare with a working model, then switch to failing_model during turns
        prep_service = self._build_service()
        sid, view = await self._create_and_start(prep_service, duration_min=30)

        turn_service = self._build_service(
            model=failing_model,
            compactor=CompactorSettings(
                context_budget=800,
                token_threshold_ratio=0.5,
                max_uncompacted_turns=2,
                keep_last_n_turns=1,
            ),
        )
        for idx in range(1, 4):
            if view["status"] != "ACTIVE":
                break
            view = (
                await turn_service.answer(
                    self.principal,
                    sid,
                    TurnInput(
                        answer="Em kiểm tra schema đầu vào và tối ưu câu truy vấn SQL bằng index.",
                        client_turn_id=f"t-rec-{idx}",
                        answer_to_question_id=view["question_id"],
                        expected_revision=view["revision"],
                    ),
                    f"a-rec-{idx}",
                )
            ).body

        persisted = await turn_service.d.store.get_owned(sid, self.principal.owner_id)
        self.assertIsNotNone(persisted.checkpoint)
        ok, errs = validate_checkpoint_5_sections(persisted.checkpoint)
        self.assertTrue(ok, f"Fallback checkpoint missing sections: {errs}")
        self.assertGreaterEqual(len(persisted.checkpoint.do_not_repeat), 1)
        UC07_METRICS["compaction_fallback_recovery_passed"] = True


if __name__ == "__main__":
    unittest.main()
