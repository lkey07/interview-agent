"""UC-05 AC2 and AC4 for the single grader (basic-v2) on the 45 gold-scored answers.

    python -m evals.uc05.basic_live            # 45 answers x 3 gradings, LLM_API_KEY / LLM_MODEL from .env
    python -m evals.uc05.basic_live --resume   # continue after a quota stop

The UC-06 runner grades the council and the single grader together; this one grades only the single
grader as the app builds it (expected_signals and competency rubrics), so a change to it can be
measured without paying for the council again. Writes evals/uc05/basic_v2_results.json.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT / "backend" / "src", ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

CHECKPOINT = Path(__file__).with_name("checkpoint_basic_v2.jsonl")  # *.jsonl is not committed
RESULTS = Path(__file__).with_name("basic_v2_results.json")
REPEATS = 3


async def run(resume: bool, timeout: float = 120) -> dict:
    from interview_app.main import build_grader

    from evals.uc06.live import DATA, _grade, build_model, item_state

    data = json.loads(Path(DATA).read_text(encoding="utf-8"))
    items = data["items"]
    model, settings = build_model(False, items, timeout)
    grader = build_grader(model, settings, "basic")
    done: dict[tuple[str, int], dict] = {}
    if resume and CHECKPOINT.exists():
        for line in CHECKPOINT.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row.get("score") is not None:
                done[(row["id"], row["repeat"])] = row
    elif CHECKPOINT.exists():
        CHECKPOINT.unlink()
    failures_in_a_row = 0
    with CHECKPOINT.open("a", encoding="utf-8") as out:
        for repeat in range(REPEATS):
            for item in items:
                if (item["id"], repeat) in done:
                    continue
                status, report, usage = await _grade(grader, item_state(item, data["level"], data["role"]), timeout)
                score = report.competencies[0] if report and report.competencies else None
                row = {"id": item["id"], "repeat": repeat, "tags": item.get("tags", []), "gold": item.get("gold"),
                       "status": status, "score": score.score if score and status == 200 else None,
                       "rubric_version": score.rubric_version if score else None,
                       "signals_found": len(score.signals_found) if score else 0,
                       "signals_missing": len(score.signals_missing) if score else 0,
                       "models": (usage or {}).get("models", {})}
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                out.flush()
                if row["score"] is None:
                    failures_in_a_row += 1
                    if failures_in_a_row >= 3:
                        print("Stopped after 3 failed gradings in a row (quota or model down); rerun with --resume.")
                        return summarize(done, items, stopped=True)
                    continue
                failures_in_a_row = 0
                done[(item["id"], repeat)] = row
    return summarize(done, items, stopped=False)


def summarize(done: dict, items: list[dict], stopped: bool) -> dict:
    first = [done[(i["id"], 0)] for i in items if (i["id"], 0) in done]
    errors = [abs(r["score"] - r["gold"]) for r in first]
    by_item = {}
    for (item_id, _), row in done.items():
        by_item.setdefault(item_id, []).append(row["score"])
    stds = [statistics.pstdev(v) for v in by_item.values() if len(v) == REPEATS]
    by_tag: dict[str, list[float]] = {}
    for r in first:
        for tag in r["tags"]:
            by_tag.setdefault(tag, []).append(abs(r["score"] - r["gold"]))
    report = {
        "timestamp": datetime.now(UTC).isoformat(),
        "rubric_versions": sorted({r["rubric_version"] for r in done.values() if r.get("rubric_version")}),
        "graded_first_round": len(first), "items": len(items), "repeats": REPEATS,
        "unfinished": len(items) * REPEATS - len(done), "stopped": stopped,
        "mae": round(statistics.fmean(errors), 3) if errors else None,
        "within_1": round(sum(e <= 1 for e in errors) / len(errors), 3) if errors else None,
        "stability": {"mean_std": round(statistics.fmean(stds), 3) if stds else None,
                      "max_std": round(max(stds), 3) if stds else None,
                      "items_std_over_0_5": sum(s > 0.5 for s in stds)},
        "with_signals": sum(1 for r in first if r["signals_found"] or r["signals_missing"]),
        "mae_by_tag": {tag: round(statistics.fmean(v), 3) for tag, v in sorted(by_tag.items())},
        "models": sorted({m for r in done.values() for m in r.get("models", {})}),
    }
    RESULTS.write_bytes((json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--resume", action="store_true")
    report = asyncio.run(run(parser.parse_args().resume))
    print(json.dumps({k: v for k, v in report.items() if k != "mae_by_tag"}, ensure_ascii=False, indent=2))
    print(f"Unfinished gradings: {report['unfinished']}; written to {RESULTS.relative_to(ROOT)}")
    return 0 if not report["unfinished"] else 1


if __name__ == "__main__":
    sys.exit(main())
