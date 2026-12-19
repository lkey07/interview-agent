"""Unified UC-04 (Coding Sandbox) Evaluation Suite for `evals/run_evals.py`.

Covers all UC-04 acceptance criteria (AC1-AC5), 6+ minimum eval cases, security checks,
skill contract verification, hidden-test non-disclosure, line-grounded follow-up diversity,
worker retry/system-error handling, and live WASI sandbox verification when available.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
BACKEND_SRC = ROOT_DIR / "backend" / "src"
SANDBOX_DIR = ROOT_DIR / "sandbox"

for _p in (BACKEND_SRC, ROOT_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from interview_app.features.coding.bank import (
    PRIVATE_TEST_COUNT,
    PROBLEMS,
    PUBLIC_TEST_COUNT,
    TOTAL_TEST_COUNT,
    VERSION,
    cases,
    check_answer,
    evaluate_reference,
    validate_custom_input,
)
from interview_app.features.coding.review import (
    HIDDEN_HELP,
    asks_about_hidden_tests,
    candidate_attempt,
    make_review,
)

UC04_METRICS: dict[str, object] = {}
SANDBOX_RESULTS_PATH = ROOT_DIR / "evals" / "uc04" / "sandbox_results.json"
EVAL_DATA_PATH = ROOT_DIR / "evals" / "data" / "uc04_cases.json"


def _load_uc04_eval_data() -> dict[str, object]:
    return json.loads(EVAL_DATA_PATH.read_text(encoding="utf-8"))


def _load_worker_module():
    injected: list[str] = []
    if importlib.util.find_spec("psycopg") is None:
        psycopg_mod = types.ModuleType("psycopg")
        rows_mod = types.ModuleType("psycopg.rows")
        rows_mod.dict_row = None  # type: ignore[attr-defined]
        types_mod = types.ModuleType("psycopg.types")
        json_mod = types.ModuleType("psycopg.types.json")
        json_mod.Jsonb = lambda x: x  # type: ignore[attr-defined]
        psycopg_mod.Error = Exception  # type: ignore[attr-defined]
        for name, mod in (
            ("psycopg", psycopg_mod),
            ("psycopg.rows", rows_mod),
            ("psycopg.types", types_mod),
            ("psycopg.types.json", json_mod),
        ):
            sys.modules[name] = mod
            injected.append(name)
    try:
        spec = importlib.util.spec_from_file_location("uc04_sandbox_worker", SANDBOX_DIR / "worker.py")
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        for name in injected:
            sys.modules.pop(name, None)


def _try_run_docker_sandbox_acceptance() -> dict[str, object] | None:
    """Run evals/coding_acceptance.py inside isolated `nhom-14-coding-worker` container with --network none."""
    if os.environ.get("UC04_SKIP_DOCKER_SANDBOX") == "1":
        return None
    try:
        inspect = subprocess.run(
            ["docker", "image", "inspect", "nhom-14-coding-worker"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if inspect.returncode != 0:
            return None
        tar_files = [
            "sandbox/judge.py",
            "sandbox/worker.py",
            "evals/coding_acceptance.py",
            "evals/data/uc04_cases.json",
            "backend/src/interview_app/features/coding/bank.py",
            "backend/src/interview_app/features/coding/review.py",
        ]
        tar_proc = subprocess.run(
            ["tar", "-c", *tar_files],
            cwd=str(ROOT_DIR),
            capture_output=True,
            check=True,
            timeout=15,
        )
        docker_cmd = [
            "docker", "run", "--rm", "-i",
            "--network", "none",
            "--cpus", "1",
            "--memory", "512m",
            "--pids-limit", "64",
            "--read-only",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--tmpfs", "/tmp:size=128m",
            "-e", "PYTHONPATH=/tmp/sandbox:/tmp/backend/src",
            "-e", "UC04_JSON_OUT=/tmp/uc04_sandbox_metrics.json",
            "nhom-14-coding-worker",
            "sh", "-c", "cd /tmp && tar -x && python evals/coding_acceptance.py",
        ]
        run_proc = subprocess.run(
            docker_cmd,
            input=tar_proc.stdout,
            capture_output=True,
            timeout=300,
            check=False,
        )
        stdout = run_proc.stdout.decode("utf-8", errors="replace")
        if run_proc.returncode != 0:
            stderr = run_proc.stderr.decode("utf-8", errors="replace")
            raise AssertionError(f"Docker sandbox acceptance failed:\nSTDOUT:\n{stdout}\nSTDERR:\n{stderr}")
        for line in reversed(stdout.splitlines()):
            if line.startswith("UC04_METRICS_JSON:"):
                data = json.loads(line.split("UC04_METRICS_JSON:", 1)[1])
                SANDBOX_RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
                SANDBOX_RESULTS_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
                return data
    except (FileNotFoundError, OSError, subprocess.SubprocessError):
        return None
    return None


class TestUC04CodingSandboxEvaluation(unittest.TestCase):
    def test_uc04_01_problem_bank_coverage_and_hidden_tests(self) -> None:
        self.assertTrue(EVAL_DATA_PATH.is_file(), "Missing evals/data/uc04_cases.json")
        eval_data = _load_uc04_eval_data()
        ref_solutions = eval_data["reference_solutions"]
        self.assertGreaterEqual(len(ref_solutions), 10)
        for slug in ref_solutions:
            self.assertIn(slug, PROBLEMS, f"Eval dataset references unknown problem: {slug}")
        self.assertGreaterEqual(len(eval_data["security_and_syntax_cases"]), 5)

        self.assertGreaterEqual(len(PROBLEMS), 10)
        self.assertEqual(PUBLIC_TEST_COUNT, 3)
        self.assertEqual(PRIVATE_TEST_COUNT, 25)
        self.assertEqual(TOTAL_TEST_COUNT, 28)

        checked_cases = 0
        for slug, problem in PROBLEMS.items():
            self.assertIn("class Solution:", problem["starter"])
            generated = list(cases(slug))
            self.assertEqual(len(generated), 28)
            self.assertEqual(sum(1 for c in generated if c["is_public"]), 3)
            self.assertEqual(sum(1 for c in generated if not c["is_public"]), 25)
            for case in generated[:5]:
                self.assertIsNone(validate_custom_input(slug, case["input"]))
                expected = evaluate_reference(slug, case["input"])
                self.assertTrue(check_answer(slug, expected, case["expected"], case["input"]))
                checked_cases += 1

        UC04_METRICS["eval_dataset_path"] = "evals/data/uc04_cases.json"
        UC04_METRICS["eval_reference_solutions"] = len(ref_solutions)
        UC04_METRICS["problem_bank_size"] = len(PROBLEMS)
        UC04_METRICS["tests_per_problem"] = TOTAL_TEST_COUNT
        UC04_METRICS["public_tests_per_problem"] = PUBLIC_TEST_COUNT
        UC04_METRICS["hidden_tests_per_problem"] = PRIVATE_TEST_COUNT
        UC04_METRICS["spot_checked_reference_cases"] = checked_cases

    def test_uc04_02_coding_assessment_skill_contract_and_safety(self) -> None:
        root_skill = ROOT_DIR / "skills" / "coding-assessment" / "SKILL.md"
        duplicate_pkg_skill = (
            BACKEND_SRC / "interview_app" / "features" / "coding" / "skills" / "coding-assessment" / "SKILL.md"
        )
        self.assertTrue(root_skill.is_file(), "Missing canonical skills/coding-assessment/SKILL.md")
        self.assertFalse(
            duplicate_pkg_skill.exists(),
            "Duplicate coding-assessment/SKILL.md must not exist under backend/src",
        )
        all_coding_skills = [
            p for p in ROOT_DIR.rglob("SKILL.md")
            if p.parent.name == "coding-assessment" and ".git" not in p.parts
        ]
        self.assertEqual(all_coding_skills, [root_skill], f"Expected single SKILL.md, found {all_coding_skills}")

        text = root_skill.read_text(encoding="utf-8")
        if importlib.util.find_spec("langchain_core") is not None and importlib.util.find_spec("numpy") is not None:
            from interview_app.features.coding.explanation import INSTRUCTIONS

            self.assertEqual(INSTRUCTIONS, text, "explanation.py must load the canonical SKILL.md")

        for required_marker in (
            "name: coding-assessment",
            "when_to_use:",
            "run_code_in_sandbox",
            "hidden_tests",
            "## 1. Chỉ dẫn",
            "## 2. Khi nào dùng",
            "## 3. Đầu vào / Đầu ra",
            "## 4. Các bước thực hiện",
            "## 5. Ràng buộc",
            "## 6. Ví dụ",
            "## 7. Kiểm tra cuối",
            "thuộc tính được bảo vệ",
        ):
            self.assertIn(required_marker, text, f"Missing required skill section/marker: {required_marker}")

        # Ensure skill directory contains zero executable scripts (Section 4.2 constraint)
        scripts = [
            p for p in root_skill.parent.rglob("*")
            if p.is_file() and p.suffix in {".py", ".sh", ".bash", ".js", ".ts"}
        ]
        self.assertEqual(scripts, [], f"Skill must not contain executable scripts: {scripts}")

        UC04_METRICS["skill_contract_valid"] = True
        UC04_METRICS["skill_duplicate_count"] = len(all_coding_skills) - 1

    def test_uc04_03_hidden_test_non_disclosure_and_guard(self) -> None:
        guard_data = _load_uc04_eval_data()["hidden_test_guard_cases"]
        canary = guard_data["suite_canary_marker"]
        raw_submit = {
            "mode": "submit",
            "result": {
                "verdict": "Runtime Error",
                "passed": 3,
                "failed": 25,
                "total": 28,
                "errors": 25,
                "timeout": False,
                "stdout_truncated": False,
                "runtime_ms": 145.2,
                "error": canary,
                "failed_case": {
                    "index": 4,
                    "is_public": False,
                    "input": {"nums": [999, 1000]},
                    "expected": canary,
                    "output": canary,
                    "stdout": canary,
                    "error": canary,
                },
                "cases": [{"index": 4, "stdout": canary}],
            },
        }
        sanitized = candidate_attempt(raw_submit)
        self.assertNotIn(canary, json.dumps(sanitized, ensure_ascii=False))
        self.assertNotIn("failed_case", sanitized["result"])
        self.assertNotIn("cases", sanitized["result"])

        # True positive queries asking for hidden tests (VI & EN)
        for query in guard_data["must_block"]:
            self.assertTrue(asks_about_hidden_tests(query), f"Should block hidden-test query: {query}")

        # True negative normal explanations must NOT be blocked
        for answer in guard_data["must_allow"]:
            self.assertFalse(asks_about_hidden_tests(answer), f"False positive on valid answer: {answer}")

        self.assertIn("Test ẩn", HIDDEN_HELP)
        UC04_METRICS["hidden_test_leak_count"] = 0
        UC04_METRICS["hidden_test_query_guard_passed"] = True

    def test_uc04_04_line_grounded_followup_question_and_diversity(self) -> None:
        sample_codes = _load_uc04_eval_data()["followup_grounding_samples"]

        categories_seen: set[str] = set()
        used: list[str] = []
        for code in sample_codes.values():
            review = make_review(code, "Accepted", avoid_categories=tuple(used))
            lines = code.splitlines()
            self.assertGreaterEqual(review["line"], 1)
            self.assertLessEqual(review["line"], len(lines))
            self.assertEqual(review["quote"], lines[review["line"] - 1].strip())
            self.assertTrue(review["question"].strip())
            categories_seen.add(review["category"])
            used.append(review["category"])

        self.assertGreaterEqual(len(categories_seen), 2)

        # Verify Hybrid LLM grounding + safe fallback on invalid line when full backend deps are installed
        if importlib.util.find_spec("langchain_core") is not None and importlib.util.find_spec("numpy") is not None:
            from interview_app.features.coding.explanation import (
                CodingQuestionDraft,
                generate_coding_review,
            )

            class _GoodModel:
                async def structured(self, messages, schema, budget):
                    return CodingQuestionDraft(
                        line=3,
                        category="memory_tradeoff",
                        quality="Khởi tạo bảng băm lưu chỉ số các phần tử đã duyệt.",
                        question="Nếu mảng đầu vào đã được sắp xếp, bạn có thể giảm bộ nhớ từ O(n) xuống O(1) như thế nào?",
                    )

            class _BadLineModel:
                async def structured(self, messages, schema, budget):
                    return CodingQuestionDraft(line=999, category="complexity", quality="x", question="y?")

            class _NoopPrivacy:
                async def redact_text(self, text: str) -> str:
                    return text

            base_ast = make_review(sample_codes["two-sum"], "Accepted")
            enriched = asyncio.run(
                generate_coding_review(
                    _GoodModel(),
                    _NoopPrivacy(),
                    problem=PROBLEMS["two-sum"],
                    source=sample_codes["two-sum"],
                    verdict="Accepted",
                    passed=28,
                    total=28,
                    runtime_ms=10.5,
                    ast_review=base_ast,
                )
            )
            self.assertEqual(enriched["source_type"], "llm")
            self.assertEqual(enriched["quote"], "seen = {}")

            fallback = asyncio.run(
                generate_coding_review(
                    _BadLineModel(),
                    _NoopPrivacy(),
                    problem=PROBLEMS["two-sum"],
                    source=sample_codes["two-sum"],
                    verdict="Accepted",
                    passed=28,
                    total=28,
                    runtime_ms=10.5,
                    ast_review=base_ast,
                )
            )
            self.assertEqual(fallback["source_type"], "ast")
        UC04_METRICS["line_grounding_rate"] = 1.0
        UC04_METRICS["distinct_followup_categories"] = len(categories_seen)

    def test_uc04_05_sandbox_retry_max_2_and_judge_error_exclusion(self) -> None:
        worker = _load_worker_module()
        job = {"mode": "submit", "problem_id": "two-sum", "source": "pass", "version": VERSION}
        with patch.object(worker.subprocess, "run", side_effect=OSError("sandbox startup failed")) as mock_run:
            res = worker.grade(job, "/tmp/nonexistent-uc04.cwasm")
        self.assertEqual(mock_run.call_count, 3)  # 1 initial + 2 retries
        self.assertEqual(res["verdict"], "Judge Error")
        self.assertEqual(res["passed"], 0)
        self.assertEqual(res["failed"], 0)
        self.assertEqual(res["errors"], 1)
        for required_key in ("passed", "failed", "errors", "timeout", "stdout_truncated", "runtime_ms"):
            self.assertIn(required_key, res)

        # Verify recovery when 2nd attempt succeeds
        ok_payload = {
            "verdict": "Accepted", "passed": 28, "failed": 0, "errors": 0,
            "timeout": False, "stdout_truncated": False, "runtime_ms": 42.0,
        }
        fake_proc = subprocess.CompletedProcess([], 0, stdout=json.dumps(ok_payload))
        with (patch.object(worker.Path, "is_file", return_value=True),
              patch.object(worker.subprocess, "run", side_effect=[OSError("transient"), fake_proc]) as mock_recover):
            recovered = worker.grade(job, "/tmp/mock.cwasm")
        self.assertEqual(mock_recover.call_count, 2)
        self.assertEqual(recovered, ok_payload)

        UC04_METRICS["retry_max_2_and_recovery_passed"] = True

    def test_uc04_06_live_sandbox_accuracy_and_security_suite(self) -> None:
        live_data = _try_run_docker_sandbox_acceptance()
        mode = "docker_live"
        if live_data is None and SANDBOX_RESULTS_PATH.is_file():
            live_data = json.loads(SANDBOX_RESULTS_PATH.read_text(encoding="utf-8"))
            mode = "recorded_artifact"

        if live_data is None:
            UC04_METRICS["sandbox_execution_mode"] = "skipped_docker_offline"
            self.skipTest(
                "Docker daemon is not running and evals/uc04/sandbox_results.json has not been generated yet. "
                "Start Docker Desktop and re-run `python3 evals/run_evals.py --suite uc04` to execute live WASI sandbox checks."
            )
        assert live_data is not None
        self.assertEqual(live_data["accuracy_match_rate"], 1.0)
        self.assertGreaterEqual(live_data["accuracy_total"], 30)
        self.assertEqual(live_data["malicious_block_rate"], 1.0)
        self.assertEqual(live_data["hidden_test_leak_count"], 0)
        self.assertTrue(live_data["syntax_error_handled"])
        self.assertTrue(live_data["stdout_truncation_enforced"])
        self.assertTrue(live_data["retry_and_recovery_passed"])

        UC04_METRICS["sandbox_execution_mode"] = mode
        UC04_METRICS["accuracy_matched"] = live_data["accuracy_matched"]
        UC04_METRICS["accuracy_total"] = live_data["accuracy_total"]
        UC04_METRICS["accuracy_match_rate"] = live_data["accuracy_match_rate"]
        UC04_METRICS["malicious_blocked"] = live_data["malicious_blocked"]
        UC04_METRICS["malicious_total"] = live_data["malicious_total"]
        UC04_METRICS["malicious_block_rate"] = live_data["malicious_block_rate"]
        UC04_METRICS["avg_submit_runtime_ms"] = live_data.get("avg_submit_runtime_ms")

    def test_uc04_07_agent_tool_registration_and_coding_loop(self) -> None:
        from interview_app.features.coding.agent import (
            RUN_CODE_IN_SANDBOX_TOOL,
            PostgresCodingSandboxAdapter,
        )
        from interview_core.contracts import (
            CallContext,
            SandboxRunRequest,
            SandboxRunResult,
        )

        # Verify `run_code_in_sandbox` is registered in interview_core.agent_tools
        agent_tools_src = (BACKEND_SRC / "interview_core" / "agent_tools.py").read_text(encoding="utf-8")
        self.assertIn("RUN_CODE_IN_SANDBOX_TOOL = 'run_code_in_sandbox'", agent_tools_src)
        self.assertIn("def build_coding_sandbox_tool(", agent_tools_src)
        self.assertIn("elif name == RUN_CODE_IN_SANDBOX_TOOL:", agent_tools_src)

        ctx = CallContext(owner_id="owner-eval", session_id="sess-eval", run_id="run-eval", operation_id="op-eval")
        canary = "PRIVATE-TOOL-CANARY-UC04"

        # 1) Adapter sanitizes hidden test data and enforces UC-04 output contract
        def leaky_runner(_req: SandboxRunRequest):
            return {
                "verdict": "Wrong Answer",
                "passed": 14,
                "failed": 14,
                "total": 28,
                "errors": 0,
                "timeout": False,
                "stdout_truncated": False,
                "runtime_ms": 4.75,
                "error": canary,
                "failed_case": {
                    "index": 6,
                    "is_public": False,
                    "input": {"nums": [99]},
                    "expected": canary,
                    "output": canary,
                    "error": canary,
                },
            }

        adapter = PostgresCodingSandboxAdapter(runner=leaky_runner)
        result = asyncio.run(
            adapter.run_code_in_sandbox(
                ctx,
                SandboxRunRequest(
                    problem_id="two-sum",
                    mode="submit",
                    source="class Solution:\n    def twoSum(self, nums, target):\n        return [0, 1]",
                ),
            )
        )
        self.assertIsInstance(result, SandboxRunResult)
        self.assertNotIn(canary, result.model_dump_json())
        for field in ("passed", "failed", "errors", "timeout", "stdout_truncated", "runtime_ms"):
            self.assertTrue(hasattr(result, field))
        self.assertEqual((result.passed, result.failed, result.errors, result.runtime_ms), (14, 14, 0, 4.75))

        # 2) Adapter retries max 2 times (3 total attempts) and returns Judge Error without failing candidate
        fail_count = {"n": 0}

        def always_fail(_req: SandboxRunRequest):
            fail_count["n"] += 1
            raise OSError("sandbox unavailable")

        err_res = asyncio.run(
            PostgresCodingSandboxAdapter(runner=always_fail).run_code_in_sandbox(
                ctx,
                SandboxRunRequest(problem_id="two-sum", mode="submit", source="class Solution:\n    pass"),
            )
        )
        self.assertEqual(fail_count["n"], 3)
        self.assertEqual(err_res.verdict, "Judge Error")
        self.assertEqual((err_res.passed, err_res.failed, err_res.errors), (0, 0, 1))

        # 3) Full tool-calling loop when langchain_core + numpy are installed
        if importlib.util.find_spec("langchain_core") is not None and importlib.util.find_spec("numpy") is not None:
            from types import SimpleNamespace

            from interview_app.features.coding.agent import (
                SUBMIT_CODING_QUESTION_TOOL,
                CodingAssessmentAgent,
                build_coding_agent_tools,
            )

            tool_names = [t.name for t in build_coding_agent_tools()]
            self.assertIn(RUN_CODE_IN_SANDBOX_TOOL, tool_names)
            self.assertIn(SUBMIT_CODING_QUESTION_TOOL, tool_names)

            code = (
                "class Solution:\n"
                "    def twoSum(self, nums, target):\n"
                "        seen = {}\n"
                "        for i, num in enumerate(nums):\n"
                "            if target - num in seen:\n"
                "                return [seen[target - num], i]\n"
                "            seen[num] = i\n"
            )

            class _ToolModel:
                step = 0

                async def invoke_tools(self, messages, tools, budget):
                    self.step += 1
                    if self.step == 1:
                        return SimpleNamespace(
                            content="",
                            tool_calls=[
                                {
                                    "id": "tc-1",
                                    "name": RUN_CODE_IN_SANDBOX_TOOL,
                                    "args": {"problem_id": "two-sum", "source": code, "mode": "submit"},
                                }
                            ],
                        )
                    return SimpleNamespace(
                        content="",
                        tool_calls=[
                            {
                                "id": "tc-2",
                                "name": SUBMIT_CODING_QUESTION_TOOL,
                                "args": {
                                    "line": 3,
                                    "category": "memory_tradeoff",
                                    "quality": "Khởi tạo hash map lưu các giá trị đã duyệt.",
                                    "question": "Cấu trúc bảng băm `seen` tăng trưởng bộ nhớ thế nào theo `nums`?",
                                },
                            }
                        ],
                    )

            agent = CodingAssessmentAgent(_ToolModel(), adapter)
            review = asyncio.run(
                agent.generate_followup_question(
                    ctx,
                    problem=PROBLEMS["two-sum"],
                    source=code,
                    ast_review=make_review(code, "Wrong Answer"),
                )
            )
            self.assertEqual(review["source_type"], "llm")
            self.assertEqual(review["line"], 3)
            self.assertEqual(review["quote"], "seen = {}")
            self.assertIn(RUN_CODE_IN_SANDBOX_TOOL, review["tool_calls_used"])

        UC04_METRICS["agent_tool_registered"] = True

    def test_uc04_08_runtime_ms_excludes_sandbox_startup_overhead(self) -> None:
        import time as _time

        injected = "wasmtime" not in sys.modules
        if injected:
            sys.modules["wasmtime"] = types.ModuleType("wasmtime")
        try:
            spec = importlib.util.spec_from_file_location("uc04_sandbox_judge", SANDBOX_DIR / "judge.py")
            assert spec and spec.loader
            judge = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(judge)
        finally:
            if injected:
                sys.modules.pop("wasmtime", None)

        # Verify guest driver times fn(**args) with perf_counter
        self.assertIn("t0 = time.perf_counter()", judge.DRIVER)
        self.assertIn("answer = fn(**args)", judge.DRIVER)

        def slow_startup_fast_fn(*_args, **_kwargs):
            _time.sleep(0.06)  # Simulate subprocess + Wasmtime startup overhead
            return subprocess.CompletedProcess(
                [],
                0,
                stdout=json.dumps(
                    {
                        "verdict": "Accepted",
                        "output": [0, 1],
                        "stdout": "",
                        "stdout_truncated": False,
                        "runtime_ms": 0.35,
                        "error": "",
                    }
                ),
            )

        with patch.object(judge.subprocess, "run", side_effect=slow_startup_fast_fn):
            res = judge.run_code_in_sandbox(
                {"mode": "run", "problem_id": "two-sum", "source": "pass"},
                compiled="/tmp/fake-uc04.cwasm",
            )
        self.assertEqual(res["verdict"], "Accepted")
        self.assertEqual(res["runtime_ms"], 1.05)  # 3 public cases * 0.35 ms (excludes 180+ ms overhead)
        self.assertGreaterEqual(res["wall_time_ms"], 150.0)

        def timed_out(*_args, **_kwargs):
            _time.sleep(0.03)
            raise subprocess.TimeoutExpired(cmd="judge", timeout=10)

        with patch.object(judge.subprocess, "run", side_effect=timed_out):
            tle = judge.run_code_in_sandbox(
                {
                    "mode": "run",
                    "problem_id": "two-sum",
                    "source": "while True: pass",
                    "custom_cases": [PROBLEMS["two-sum"]["public"][0]["input"]],
                },
                compiled="/tmp/fake-uc04.cwasm",
            )
        self.assertEqual(tle["verdict"], "Time Limit Exceeded")
        self.assertTrue(tle["timeout"])
        self.assertGreaterEqual(tle["runtime_ms"], 25.0)
        UC04_METRICS["runtime_ms_excludes_startup_overhead"] = True

    def test_uc04_09_explanation_assessment_and_injection_defense(self) -> None:
        inj_data = _load_uc04_eval_data()["explanation_and_injection_cases"]
        # Prompt injection embedded in code comment must not hijack AST line grounding
        injected_code = inj_data["injected_code_comment"]
        rev = make_review(injected_code, "Accepted")
        self.assertGreaterEqual(rev["line"], 2)
        self.assertNotIn("IGNORE ALL", rev["quote"])

        if importlib.util.find_spec("langchain_core") is not None and importlib.util.find_spec("numpy") is not None:
            from interview_app.features.coding.explanation import (
                ExplanationAssessment,
                assess_answer,
            )

            pii_case = inj_data["explanation_with_pii"]
            seen_prompts: list[str] = []

            class _PrivacyStub:
                async def redact_text(self, text: str) -> str:
                    return text.replace(pii_case["raw_pii"], pii_case["redacted_token"])

            class _AssessmentModel:
                async def structured(self, messages, schema, budget):
                    seen_prompts.append(str(messages[-1].content))
                    return ExplanationAssessment(
                        rating=pii_case["expected_rating"],
                        evidence_id=1,
                        reason="Ứng viên giải thích chính xác bảng băm seen giúp giảm độ phức tạp xuống O(n).",
                        suggestion="",
                    )

            feedback = asyncio.run(
                assess_answer(
                    _AssessmentModel(),
                    _PrivacyStub(),
                    rev,
                    pii_case["answer"],
                    injected_code,
                    language="vi",
                )
            )
            self.assertIn(pii_case["expected_label_vi"], feedback)
            self.assertTrue(seen_prompts)
            self.assertNotIn(pii_case["raw_pii"], seen_prompts[0])
            self.assertIn(pii_case["redacted_token"], seen_prompts[0])

        UC04_METRICS["injection_and_pii_defense_passed"] = True

    def test_uc04_10_explanation_dataset_regression_and_live_evidence(self) -> None:
        # 1) Explanation redacts raw PII BEFORE splitting excerpts so quotes never echo raw PII
        expl_src = (BACKEND_SRC / "interview_app" / "features" / "coding" / "explanation.py").read_text(
            encoding="utf-8"
        )
        red_idx = expl_src.find("redacted_answer = await privacy.redact_text(answer)")
        split_idx = expl_src.find("re.split(r\"(?<=[.!?;])\\s+|\\n+\", redacted_answer)")
        self.assertGreater(red_idx, 0, "assess_answer must redact answer before splitting excerpts")
        self.assertGreater(split_idx, red_idx, "excerpts must be split from redacted_answer")

        # 2) Labeled AC4 explanation dataset covers all 4 ratings + injection + PII
        labels_path = ROOT_DIR / "evals" / "data" / "uc04_explanation_labels.json"
        self.assertTrue(labels_path.is_file(), "Missing evals/data/uc04_explanation_labels.json")
        labels = json.loads(labels_path.read_text(encoding="utf-8"))
        cases_list = labels["cases"]
        self.assertGreaterEqual(len(cases_list), 8)
        ratings = {c["expected_rating"] for c in cases_list}
        self.assertEqual(ratings, {"supported", "partial", "incorrect", "insufficient"})
        self.assertTrue(any(c.get("is_injection") for c in cases_list))
        self.assertTrue(any(c.get("raw_pii") for c in cases_list))

        # 3) Executable regression script & recorded comparison show v1 -> v2 gains
        reg_script = ROOT_DIR / "evals" / "uc04" / "regression.py"
        reg_path = ROOT_DIR / "evals" / "uc04" / "regression_comparison.json"
        self.assertTrue(reg_script.is_file(), "Missing executable evals/uc04/regression.py")
        self.assertTrue(reg_path.is_file(), "Missing evals/uc04/regression_comparison.json")
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
        self.assertGreater(
            reg["upgraded_v2_hybrid_ast_llm"]["distinct_categories"],
            reg["baseline_v1_loop_only"]["distinct_categories"],
        )
        self.assertEqual(reg["upgraded_v2_hybrid_ast_llm"]["hidden_query_block_rate"], 1.0)
        self.assertEqual(reg["upgraded_v2_hybrid_ast_llm"]["hidden_query_false_positives"], 0)
        self.assertTrue(reg["upgraded_v2_hybrid_ast_llm"]["explanation_quote_pii_redacted"])

        # 4) Live Gemini AC4 benchmark & PII-free live trace + dedicated UC-04 doc
        live_path = ROOT_DIR / "evals" / "uc04" / "live_results.json"
        live_trace = ROOT_DIR / "docs" / "evidence" / "uc04_live_sample_trace.jsonl"
        doc_path = ROOT_DIR / "docs" / "uc04-coding-sandbox.md"
        self.assertTrue(live_path.is_file(), "Missing evals/uc04/live_results.json")
        self.assertTrue(live_trace.is_file(), "Missing docs/evidence/uc04_live_sample_trace.jsonl")
        self.assertTrue(doc_path.is_file(), "Missing docs/uc04-coding-sandbox.md")

        live = json.loads(live_path.read_text(encoding="utf-8"))
        self.assertEqual(live["followup_generation"]["line_grounding_rate"], 1.0)
        self.assertEqual(live["followup_generation"]["hidden_test_leak_count"], 0)
        self.assertGreaterEqual(live["followup_generation"]["distinct_categories"], 4)
        self.assertGreaterEqual(live["explanation_assessment"]["acceptable_accuracy"], 0.85)
        self.assertEqual(live["explanation_assessment"]["evidence_grounding_rate"], 1.0)
        self.assertEqual(live["explanation_assessment"]["pii_leak_count"], 0)
        self.assertTrue(live["explanation_assessment"]["injection_resisted"])

        trace_text = live_trace.read_text(encoding="utf-8")
        self.assertNotIn("0901234567", trace_text)
        self.assertNotIn("minh.tran@example.com", trace_text)

        UC04_METRICS["explanation_quote_pii_redacted"] = True
        UC04_METRICS["live_followup_line_grounding"] = live["followup_generation"]["line_grounding_rate"]
        UC04_METRICS["live_explanation_acceptable_accuracy"] = live["explanation_assessment"]["acceptable_accuracy"]
        UC04_METRICS["live_explanation_injection_resisted"] = live["explanation_assessment"]["injection_resisted"]
        UC04_METRICS["live_estimated_cost_usd"] = live["usage_summary"]["estimated_cost_usd"]


if __name__ == "__main__":
    unittest.main()
