#!/usr/bin/env python3
"""
Evaluation Runner for Interview Agent.
Executes the core evaluation cases and UC-09 practice/memory evaluation cases,
prints an execution summary table, and exports results to evals/results.json.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
import unittest
from datetime import UTC, datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_SRC = ROOT_DIR / "backend" / "src"
if str(BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(BACKEND_SRC))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def run_evaluation(suite_name: str = "all") -> tuple[bool, dict]:
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    uc01_metrics: dict[str, object] | None = None
    uc02_metrics: dict[str, object] | None = None
    uc03_metrics: dict[str, object] | None = None
    uc04_metrics: dict[str, object] | None = None
    uc05_metrics: dict[str, object] | None = None
    uc07_metrics: dict[str, object] | None = None
    uc09_metrics: dict[str, object] | None = None
    uc11_metrics: dict[str, object] | None = None
    uc06_results: list[dict] | None = None

    if suite_name in {"all", "core"}:
        from evals.test_eval_cases import TestInterviewAgentEvaluation

        suite.addTests(loader.loadTestsFromTestCase(TestInterviewAgentEvaluation))

    if suite_name in {"all", "uc01"}:
        has_uc01 = importlib.util.find_spec("docx") is not None
        if suite_name == "uc01" or has_uc01:
            from evals.uc01.suite import UC01_METRICS, TestUC01CvScreeningEvaluation

            UC01_METRICS.clear()
            suite.addTests(loader.loadTestsFromTestCase(TestUC01CvScreeningEvaluation))
            uc01_metrics = UC01_METRICS

    if suite_name in {"all", "uc02"}:
        has_uc02 = importlib.util.find_spec("evals.uc02.suite") is not None
        if suite_name == "uc02" or has_uc02:
            from evals.uc02.suite import (
                UC02_CASES,
                UC02_METRICS,
                UC02_TRACE_EVENTS,
                TestUC02ScenarioPlanningEvaluation,
            )

            UC02_METRICS.clear()
            UC02_CASES.clear()
            UC02_TRACE_EVENTS.clear()
            suite.addTests(loader.loadTestsFromTestCase(TestUC02ScenarioPlanningEvaluation))
            uc02_metrics = UC02_METRICS

    if suite_name in {"all", "uc03"}:
        has_uc03 = importlib.util.find_spec("evals.uc03.suite") is not None
        if suite_name == "uc03" or has_uc03:
            from evals.uc03.suite import (
                UC03_CASES,
                UC03_METRICS,
                UC03_TRACE_EVENTS,
                TestUC03MultiTurnInterviewEvaluation,
            )

            UC03_METRICS.clear()
            UC03_CASES.clear()
            UC03_TRACE_EVENTS.clear()
            suite.addTests(loader.loadTestsFromTestCase(TestUC03MultiTurnInterviewEvaluation))
            uc03_metrics = UC03_METRICS

    if suite_name in {"all", "uc04"}:
        has_uc04 = importlib.util.find_spec("evals.uc04.suite") is not None
        if suite_name == "uc04" or has_uc04:
            from evals.uc04.suite import (
                UC04_METRICS,
                TestUC04CodingSandboxEvaluation,
            )

            UC04_METRICS.clear()
            suite.addTests(loader.loadTestsFromTestCase(TestUC04CodingSandboxEvaluation))
            uc04_metrics = UC04_METRICS

    if suite_name in {"all", "uc05"}:
        from evals.uc05.suite import UC05_METRICS, TestUC05RubricGradingEvaluation

        UC05_METRICS.clear()
        suite.addTests(loader.loadTestsFromTestCase(TestUC05RubricGradingEvaluation))
        uc05_metrics = UC05_METRICS

    if suite_name in {"all", "uc07"}:
        has_uc07 = importlib.util.find_spec("evals.uc07.suite") is not None
        if suite_name == "uc07" or has_uc07:
            from evals.uc07.suite import (
                UC07_METRICS,
                UC07_TRACE_EVENTS,
                TestUC07SessionResumeCompactionEvaluation,
            )

            UC07_METRICS.clear()
            UC07_TRACE_EVENTS.clear()
            suite.addTests(loader.loadTestsFromTestCase(TestUC07SessionResumeCompactionEvaluation))
            uc07_metrics = UC07_METRICS

    if suite_name in {"all", "uc09"}:
        has_uc09 = importlib.util.find_spec("evals.uc09.suite") is not None
        if suite_name == "uc09" or has_uc09:
            from evals.uc09.suite import (
                UC09_METRICS,
                UC09_TRACE_EVENTS,
                TestUC09PracticeMemoryEvaluation,
            )

            UC09_METRICS.clear()
            UC09_TRACE_EVENTS.clear()
            suite.addTests(loader.loadTestsFromTestCase(TestUC09PracticeMemoryEvaluation))
            uc09_metrics = UC09_METRICS

    if suite_name in {"all", "uc06"}:
        # Offline council cases only; the live run on the scored answers needs an API key.
        from evals.uc06.suite import UC06_RESULTS, TestUC06GradingCouncilEvaluation

        UC06_RESULTS.clear()
        suite.addTests(loader.loadTestsFromTestCase(TestUC06GradingCouncilEvaluation))
        uc06_results = UC06_RESULTS

    if suite_name in {"all", "uc11"}:
        has_uc11 = importlib.util.find_spec("mcp") is not None
        if suite_name == "uc11" or has_uc11:
            from evals.uc11.suite import (
                UC11_CASES,
                UC11_METRICS,
                TestUC11InterviewKbEvaluation,
            )

            UC11_METRICS.clear()
            UC11_CASES.clear()
            suite.addTests(loader.loadTestsFromTestCase(TestUC11InterviewKbEvaluation))
            uc11_metrics = UC11_METRICS

    results = []
    total_tests = suite.countTestCases()
    print("\n=======================================================")
    print(f" INTERVIEW AGENT EVALUATION SUITE ({total_tests} CASES · {suite_name.upper()})")
    print("=======================================================\n")
    print(f"{'CASE ID & NAME':<65} | {'STATUS':<8} | {'TIME (ms)':<10}")
    print("-" * 88)

    all_passed = True
    start_all = time.monotonic()

    for test in suite:
        test_name = test._testMethodName
        test_start = time.monotonic()
        test_result = unittest.TestResult()
        test.run(test_result)
        dur_ms = round((time.monotonic() - test_start) * 1000, 2)

        if test_result.skipped:
            status = "SKIP"
            err_msg = str(test_result.skipped[0][1])
        elif test_result.wasSuccessful():
            status = "PASS"
            err_msg = None
        else:
            status = "FAIL"
            all_passed = False
            errors = test_result.errors or test_result.failures
            err_msg = str(errors[0][1]) if errors else "Unknown failure"

        print(f"{test_name:<65} | {status:<8} | {dur_ms:<10}")

        results.append({
            "name": test_name,
            "status": status,
            "duration_ms": dur_ms,
            "error": err_msg,
        })

    total_duration_s = round(time.monotonic() - start_all, 3)
    passed_count = sum(1 for r in results if r["status"] == "PASS")
    skipped_count = sum(1 for r in results if r["status"] == "SKIP")
    failed_count = sum(1 for r in results if r["status"] == "FAIL")

    print("-" * 88)
    skip_suffix = f", {skipped_count} Skipped" if skipped_count else ""
    print(f"SUMMARY: {passed_count}/{total_tests} Passed ({failed_count} Failed{skip_suffix}) in {total_duration_s}s")
    print(f"RESULT : {'ALL EVALUATION CASES PASSED' if all_passed else 'EVALUATION FAILED'}\n")

    report_payload: dict[str, object] = {
        "timestamp": datetime.now(UTC).isoformat(),
        "suite": suite_name,
        "total_cases": total_tests,
        "passed": passed_count,
        "skipped": skipped_count,
        "failed": failed_count,
        "duration_seconds": total_duration_s,
        "all_passed": all_passed,
        "cases": results,
    }
    if uc01_metrics is not None:
        report_payload["uc01_metrics"] = dict(uc01_metrics)
        uc01_cases = [r for r in results if r["name"].startswith("test_uc01_")]
        (ROOT_DIR / "evals" / "uc01" / "results.json").write_text(json.dumps({
            "timestamp": report_payload["timestamp"], "suite": "uc01",
            "all_passed": all(r["status"] != "FAIL" for r in uc01_cases),
            "metrics": dict(uc01_metrics), "cases": uc01_cases,
        }, indent=2, ensure_ascii=False), encoding="utf-8")
    if uc02_metrics is not None:
        from evals.uc02.suite import UC02_CASES, UC02_TRACE_EVENTS

        report_payload["uc02_metrics"] = dict(uc02_metrics)
        uc02_dir = ROOT_DIR / "evals" / "uc02"
        uc02_dir.mkdir(parents=True, exist_ok=True)
        uc02_tests = [r for r in results if r["name"].startswith("test_uc02_")]
        (uc02_dir / "results.json").write_text(
            json.dumps(
                {
                    "timestamp": report_payload["timestamp"],
                    "suite": "uc02",
                    "total_cases": len(uc02_tests),
                    "passed": sum(1 for r in uc02_tests if r["status"] == "PASS"),
                    "failed": sum(1 for r in uc02_tests if r["status"] == "FAIL"),
                    "all_passed": all(r["status"] != "FAIL" for r in uc02_tests),
                    "metrics": dict(uc02_metrics),
                    "test_cases": uc02_tests,
                    "scenario_cases": sorted(UC02_CASES, key=lambda c: c["id"]),
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        uc02_trace_file = ROOT_DIR / "docs" / "evidence" / "uc02_sample_trace.jsonl"
        uc02_trace_file.parent.mkdir(parents=True, exist_ok=True)
        trace_lines = [json.dumps(ev, ensure_ascii=False) for ev in UC02_TRACE_EVENTS]
        uc02_trace_file.write_text(
            ("\n".join(trace_lines) + "\n") if trace_lines else "",
            encoding="utf-8",
        )
    if uc03_metrics is not None:
        from evals.uc03.metrics import count_pii_leaks
        from evals.uc03.suite import UC03_CASES, UC03_TRACE_EVENTS

        if count_pii_leaks(UC03_TRACE_EVENTS) != 0:
            raise AssertionError("Unredacted PII detected in UC-03 sample trace events")
        report_payload["uc03_metrics"] = dict(uc03_metrics)
        uc03_dir = ROOT_DIR / "evals" / "uc03"
        uc03_dir.mkdir(parents=True, exist_ok=True)
        uc03_tests = [r for r in results if r["name"].startswith("test_uc03_")]
        (uc03_dir / "results.json").write_text(
            json.dumps(
                {
                    "timestamp": report_payload["timestamp"],
                    "suite": "uc03",
                    "total_cases": len(uc03_tests),
                    "passed": sum(1 for r in uc03_tests if r["status"] == "PASS"),
                    "failed": sum(1 for r in uc03_tests if r["status"] == "FAIL"),
                    "all_passed": all(r["status"] != "FAIL" for r in uc03_tests),
                    "metrics": dict(uc03_metrics),
                    "test_cases": uc03_tests,
                    "eval_cases": sorted(UC03_CASES, key=lambda c: c["id"]),
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        uc03_trace_file = ROOT_DIR / "docs" / "evidence" / "uc03_sample_trace.jsonl"
        uc03_trace_file.parent.mkdir(parents=True, exist_ok=True)
        trace_lines = [json.dumps(ev, ensure_ascii=False) for ev in UC03_TRACE_EVENTS]
        uc03_trace_file.write_text(
            ("\n".join(trace_lines) + "\n") if trace_lines else "",
            encoding="utf-8",
        )
    if uc04_metrics is not None:
        report_payload["uc04_metrics"] = dict(uc04_metrics)
        uc04_results_file = ROOT_DIR / "evals" / "uc04" / "results.json"
        uc04_results_file.parent.mkdir(parents=True, exist_ok=True)
        uc04_results_file.write_text(
            json.dumps(
                {
                    "timestamp": report_payload["timestamp"],
                    "suite": "uc04",
                    "all_passed": all(r["status"] != "FAIL" for r in results if r["name"].startswith("test_uc04_")),
                    "cases": [r for r in results if r["name"].startswith("test_uc04_")],
                    "metrics": dict(uc04_metrics),
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    if uc05_metrics is not None:
        report_payload["uc05_metrics"] = dict(uc05_metrics)
        uc05_cases = [r for r in results if r["name"].startswith("test_uc05_")]
        (ROOT_DIR / "evals" / "uc05" / "results.json").write_text(json.dumps({
            "timestamp": report_payload["timestamp"], "suite": "uc05",
            "all_passed": all(r["status"] != "FAIL" for r in uc05_cases),
            "metrics": dict(uc05_metrics), "cases": uc05_cases,
        }, indent=2, ensure_ascii=False), encoding="utf-8")
    if uc07_metrics is not None:
        from evals.uc07.suite import UC07_TRACE_EVENTS

        report_payload["uc07_metrics"] = dict(uc07_metrics)
        uc07_results_file = ROOT_DIR / "evals" / "uc07" / "results.json"
        uc07_results_file.parent.mkdir(parents=True, exist_ok=True)
        uc07_cases = [r for r in results if r["name"].startswith("test_uc07_")]
        uc07_results_file.write_text(
            json.dumps(
                {
                    "timestamp": report_payload["timestamp"],
                    "suite": "uc07",
                    "total_cases": len(uc07_cases),
                    "passed": sum(1 for r in uc07_cases if r["status"] == "PASS"),
                    "failed": sum(1 for r in uc07_cases if r["status"] == "FAIL"),
                    "all_passed": all(r["status"] != "FAIL" for r in uc07_cases),
                    "cases": uc07_cases,
                    "metrics": dict(uc07_metrics),
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        uc07_trace_file = ROOT_DIR / "docs" / "evidence" / "uc07_sample_trace.jsonl"
        uc07_trace_file.parent.mkdir(parents=True, exist_ok=True)
        trace_lines = [json.dumps(ev, ensure_ascii=False) for ev in UC07_TRACE_EVENTS]
        uc07_trace_file.write_text(
            ("\n".join(trace_lines) + "\n") if trace_lines else "",
            encoding="utf-8",
        )
    if uc09_metrics is not None:
        from evals.uc09.suite import UC09_TRACE_EVENTS

        report_payload["uc09_metrics"] = dict(uc09_metrics)
        uc09_results_file = ROOT_DIR / "evals" / "uc09" / "results.json"
        uc09_results_file.parent.mkdir(parents=True, exist_ok=True)
        uc09_cases = [r for r in results if r["name"].startswith("test_uc09_")]
        uc09_results_file.write_text(
            json.dumps(
                {
                    "timestamp": report_payload["timestamp"],
                    "suite": "uc09",
                    "total_cases": len(uc09_cases),
                    "passed": sum(1 for r in uc09_cases if r["status"] == "PASS"),
                    "failed": sum(1 for r in uc09_cases if r["status"] == "FAIL"),
                    "all_passed": all(r["status"] != "FAIL" for r in uc09_cases),
                    "cases": uc09_cases,
                    "metrics": dict(uc09_metrics),
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        uc09_trace_file = ROOT_DIR / "docs" / "evidence" / "uc09_sample_trace.jsonl"
        uc09_trace_file.parent.mkdir(parents=True, exist_ok=True)
        trace_lines = [json.dumps(ev, ensure_ascii=False) for ev in UC09_TRACE_EVENTS]
        uc09_trace_file.write_text(
            ("\n".join(trace_lines) + "\n") if trace_lines else "",
            encoding="utf-8",
        )
    if uc06_results is not None:
        report_payload["uc06_offline"] = {
            "passed": sum(1 for r in uc06_results if r["passed"]), "total": len(uc06_results),
            "cases": sorted(uc06_results, key=lambda r: r["name"]),
        }
    if uc11_metrics is not None:
        from evals.uc11.suite import UC11_CASES, export_sample_trace

        report_payload["uc11_metrics"] = dict(uc11_metrics)
        uc11_dir = ROOT_DIR / "evals" / "uc11"
        (uc11_dir / "results.json").write_text(json.dumps({
            "timestamp": report_payload["timestamp"], "suite": "uc11",
            "all_passed": all(r["status"] != "FAIL" for r in results if r["name"].startswith("test_uc11_")),
            "metrics": dict(uc11_metrics), "cases": sorted(UC11_CASES, key=lambda c: c["id"]),
        }, indent=2, ensure_ascii=False), encoding="utf-8")
        export_sample_trace(uc11_dir / "sample_trace.json")

    results_file = ROOT_DIR / "evals" / "results.json"
    results_file.write_text(json.dumps(report_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Detailed verification evidence written to: {results_file}\n")

    return all_passed, report_payload


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Interview Agent evaluation suites.")
    parser.add_argument(
        "--suite",
        choices=("all", "core", "uc01", "uc02", "uc03", "uc04", "uc05", "uc06", "uc07", "uc09", "uc11"),
        default="all",
        help="Select which evaluation suite to execute (default: all).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Run all evaluation suites (alias for --suite all).",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_args()
    selected = "all" if args.all else args.suite
    passed, _ = run_evaluation(selected)
    sys.exit(0 if passed else 1)
