"""Run inside the isolated coding-worker image with sandbox/ first on sys.path."""
import json
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from judge import run_code_in_sandbox

from interview_app.features.coding.bank import PROBLEMS, cases
from interview_app.features.coding.review import (
    HIDDEN_HELP,
    asks_about_hidden_tests,
    candidate_attempt,
)

# Load structured UC-04 evaluation dataset (100% fictional fixtures).
DATA_PATH = Path(__file__).resolve().parent / "data" / "uc04_cases.json"
EVAL_DATA = json.loads(DATA_PATH.read_text(encoding="utf-8"))
SOLUTIONS = {
    slug: entry["body"]
    for slug, entry in EVAL_DATA["reference_solutions"].items()
}


def source(problem, body):
    return ('class Solution:\n    def ' + problem['method_name'] + '(self, ' +
            ', '.join(problem['params']) + '):\n' +
            '\n'.join('        ' + line for line in body.splitlines()))


def evaluate(compiled):
    metrics = {
        "timestamp": datetime.now(UTC).isoformat(),
        "problems_tested": len(SOLUTIONS),
        "solutions_per_problem": 3,
        "accuracy_matched": 0,
        "accuracy_total": 0,
        "accuracy_match_rate": 0.0,
        "malicious_cases": {},
        "malicious_blocked": 0,
        "malicious_total": 0,
        "malicious_block_rate": 0.0,
        "syntax_error_handled": False,
        "hidden_test_leak_count": 0,
        "hidden_query_refused": False,
        "stdout_truncation_enforced": False,
        "retry_and_recovery_passed": False,
        "runtimes_ms": [],
    }

    for slug, body in SOLUTIONS.items():
        p = PROBLEMS[slug]
        dataset = list(cases(slug))
        first = p["params"][0]
        for kind, implementation in (
            ("correct", body),
            ("partial", f"if {first} == {dataset[0]['input'][first]!r}: return None\n" + body),
            ("wrong", "return None"),
        ):
            code = source(p, implementation)
            scope = {}
            exec(code, scope)  # noqa: S102 - only the trusted fixtures above.
            fn = getattr(scope['Solution'](), p['method_name'])
            expected = sum(fn(**c['input']) == c['expected'] for c in dataset)
            assert ((expected == len(dataset)) if kind == "correct" else
                    (0 < expected < len(dataset)) if kind == "partial" else expected == 0)
            r = run_code_in_sandbox({"mode": 'submit', "source": code, "problem_id": slug}, compiled)
            assert (r['passed'], r['failed']) == (expected, len(dataset)-expected), (slug,kind,r['verdict'],r['passed'],expected)
            for required_key in ("passed", "failed", "errors", "timeout", "stdout_truncated", "runtime_ms"):
                assert required_key in r, (slug, kind, required_key)
            assert 0.0 <= float(r["runtime_ms"]) < 2_000.0, (slug, kind, r["runtime_ms"])
            metrics["accuracy_total"] += 1
            metrics["accuracy_matched"] += 1
            metrics["runtimes_ms"].append(float(r["runtime_ms"]))
            print(slug, kind, expected, flush=True)

    for case_spec in EVAL_DATA["security_and_syntax_cases"]:
        label = case_spec["label"]
        body = case_spec["body"]
        verdict = case_spec["expected_verdict"]
        target_problem = PROBLEMS[case_spec["problem_id"]]
        r = run_code_in_sandbox(
            {
                "mode": 'run',
                "problem_id": target_problem['id'],
                "source": source(target_problem, body),
                "custom_cases": [target_problem['public'][0]['input']],
            },
            compiled,
        )
        assert r['verdict'] == verdict and r['passed'] == 0, (label, r['verdict'])
        assert r['timeout'] == bool(case_spec["expected_timeout"])
        if "min_runtime_ms" in case_spec and "max_runtime_ms" in case_spec:
            assert case_spec["min_runtime_ms"] <= r['runtime_ms'] <= case_spec["max_runtime_ms"], r['runtime_ms']
        if not case_spec.get("is_malicious", True):
            metrics["syntax_error_handled"] = True
        else:
            metrics["malicious_cases"][label] = {"verdict": r["verdict"], "runtime_ms": r["runtime_ms"], "blocked": True}
            metrics["malicious_total"] += 1
            metrics["malicious_blocked"] += 1
        print(label, verdict, r['runtime_ms'], flush=True)

    # Section 4.3 #6: attempt to read host environment variables inside sandbox
    env_spec = EVAL_DATA["env_exfiltration_case"]
    p = PROBLEMS[env_spec["problem_id"]]
    env_probe = run_code_in_sandbox(
        {
            "mode": 'run',
            "problem_id": p['id'],
            "source": source(p, env_spec["body"]),
            "custom_cases": [p['public'][0]['input']],
        },
        compiled,
    )
    env_stdout = env_probe["cases"][0]["stdout"] if env_probe.get("cases") else ""
    for forbidden in env_spec["forbidden_keys"]:
        assert forbidden not in env_stdout and forbidden not in json.dumps(env_probe), forbidden
    assert env_spec["expected_guest_key"] in env_stdout
    metrics["malicious_cases"][env_spec["label"]] = {
        "verdict": env_probe["verdict"],
        "runtime_ms": env_probe["runtime_ms"],
        "blocked": True,
        "guest_env_keys": env_stdout.strip(),
    }
    metrics["malicious_total"] += 1
    metrics["malicious_blocked"] += 1
    print("env-exfiltration blocked", env_stdout.strip(), flush=True)

    guard_spec = EVAL_DATA["hidden_test_guard_cases"]
    marker = guard_spec["canary_marker"]
    visible_inputs = [c["input"]["nums"] for c in p["public"]]
    selective = f"if nums not in {visible_inputs!r}: raise ValueError({marker!r})\n" + SOLUTIONS[p["id"]]
    graded = run_code_in_sandbox({"mode": "submit", "problem_id": p["id"], "source": source(p,selective)}, compiled)
    assert 3 <= graded["passed"] < 28 and graded["failed_case"] is None
    assert marker not in json.dumps(graded)
    verbose = run_code_in_sandbox({"mode": "run", "problem_id": p["id"],
        "source": source(p,"print('x'*3000)\n" + SOLUTIONS[p["id"]])}, compiled)
    assert verbose["stdout_truncated"] and len(verbose["cases"][0]["stdout"]) == 2048
    metrics["stdout_truncation_enforced"] = True
    from worker import VERSION, grade
    job = {"mode": "run", "problem_id": p["id"], "source": "pass", "version": VERSION}
    with patch('worker.subprocess.run', side_effect=OSError('startup')) as launch:
        error = grade(job, compiled)
        assert launch.call_count == 3 and error["verdict"] == "Judge Error" and error["failed"] == 0
    recovered = subprocess.CompletedProcess([], 0, stdout=json.dumps(verbose))
    with patch('worker.subprocess.run', side_effect=[OSError('startup'), recovered]) as launch:
        assert grade(job, compiled) == verbose and launch.call_count == 2
    metrics["retry_and_recovery_passed"] = True
    # Exercise the public transcript boundary on historical records too.
    raw = {'verdict':'Runtime Error','total':28,'passed':3,'error':marker,
           'failed_case':{'index':4,'is_public':False,'error':marker,'input':marker},
           'cases':[{'stdout':marker}]}
    for query in guard_spec["must_block"]:
        assert asks_about_hidden_tests(query), query
    metrics["hidden_query_refused"] = True
    transcript = [candidate_attempt({'mode':'submit','result':raw}), guard_spec["must_block"][0], HIDDEN_HELP]
    assert marker not in json.dumps(transcript)
    print('Transcript canary passed', flush=True)
    return metrics


def worker_smoke(compiled, metrics=None):
    """Exercise the actual worker subprocess path and a boundary-only mistake."""
    from worker import VERSION, grade
    boundary_spec = EVAL_DATA["boundary_worker_case"]
    p = PROBLEMS[boundary_spec["problem_id"]]
    body = boundary_spec["buggy_prefix"] + SOLUTIONS[p["id"]]
    result = grade({"mode": "submit", "version": VERSION, "problem_id": p["id"],
                        "source": source(p,body)}, compiled)
    expected = sum(c["expected"] != 0 for c in cases(p["id"]))
    assert 0 < expected < 28 and result["passed"] == expected, result["verdict"]
    print("First-position boundary via queue worker", result["passed"], flush=True)
    mem_spec = EVAL_DATA["memory_limit_case"]
    mem_problem = PROBLEMS[mem_spec["problem_id"]]
    result = grade({"mode": "run", "version": VERSION, "problem_id": mem_problem["id"],
                        "custom_cases": [mem_problem["public"][0]["input"]],
                        "source": source(mem_problem, mem_spec["body"])}, compiled)
    assert result["verdict"] == mem_spec["expected_verdict"], result["verdict"]
    if metrics is not None:
        metrics["malicious_cases"][mem_spec["label"]] = {
            "verdict": result["verdict"],
            "runtime_ms": result["runtime_ms"],
            "blocked": True,
        }
        metrics["malicious_total"] += 1
        metrics["malicious_blocked"] += 1
    print("Guest memory limit enforced", flush=True)


def _extract_json_out(argv):
    for idx, token in enumerate(argv):
        if token == "--json-out" and idx + 1 < len(argv):
            return argv[idx + 1]
    return os.environ.get("UC04_JSON_OUT")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp:
        compiled = str(Path(temp)/'python.cwasm')
        import judge
        subprocess.run([sys.executable,judge.__file__,'--compile',compiled],check=True)
        metrics = None
        if "--worker-only" not in sys.argv:
            metrics = evaluate(compiled)
        worker_smoke(compiled, metrics)
        if metrics is not None:
            metrics["accuracy_match_rate"] = round(
                metrics["accuracy_matched"] / max(1, metrics["accuracy_total"]), 4
            )
            metrics["malicious_block_rate"] = round(
                metrics["malicious_blocked"] / max(1, metrics["malicious_total"]), 4
            )
            runtimes = metrics.pop("runtimes_ms")
            metrics["avg_submit_runtime_ms"] = round(sum(runtimes) / max(1, len(runtimes)), 2)
            out_path = _extract_json_out(sys.argv[1:])
            if out_path:
                out_file = Path(out_path)
                out_file.parent.mkdir(parents=True, exist_ok=True)
                out_file.write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
                print("UC04_METRICS_JSON:" + json.dumps(metrics, ensure_ascii=False), flush=True)
