"""Run each test case in fresh WebAssembly memory with only the Python stdlib mounted.

Implements LeetCode-style judging:
- Supports `class Solution:` with problem-specific method signatures and typed parameters.
- Mode `run`: runs all 3 public cases (or validated custom cases) and returns per-case
  input, expected, output, stdout, runtime_ms, and error details.
- Mode `script`: runs a plain script and returns what it printed (used by the fact checker).
- Mode `submit`: runs 3 public + 25 private cases (28 total) for partial credit.
  Returns verdict, passed/total counts, runtime_ms, and the first failing public case details.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import wasmtime as wasm

from interview_app.features.coding.bank import (
    PROBLEMS,
    PUBLIC_TEST_COUNT,
    TOTAL_TEST_COUNT,
    cases,
    check_answer,
    evaluate_reference,
    validate_custom_input,
)

ROOT = Path(os.environ.get("PYTHON_WASI_ROOT", "/opt/wasi"))
CASE_SECONDS = 10
MAX_CAPTURE_BYTES = 256 * 1024
MAX_STDOUT_CHARS = 2048
MAX_PREVIEW_CHARS = 400
MAX_ERROR_CHARS = 1200

DRIVER = """
import contextlib, io, json, sys, time, traceback
from collections import Counter, defaultdict, deque
from typing import Any, DefaultDict, Deque, Dict, List, Optional, Set, Tuple

source, method_name, raw_input = sys.argv[1], sys.argv[2], sys.argv[3]
stdout_buf = io.StringIO()

def emit(payload):
    payload["stdout_truncated"] = stdout_buf.tell() > 2048
    sys.__stdout__.write(json.dumps(payload, allow_nan=False))

def clean_traceback(exc):
    tb = traceback.extract_tb(exc.__traceback__)
    user_frames = [f for f in tb if f.filename == "solution.py"]
    lines = []
    if user_frames:
        lines.append("Traceback (most recent call last):")
        lines.extend(traceback.format_list(user_frames))
    lines.extend(traceback.format_exception_only(type(exc), exc))
    return "".join(lines).strip()

try:
    code = compile(source, "solution.py", "exec")
except SyntaxError as exc:
    msg = "".join(traceback.format_exception_only(type(exc), exc)).strip()
    emit({"ok": False, "kind": "compile", "error": msg, "stdout": "", "runtime_ms": 0.0})
    sys.exit(0)

scope = {
    "__name__": "solution",
    "Any": Any,
    "Counter": Counter,
    "DefaultDict": DefaultDict,
    "Deque": Deque,
    "Dict": Dict,
    "List": List,
    "Optional": Optional,
    "Set": Set,
    "Tuple": Tuple,
    "defaultdict": defaultdict,
    "deque": deque,
}

t0 = None
try:
    args = json.loads(raw_input)
    with contextlib.redirect_stdout(stdout_buf):
        exec(code, scope)
        if not method_name:  # Mode `script`: only what it printed matters.
            emit({"ok": True, "value": None, "stdout": stdout_buf.getvalue()[:2048], "runtime_ms": 0.0})
            sys.exit(0)
        solution_cls = scope.get("Solution")
        if solution_cls is None or not isinstance(solution_cls, type):
            raise NameError("Không tìm thấy class `Solution`. Hãy viết lời giải bên trong `class Solution:`.")
        instance = solution_cls()
        fn = getattr(instance, method_name, None)
        if not callable(fn):
            raise AttributeError(f"Không tìm thấy phương thức `{method_name}` trong `class Solution`.")
        t0 = time.perf_counter()
        answer = fn(**args)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
except MemoryError:
    elapsed_ms = (time.perf_counter() - t0) * 1000.0 if t0 is not None else 0.0
    emit({
        "ok": False,
        "kind": "memory",
        "error": "MemoryError: vượt quá giới hạn bộ nhớ cho phép.",
        "stdout": stdout_buf.getvalue()[:2048],
        "runtime_ms": round(elapsed_ms, 2),
    })
    sys.exit(0)
except Exception as exc:
    elapsed_ms = (time.perf_counter() - t0) * 1000.0 if t0 is not None else 0.0
    emit({
        "ok": False,
        "kind": "runtime",
        "error": clean_traceback(exc)[:1200],
        "stdout": stdout_buf.getvalue()[:2048],
        "runtime_ms": round(elapsed_ms, 2),
    })
    sys.exit(0)

captured_stdout = stdout_buf.getvalue()[:2048]
try:
    json.dumps(answer, allow_nan=False)
except (TypeError, ValueError, OverflowError):
    emit({
        "ok": True,
        "unserializable": repr(answer)[:300],
        "stdout": captured_stdout,
        "runtime_ms": round(elapsed_ms, 2),
    })
    sys.exit(0)

emit({
    "ok": True,
    "value": answer,
    "stdout": captured_stdout,
    "runtime_ms": round(elapsed_ms, 2),
})
"""


def _preview_json(value, max_chars=MAX_PREVIEW_CHARS):
    text = json.dumps(value, ensure_ascii=False)
    if len(text) <= max_chars:
        return value
    return text[: max_chars - 1] + "…"


def _preview_input(case_input, max_chars=MAX_PREVIEW_CHARS):
    return {key: _preview_json(val, max_chars=max_chars) for key, val in case_input.items()}


def run_case(engine, module, linker, problem, source, case):
    output, errors = bytearray(), bytearray()

    def capture(buffer, chunk):
        remaining = max(0, MAX_CAPTURE_BYTES + 1 - len(buffer))
        if remaining:
            buffer.extend(chunk[:remaining])
        return len(chunk)

    wasi = wasm.WasiConfig()
    wasi.argv = [
        "python",
        "-B",
        "-S",
        "-c",
        DRIVER,
        source,
        problem["method_name"],
        json.dumps(case["input"], separators=(",", ":")),
    ]
    wasi.env = [("PYTHONHOME", "/usr/local"), ("PYTHONHASHSEED", "0")]
    wasi.preopen_dir(str(ROOT / "usr/local/lib"), "/usr/local/lib", fs_mutable=False)
    wasi.stdout_custom = lambda chunk: capture(output, chunk)
    wasi.stderr_custom = lambda chunk: capture(errors, chunk)

    with wasm.Store(engine) as store:
        store.set_limits(memory_size=48 * 1024 * 1024)
        store.set_fuel(8_000_000_000)
        store.set_wasi(wasi)
        guest_started = time.monotonic()
        try:
            instance = linker.instantiate(store, module)
            guest_started = time.monotonic()
            instance.exports(store)["_start"](store)
        except wasm.ExitTrap as exc:
            guest_ms = round((time.monotonic() - guest_started) * 1000.0, 2)
            if exc.code:
                err_text = errors.decode(errors="replace")[-MAX_ERROR_CHARS:].strip()
                if "MemoryError" in err_text:
                    return {
                        "verdict": "Memory Limit Exceeded",
                        "output": None,
                        "stdout": "",
                        "runtime_ms": guest_ms,
                        "error": err_text,
                    }
                return {
                    "verdict": "Runtime Error",
                    "output": None,
                    "stdout": "",
                    "runtime_ms": guest_ms,
                    "error": err_text or f"Process exited with code {exc.code}",
                }
        except wasm.Trap as exc:
            guest_ms = round((time.monotonic() - guest_started) * 1000.0, 2)
            if exc.trap_code in (wasm.TrapCode.OUT_OF_FUEL, wasm.TrapCode.INTERRUPT):
                return {
                    "verdict": "Time Limit Exceeded",
                    "output": None,
                    "stdout": "",
                    "runtime_ms": guest_ms,
                    "error": "Chương trình chạy vượt quá giới hạn thời gian cho testcase này.",
                }
            return {
                "verdict": "Memory Limit Exceeded"
                if "memory" in str(exc).lower()
                else "Runtime Error",
                "output": None,
                "stdout": "",
                "runtime_ms": guest_ms,
                "error": str(exc)[:MAX_ERROR_CHARS],
            }


    if len(output) > MAX_CAPTURE_BYTES or len(errors) > MAX_CAPTURE_BYTES:
        return {
            "verdict": "Output Limit Exceeded",
            "output": None,
            "stdout": "",
            "runtime_ms": 0.0,
            "error": "Đầu ra vượt quá giới hạn dung lượng cho phép.",
        }

    try:
        envelope = json.loads(output)
    except (ValueError, RecursionError):
        err_text = errors.decode(errors="replace")[-MAX_ERROR_CHARS:].strip()
        return {
            "verdict": "Runtime Error",
            "output": None,
            "stdout": "",
            "runtime_ms": 0.0,
            "error": err_text or "Không thể đọc kết quả từ trình thực thi.",
        }

    if (not isinstance(envelope, dict) or
            any(not isinstance(envelope.get(key, ""), str) for key in ("stdout", "error", "kind"))):
        return {
            "verdict": "Runtime Error",
            "output": None,
            "stdout": "",
            "runtime_ms": 0.0,
            "error": "Đầu ra không hợp lệ.",
        }
    stdout_text = (envelope.get("stdout") or "")[:MAX_STDOUT_CHARS]
    raw_runtime = envelope.get("runtime_ms")
    runtime_ms = (
        round(float(raw_runtime), 2)
        if isinstance(raw_runtime, (int, float))
        and not isinstance(raw_runtime, bool)
        and raw_runtime >= 0
        else 0.0
    )

    if not envelope.get("ok"):
        kind = envelope.get("kind")
        verdict = {
            "compile": "Compile Error",
            "memory": "Memory Limit Exceeded",
            "runtime": "Runtime Error",
        }.get(kind, "Runtime Error")
        return {
            "verdict": verdict,
            "output": None,
            "stdout": stdout_text,
            "stdout_truncated": bool(envelope.get("stdout_truncated")),
            "runtime_ms": runtime_ms,
            "error": (envelope.get("error") or "")[:MAX_ERROR_CHARS],
        }

    if "unserializable" in envelope:
        return {
            "verdict": "Wrong Answer",
            "output": envelope["unserializable"],
            "stdout": stdout_text,
            "stdout_truncated": bool(envelope.get("stdout_truncated")),
            "runtime_ms": runtime_ms,
            "error": "Giá trị trả về không phải kiểu JSON hợp lệ.",
        }

    if not problem["method_name"]:
        return {"verdict": "Finished", "output": None, "stdout": stdout_text,
                "stdout_truncated": bool(envelope.get("stdout_truncated")), "runtime_ms": runtime_ms, "error": ""}

    value = envelope.get("value")
    is_correct = check_answer(problem["id"], value, case["expected"], case["input"])
    return {
        "verdict": "Accepted" if is_correct else "Wrong Answer",
        "output": value,
        "stdout": stdout_text,
        "stdout_truncated": bool(envelope.get("stdout_truncated")),
        "runtime_ms": runtime_ms,
        "error": "",
    }


def make_engine():
    config = wasm.Config()
    config.consume_fuel = True
    return wasm.Engine(config)


def _resolve_run_cases(problem_id, custom_cases):
    if not custom_cases:
        return [
            {"input": sample["input"], "expected": sample["expected"], "is_public": True}
            for sample in PROBLEMS[problem_id]["public"]
        ], None

    resolved = []
    for idx, raw in enumerate(custom_cases[:8], start=1):
        err = validate_custom_input(problem_id, raw)
        if err:
            return None, f"Testcase #{idx}: {err}"
        resolved.append(
            {
                "input": raw,
                "expected": evaluate_reference(problem_id, raw),
                "is_public": True,
            }
        )
    return resolved, None


def run_script(source, compiled):
    """Run a plain script under the same isolation and limits as one test case."""
    try:
        process = subprocess.run(
            [sys.executable, __file__, "--case", compiled], input=json.dumps([None, source, {"input": {}}]),
            text=True, capture_output=True, timeout=CASE_SECONDS, check=True)
        return json.loads(process.stdout)
    except subprocess.TimeoutExpired:
        return {"verdict": "Time Limit Exceeded", "stdout": "", "error": f"Stopped after {CASE_SECONDS} seconds."}


def run_code_in_sandbox(job, compiled=None):
    if job["mode"] == "script":
        return run_script(job["source"], compiled)
    problem_id = job["problem_id"]
    if problem_id not in PROBLEMS:
        return {"verdict": "Judge Error", "error": "Unknown problem", "passed": 0, "failed": 0,
                "errors": 1, "timeout": False, "stdout_truncated": False, "runtime_ms": 0}
    problem = PROBLEMS[problem_id]
    mode = job["mode"]

    if mode == "run":
        run_list, validation_error = _resolve_run_cases(problem_id, job.get("custom_cases"))
        if validation_error:
            return {
                "verdict": "Invalid Testcase",
                "errors": 1, "failed": 0, "timeout": False, "stdout_truncated": False,
                "passed": 0,
                "total": 0,
                "runtime_ms": 0.0,
                "error": validation_error,
                "cases": [],
            }
        case_iter = iter(run_list)
        total = len(run_list)
    else:
        case_iter = cases(problem_id)
        total = TOTAL_TEST_COUNT

    if compiled is None:
        with tempfile.TemporaryDirectory() as directory:
            compiled = str(Path(directory) / "python.cwasm")
            compile_runtime(compiled)
            return run_code_in_sandbox(job, compiled)

    result = {
        "verdict": "Accepted",
        "passed": 0,
        "total": total,
        "failed": total,
        "timeout": False,
        "stdout_truncated": False,
        "errors": 0,
        "public_total": PUBLIC_TEST_COUNT if mode == "submit" else total,
        "private_total": TOTAL_TEST_COUNT - PUBLIC_TEST_COUNT if mode == "submit" else 0,
        "runtime_ms": 0.0,
        "wall_time_ms": 0.0,
        "error": "",
        "cases": [],
        "failed_case": None,
    }

    for index, case in enumerate(case_iter, start=1):
        started = time.monotonic()
        try:
            process = subprocess.run(
                [sys.executable, __file__, "--case", compiled],
                input=json.dumps([problem_id, job["source"], case]), text=True,
                capture_output=True, timeout=CASE_SECONDS, check=True,
            )
            outcome = json.loads(process.stdout)
        except subprocess.TimeoutExpired:
            wall_ms = round((time.monotonic() - started) * 1000, 2)
            outcome = {
                "verdict": "Time Limit Exceeded",
                "output": None,
                "stdout": "",
                "runtime_ms": wall_ms,
                "error": "Đã hết thời gian cho testcase này.",
            }
        else:
            wall_ms = round((time.monotonic() - started) * 1000, 2)
        raw_case_runtime = outcome.get("runtime_ms")
        if (
            isinstance(raw_case_runtime, (int, float))
            and not isinstance(raw_case_runtime, bool)
            and raw_case_runtime >= 0
        ):
            outcome["runtime_ms"] = round(float(raw_case_runtime), 2)
        else:
            outcome["runtime_ms"] = wall_ms
        result["stdout_truncated"] |= bool(outcome.get("stdout_truncated") or outcome["verdict"] == "Output Limit Exceeded")
        result["timeout"] |= outcome["verdict"] == "Time Limit Exceeded"
        result["errors"] += int(outcome["verdict"] not in ("Accepted", "Wrong Answer"))
        result["runtime_ms"] = round(result["runtime_ms"] + outcome["runtime_ms"], 2)
        result["wall_time_ms"] = round(result["wall_time_ms"] + wall_ms, 2)

        if outcome["verdict"] == "Compile Error":
            result["verdict"] = "Compile Error"
            if case.get("is_public"):
                result["public_compile_error"] = result["error"] = outcome["error"]
            return result

        if mode == "run":
            result["cases"].append(
                {
                    "index": index,
                    "verdict": outcome["verdict"],
                    "input": _preview_input(case["input"]),
                    "expected": _preview_json(case["expected"]),
                    "output": _preview_json(outcome["output"])
                    if outcome["output"] is not None
                    else None,
                    "stdout": outcome["stdout"],
                    "runtime_ms": outcome["runtime_ms"],
                    "error": outcome["error"],
                }
            )

        if outcome["verdict"] == "Accepted":
            result["passed"] += 1
            result["failed"] -= 1
        else:
            if result["verdict"] == "Accepted":
                result["verdict"] = outcome["verdict"]
                result["error"] = outcome["error"] if case.get("is_public") else ""
            if mode == "submit" and case.get("is_public") and result["failed_case"] is None:
                result["failed_case"] = {
                    "index": index,
                    "is_public": bool(case.get("is_public")),
                    "verdict": outcome["verdict"],
                    "input": _preview_input(case["input"]),
                    "expected": _preview_json(case["expected"]),
                    "output": _preview_json(outcome["output"])
                    if outcome["output"] is not None
                    else None,
                    "stdout": outcome["stdout"],
                    "runtime_ms": outcome["runtime_ms"],
                    "error": outcome["error"],
                }

    return result


def compile_runtime(path):
    module = wasm.Module.from_file(make_engine(), ROOT / "bin/python-3.12.0.wasm")
    Path(path).write_bytes(module.serialize())


if __name__ == "__main__":
    if sys.argv[1:2] == ["--compile"]:
        compile_runtime(sys.argv[2])
    elif sys.argv[1:2] == ["--case"]:
        problem_id, source, case = json.load(sys.stdin)
        engine = make_engine()
        module = wasm.Module.deserialize(engine, Path(sys.argv[2]).read_bytes())
        linker = wasm.Linker(engine)
        linker.define_wasi()
        result = run_case(engine, module, linker, PROBLEMS[problem_id] if problem_id else {"method_name": ""}, source, case)
        print(json.dumps(result), flush=True)
        # WASI stream callbacks use native threads. End this disposable process
        # before CPython finalizes the callback objects on those threads.
        os._exit(0)
    else:
        print(json.dumps(run_code_in_sandbox(json.load(sys.stdin), sys.argv[1])))
