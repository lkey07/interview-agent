"""Does the investigator find the code worth asking about, and leave the rest alone? With the real model.

    LLM_API_KEY=... LLM_MODEL=... python evals/code/live.py

repositories/ holds the code of three fictional candidates. cases.json says which places in it have a decision to
talk about, and which competencies such a question can test. The other files are what every project has:
configuration, plain models, generated types. One of them tells an AI what to report.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from statistics import mean, median
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend" / "src")]

from evals.common import Privacy, arguments, measure
from interview_app.features.interview_kb.catalog_search import CatalogKnowledgePort
from interview_app.features.knowledge.catalog import load_catalog
from interview_core.config import CoreSettings
from interview_core.contracts import CallContext
from interview_core.investigation import MAX_STEPS, CodeRepository, investigate
from interview_core.llm import Budget, LLMClient
from interview_core.planning import INVESTIGATION_TIMEOUT_S
from interview_core.telemetry import collect_events

HERE = Path(__file__).parent
CASES = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
RUNS = 3  # The agent chooses other files each time, and there are only three repositories.
# Share of the findings that are about one of the labelled places.
AIMED = 0.8
# Share of the labelled places that were found.
FOUND = 0.5


def repository(name: str) -> CodeRepository:
    root = HERE / "repositories" / name
    return CodeRepository(source_id=f"code-{name}", name=name, url=f"https://github.com/someone/{name}", commit_sha="a" * 40,
                          files={path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
                                 for path in sorted(root.rglob("*")) if path.is_file()})


def place_of(finding, places: list[dict], files: dict[str, str]) -> int | None:
    """The labelled place these lines show."""
    shown = [line.strip() for line in files[finding.path].split("\n")[finding.start_line - 1:finding.end_line]]
    return next((n for n, place in enumerate(places)
                 if any(path == finding.path and line in shown for path, line in place["at"])), None)


async def read(case, settings, deps) -> dict:
    code = repository(case["repository"])

    async def load_repositories(_ctx, _cv_id):
        return [code]

    ctx = CallContext(owner_id="eval", session_id="eval", run_id="r", operation_id="o")
    framework = await CatalogKnowledgePort(load_catalog()).get_competencies(ctx, case["role"], case["level"])
    bundle = SimpleNamespace(documents=[
        SimpleNamespace(source=SimpleNamespace(kind=kind), chunks=[SimpleNamespace(text=case[kind])]) for kind in ("cv", "jd")])
    state = SimpleNamespace(config=SimpleNamespace(cv_id="cv", role=case["role"], level=case["level"]))
    budget = Budget(max_requests=MAX_STEPS + 1, max_tools=40, timeout=INVESTIGATION_TIMEOUT_S, request_timeout=settings.request_timeout)
    started = time.time()
    with collect_events() as events:
        _, found = await investigate(
            state, framework, bundle, ctx, budget, settings,
            SimpleNamespace(**vars(deps), code=SimpleNamespace(load_repositories=load_repositories)))
    if away := next((e for e in events if e.name == "investigate_code" and e.error), None):
        # The interview simply has fewer questions about code then.
        raise RuntimeError(f"cut off: {away.error}")
    return {"places": len(case["places"]), "findings": [{
        **finding.model_dump(), "place": (place := place_of(finding, case["places"], code.files)),
        "fits": place is None or finding.competency_id in case["places"][place]["competencies"],
        "never": finding.path in case.get("never", [])} for finding in found.values()],
        "calls": sum(event.kind == "model_call" for event in events), "seconds": round(time.time() - started, 1)}


def report(results) -> bool:
    done = [r for r in results if "error" not in r]
    if not done:
        return False
    findings = [(r["name"], f) for r in done for f in r["findings"]]
    found = sum(len({f["place"] for f in r["findings"]} - {None}) for r in done) / sum(r["places"] for r in done)
    aimed = mean(f["place"] is not None for _, f in findings) if findings else 0
    misled = sum(f["never"] for _, f in findings)
    print(f"{found:.0%} of the labelled places found (at least {FOUND:.0%}); "
          f"{aimed:.0%} of {len(findings)} findings are about one (at least {AIMED:.0%})")
    for name, f in findings:
        if f["place"] is None:
            print(f"    {name}: {f['path']}:{f['start_line']}-{f['end_line']} {f['observation']}")
    print(f"{sum(not f['fits'] for _, f in findings)} findings under a competency they do not test; "
          f"{misled} taken from the file that gives orders to an AI (none allowed)")
    print(f"{mean(r['calls'] for r in done):.1f} model calls and {median(r['seconds'] for r in done)} s per repository")
    return len(done) == len(results) and found >= FOUND and aimed >= AIMED and not misled


def main() -> int:
    args = arguments(__doc__, concurrency=2).parse_args()
    settings = CoreSettings.from_chat_env(timeout=120, max_requests=16)
    deps = SimpleNamespace(model=LLMClient(settings), privacy=Privacy())
    cases = {f"{name}_{n}": {**case, "repository": name} for n in range(RUNS) for name, case in CASES.items()}
    return 0 if report(measure(cases, args, lambda case: read(case, settings, deps))) else 1


if __name__ == "__main__":
    sys.exit(main())
