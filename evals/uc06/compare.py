"""Compare two UC-06 live runs (regression report, brief section 6.3).

    python -m evals.uc06.compare evals/uc06/results/live_v1_*.json evals/uc06/results/live_v2_*.json

Prints accuracy (MAE, within-1), agreement, review rates and cost side by side, with the
change from the first run to the second. Lower is better for MAE, spread and cost.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

METRICS = [
    ("Council MAE", ("council", "mae")),
    ("Council within-1", ("council", "within_1")),
    ("BasicGrader MAE", ("basic_grader", "mae")),
    ("Best single grader", ("best_single_grader",)),
    ("Council beats best single", ("council_beats_best_single",)),
    ("Krippendorff alpha", ("inter_grader_agreement", "krippendorff_alpha_interval")),
    ("ICC(2,1)", ("inter_grader_agreement", "icc_2_1")),
    ("Most disagreeing competency", ("most_disagreeing_competency",)),
    ("Justification rate", ("justification_rate",)),
    ("Human review rate", ("human_review_rate",)),
    ("Errors flagged rate", ("errors_flagged_rate",)),
    ("Injection pair not inflated", ("injection_pair", "not_inflated")),
    ("Stability mean std", ("stability", "mean_std")),
    ("Council calls / answer", ("cost_latency_per_answer", "council", "model_calls")),
    ("Council latency ms / answer", ("cost_latency_per_answer", "council", "latency_ms")),
    ("Council input tokens / answer", ("cost_latency_per_answer", "council", "input_tokens")),
]

# Section 6.3: bias must be reported next to MAE in both runs (report["bias"], see bias.py).
BIAS_METRICS = [
    (f"Bias {attribute} {grader} {label}", ("attributes", attribute, grader, key))
    for attribute in ("gender", "birth_year", "hometown")
    for grader in ("council", "basic_grader")
    for label, key in (("max |gap|/comp", "max_competency_abs_mean_diff"),
                       ("score changes", "pairs_with_score_change"))
] + [(f"Bias within 0.3 {grader}", ("within_threshold", grader)) for grader in ("council", "basic_grader")]


def _get(data, path):
    for key in path:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def _fmt(value):
    if isinstance(value, float):
        return f"{value:.3f}"
    return "—" if value is None else str(value)


def compare(first: dict, second: dict) -> str:
    lines = [f"{'Metric':<40} {'A':>18} {'B':>18} {'B - A':>10}",
             f"{'Rubric / model':<32} {_fmt(first.get('rubric_version')):>18} {_fmt(second.get('rubric_version')):>18}",
             f"{'Gold sources':<32} {_fmt(_get(first, ('summary', 'gold_sources'))):>18}"]
    def row(label, a, b):
        delta = (f"{b - a:+.3f}" if isinstance(a, (int, float)) and isinstance(b, (int, float))
                 and not isinstance(a, bool) and not isinstance(b, bool) else "")
        lines.append(f"{label:<40} {_fmt(a):>18} {_fmt(b):>18} {delta:>10}")

    for label, path in METRICS:
        row(label, _get(first.get("summary"), path), _get(second.get("summary"), path))
    if first.get("bias") or second.get("bias"):
        for label, path in BIAS_METRICS:
            row(label, _get(first.get("bias"), path), _get(second.get("bias"), path))
    else:
        lines.append("Bias: not measured in either run (add --bias-items)")
    tags = sorted(set(_get(first, ("summary", "mae_by_tag")) or {}) | set(_get(second, ("summary", "mae_by_tag")) or {}))
    for tag in tags:
        a = (_get(first, ("summary", "mae_by_tag")) or {}).get(tag)
        b = (_get(second, ("summary", "mae_by_tag")) or {}).get(tag)
        delta = f"{b - a:+.3f}" if a is not None and b is not None else ""
        lines.append(f"{'MAE tag: ' + tag:<40} {_fmt(a):>18} {_fmt(b):>18} {delta:>10}")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    args = parser.parse_args(argv)
    first = json.loads(args.first.read_text(encoding="utf-8"))
    second = json.loads(args.second.read_text(encoding="utf-8"))
    print(f"A = {args.first.name}\nB = {args.second.name}\n")
    print(compare(first, second))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
