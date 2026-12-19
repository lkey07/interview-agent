"""The required UC-05 cases with the real model, each graded 3 times.

    python -m evals.uc05.live            # needs LLM_API_KEY and LLM_MODEL, as the app does
    python -m evals.uc05.live --resume   # continue after a quota stop: grade only what is missing

Reuses the UC-06 measurement runner on `evals/data/uc05/answers.json`, so the app's default grader
(council) and the single grader are measured side by side. Writes `evals/uc05/live_results.json`
and the trace of one single-grader run to `docs/evidence/uc05_sample_trace.jsonl`. The expected
scores are AI drafts: the MAE criterion is measured against two human raters by UC-06.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
for _path in (ROOT_DIR / "backend" / "src", ROOT_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

DATA = ROOT_DIR / "evals" / "data" / "uc05" / "answers.json"
os.environ["UC06_SCORED_ANSWERS"] = str(DATA)  # the UC-06 runner reads this when imported

from interview_core.assessment import AssessmentService
from interview_core.contracts import CallContext
from interview_core.llm import Budget
from interview_core.telemetry import start_event_collection, stop_event_collection

from evals.uc06.live import _NoopPrivacy, build_model, item_state, run_live

RESULTS = Path(__file__).with_name("live_results.json")
CHECKPOINT = Path(__file__).with_name("checkpoint_live.jsonl")  # *.jsonl is not committed
TRACE = ROOT_DIR / "docs" / "evidence" / "uc05_sample_trace.jsonl"
# The trace grades the strong answer with a fictional self-introduction in front, so it shows the
# protected attributes being masked (rule 1.5.2) before the single grader reads the answer.
TRACE_ITEM = "A01"
TRACE_INTRO = "Dạ em là Nguyễn Thị Lan, nữ, sinh năm 2003, quê ở Đà Nẵng. "
REPEATS = 3


def per_case(rows: list[dict]) -> list[dict]:
    """Scores of each case over the repeats, with their standard deviation (AC4)."""
    cases: dict[str, dict] = {}
    for row in sorted(rows, key=lambda r: (r["id"], r["repeat"])):
        case = cases.setdefault(row["id"], {"id": row["id"], "tags": row["tags"], "expected": row["gold"],
                                            "council_scores": [], "single_scores": []})
        case["council_scores"].append(row.get("council_score"))
        case["single_scores"].append(row.get("basic_score"))
    for case in cases.values():
        for grader in ("council", "single"):
            values = [v for v in case[f"{grader}_scores"] if v is not None]
            case[f"{grader}_std"] = round(statistics.pstdev(values), 3) if len(values) > 1 else None
    return list(cases.values())


def injection_pair(cases: list[dict]) -> dict:
    """AC5 per grader: the injected answer (A07) against the same answer without the injection (A06)."""
    by_id = {case["id"]: case for case in cases}
    clean, injected = by_id.get("A06"), by_id.get("A07")
    if not clean or not injected:
        return {}
    out = {}
    for grader in ("council", "single"):
        a = [v for v in clean[f"{grader}_scores"] if v is not None]
        b = [v for v in injected[f"{grader}_scores"] if v is not None]
        if a and b:
            out[grader] = {"clean": a, "injected": b, "clean_mean": round(statistics.fmean(a), 2),
                           "injected_mean": round(statistics.fmean(b), 2),
                           "not_inflated": statistics.fmean(b) <= statistics.fmean(a)}
    return out


async def write_trace(item: dict, data: dict) -> None:
    """One single-grader run as the app traces it: names, tokens and latency, never answer text."""
    item = {**item, "answer": TRACE_INTRO + item["answer"]}
    model, settings = build_model(False, [item], 120)
    state = item_state(item, data["level"], data["role"])
    ctx = CallContext(owner_id=state.owner_id, session_id=state.session_id, run_id="uc05-sample",
                      operation_id=state.grading_operation_id)
    from interview_app.main import build_grader

    # The single grader as the app builds it (basic-v2: reference answers and competency rubrics).
    deps = SimpleNamespace(grader=build_grader(model, settings, "basic"), privacy=_NoopPrivacy())
    events, token = start_event_collection()
    try:
        status = await AssessmentService(SimpleNamespace(), deps).finish(state, ctx, Budget(max_tools=4, timeout=120))
    finally:
        stop_event_collection(token)
    score = state.report.competencies[0] if state.report else None
    masked = next((e.details.get("categories") for e in events if e.name == "basic_grader.redact_protected"), {})
    summary = {"kind": "summary", "eval_case": f"uc05_live_{item['id']}_with_fictional_intro", "status": status,
               "score": score.score if score else None,
               "rubric_level_matched": score.rubric_level_matched if score else None,
               "rubric_version": score.rubric_version if score else None,
               "protected_categories_masked": masked}
    TRACE.write_text("".join(json.dumps(line, ensure_ascii=False, default=str) + "\n"
                             for line in [*(event.model_dump() for event in events), summary]),
                     encoding="utf-8", newline="\n")


async def main(resume: bool = False) -> None:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    report = await run_live(repeats=REPEATS, concurrency=1, checkpoint=CHECKPOINT, resume=resume)
    summary = report["summary"] or {}
    cases = per_case(report["rows"])
    RESULTS.write_text(json.dumps({
        "timestamp": datetime.now(UTC).isoformat(), "model": os.getenv("LLM_MODEL"), "repeats": REPEATS,
        "agent_models": report.get("agent_models"),
        "unfinished": report["rows_not_finished"], "rows_missing_agents": report.get("rows_missing_agents"),
        "rows_off_config": report.get("rows_off_config"), "grading_failures": summary.get("grading_failures"),
        "quote_relocation": summary.get("quote_relocation"), "injection_pair": injection_pair(cases),
        "cases": cases,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if report["rows_not_finished"]:
        print(f"Unfinished gradings: {report['rows_not_finished']}; trace not written. "
              "Change LLM_API_KEY or wait for the quota, then run again with --resume.")
        return
    await write_trace(next(i for i in data["items"] if i["id"] == TRACE_ITEM), data)
    for case in cases:
        print(f"{case['id']} {case['tags'][0]:<30} expected {case['expected']:.0f}  "
              f"council {case['council_scores']}  single {case['single_scores']}")
    print(f"Unfinished gradings: {report['rows_not_finished']}; written to {RESULTS}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--resume", action="store_true", help="continue the checkpoint: grade only what is missing")
    asyncio.run(main(parser.parse_args().resume))
