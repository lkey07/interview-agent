"""Run the UC-11 suite alone: ``python -m evals.uc11.run``.

Writes ``evals/uc11/results.json`` (cases + metrics) and ``evals/uc11/sample_trace.json``
(audit rows and trace events of the run; fictional fixture data only).
"""
from __future__ import annotations

import json
import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path

from evals.uc11.suite import (
    UC11_CASES,
    UC11_METRICS,
    TestUC11InterviewKbEvaluation,
    export_sample_trace,
)

HERE = Path(__file__).resolve().parent


def main() -> int:
    suite = unittest.TestLoader().loadTestsFromTestCase(TestUC11InterviewKbEvaluation)
    outcome = unittest.TextTestRunner(verbosity=2).run(suite)
    payload = {"timestamp": datetime.now(UTC).isoformat(), "suite": "uc11", "all_passed": outcome.wasSuccessful(),
               "metrics": dict(UC11_METRICS), "cases": sorted(UC11_CASES, key=lambda c: c["id"])}
    (HERE / "results.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    export_sample_trace(HERE / "sample_trace.json")
    print(json.dumps(payload["metrics"], indent=2, ensure_ascii=False))
    return 0 if outcome.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
