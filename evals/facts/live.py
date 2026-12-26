"""Does the fact checker prove wrong statements wrong, and leave right ones alone? With the real model.

    LLM_API_KEY=... LLM_MODEL=... DATABASE_URL=... python evals/facts/live.py

statements.json holds fictional interviews about languages, databases and tools. Every answer has two statements
that were labelled in advance. In ten interviews one of the two is false. In the four called rules_* both are true
in ordinary use but have a rare exception, which must not count against the candidate.

It needs the stored documentation, so it runs next to the app (see evals/README.md).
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

from evals.common import Privacy, agent_tools, arguments, interview, measure
from interview_core.answer_check import asks_about
from interview_core.assessment import grade_questions
from interview_core.config import CoreSettings
from interview_core.contracts import CallContext
from interview_core.fact_checking import check_facts
from interview_core.llm import LLMClient
from interview_core.telemetry import collect_events

INTERVIEWS = json.loads((Path(__file__).parent / "statements.json").read_text(encoding="utf-8"))
# Share of the false statements proven wrong. The rest stays without a verdict, which costs the candidate nothing.
PROVEN = 0.7
# Share of the true statements called wrong: this takes points from somebody who was right.
ACCUSED = 0.03


async def check(case, settings, deps) -> dict:
    answers = {f"q{n}": answer for n, answer in enumerate(case["answers"])}
    questions = [{"question_id": key, "text": answer["question"]} for key, answer in answers.items()]
    said = {key: " ".join(statement["text"] for statement in answer["statements"]) for key, answer in answers.items()}
    state = interview({**case, "duration_min": 30, "sections": [
        {"competency_id": "TOPIC", "time_budget_min": 30, "questions": questions}]}, said)
    started = time.time()
    with collect_events() as events:
        checks = await check_facts(state, grade_questions(state),
                                   CallContext(owner_id="eval", session_id="eval", run_id="r", operation_id="o"), settings, deps)
    if checks is None or (away := next((e for e in events if e.name == "check_facts" and e.error), None)):
        # The report simply has fewer facts then: that says nothing about the agent.
        raise RuntimeError(f"cut off: {away.error if checks is not None else 'nothing was settled'}")
    return {"statements": [{
        **statement, "checks": [{"verdict": c.verdict, "explanation": c.explanation, "quotes": [s.quote for s in c.sources]}
                                for c in checks if c.question_id == key and asks_about(c.claim, statement["text"], said[key])]}
        for key, answer in answers.items() for statement in answer["statements"]],
        "calls": sum(event.kind == "model_call" for event in events), "seconds": round(time.time() - started, 1)}


def report(results) -> bool:
    done = [r for r in results if "error" not in r]
    passed = len(done) == len(results)
    for true, verdict, limit in ((False, "incorrect", PROVEN), (True, "incorrect", ACCUSED), (False, "correct", 0)):
        rows = [(r["name"], s, any(c["verdict"] == verdict for c in s["checks"]))
                for r in done for s in r["statements"] if s["true"] is true]
        if not rows:
            continue
        share, wanted = mean(found for *_, found in rows), true is False and verdict == "incorrect"
        ok = share >= limit if wanted else share <= limit
        passed &= ok
        print(f"{len(rows)} {'true' if true else 'false'} statements: {share:.0%} called {verdict} "
              f"({'at least' if wanted else 'at most'} {limit:.0%}) {'ok' if ok else 'FAILED'}")
        for name, statement, found in rows:
            if found is not wanted:
                print(f"    {name}: {statement['text']}")
    if done:
        print(f"{mean(r['calls'] for r in done):.1f} model calls and {median(r['seconds'] for r in done)} s per interview")
    return passed


def main() -> int:
    args = arguments(__doc__, concurrency=2).parse_args()
    settings = CoreSettings.from_chat_env(timeout=120, max_requests=16)
    deps = SimpleNamespace(model=LLMClient(settings), privacy=Privacy(), code=None, **agent_tools())
    return 0 if report(measure(INTERVIEWS, args, lambda case: check(case, settings, deps))) else 1


if __name__ == "__main__":
    sys.exit(main())
