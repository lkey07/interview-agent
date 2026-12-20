"""Run UC-06 evals.

    python -m evals.uc06.run                      # offline coordination cases (no API key)
    python -m evals.uc06.run --live               # 45 scored answers with the configured LLM
    python -m evals.uc06.run --live --repeats 3   # plus stability (std-dev of 3 gradings)
    python -m evals.uc06.run --live --fake-model  # smoke-test the live runner offline
    python -m evals.uc06.run --live --rubric v1   # baseline for the regression comparison
    python -m evals.uc06.run --live --bias-items 10 --bias-repeats 2   # plus the bias pairs (6.3)
    python -m evals.uc06.run --live --bias-only --bias-items 10        # bias pairs alone
    python -m evals.uc06.compare A.json B.json    # compare two live runs

Results are written to evals/uc06/results/.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT / "backend" / "src", ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

RESULTS = Path(__file__).parent / "results"


def _write(name: str, payload: dict) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / name
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def run_offline() -> bool:
    from evals.uc06.cases import run_all

    results = asyncio.run(run_all())
    print(f"\nUC-06 grading council: {len(results)} offline cases\n" + "-" * 72)
    for result in results:
        print(f"{'PASS' if result.passed else 'FAIL':<5} {result.name}")
        for check, ok in result.checks.items():
            if not ok:
                print(f"      x {check}")
        if not result.passed and "error" in result.details:
            print(f"      {result.details['error']}")
    passed = sum(r.passed for r in results)
    print("-" * 72 + f"\n{passed}/{len(results)} cases passed")
    path = _write("offline.json", {
        "timestamp": datetime.now(UTC).isoformat(),
        "uc": "UC-06",
        "passed": passed,
        "total": len(results),
        "cases": [r.as_dict() for r in results],
    })
    print(f"Results: {path.relative_to(ROOT)}")
    return passed == len(results)


def run_live(args) -> bool:
    from evals.uc06.live import run_live as live

    rubric = {"v1": "council-rubric-v1", "v2": "council-rubric-v2", "v3": "council-rubric-v3",
              "v4": "council-rubric-v4", "v5": "council-rubric-v5"}[args.rubric]
    kind = "bias" if args.bias_only else "live"
    checkpoint = (Path(args.checkpoint) if args.checkpoint
                  else RESULTS / f"checkpoint_{kind}{'_fake' if args.fake_model else ''}_{args.rubric}.jsonl")
    report = asyncio.run(live(fake=args.fake_model, limit=args.limit, repeats=args.repeats,
                              concurrency=args.concurrency, rubric_version=rubric,
                              agent_models=args.agent_models, bias_items=args.bias_items,
                              bias_repeats=args.bias_repeats, bias_only=args.bias_only,
                              checkpoint=checkpoint, resume=args.resume,
                              allow_fallbacks=args.allow_fallbacks,
                              max_consecutive_failures=args.max_consecutive_failures))
    report["timestamp"] = datetime.now(UTC).isoformat()
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    name = f"{kind}_fake_{args.rubric}.json" if args.fake_model else f"{kind}_{args.rubric}_{stamp}.json"
    path = _write(name, report)
    if report["summary"] is not None:
        print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    if "bias" in report:
        print(json.dumps({k: v for k, v in report["bias"].items() if k != "redaction"}, ensure_ascii=False, indent=2))
        print(json.dumps({a: {k: v[k] for k in ("pairs", "identical_after_redaction")}
                          for a, v in report["bias"]["redaction"].items()}, ensure_ascii=False))
    print(f"Results: {path.relative_to(ROOT)}")
    print(f"Unfinished gradings: {report['rows_not_finished']} (council short of an agent: "
          f"{report['rows_missing_agents']}), answered by other models: {report['rows_off_config']}")
    if report["stopped_after_failures"]:
        print(f"Stopped after {report['stopped_after_failures']} council gradings in a row failed or "
              "lacked an agent "
              "(quota exhausted or models down). Change LLM_API_KEY in .env or wait for the quota, "
              "then run the same command again with --resume.")
    return True


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--live", action="store_true", help="grade the scored answers")
    parser.add_argument("--fake-model", action="store_true", help="use an offline fake model for --live")
    parser.add_argument("--limit", type=int, default=None, help="only the first N answers")
    parser.add_argument("--repeats", type=int, default=1, help="grade each answer N times (stability)")
    parser.add_argument("--concurrency", type=int, default=1,
                        help="answers graded in parallel (each council grading already makes 3 parallel "
                             "calls; more than 1 runs into free-tier per-minute limits)")
    parser.add_argument("--allow-fallbacks", action="store_true",
                        help="let a rate-limited call switch to LLM_FALLBACK_MODELS as the app does "
                             "(such gradings are off-config and graded again on --resume)")
    parser.add_argument("--max-consecutive-failures", type=int, default=3,
                        help="stop starting new gradings after N council failures in a row (0 = never)")
    parser.add_argument("--rubric", choices=("v1", "v2", "v3", "v4", "v5"), default="v5",
                        help="council rubric version (v4 is what the app uses: v3 plus the competency "
                             "rubrics of data/knowledge/rubrics)")
    parser.add_argument("--bias-items", type=int, default=0,
                        help="answers used for protected-attribute pairs (0 = no bias check)")
    parser.add_argument("--bias-repeats", type=int, default=1, help="grade each bias variant N times")
    parser.add_argument("--bias-only", action="store_true", help="only the bias pairs, not the 45 answers")
    parser.add_argument("--resume", action="store_true",
                        help="continue the run in the checkpoint: grade only what is missing or failed")
    parser.add_argument("--checkpoint", default=None,
                        help="checkpoint file (default evals/uc06/results/checkpoint_<live|bias>_<rubric>.jsonl)")
    parser.add_argument("--agent-models", default=None,
                        help="per-agent models, e.g. moderator=gemini-3.1-flash-lite "
                             "(default: COUNCIL_AGENT_MODELS from .env, as in the app)")
    args = parser.parse_args(argv)
    ok = run_live(args) if args.live else run_offline()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
