"""Write a UC-06 sample trace (spec §7.5) from one real council grading.

    python -m evals.uc06.sample_trace                 # answer A10, retried until graders disagree
    python -m evals.uc06.sample_trace --item A14 --attempts 2

The answer is one of the 45 fictional scored answers. The trace holds only what the app's trace
holds: event names, agents, models, tokens, latency and payload digests, never the question or
answer text (the questions come from the private question bank). A grading counts only when every
council agent answered, with the configured models (no fallback model), like the live eval.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT / "backend" / "src", ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

OUT = ROOT / "docs" / "evidence" / "uc06_sample_trace.jsonl"


async def capture(item_id: str, attempts: int, timeout: float) -> tuple[list[dict], dict] | None:
    from evals.uc06.live import (
        DATA,
        _NoopPrivacy,
        build_model,
        council_degraded,
        item_state,
    )
    from interview_app.main import build_grader
    from interview_core.assessment import AssessmentService
    from interview_core.contracts import CallContext
    from interview_core.llm import Budget
    from interview_core.telemetry import start_event_collection, stop_event_collection

    data = json.loads(DATA.read_text(encoding="utf-8"))
    item = next(i for i in data["items"] if i["id"] == item_id)
    model, settings = build_model(False, [item], timeout)
    council = build_grader(model, settings, "council")
    allowed = set(council.model_labels.values())
    best = None
    for attempt in range(1, attempts + 1):
        state = item_state(item, data["level"], data["role"])
        ctx = CallContext(owner_id=state.owner_id, session_id=state.session_id, run_id=f"uc06-sample-{attempt}",
                          operation_id=state.grading_operation_id)
        deps = SimpleNamespace(grader=council, privacy=_NoopPrivacy())
        events, token = start_event_collection()
        try:
            status = await AssessmentService(SimpleNamespace(), deps).finish(
                state, ctx, Budget(max_tools=4, timeout=timeout))
        finally:
            stop_event_collection(token)
        models = {str(e.details.get("model")) for e in events if e.kind == "model_call"}
        report = state.report
        comp = report.competencies[0] if report and report.competencies else None
        cc = report.council.competencies[0] if report and report.council and report.council.competencies else None
        justified = bool(cc and cc.justification_round)
        missing = council_degraded(report)
        print(f"attempt {attempt}: status {status}, models {sorted(models)}, justification round {justified}, "
              f"agents without an answer {missing or 'none'}")
        if status != 200 or not comp or not cc or not models <= allowed or missing:
            continue
        summary = {
            "eval_case": f"uc06_live_{item_id}", "item_id": item_id, "attempt": attempt,
            "rubric_version": council.rubric_version, "agent_models": council.model_labels,
            "gold": item.get("gold"), "council_score": comp.score,
            "needs_human_review": comp.needs_human_review,
            "grader_initial": {s.grader_id: s.initial_score for s in cc.grader_scores},
            "grader_final": {s.grader_id: s.final_score for s in cc.grader_scores},
            "initial_spread": cc.initial_spread, "final_spread": cc.final_spread,
            "justification_round": justified,
            "independent_round_had_peer_scores": any(
                e.contains_peer_scores for e in report.council.trace if e.round == "independent"),
        }
        lines = [{**e.model_dump(), "eval_case": summary["eval_case"]} for e in events]
        best = (lines, summary)
        if justified:
            break
    return best


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--item", default="A10", help="scored answer id (A10 and A14 split the graders before)")
    parser.add_argument("--attempts", type=int, default=3,
                        help="grade up to N times, stopping at the first grading with a justification round")
    parser.add_argument("--timeout", type=float, default=180)
    args = parser.parse_args(argv)
    result = asyncio.run(capture(args.item, args.attempts, args.timeout))
    if result is None:
        print("No grading finished on the configured models; nothing written.")
        return 1
    lines, summary = result
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="\n") as handle:
        for line in lines:
            handle.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
        handle.write(json.dumps({"kind": "summary", **summary}, ensure_ascii=False) + "\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Wrote {len(lines) + 1} lines to {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
