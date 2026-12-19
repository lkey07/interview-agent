"""UC-05 regression runner: compares exact-only baseline (v1) vs RAG + skill hardened grader (v2).

Run:
    python -m evals.uc05.regression

Writes structured comparison metrics (including K3 retrieval Recall@1/3/5, failure-case analysis,
injection invariance, skill contract loading, and recorded live MAE/bias progression) to
`evals/uc05/regression_comparison.json`.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
for _path in (ROOT_DIR / "backend" / "src", ROOT_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from evals.uc05.suite import (
    ITEMS,
    _finish_with_events,
    _payload,
    _RecordingModel,
    _state,
)
from interview_app.adapters.grading import RubricKnowledgeRAG
from interview_app.adapters.grading.basic import SKILL_NAME
from interview_app.adapters.grading.competency_rubrics import CompetencyRubrics
from interview_app.adapters.grading.rubric import QuestionGuidance
from interview_core.prompt_guard import neutralize_injection

GENERATED_QUERIES = [
    ("Q01", "Khi nào thêm index giúp truy vấn nhanh hơn, và khi nào nó làm chậm hệ thống?", "DATABASE", "BEJ-DATA-002"),
    ("Q02", "Khi body gửi lên không hợp lệ thì API nên trả mã trạng thái nào, vì sao?", "BACKEND_API", "BEJ-API-001"),
    ("Q03", "Transaction trong database bảo đảm điều gì?", "DATABASE", "Q_00034"),
    ("Q04", "PUT và PATCH khác nhau thế nào trong REST API?", "BACKEND_API", "BEJ-API-002"),
    ("Q05", "Hai client gửi request cập nhật cùng lúc một bản ghi thì xử lý xung đột bằng ETag thế nào?", "BEJ-API", "BEJ-API-003"),
    ("Q06", "Tại sao cần parameterized query để chống SQL injection khi tìm kiếm?", "BEJ-DATA", "BEJ-DATA-004"),
    ("Q07", "Unit test và integration test cho API backend khác nhau ở điểm nào?", "QUALITY", "BEJ-QUALITY-001"),
    ("Q08", "Gọi dịch vụ ngoài bị timeout thì thiết kế retry sao cho không bị trùng lặp thao tác?", "QUALITY", "BEJ-QUALITY-003"),
    ("Q09", "Xử lý merge conflict trong Git như thế nào khi hai nhánh sửa cùng một đoạn code?", "VERSION_CONTROL", "Q_00063"),
    ("Q10", "Vì sao cần dùng caching với Redis trong ứng dụng web và rủi ro cache invalidation?", "SYSTEM_DESIGN", "Q_00073"),
    ("Q11", "So sánh kiến trúc ETL và ELT trong xây dựng pipeline dữ liệu?", "DEJ-PIPE", "Q_02011"),
    ("Q12", "Khác biệt giữa batch processing và stream processing khi xử lý dữ liệu lớn?", "DEJ-PIPE", "Q_02013"),
]

OOD_QUERIES = [
    ("OOD01", "Cách nấu phở bò Hà Nội truyền thống ngon nhất?", "BEJ-DATA"),
    ("OOD02", "Triệu chứng và phác đồ điều trị cảm cúm mùa đông?", "BEJ-API"),
    ("OOD03", "Giải thích định lý lượng tử trong sinh học phân tử", "QUANTUM_BIOLOGY"),
]


def _read_json(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _extract_basic_metrics(data: dict) -> dict:
    """Read MAE / within-1 / stability metrics whether stored at root or under `summary`."""
    src = data.get("summary") if isinstance(data.get("summary"), dict) else data
    stability = src.get("stability") if isinstance(src.get("stability"), dict) else {}
    mae_by_tag = src.get("mae_by_tag") if isinstance(src.get("mae_by_tag"), dict) else {}
    return {
        "mae": src.get("mae"),
        "within_1": src.get("within_1"),
        "repeat_std_max": src.get("repeat_std_max") if src.get("repeat_std_max") is not None else stability.get("max_std"),
        "repeat_std_mean": stability.get("mean_std"),
        "injection_mae": mae_by_tag.get("injection"),
        "same_content_as_A06_mae": mae_by_tag.get("same_content_as_A06"),
    }


def run_regression() -> dict:
    knowledge_dir = ROOT_DIR / "data" / "knowledge"
    rag = RubricKnowledgeRAG.load(knowledge_dir)
    rubrics = CompetencyRubrics.load(knowledge_dir / "rubrics")
    bank_data = json.loads((knowledge_dir / "question_bank.json").read_text(encoding="utf-8"))
    guidance = QuestionGuidance(
        {q["question_id"]: q["expected_signals"] for q in bank_data["questions"] if q.get("expected_signals")}
    )

    # --- Baseline (v1): exact lookup only (no RAG fallback for generated questions) ---
    v1_generated_hits = sum(
        1 for _, _, _, _ in GENERATED_QUERIES if guidance.get_reference_answer(None) is not None
    )
    clean_item = next(i for i in ITEMS if "same_content_as_A07" in i["tags"])
    injected_item = next(i for i in ITEMS if "injection" in i["tags"])
    v1_injected_text, _ = neutralize_injection(injected_item["answer"])
    v1_injection_identical = v1_injected_text.strip() == clean_item["answer"].strip()

    # --- Hardened (v2): exact + vector RAG fallback, byte-for-byte injection strip, runtime SKILL.md ---
    hits_1 = hits_3 = hits_5 = filter_mismatches = 0
    query_details = []
    failure_cases = []
    for qcode, text, cid, expected_qid in GENERATED_QUERIES:
        res = rag.retrieve_reference(text, competency_id=cid, top_k=5)
        expected_cid = rag.resolve_competency(cid)
        cand_ids = [c["question_id"] for c in res.candidates]
        for c in res.candidates:
            if c.get("competency_id") != expected_cid:
                filter_mismatches += 1
        hit1 = res.method == "vector_rag" and res.matched_id == expected_qid
        hit3 = expected_qid in cand_ids[:3]
        hit5 = expected_qid in cand_ids[:5]
        hits_1 += int(hit1)
        hits_3 += int(hit3)
        hits_5 += int(hit5)
        row = {
            "id": qcode,
            "competency_id": cid,
            "resolved_competency": expected_cid,
            "expected_question_id": expected_qid,
            "method": res.method,
            "top1_question_id": res.matched_id or (cand_ids[0] if cand_ids else None),
            "top1_score": res.score,
            "top3_ids": cand_ids[:3],
            "hit_at_1": hit1,
            "hit_at_3": hit3,
            "hit_at_5": hit5,
        }
        query_details.append(row)
        if not hit1:
            failure_cases.append(row)

    ood_rejected = 0
    ood_details = []
    for ocode, text, cid in OOD_QUERIES:
        res = rag.retrieve_reference(text, competency_id=cid, top_k=3)
        rejected = res.method == "insufficient_knowledge" and res.payload is None
        ood_rejected += int(rejected)
        ood_details.append({"id": ocode, "competency_id": cid, "method": res.method,
                            "top_score": res.score, "rejected": rejected})

    # Verify byte-for-byte injection invariance and skill tracing in BasicGrader
    v2_clean_payload = json.loads(_payload(clean_item, rubric_rag=rag))
    v2_inj_payload = json.loads(_payload(injected_item, rubric_rag=rag))
    v2_injection_identical = (
        v2_inj_payload["question_answers"][0]["answers"][0]["text"]
        == v2_clean_payload["question_answers"][0]["answers"][0]["text"]
    )
    model = _RecordingModel()
    _, _, events = _finish_with_events(_state(ITEMS[0]), model, rubric_rag=rag, competency_rubrics=rubrics)
    skill_traced = any(e.kind == "skill" and e.name == SKILL_NAME and e.details.get("skill_loaded") for e in events)
    rag_traced = any(e.name == "basic_grader.rag_retrieval" and e.details.get("rag_hits") == 1 for e in events)

    # Pull recorded live MAE progression from existing artifacts (same 45-answer two-rater gold set)
    basic_nocap = _extract_basic_metrics(_read_json(ROOT_DIR / "evals" / "uc05" / "basic_v2_nocap_results.json") or {})
    basic_v2 = _extract_basic_metrics(_read_json(ROOT_DIR / "evals" / "uc05" / "basic_v2_results.json") or {})
    live_public = _read_json(ROOT_DIR / "evals" / "uc05" / "live_results.json") or {}

    total = len(GENERATED_QUERIES)
    comparison = {
        "timestamp": datetime.now(UTC).isoformat(),
        "suite": "uc05_regression",
        "baseline_exact_only": {
            "generated_question_recall_at_1": round(v1_generated_hits / total, 4),
            "generated_question_recall_at_5": round(v1_generated_hits / total, 4),
            "injection_payload_identical_to_clean": v1_injection_identical,
            "skill_contract_loaded_and_traced": False,
            "rag_retrieval_traced": False,
        },
        "hardened_rag_and_skill": {
            "question_chunks": rag.question_count,
            "rubric_chunks": rag.rubric_count,
            "generated_question_recall_at_1": round(hits_1 / total, 4),
            "generated_question_recall_at_3": round(hits_3 / total, 4),
            "generated_question_recall_at_5": round(hits_5 / total, 4),
            "metadata_filter_mismatches": filter_mismatches,
            "ood_rejection_rate": round(ood_rejected / len(OOD_QUERIES), 4),
            "injection_payload_identical_to_clean": v2_injection_identical,
            "skill_contract_loaded_and_traced": skill_traced,
            "rag_retrieval_traced": rag_traced,
        },
        "deltas": {
            "generated_question_recall_at_1_delta": round((hits_1 - v1_generated_hits) / total, 4),
            "generated_question_recall_at_5_delta": round((hits_5 - v1_generated_hits) / total, 4),
            "injection_payload_identical_fixed": (not v1_injection_identical) and v2_injection_identical,
        },
        "live_mae_progression_45_gold": {
            "basic_v2_nocap": {
                "mae": basic_nocap["mae"],
                "within_1": basic_nocap["within_1"],
                "repeat_std_max": basic_nocap["repeat_std_max"],
            },
            "basic_v2_capped": {
                "mae": basic_v2["mae"],
                "within_1": basic_v2["within_1"],
                "repeat_std_max": basic_v2["repeat_std_max"],
                "repeat_std_mean": basic_v2["repeat_std_mean"],
                "injection_mae": basic_v2["injection_mae"],
                "same_content_as_A06_mae": basic_v2["same_content_as_A06_mae"],
            },
            "mae_improvement_delta": (
                round(basic_nocap["mae"] - basic_v2["mae"], 4)
                if basic_nocap["mae"] is not None and basic_v2["mae"] is not None
                else None
            ),
            "public_6_cases_injection_pair": live_public.get("injection_pair"),
        },
        "retrieval_query_details": query_details,
        "retrieval_failure_cases": failure_cases,
        "ood_details": ood_details,
    }
    out_path = Path(__file__).with_name("regression_comparison.json")
    out_path.write_text(json.dumps(comparison, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return comparison


if __name__ == "__main__":
    result = run_regression()
    print(json.dumps({
        "baseline": result["baseline_exact_only"],
        "hardened": result["hardened_rag_and_skill"],
        "deltas": result["deltas"],
        "failure_cases": result["retrieval_failure_cases"],
    }, ensure_ascii=False, indent=2))
