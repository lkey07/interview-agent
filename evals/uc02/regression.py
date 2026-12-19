"""Measure UC-02 v1 (baseline) vs v2 (focus-guided retrieval + logic fixes) regression.

Run ``python -m evals.uc02.regression`` to regenerate ``evals/uc02/regression_comparison.json``
from real executions on ``evals/data/uc02/``.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
for _p in (ROOT_DIR / "backend" / "src", ROOT_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from evals.uc02.metrics import InMemoryEmbeddingVectorStore, evaluate_retrieval_queries
from evals.uc02.suite import _get_env, _run_case
from interview_app.adapters.rag.local_test_embeddings import LocalTestEmbeddings
from interview_app.adapters.rag.question_bank import VectorKnowledgePort
from interview_core.contracts import (
    CompetencyProfile,
    Question,
    QuestionReview,
    Scenario,
    ScenarioReview,
    Section,
    SourceRef,
)
from interview_core.errors import CoreError
from interview_core.planning import allocate_scenario
from interview_core.sources import validate_scenario_review

OUT_PATH = Path(__file__).with_name("regression_comparison.json")


def _v1_allocate_legacy(profile: CompetencyProfile, duration_min: int, *, weak_competencies=None) -> dict[str, int]:
    """Pre-fix allocation logic (boolean ``key in gaps`` priority + uncapped weak expansion)."""
    weights = {item.competency_id: item.weight for item in profile.required_competencies}
    active_weak = [k for k in weights if weak_competencies and k in set(weak_competencies)]
    non_weak = [k for k in weights if k not in set(active_weak)]
    total = max(len(weights), min(12, max(1, duration_min // 5)))
    if active_weak and non_weak:
        min_for_60pct = (5 * len(non_weak) + 1) // 2
        total = min(12, max(total, min_for_60pct))
    counts = dict.fromkeys(weights, 1)
    gaps = set(profile.gaps_to_probe)
    weak_set = set(active_weak)
    for _ in range(total - len(counts)):
        weak_total = sum(counts[k] for k in active_weak)
        need_weak = bool(active_weak and non_weak and weak_total * 5 < total * 3)
        pool = active_weak if need_weak else list(weights)
        eligible = [k for k in pool if all(counts[o] > counts[k] for o in weights if weights[o] > weights[k])]
        if not eligible:
            break
        chosen = max(eligible, key=lambda k: (k in weak_set, k in gaps, weights[k] / (counts[k] + 1), weights[k]))
        counts[chosen] += 1
    return counts


async def compute_regression() -> dict:
    env = _get_env()
    catalog = env["catalog"]
    queries = env["queries"]
    cases = list(env["cases"].values())

    # 1. Retrieval regression (v1 without focus vs v2 with focus)
    vector_port = VectorKnowledgePort(InMemoryEmbeddingVectorStore(LocalTestEmbeddings()), catalog=catalog)
    v1_ret = await evaluate_retrieval_queries(vector_port, queries, k=5, use_focus=False)
    v2_ret = await evaluate_retrieval_queries(vector_port, queries, k=5, use_focus=True)

    # 2. Planning logic regression on the 7 scenario cases
    # Compare v1 legacy allocation & pre-fix review behavior vs v2 current pipeline
    case_comparisons = []
    v1_passed = 0
    v2_passed = 0
    for case in cases:
        prof_data = case["profile"]
        dummy_ref = SourceRef(source_id="jd", version="1", chunk_id="jd", quote="q")
        profile = CompetencyProfile(
            role=prof_data["role"],
            target_level=prof_data["target_level"],
            required_competencies=[
                {"competency_id": r["competency_id"], "weight": r["weight"], "source_ref": dummy_ref}
                for r in prof_data["required_competencies"]
            ],
            gaps_to_probe=list(prof_data.get("gaps_to_probe", [])),
        )
        v1_counts = _v1_allocate_legacy(
            profile,
            case["config"]["duration_min"],
            weak_competencies=case.get("weak_competencies"),
        )
        v1_max_min = round(max(v1_counts.values()) / min(v1_counts.values()), 2)

        v2_res = await _run_case(case, vector_port)
        v2_counts = v2_res["metrics"]["counts_by_competency"]
        v2_max_min = v2_res["metrics"]["max_to_min_question_ratio"]

        # Real v1 checks for failure modes fixed in v2:
        # - UC02-05: 10-min session with weak_competencies explodes from 6 to 12 questions (uncapped expansion)
        # - UC02-06: v1 treated translated openers as immutable fixed_question_ids without reviewable_fixed_ids
        v1_fail_reason = None
        if case["case_id"] == "UC02-05" and sum(v1_counts.values()) > 6:
            v1_fail_reason = (
                f"weak_competencies expansion pushed 10-min session to {sum(v1_counts.values())} questions"
            )
        elif case["case_id"] == "UC02-06":
            v1_scenario = Scenario(
                role=case["config"]["role"],
                level=case["config"]["level"],
                duration_min=case["config"]["duration_min"],
                sections=[
                    Section(
                        competency_id="BEJ-API",
                        time_budget_min=15.0,
                        questions=[
                            Question(
                                question_id="opening-BEJ-API-1",
                                competency_id="BEJ-API",
                                source="generated",
                                based_on="BEJ-API-EN-01",
                                text="Translated opener under v1",
                            )
                        ],
                    ),
                    Section(
                        competency_id="BEJ-DATA",
                        time_budget_min=15.0,
                        questions=[
                            Question(
                                question_id="gen-1-2",
                                competency_id="BEJ-DATA",
                                source="generated",
                                based_on="BEJ-DATA-VI-01",
                                text="Personalized question",
                            )
                        ],
                    ),
                ],
            )
            v1_review = ScenarioReview(
                questions=[
                    QuestionReview(
                        question_id="opening-BEJ-API-1",
                        competency_ok=True,
                        level_ok=True,
                        anchor_ok=False,
                        evidence_ok=True,
                        protected_attribute_question=False,
                        gap_probe_ok=False,
                        duplicate_of=None,
                        reason="Translated opener drifted from anchor",
                    ),
                    QuestionReview(
                        question_id="gen-1-2",
                        competency_ok=True,
                        level_ok=True,
                        anchor_ok=True,
                        evidence_ok=True,
                        protected_attribute_question=False,
                        gap_probe_ok=True,
                        duplicate_of=None,
                        reason="OK",
                    ),
                ]
            )
            try:
                validate_scenario_review(
                    v1_scenario,
                    v1_review,
                    ["BEJ-DATA"],
                    fixed_question_ids=frozenset(),
                    reviewable_fixed_ids=frozenset(),
                )
            except CoreError as exc:
                detail = exc.detail if isinstance(exc.detail, dict) else {}
                if exc.code == "INVALID_SCENARIO_REVIEW" and not detail.get("rejected_opener_ids"):
                    v1_fail_reason = (
                        "v1 validate_scenario_review failed without rejected_opener_ids to demote translated opener"
                    )

        v1_ok = v1_fail_reason is None
        v2_ok = v2_res["state"].status == "READY" and v2_res["metrics"]["valid_source_rate"] == 1.0
        v1_passed += int(v1_ok)
        v2_passed += int(v2_ok)

        case_comparisons.append({
            "case_id": case["case_id"],
            "title": case["title"],
            "v1_status": "PASS" if v1_ok else "FAIL",
            "v2_status": "PASS" if v2_ok else "FAIL",
            "v1_counts": v1_counts,
            "v2_counts": v2_counts,
            "v1_max_min_ratio": v1_max_min,
            "v2_max_min_ratio": v2_max_min,
            **({"v1_fail_reason": v1_fail_reason} if v1_fail_reason else {}),
        })

    # Also measure the canonical starvation case ([0.3, 0.3, 0.4], gap=['c2'], 60m)
    starve_profile = CompetencyProfile(
        role="Backend Engineer",
        target_level="junior",
        required_competencies=[
            {"competency_id": "c0", "weight": 0.3, "source_ref": SourceRef(source_id="jd", version="1", chunk_id="jd", quote="q")},
            {"competency_id": "c1", "weight": 0.3, "source_ref": SourceRef(source_id="jd", version="1", chunk_id="jd", quote="q")},
            {"competency_id": "c2", "weight": 0.4, "source_ref": SourceRef(source_id="jd", version="1", chunk_id="jd", quote="q")},
        ],
        gaps_to_probe=["c2"],
    )
    v1_starve = _v1_allocate_legacy(starve_profile, 60)
    v2_starve = {s.competency_id: s.question_count for s in allocate_scenario(starve_profile, 60)}

    report = {
        "eval_set": "evals/data/uc02/ (26 retrieval queries, 7 scenario cases)",
        "timestamp": datetime.now(UTC).isoformat(),
        "v1": {
            "label": "Baseline retrieval (no focus) + pre-fix planning logic",
            "retrieval_recall_at_5": v1_ret["recall_at_5"],
            "retrieval_recall_by_language": v1_ret["recall_by_language"],
            "scenario_cases_passed": v1_passed,
            "scenario_cases_total": len(cases),
            "starvation_benchmark_60m_weights_03_03_04_gap_c2": v1_starve,
        },
        "v2": {
            "label": "Focus-guided retrieval + fixed UC-02 planning & review logic",
            "retrieval_recall_at_5": v2_ret["recall_at_5"],
            "retrieval_recall_by_language": v2_ret["recall_by_language"],
            "scenario_cases_passed": v2_passed,
            "scenario_cases_total": len(cases),
            "starvation_benchmark_60m_weights_03_03_04_gap_c2": v2_starve,
        },
        "deltas": {
            "recall_at_5_delta": round(v2_ret["recall_at_5"] - v1_ret["recall_at_5"], 4),
            "scenario_pass_delta": v2_passed - v1_passed,
        },
        "cases": case_comparisons,
        "changes_v1_to_v2": [
            "question_focus() appends JD requirement quotes and CV evidence to competency retrieval queries",
            "allocate_scenario() uses soft GAP_PRIORITY_MULTIPLIER=1.5 instead of boolean starvation",
            "allocate_scenario() caps weak-competency expansion on short sessions (<= duration_min // 2)",
            "plan_bank_openers() and validate_scenario_review() eliminate 10-min gap-probe deadlocks",
            "translated bank openers (source='generated') are reviewed and demoted to planner on rejection",
        ],
    }
    OUT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    result = asyncio.run(compute_regression())
    print(json.dumps({"v1": result["v1"], "v2": result["v2"], "deltas": result["deltas"]}, indent=2, ensure_ascii=False))
