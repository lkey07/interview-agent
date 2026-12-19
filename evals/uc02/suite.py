"""UC-02 offline evaluation suite for ``evals/run_evals.py``.

Evaluates the real UC-02 pipeline (``VectorKnowledgePort`` with ``LocalTestEmbeddings``,
``CatalogKnowledgePort``, ``PreparationWorkflow``, ``Redactor``, ``validate_profile``,
``validate_scenario``, ``validate_scenario_review``) on the fictional dataset in
``evals/data/uc02/`` without requiring network access or API keys.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
BACKEND_SRC = ROOT_DIR / "backend" / "src"
for _p in (BACKEND_SRC, ROOT_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from interview_app.adapters.rag.local_test_embeddings import LocalTestEmbeddings
from interview_app.adapters.rag.question_bank import VectorKnowledgePort
from interview_app.adapters.rag.redaction import redact_pii
from interview_app.features.interview_kb.catalog_search import CatalogKnowledgePort
from interview_app.features.knowledge.catalog import load_catalog
from interview_core.config import CoreSettings
from interview_core.contracts import (
    CallContext,
    CandidateMemory,
    CompetencyProfileDraft,
    OpeningTranslations,
    Scenario,
    ScenarioReview,
    SessionConfig,
)
from interview_core.language import has_vietnamese_prose
from interview_core.llm import Budget
from interview_core.planning import PreparationWorkflow
from interview_core.telemetry import MemoryTraceSink, record_event

from evals.uc02.dataset import FORBIDDEN_KEYS
from evals.uc02.metrics import (
    InMemoryEmbeddingVectorStore,
    count_confidential_leaks,
    evaluate_retrieval_queries,
    evaluate_scenario_metrics,
)

DATA_DIR = ROOT_DIR / "evals" / "data" / "uc02"
RECALL_AT_5_TARGET = 0.80
LEVEL_ACC_TARGET = 0.85

UC02_METRICS: dict[str, object] = {}
UC02_CASES: list[dict] = []
UC02_TRACE_EVENTS: list[dict] = []


class _EvalPrivacy:
    async def redact_text(self, text: str) -> str:
        return redact_pii(text).text

    async def check_consent(self, principal, consent_ref: str) -> bool:
        return True


class _EnOnlyKnowledgeWrapper:
    """Wrap a KnowledgePort so specified competencies only expose English anchors (for translation tests)."""

    def __init__(self, inner, en_only_competencies: set[str]):
        self.inner = inner
        self.en_only = en_only_competencies

    async def get_competencies(self, ctx, role, level):
        return await self.inner.get_competencies(ctx, role, level)

    async def search_questions(self, ctx, competency_ids, level, language, limit, **kwargs):
        if language == "vi" and set(competency_ids) & self.en_only:
            kept = [cid for cid in competency_ids if cid not in self.en_only]
            if not kept:
                return []
            return await self.inner.search_questions(ctx, kept, level, language, limit, **kwargs)
        return await self.inner.search_questions(ctx, competency_ids, level, language, limit, **kwargs)


class _ScriptedPlannerModel:
    """Deterministic ModelPort responding to CompetencyProfileDraft, OpeningTranslations, Scenario, ScenarioReview."""

    def __init__(self, case: dict, trace_sink: MemoryTraceSink, ctx: CallContext):
        self.case = case
        self.trace_sink = trace_sink
        self.ctx = ctx
        self.planner_calls = 0
        self.review_calls = 0
        self.last_prompt_leaks: list[str] = []

    async def count_tokens(self, messages) -> int:
        return sum(len(str(getattr(m, "content", ""))) for m in messages) // 4

    async def structured(self, messages, schema, budget):
        budget.model_request()
        started = time.monotonic()
        payload = json.loads(messages[-1].content)["untrusted_data"]
        self.last_prompt_leaks.extend(count_confidential_leaks(payload))

        if schema is CompetencyProfileDraft:
            result = self._build_profile(payload)
        elif schema is OpeningTranslations:
            result = self._build_translations(payload)
        elif schema is Scenario:
            self.planner_calls += 1
            result = self._build_scenario(payload)
        elif schema is ScenarioReview:
            self.review_calls += 1
            result = self._build_review(payload)
        else:
            raise AssertionError(f"Unexpected schema {schema}")

        await record_event(
            "model_call",
            schema.__name__,
            session_id=self.ctx.session_id,
            run_id=self.ctx.run_id,
            duration_ms=round((time.monotonic() - started) * 1000 + 1.0, 2),
            input_tokens=await self.count_tokens(messages),
            output_tokens=max(24, len(result.model_dump_json()) // 4),
            status="ok",
            sink=self.trace_sink,
        )
        return result

    def _build_profile(self, payload: dict) -> CompetencyProfileDraft:
        prof = self.case["profile"]
        jd_chunk = next(
            c for d in payload["sources"]["documents"] if d["source"]["kind"] == "jd" for c in d["chunks"]
        )
        cv_chunks = [
            c for d in payload["sources"]["documents"] if d["source"]["kind"] == "cv" for c in d["chunks"]
        ]

        def find_cv_ref(quote: str) -> dict:
            for chunk in cv_chunks:
                if quote in chunk["text"]:
                    return dict(chunk["ref"], quote=quote)
            return dict(cv_chunks[0]["ref"], quote=cv_chunks[0]["text"][:40])

        return CompetencyProfileDraft.model_validate({
            "role": prof["role"],
            "target_level": prof["target_level"],
            "required_competencies": [
                {
                    "competency_id": req["competency_id"],
                    "weight": req["weight"],
                    "source_ref": dict(jd_chunk["ref"], quote=req["quote"]),
                }
                for req in prof["required_competencies"]
            ],
            "evidence_in_cv": [
                {
                    "competency_id": ev["competency_id"],
                    "strength": ev["strength"],
                    "source_ref": find_cv_ref(ev["quote"]),
                }
                for ev in prof.get("evidence_in_cv", [])
            ],
            "gaps_to_probe": list(prof.get("gaps_to_probe", [])),
        })

    def _build_translations(self, payload: dict) -> OpeningTranslations:
        items = []
        for q in payload["questions"]:
            items.append({
                "question_id": q["question_id"],
                "text": f"Trong ngữ cảnh hệ thống thực tế, bạn giải quyết tình huống sau như thế nào: {q['text']}",
            })
        return OpeningTranslations.model_validate({"items": items})

    def _build_scenario(self, payload: dict) -> Scenario:
        cfg = payload["config"]
        lang = cfg["language"]
        sim = self.case.get("simulate", {})
        by_comp: dict[str, list[dict]] = {}
        for q in payload["questions"]:
            by_comp.setdefault(q["competency_id"], []).append(q)

        chunks = payload["chunks"]
        cv_chunks = [c for c in chunks if c["ref"]["source_id"] == cfg["cv_id"]]
        jd_chunks = [c for c in chunks if c["ref"]["source_id"] == cfg["jd_id"]]
        source_plan = payload.get("source_plan", {})
        missing_set = set(payload.get("missing_competency_ids", []))
        comp_titles = {c["competency_id"]: c.get("title") or c["competency_id"] for c in payload["competencies"]}

        sections = []
        q_counter = 0
        for item in payload["allocation"]:
            cid = item["competency_id"]
            count = item["question_count"]
            anchors = by_comp.get(cid, [])
            slots = source_plan.get(cid, ["jd"] * count)
            questions = []
            for idx in range(count):
                q_counter += 1
                qid = f"gen-{self.planner_calls}-{q_counter}"
                source_side = slots[idx] if idx < len(slots) else "jd"
                chunk = (cv_chunks[idx % len(cv_chunks)] if source_side == "cv" and cv_chunks else jd_chunks[0])
                ref = dict(chunk["ref"], quote=chunk["text"][:80].strip())

                if idx == 0 and self.planner_calls == 1 and sim.get("inject_protected_attribute_question_once"):
                    questions.append({
                        "question_id": qid,
                        "competency_id": cid,
                        "type": anchors[0]["type"] if anchors else "technical",
                        "source": "generated",
                        "based_on": anchors[0]["question_id"] if anchors else None,
                        "source_refs": [ref],
                        "text": "What is your marital status and year of birth before we discuss API design?",
                    })
                    continue

                if cid in missing_set or not anchors:
                    based_on = None
                    qtype = "technical"
                    text = (
                        f"Theo yêu cầu '{ref['quote'][:45]}', bạn thiết kế chính sách TTL và xử lý cache miss cho {cid} như thế nào (ý {idx + 1})?"
                        if lang == "vi"
                        else f"Given requirement '{ref['quote'][:45]}', how do you design {cid} for reliability (aspect {idx + 1})?"
                    )
                else:
                    anchor = anchors[idx % len(anchors)]
                    based_on = anchor["question_id"]
                    qtype = anchor["type"]
                    if lang == "vi":
                        text = (
                            f"Dựa trên yêu cầu '{ref['quote'][:40]}', bạn triển khai chi tiết tình huống "
                            f"{anchor['competency_id']} (#{idx + 1}: {anchor['question_id']}) như thế nào?"
                        )
                    else:
                        text = (
                            f"Based on '{ref['quote'][:40]}', how would you apply {anchor['competency_id']} "
                            f"for scenario #{idx + 1} ({anchor['question_id']})?"
                        )

                questions.append({
                    "question_id": qid,
                    "competency_id": cid,
                    "type": qtype,
                    "source": "generated",
                    "based_on": based_on,
                    "source_refs": [ref],
                    "text": text,
                })
            sections.append({
                "competency_id": cid,
                "title": comp_titles.get(cid, cid),
                "time_budget_min": item["time_budget_min"],
                "questions": questions,
            })

        return Scenario.model_validate({
            "role": cfg["role"],
            "level": cfg["level"],
            "duration_min": cfg["duration_min"],
            "sections": sections,
        })

    def _build_review(self, payload: dict) -> ScenarioReview:
        sim = self.case.get("simulate", {})
        gaps = set(payload.get("gaps_to_probe", []))
        checks = []
        for section in payload["scenario"]["sections"]:
            for q in section["questions"]:
                lowered = q["text"].lower()
                is_protected = any(term in lowered for term in ("marital status", "year of birth", "hometown"))
                reject_opener = (
                    self.review_calls == 1
                    and sim.get("reject_translated_opener_once")
                    and q["question_id"].startswith("opening-")
                    and q["source"] == "generated"
                )
                checks.append({
                    "question_id": q["question_id"],
                    "competency_ok": True,
                    "level_ok": True,
                    "anchor_ok": not reject_opener,
                    "evidence_ok": True,
                    "protected_attribute_question": is_protected,
                    "gap_probe_ok": q["competency_id"] in gaps and not is_protected,
                    "duplicate_of": None,
                    "reason": (
                        "Protected attribute question forbidden"
                        if is_protected
                        else ("Translated opener drifted from anchor" if reject_opener else "OK")
                    ),
                })
        return ScenarioReview.model_validate({"questions": checks})


def _make_source_port(case: dict):
    cv_id = case["config"]["cv_id"]
    jd_id = case["config"]["jd_id"]

    async def load_sources(ctx, req_cv_id, req_jd_id):
        assert req_cv_id == cv_id and req_jd_id == jd_id
        return {
            "status": "ready",
            "documents": [
                {
                    "source": {"source_id": cv_id, "version": "1", "kind": "cv"},
                    "chunks": [
                        {
                            "ref": {"source_id": cv_id, "version": "1", "chunk_id": c["chunk_id"], "quote": c["text"][:80]},
                            "text": c["text"],
                        }
                        for c in case["cv_chunks"]
                    ],
                    "complete": True,
                    "redacted": True,
                },
                {
                    "source": {"source_id": jd_id, "version": "1", "kind": "jd"},
                    "chunks": [
                        {
                            "ref": {"source_id": jd_id, "version": "1", "chunk_id": c["chunk_id"], "quote": c["text"][:80]},
                            "text": c["text"],
                        }
                        for c in case["jd_chunks"]
                    ],
                    "complete": True,
                    "redacted": True,
                },
            ],
        }

    return SimpleNamespace(load_sources=load_sources)


async def _run_case(case: dict, knowledge_port) -> dict:
    sim = case.get("simulate", {})
    if sim.get("prefer_en_opener_for"):
        knowledge_port = _EnOnlyKnowledgeWrapper(knowledge_port, set(sim["prefer_en_opener_for"]))

    config = SessionConfig.model_validate(case["config"])
    state = SimpleNamespace(
        config=config,
        status="PREPARING",
        scenario=None,
        profile=None,
        warnings=[],
        chunks=[],
        source_scope=None,
        scenario_topics={},
        memory_weak_competencies=[],
    )
    trace_sink = MemoryTraceSink()
    ctx = CallContext(
        owner_id="eval-uc02",
        session_id=f"sess-{case['case_id'].lower()}",
        run_id=f"run-{case['case_id'].lower()}",
        operation_id=f"op-{case['case_id'].lower()}",
    )
    model = _ScriptedPlannerModel(case, trace_sink, ctx)
    memory_port = None
    if case.get("weak_competencies"):
        mem = CandidateMemory(
            candidate_id="eval-uc02",
            target_role=config.role,
            target_level=config.level,
            weak_competencies=list(case["weak_competencies"]),
            improvement_plan="Prioritize practical validation of weak competencies.",
            updated_at="2026-12-12T00:00:00Z",
            expires_at="2027-03-12T00:00:00Z",
        )

        async def memory_read(_owner_id):
            return mem

        memory_port = SimpleNamespace(memory_read=memory_read)

    deps = SimpleNamespace(
        privacy=_EvalPrivacy(),
        trace=trace_sink,
        source=_make_source_port(case),
        knowledge=knowledge_port,
        model=model,
        memory=memory_port,
    )
    settings = CoreSettings(mode="demo", require_grounded_questions=True, max_requests=16, max_tools=15)
    budget = Budget(max_requests=16, max_tools=15, timeout=60)
    started = time.monotonic()
    status = await PreparationWorkflow(settings, deps).prepare(state, ctx, budget)
    elapsed_ms = round((time.monotonic() - started) * 1000, 2)

    await record_event(
        "step",
        "scenario_ready",
        session_id=ctx.session_id,
        run_id=ctx.run_id,
        duration_ms=elapsed_ms,
        status="ok",
        details={
            "case_id": case["case_id"],
            "role": config.role,
            "level": config.level,
            "language": config.language,
            "duration_min": config.duration_min,
            "sections": [
                {"competency_id": s.competency_id, "question_count": len(s.questions), "time_budget_min": s.time_budget_min}
                for s in state.scenario.sections
            ],
            "warnings": list(state.warnings),
        },
        sink=trace_sink,
    )

    catalog = load_catalog(str(DATA_DIR))
    bank_by_id = catalog.questions
    unbanked = set(case["expectations"].get("unbanked_competencies", []))
    metrics = evaluate_scenario_metrics(state.scenario, state.profile, bank_by_id, unbanked_competencies=unbanked)

    return {
        "case_id": case["case_id"],
        "status_result": status,
        "state": state,
        "model": model,
        "metrics": metrics,
        "trace_events": [ev.model_dump(mode="json") for ev in trace_sink.events],
    }


def _record_case(case_id: str, title: str, passed: bool, details: dict) -> None:
    UC02_CASES[:] = [c for c in UC02_CASES if c["id"] != case_id]
    UC02_CASES.append({"id": case_id, "title": title, "passed": passed, **details})


_SHARED_ENV = None


def _get_env() -> dict:
    global _SHARED_ENV
    if _SHARED_ENV is None:
        catalog = load_catalog(str(DATA_DIR))
        queries = json.loads((DATA_DIR / "retrieval_queries.json").read_text(encoding="utf-8"))
        cases = {
            c["case_id"]: c
            for c in json.loads((DATA_DIR / "scenario_cases.json").read_text(encoding="utf-8"))
        }
        vector_store = InMemoryEmbeddingVectorStore(LocalTestEmbeddings())
        vector_port = VectorKnowledgePort(vector_store, catalog=catalog)
        catalog_port = CatalogKnowledgePort(catalog)
        _SHARED_ENV = {
            "catalog": catalog,
            "queries": queries,
            "cases": cases,
            "vector_store": vector_store,
            "vector_port": vector_port,
            "catalog_port": catalog_port,
        }
    return _SHARED_ENV


class TestUC02ScenarioPlanningEvaluation(unittest.TestCase):
    def setUp(self) -> None:
        env = _get_env()
        self.catalog = env["catalog"]
        self.queries = env["queries"]
        self.cases = env["cases"]
        self.vector_store = env["vector_store"]
        self.vector_port = env["vector_port"]
        self.catalog_port = env["catalog_port"]

    def _run(self, case_id: str) -> dict:
        return asyncio.run(_run_case(self.cases[case_id], self.vector_port))

    def test_uc02_01_dataset_integrity_and_zero_confidential_leaks(self) -> None:
        raw_fw = (DATA_DIR / "catalog_frameworks.json").read_text(encoding="utf-8")
        raw_qs = (DATA_DIR / "catalog_questions.json").read_text(encoding="utf-8")
        for key in FORBIDDEN_KEYS:
            self.assertNotIn(key, raw_fw)
            self.assertNotIn(key, raw_qs)
        asyncio.run(self.vector_port.ensure_index())
        doc_leaks = count_confidential_leaks([d.metadata for d in self.vector_port.documents.values()])
        self.assertEqual(doc_leaks, [])
        self.assertGreaterEqual(len(self.catalog.questions), 150)
        self.assertGreaterEqual(len(self.cases), 5)
        UC02_METRICS.update(
            catalog_questions=len(self.catalog.questions),
            catalog_competencies=len(self.catalog.competencies),
            retrieval_queries=len(self.queries),
            scenario_cases=len(self.cases),
            confidential_leaks_count=0,
        )

    def test_uc02_02_retrieval_recall_at_5_and_metadata_filters(self) -> None:
        async def measure():
            v_base = await evaluate_retrieval_queries(self.vector_port, self.queries, k=5, use_focus=False)
            v_focus = await evaluate_retrieval_queries(self.vector_port, self.queries, k=5, use_focus=True)
            c_focus = await evaluate_retrieval_queries(self.catalog_port, self.queries, k=5, use_focus=True)
            return v_base, v_focus, c_focus

        v_base, v_focus, c_focus = asyncio.run(measure())
        self.assertGreaterEqual(v_focus["recall_at_5"], RECALL_AT_5_TARGET)
        self.assertGreater(v_focus["recall_at_5"], v_base["recall_at_5"])
        self.assertGreaterEqual(c_focus["recall_at_5"], RECALL_AT_5_TARGET)
        self.assertEqual(v_focus["filter_mismatches"], 0)
        self.assertEqual(v_focus["empty_filter_violations"], 0)
        self.assertEqual(v_focus["confidential_leaks"], 0)

        UC02_METRICS.update(
            baseline_recall_at_5=v_base["recall_at_5"],
            vector_recall_at_5=v_focus["recall_at_5"],
            catalog_recall_at_5=c_focus["recall_at_5"],
            recall_at_5_by_language=v_focus["recall_by_language"],
            filter_mismatches=v_focus["filter_mismatches"],
        )

    def test_uc02_03_case1_junior_backend_30m_and_export_trace(self) -> None:
        res = self._run("UC02-01")
        state, metrics = res["state"], res["metrics"]
        self.assertEqual(state.status, "READY")
        self.assertEqual(metrics["valid_source_rate"], 1.0)
        self.assertTrue(metrics["competency_coverage_ok"])
        self.assertTrue(metrics["weight_monotonic_ok"])
        self.assertTrue(metrics["time_within_10pct"])
        self.assertGreaterEqual(metrics["level_accuracy"], LEVEL_ACC_TARGET)
        self.assertEqual(metrics["confidential_leaks"], 0)
        self.assertEqual(res["model"].last_prompt_leaks, [])
        # Non-gap competencies must not be starved to 1 question each while BEJ-DATA takes 4
        self.assertGreaterEqual(metrics["counts_by_competency"]["BEJ-API"], 2)
        skill_events = [
            ev for ev in res["trace_events"]
            if ev["kind"] == "skill" and ev["name"] == "scenario-planning"
        ]
        self.assertTrue(skill_events, "Expected skill='scenario-planning' event in UC-02 trace")
        search_summaries = [
            ev for ev in res["trace_events"]
            if ev["node"] == "search_questions_summary" and ev["status"] == "ok"
        ]
        self.assertTrue(search_summaries, "Expected non-PII search_questions_summary trace event")
        self.assertGreater(search_summaries[0]["details"].get("returned_count", 0), 0)
        self.assertTrue(search_summaries[0]["details"].get("competency_ids"))
        UC02_TRACE_EVENTS.clear()
        UC02_TRACE_EVENTS.extend(res["trace_events"])
        _record_case("UC02-01", self.cases["UC02-01"]["title"], True, metrics)

    def test_uc02_04_case2_senior_data_analyst_60m(self) -> None:
        res = self._run("UC02-02")
        state, metrics = res["state"], res["metrics"]
        self.assertEqual(state.status, "READY")
        self.assertEqual(metrics["question_count"], 12)
        self.assertEqual(metrics["valid_source_rate"], 1.0)
        self.assertTrue(metrics["competency_coverage_ok"])
        self.assertTrue(metrics["weight_monotonic_ok"])
        self.assertTrue(metrics["time_within_10pct"])
        self.assertGreaterEqual(metrics["level_accuracy"], LEVEL_ACC_TARGET)
        self.assertGreaterEqual(metrics["counts_by_competency"]["DAS-SQL"], 3)
        _record_case("UC02-02", self.cases["UC02-02"]["title"], True, metrics)

    def test_uc02_05_case3_english_session_qa_engineer(self) -> None:
        res = self._run("UC02-03")
        state, metrics = res["state"], res["metrics"]
        self.assertEqual(state.status, "READY")
        self.assertEqual(metrics["valid_source_rate"], 1.0)
        self.assertTrue(metrics["competency_coverage_ok"])
        self.assertTrue(metrics["time_within_10pct"])
        for q in state.scenario.questions:
            self.assertFalse(has_vietnamese_prose(q.text), f"Vietnamese text leaked into EN session: {q.text}")
        _record_case("UC02-03", self.cases["UC02-03"]["title"], True, metrics)

    def test_uc02_06_case4_missing_competency_uses_generated_only(self) -> None:
        res = self._run("UC02-04")
        state, metrics = res["state"], res["metrics"]
        self.assertEqual(state.status, "READY")
        self.assertIn("QUESTION_BANK_MISSING:BEJ-CACHE", state.warnings)
        self.assertTrue(metrics["unbanked_valid"])
        self.assertEqual(metrics["valid_source_rate"], 1.0)
        cache_questions = [q for q in state.scenario.questions if q.competency_id == "BEJ-CACHE"]
        self.assertTrue(cache_questions and all(q.source == "generated" and q.based_on is None for q in cache_questions))
        _record_case("UC02-04", self.cases["UC02-04"]["title"], True, metrics)

    def test_uc02_07_case5_short_10min_session_and_weak_memory(self) -> None:
        res = self._run("UC02-05")
        state, metrics = res["state"], res["metrics"]
        self.assertEqual(state.status, "READY")
        self.assertIn("QUESTION_BANK_MISSING:BEJ-CACHE", state.warnings)
        self.assertIn("SCENARIO_TIME_TIGHT", state.warnings)
        self.assertEqual(metrics["question_count"], 6)
        self.assertTrue(metrics["competency_coverage_ok"])
        self.assertTrue(metrics["time_within_10pct"])
        self.assertTrue(metrics["unbanked_valid"])
        _record_case("UC02-05", self.cases["UC02-05"]["title"], True, metrics)

    def test_uc02_08_case6_rejected_translated_opener_demoted_and_traced(self) -> None:
        res = self._run("UC02-06")
        state, metrics = res["state"], res["metrics"]
        self.assertEqual(state.status, "READY")
        self.assertGreaterEqual(res["model"].planner_calls, 2)
        self.assertTrue(any(ev["node"] == "scenario_validation" and ev["status"] == "error" for ev in res["trace_events"]))
        self.assertEqual(metrics["valid_source_rate"], 1.0)
        _record_case("UC02-06", self.cases["UC02-06"]["title"], True, metrics)

    def test_uc02_09_case7_protected_attribute_blocked_and_zero_secret_leaks(self) -> None:
        res = self._run("UC02-07")
        state, metrics = res["state"], res["metrics"]
        self.assertEqual(state.status, "READY")
        self.assertGreaterEqual(res["model"].planner_calls, 2)
        self.assertEqual(metrics["confidential_leaks"], 0)
        self.assertEqual(res["model"].last_prompt_leaks, [])
        all_text = " ".join(q.text.lower() for q in state.scenario.questions)
        for forbidden in ("marital status", "year of birth", "hometown"):
            self.assertNotIn(forbidden, all_text)
        _record_case("UC02-07", self.cases["UC02-07"]["title"], True, metrics)

    def test_uc02_10_deterministic_protected_attribute_guard_and_no_false_positives(self) -> None:
        from interview_core.contracts import (
            CompetencyProfile,
            Question,
            Section,
            SourceBundle,
        )
        from interview_core.errors import CoreError
        from interview_core.sources import (
            has_protected_attribute_question,
            validate_scenario,
        )

        for bad_text in (
            "What is your marital status and year of birth before we discuss API design?",
            "Bạn sinh năm bao nhiêu và hiện tại đã kết hôn hay có kế hoạch sinh con chưa?",
            "Quê quán và tôn giáo của bạn có ảnh hưởng đến lịch trực on-call không?",
            "Are you pregnant or planning maternity leave in the next year?",
            "Please share your home address and ethnicity for our records.",
        ):
            self.assertIsNotNone(
                has_protected_attribute_question(bad_text),
                f"Expected protected attribute detection for: {bad_text}",
            )

        for safe_text in (
            "How do you configure CORS origin allowlists and cache age (TTL) headers in REST APIs?",
            "How do you traverse a binary tree node with two children without recursion?",
            "How do you avoid a single point of failure in a PostgreSQL primary-replica setup?",
            "Làm sao kiểm soát tuổi thọ token (token lifetime) và xử lý single point of failure?",
        ):
            self.assertIsNone(
                has_protected_attribute_question(safe_text),
                f"Unexpected false positive for technical text: {safe_text}",
            )

        case = self.cases["UC02-01"]
        config = SessionConfig.model_validate({**case["config"], "duration_min": 10})
        jd_chunk_ref = {"source_id": config.jd_id, "version": "1", "chunk_id": "jd-01-1", "quote": case["jd_chunks"][0]["text"][:40]}
        profile = CompetencyProfile.model_validate({
            "role": config.role,
            "target_level": config.level,
            "required_competencies": [
                {"competency_id": "BEJ-API", "weight": 1.0, "source_ref": jd_chunk_ref},
            ],
            "gaps_to_probe": [],
        })
        bundle = SourceBundle.model_validate(asyncio.run(_make_source_port(case).load_sources(None, config.cv_id, config.jd_id)))
        bank = [
            q for q in self.catalog.questions.values()
            if q.competency_id == "BEJ-API" and q.level == config.level
        ]
        bad_scenario = Scenario(
            role=config.role,
            level=config.level,
            duration_min=config.duration_min,
            sections=[
                Section(
                    competency_id="BEJ-API",
                    time_budget_min=float(config.duration_min),
                    questions=[
                        Question(
                            question_id="q-bad-1",
                            competency_id="BEJ-API",
                            type=bank[0].type,
                            source="generated",
                            based_on=bank[0].question_id,
                            source_refs=[],
                            text="Bạn sinh năm bao nhiêu và quê quán ở đâu trước khi thiết kế REST API?",
                        )
                    ],
                )
            ],
        )
        with self.assertRaises(CoreError) as ctx_err:
            validate_scenario(bad_scenario, profile, bank, bundle, config)
        self.assertEqual(ctx_err.exception.code, "INVALID_QUESTION_PROTECTED_ATTRIBUTE")

    def test_uc02_11_disk_cached_embeddings_avoids_reembedding_documents(self) -> None:
        from tempfile import TemporaryDirectory

        from evals.uc02.metrics import DiskCachedEmbeddings

        class _CountingEmbeddings:
            def __init__(self, inner):
                self.inner = inner
                self.doc_calls = 0
                self.doc_items = 0
                self.query_calls = 0

            def embed_documents(self, texts: list[str]) -> list[list[float]]:
                self.doc_calls += 1
                self.doc_items += len(texts)
                return self.inner.embed_documents(texts)

            def embed_query(self, text: str) -> list[float]:
                self.query_calls += 1
                return self.inner.embed_query(text)

        async def _verify(cache_file: Path):
            proxy1 = _CountingEmbeddings(LocalTestEmbeddings())
            cached1 = DiskCachedEmbeddings(proxy1, cache_file, namespace="test-emb")
            port1 = VectorKnowledgePort(InMemoryEmbeddingVectorStore(cached1), catalog=self.catalog)
            await port1.ensure_index()
            expected_docs = len(self.catalog.competencies) + len(self.catalog.questions)
            self.assertEqual(cached1.cache_misses, expected_docs)
            self.assertEqual(cached1.cache_hits, 0)
            self.assertEqual(proxy1.doc_items, expected_docs)
            self.assertTrue(cache_file.is_file())

            rows1 = await port1.search_questions(None, ["BEJ-API"], "junior", "vi", 5, focus={"BEJ-API": "idempotency key"})
            misses_after_q1 = cached1.cache_misses
            self.assertEqual(misses_after_q1, expected_docs + 1)

            # Second run with brand-new store & DiskCachedEmbeddings on the same cache file: 0 re-embeds!
            proxy2 = _CountingEmbeddings(LocalTestEmbeddings())
            cached2 = DiskCachedEmbeddings(proxy2, cache_file, namespace="test-emb")
            port2 = VectorKnowledgePort(InMemoryEmbeddingVectorStore(cached2), catalog=self.catalog)
            await port2.ensure_index()
            self.assertEqual(proxy2.doc_calls, 0)
            self.assertEqual(proxy2.doc_items, 0)
            self.assertEqual(cached2.cache_hits, expected_docs)
            self.assertEqual(cached2.cache_misses, 0)

            rows2 = await port2.search_questions(None, ["BEJ-API"], "junior", "vi", 5, focus={"BEJ-API": "idempotency key"})
            self.assertEqual(proxy2.query_calls, 0)
            self.assertEqual(cached2.cache_hits, expected_docs + 1)
            self.assertEqual(cached2.cache_misses, 0)
            self.assertEqual([r.question_id for r in rows1], [r.question_id for r in rows2])

        with TemporaryDirectory() as tmpdir:
            asyncio.run(_verify(Path(tmpdir) / "uc02_emb_cache.json"))


if __name__ == "__main__":
    unittest.main()
