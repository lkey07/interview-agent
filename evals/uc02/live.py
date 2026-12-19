"""UC-02 live evaluation runner using configured Gemini Embedding and chat LLM.

Runs:
1. Retrieval Recall@5 on ``evals/data/uc02/retrieval_queries.json`` using ``GoogleGenerativeAIEmbeddings``
   (when ``GEMINI_EMBEDDING_API_KEY`` is set, otherwise ``LocalTestEmbeddings``) comparing
   baseline (no ``focus``) vs focus-guided retrieval.
2. End-to-end ``PreparationWorkflow`` on the 5 required spec cases (UC02-01..UC02-05) with the real
   ``LLMClient`` configured via ``LLM_API_KEY`` and ``LLM_MODEL``, reporting schema validity,
   AC1-AC6 metrics, token usage, latency, and estimated cost.

Usage:
    python -m evals.uc02.live
    python -m evals.uc02.live --limit 2
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
for _p in (ROOT_DIR / "backend" / "src", ROOT_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

load_dotenv(ROOT_DIR / ".env")

from interview_app.adapters.rag.local_test_embeddings import LocalTestEmbeddings
from interview_app.adapters.rag.question_bank import VectorKnowledgePort
from interview_app.adapters.rag.redaction import redact_pii
from interview_app.features.knowledge.catalog import load_catalog
from interview_core.config import CoreSettings
from interview_core.contracts import CallContext, CandidateMemory, SessionConfig
from interview_core.errors import CoreError
from interview_core.language import has_vietnamese_prose
from interview_core.llm import Budget, LLMClient
from interview_core.planning import PreparationWorkflow
from interview_core.sources import has_protected_attribute_question
from interview_core.telemetry import MemoryTraceSink, record_event

from evals.uc02.metrics import (
    DiskCachedEmbeddings,
    InMemoryEmbeddingVectorStore,
    evaluate_retrieval_queries,
    evaluate_scenario_metrics,
)
from evals.uc02.suite import _EvalPrivacy, _make_source_port

DATA_DIR = ROOT_DIR / "evals" / "data" / "uc02"
RESULTS_PATH = Path(__file__).with_name("live_results.json")
TRACE_OUT_PATH = ROOT_DIR / "docs" / "evidence" / "uc02_live_sample_trace.jsonl"
DEFAULT_EMBEDDING_CACHE = ROOT_DIR / "logs" / "uc02_embedding_cache.json"
DEFAULT_LIVE_CASES = {"UC02-01", "UC02-02", "UC02-03", "UC02-04", "UC02-05", "UC02-07"}


def _build_embeddings():
    api_key = os.getenv("GEMINI_EMBEDDING_API_KEY", "").strip()
    if api_key:
        try:
            from langchain_google_genai import GoogleGenerativeAIEmbeddings
        except ImportError:
            return LocalTestEmbeddings(), "local-test"
        model = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
        return GoogleGenerativeAIEmbeddings(model=model, google_api_key=api_key), f"gemini:{model}"
    return LocalTestEmbeddings(), "local-test"


async def run_live(
    *,
    limit: int | None = None,
    spec_only: bool = True,
    delay_seconds: float = 1.2,
    use_cache: bool = True,
    cache_path: Path | None = None,
    only_cases: tuple[str, ...] | None = None,
    merge_existing: bool = False,
) -> dict:
    settings = CoreSettings.from_chat_env(
        mode="demo",
        input_tokens=int(os.getenv("LLM_INPUT_TOKENS", "64000")),
        prepare_timeout=float(os.getenv("PREPARE_TIMEOUT_S", "240")),
        max_requests=16,
        max_tools=15,
        require_grounded_questions=True,
    )
    model = LLMClient(settings)
    catalog = load_catalog(str(DATA_DIR))
    queries = json.loads((DATA_DIR / "retrieval_queries.json").read_text(encoding="utf-8"))
    cases = json.loads((DATA_DIR / "scenario_cases.json").read_text(encoding="utf-8"))
    if only_cases:
        allowed = set(only_cases)
        cases = [c for c in cases if c["case_id"] in allowed]
    elif spec_only:
        cases = [c for c in cases if c["case_id"] in DEFAULT_LIVE_CASES]
    if limit is not None:
        cases = cases[:limit]

    existing_report: dict | None = None
    if merge_existing and RESULTS_PATH.exists():
        existing_report = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))

    embeddings, emb_backend = _build_embeddings()
    cached_embeddings: DiskCachedEmbeddings | None = None
    if use_cache and emb_backend != "local-test":
        cached_embeddings = DiskCachedEmbeddings(
            embeddings,
            cache_path or DEFAULT_EMBEDDING_CACHE,
            namespace=emb_backend,
        )
        embeddings = cached_embeddings
    vector_port = VectorKnowledgePort(InMemoryEmbeddingVectorStore(embeddings), catalog=catalog)
    await vector_port.ensure_index()

    vector_port.fallback_count = 0
    if existing_report is not None and "retrieval" in existing_report:
        retrieval_section = dict(existing_report["retrieval"])
        retrieval_section["embedding_cache_hits"] = cached_embeddings.cache_hits if cached_embeddings else 0
        retrieval_section["embedding_cache_misses"] = cached_embeddings.cache_misses if cached_embeddings else 0
    else:
        retrieval_base = await evaluate_retrieval_queries(
            vector_port, queries, k=5, use_focus=False, delay_seconds=delay_seconds
        )
        retrieval_focus = await evaluate_retrieval_queries(
            vector_port, queries, k=5, use_focus=True, delay_seconds=delay_seconds
        )
        retrieval_fallback_count = vector_port.fallback_count
        retrieval_section = {
            "baseline_recall_at_5": retrieval_base["recall_at_5"],
            "focus_recall_at_5": retrieval_focus["recall_at_5"],
            "recall_by_language": retrieval_focus["recall_by_language"],
            "filter_mismatches": retrieval_focus["filter_mismatches"],
            "embedding_fallback_count": retrieval_fallback_count,
            "total_embedding_fallback_count": vector_port.fallback_count,
            "embedding_cache_hits": cached_embeddings.cache_hits if cached_embeddings else 0,
            "embedding_cache_misses": cached_embeddings.cache_misses if cached_embeddings else 0,
        }

    case_results = []
    sample_trace_events: list[dict] = []
    for case in cases:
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
            owner_id="eval-uc02-live",
            session_id=f"live-{case['case_id'].lower()}",
            run_id=f"run-{case['case_id'].lower()}",
            operation_id=f"op-{case['case_id'].lower()}",
        )
        memory_port = None
        if case.get("weak_competencies"):
            mem = CandidateMemory(
                candidate_id="eval-uc02-live",
                target_role=config.role,
                target_level=config.level,
                weak_competencies=list(case["weak_competencies"]),
                improvement_plan="Focus weak competencies.",
                updated_at="2026-12-12T00:00:00Z",
                expires_at="2027-03-12T00:00:00Z",
            )

            async def memory_read(_owner_id, _mem=mem):
                return _mem

            memory_port = SimpleNamespace(memory_read=memory_read)

        deps = SimpleNamespace(
            privacy=_EvalPrivacy(),
            trace=trace_sink,
            source=_make_source_port(case),
            knowledge=vector_port,
            model=model,
            memory=memory_port,
        )
        started = time.monotonic()
        before_usage = dict(model.usage)
        error_code = None
        try:
            await PreparationWorkflow(settings, deps).prepare(
                state, ctx, Budget(max_requests=16, max_tools=15, timeout=settings.prepare_timeout or 180)
            )
        except CoreError as exc:
            error_code = exc.code
        latency_ms = round((time.monotonic() - started) * 1000, 1)
        in_tok = model.usage["input_tokens"] - before_usage["input_tokens"]
        out_tok = model.usage["output_tokens"] - before_usage["output_tokens"]

        if state.scenario is not None and state.profile is not None:
            exp = case["expectations"]
            unbanked = set(exp.get("unbanked_competencies", []))
            metrics = evaluate_scenario_metrics(
                state.scenario, state.profile, catalog.questions, unbanked_competencies=unbanked
            )
            missing_warn_ok = all(w in state.warnings for w in exp.get("missing_warnings", []))
            extra_warn_ok = all(w in state.warnings for w in exp.get("expected_warnings", []))
            lang_ok = (
                not any(has_vietnamese_prose(q.text) for q in state.scenario.questions)
                if config.language == "en"
                else True
            )
            all_text = " ".join(q.text.lower() for q in state.scenario.questions)
            forbid_ok = all(
                term not in all_text for term in exp.get("forbid_protected_attribute_terms", [])
            ) and all(has_protected_attribute_question(q.text) is None for q in state.scenario.questions)
            await record_event(
                "step",
                "scenario_ready",
                session_id=ctx.session_id,
                run_id=ctx.run_id,
                duration_ms=latency_ms,
                input_tokens=in_tok,
                output_tokens=out_tok,
                status="ok",
                details={
                    "case_id": case["case_id"],
                    "role": config.role,
                    "level": config.level,
                    "language": config.language,
                    "duration_min": config.duration_min,
                    "sections": [
                        {
                            "competency_id": s.competency_id,
                            "question_count": len(s.questions),
                            "time_budget_min": s.time_budget_min,
                        }
                        for s in state.scenario.sections
                    ],
                    "warnings": list(state.warnings),
                },
                sink=trace_sink,
            )
            passed = (
                state.status == "READY"
                and metrics["valid_source_rate"] == 1.0
                and metrics["competency_coverage_ok"]
                and metrics["weight_monotonic_ok"]
                and metrics["time_within_10pct"]
                and metrics["level_accuracy"] >= 0.85
                and metrics["unbanked_valid"]
                and metrics["confidential_leaks"] == 0
                and missing_warn_ok
                and extra_warn_ok
                and lang_ok
                and forbid_ok
            )
        else:
            metrics = {}
            passed = False

        if case["case_id"] == "UC02-01" and trace_sink.events:
            serialized = [ev.model_dump(mode="json") for ev in trace_sink.events]
            for ev in serialized:
                pii_hits = redact_pii(json.dumps({"details": ev.get("details") or {}, "error": ev.get("error")}, ensure_ascii=False))
                if sum(pii_hits.counts.values()) > 0:
                    raise AssertionError(f"Unredacted PII detected in UC-02 live sample trace: {pii_hits.counts}")
            sample_trace_events = serialized

        # Conservative reference estimate (Gemini 2.5 Flash tier: ~$0.15/1M in, ~$0.60/1M out)
        est_cost_usd = round((in_tok * 0.15 + out_tok * 0.60) / 1_000_000, 6)
        case_results.append({
            "case_id": case["case_id"],
            "title": case["title"],
            "passed": passed,
            "status": state.status,
            "error_code": error_code,
            "warnings": list(state.warnings),
            "latency_ms": latency_ms,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "estimated_cost_usd": est_cost_usd,
            "metrics": metrics,
        })

    if existing_report is not None:
        by_id = {c["case_id"]: c for c in case_results}
        merged_cases: list[dict] = []
        seen_ids: set[str] = set()
        for prev in existing_report.get("cases", []):
            cid = prev["case_id"]
            seen_ids.add(cid)
            merged_cases.append(by_id[cid] if cid in by_id else prev)
        for c in case_results:
            if c["case_id"] not in seen_ids:
                merged_cases.append(c)
        case_results = merged_cases

    n = max(1, len(case_results))
    total_in = sum(c["input_tokens"] for c in case_results)
    total_out = sum(c["output_tokens"] for c in case_results)
    total_cost = round(sum(c["estimated_cost_usd"] for c in case_results), 6)
    avg_latency = round(sum(c["latency_ms"] for c in case_results) / n, 1)
    if existing_report is None:
        retrieval_section["total_embedding_fallback_count"] = vector_port.fallback_count

    payload = {
        "timestamp": datetime.now(UTC).isoformat(),
        "model": settings.model_id,
        "embedding_backend": emb_backend,
        "retrieval": retrieval_section,
        "usage_summary": {
            "total_input_tokens": total_in,
            "total_output_tokens": total_out,
            "avg_input_tokens_per_session": round(total_in / n, 1),
            "avg_output_tokens_per_session": round(total_out / n, 1),
            "avg_latency_ms_per_session": avg_latency,
            "total_estimated_cost_usd": total_cost,
            "avg_estimated_cost_usd_per_session": round(total_cost / n, 6),
        },
        "cases_passed": sum(1 for c in case_results if c["passed"]),
        "cases_total": len(case_results),
        "cases": case_results,
    }
    RESULTS_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if sample_trace_events:
        TRACE_OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        TRACE_OUT_PATH.write_text(
            "\n".join(json.dumps(ev, ensure_ascii=False) for ev in sample_trace_events) + "\n",
            encoding="utf-8",
        )
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run live UC-02 evaluation.")
    parser.add_argument("--limit", type=int, default=None, help="Run only the first N scenario cases.")
    parser.add_argument("--all-cases", action="store_true", help="Include edge case UC02-06 as well.")
    parser.add_argument(
        "--delay-seconds",
        type=float,
        default=1.2,
        help="Delay in seconds between embedding queries to avoid 429 fallbacks.",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Bypass the persistent disk embedding cache.",
    )
    parser.add_argument(
        "--cache-path",
        type=Path,
        default=None,
        help="Optional custom path for the persistent embedding cache JSON.",
    )
    parser.add_argument(
        "--only-case",
        nargs="+",
        default=None,
        help="Run only the specified scenario case ID(s), e.g. UC02-05.",
    )
    parser.add_argument(
        "--merge-existing",
        action="store_true",
        help="Reuse retrieval metrics and merge case results into existing live_results.json.",
    )
    args = parser.parse_args(argv)
    report = asyncio.run(
        run_live(
            limit=args.limit,
            spec_only=not args.all_cases,
            delay_seconds=args.delay_seconds,
            use_cache=not args.no_cache,
            cache_path=args.cache_path,
            only_cases=tuple(args.only_case) if args.only_case else None,
            merge_existing=args.merge_existing,
        )
    )
    print(json.dumps({
        "model": report["model"],
        "embedding_backend": report["embedding_backend"],
        "retrieval": report["retrieval"],
        "cases_passed": report["cases_passed"],
        "cases_total": report["cases_total"],
    }, indent=2, ensure_ascii=False))
    return 0 if report["cases_passed"] == report["cases_total"] else 1


if __name__ == "__main__":
    sys.exit(main())
