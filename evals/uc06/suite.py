"""UC-06 offline coordination cases as a unittest suite for `evals/run_evals.py --all` (brief 6.1).

The same cases as `python -m evals.uc06.run` (no API key, deterministic). The live measurement on
the 45 scored answers needs a model and quota, so it stays a separate command
(`python -m evals.uc06.run --live ...`, see docs/uc06-grading-council.md section 7).
"""

from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
for _p in (ROOT_DIR / "backend" / "src", ROOT_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from evals.uc06.cases import CASES  # noqa: E402

UC06_RESULTS: list[dict] = []


class TestUC06GradingCouncilEvaluation(unittest.TestCase):
    """One test per offline case; a failed case lists the checks that did not hold."""


def _make_test(case):
    def test(self):
        result = asyncio.run(case())
        UC06_RESULTS[:] = [r for r in UC06_RESULTS if r["name"] != result.name]
        UC06_RESULTS.append(result.as_dict())
        failed = [name for name, ok in result.checks.items() if not ok]
        self.assertTrue(result.passed, f"{result.name}: failed checks {failed} {result.details}")
    test.__doc__ = case.__doc__
    return test


for _index, _case in enumerate(CASES, 1):
    setattr(TestUC06GradingCouncilEvaluation, f"test_uc06_{_index:02d}_{_case.__name__.removeprefix('case_')}",
            _make_test(_case))
