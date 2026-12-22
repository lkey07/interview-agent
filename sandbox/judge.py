"""Run Python in fresh WebAssembly memory with only the Python stdlib mounted.

- Mode `script`: runs a plain script and returns what it printed (fact checker, coach, and the "Run" button
  of a live-coding interview).
- Mode `submit`: calls the candidate's function on the hidden tests of a live-coding problem and returns the
  verdict of each test with its group, never its input.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import wasmtime as wasm

from interview_app.features.coding.bank import PROBLEMS

ROOT = Path(os.environ.get("PYTHON_WASI_ROOT", "/opt/wasi"))
CASE_SECONDS = 10
MAX_CAPTURE_BYTES = 256 * 1024
MAX_STDOUT_CHARS = 2048
MAX_ERROR_CHARS = 1200
# A solution that is too slow is too slow on every large test: two of them settle it.
MAX_TIMEOUTS = 2

DRIVER = """
import contextlib, io, json, sys, time, traceback
from collections import Counter, defaultdict, deque
from typing import Any, DefaultDict, Deque, Dict, List, Optional, Set, Tuple

source, function_name, raw_input = sys.argv[1], sys.argv[2], sys.argv[3]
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
    "__name__": "solution" if function_name else "__main__",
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
        if not function_name:  # Mode `script`: only what it printed matters.
            emit({"ok": True, "value": None, "stdout": stdout_buf.getvalue()[:2048], "runtime_ms": 0.0})
            sys.exit(0)
        fn = scope.get(function_name)
        if not callable(fn):
            raise NameError(f"name '{function_name}' is not defined")
        t0 = time.perf_counter()
        answer = fn(*args)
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


def run_case(engine, module, linker, function, source, arguments, expected):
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
        function,
        json.dumps(arguments, separators=(",", ":")),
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

    if not function:
        return {"verdict": "Finished", "output": None, "stdout": stdout_text,
                "stdout_truncated": bool(envelope.get("stdout_truncated")), "runtime_ms": runtime_ms, "error": ""}

    value = envelope.get("value")
    is_correct = value == expected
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


def run_isolated(function, source, arguments, expected, compiled):
    try:
        process = subprocess.run(
            [sys.executable, __file__, "--case", compiled],
            input=json.dumps([function, source, arguments, expected]),
            text=True, capture_output=True, timeout=CASE_SECONDS, check=True)
        return json.loads(process.stdout)
    except subprocess.TimeoutExpired:
        return {"verdict": "Time Limit Exceeded", "stdout": "", "error": f"Stopped after {CASE_SECONDS} seconds."}


def judge(problem_id, source, compiled):
    """The verdict of every hidden test, by group. Tests after MAX_TIMEOUTS slow ones count as timed out."""
    problem = PROBLEMS.get(problem_id)
    if problem is None:
        return {"verdict": "Judge Error", "tests": []}
    tests, timeouts = [], 0
    for group, arguments in problem.tests():
        if timeouts == MAX_TIMEOUTS:
            tests.append({"group": group, "verdict": "Time Limit Exceeded", "error": ""})
            continue
        # The expected answer is worked out first: it stays out of reach of the candidate's code.
        expected = json.loads(json.dumps(problem.solve(*arguments)))
        outcome = run_isolated(problem.function, source, arguments, expected, compiled)
        timeouts += outcome["verdict"] == "Time Limit Exceeded"
        tests.append({"group": group, "verdict": outcome["verdict"], "error": outcome.get("error") or ""})
        if outcome["verdict"] == "Compile Error":
            break
    failed = next((test["verdict"] for test in tests if test["verdict"] != "Accepted"), None)
    return {"verdict": failed or "Accepted", "tests": tests}


def run_job(job, compiled):
    if job["mode"] == "script":
        return run_isolated("", job["source"], [], None, compiled)
    return judge(job["problem_id"], job["source"], compiled)


def compile_runtime(path):
    module = wasm.Module.from_file(make_engine(), ROOT / "bin/python-3.12.0.wasm")
    Path(path).write_bytes(module.serialize())


if __name__ == "__main__":
    if sys.argv[1:2] == ["--compile"]:
        compile_runtime(sys.argv[2])
    elif sys.argv[1:2] == ["--case"]:
        function, source, arguments, expected = json.load(sys.stdin)
        engine = make_engine()
        module = wasm.Module.deserialize(engine, Path(sys.argv[2]).read_bytes())
        linker = wasm.Linker(engine)
        linker.define_wasi()
        result = run_case(engine, module, linker, function, source, arguments, expected)
        print(json.dumps(result), flush=True)
        # WASI stream callbacks use native threads. End this disposable process
        # before CPython finalizes the callback objects on those threads.
        os._exit(0)
    else:
        print(json.dumps(run_job(json.load(sys.stdin), sys.argv[1])))
