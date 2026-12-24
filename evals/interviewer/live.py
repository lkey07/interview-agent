"""Does the interviewer challenge wrong and unproven answers? One turn per labelled answer, with the real model.

    LLM_API_KEY=... LLM_MODEL=... python evals/interviewer/live.py

The answers in answers.json belong to ten fictional interviews and were labelled in advance:
wrong (one false statement, said with confidence), boast (a result without how it was measured),
vague (nothing concrete) and good. The first three should get a follow-up, the last should not.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from statistics import mean, median
from types import SimpleNamespace

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
for _path in (ROOT_DIR / "backend" / "src", ROOT_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from interview_app.adapters.identity.local import LocalClock, redact
from interview_core.answer_check import asks_about
from interview_core.config import CoreSettings
from interview_core.context import FullHistoryContext
from interview_core.contracts import (
    CallContext,
    Scenario,
    SessionConfig,
    SessionState,
    Turn,
)
from interview_core.errors import MODEL_AWAY
from interview_core.interviewing import InterviewWorkflow
from interview_core.llm import Budget, LLMClient
from interview_core.telemetry import MemoryTraceSink

DATA = json.loads((Path(__file__).parent / "answers.json").read_text(encoding="utf-8"))
# Share of answers that get a follow-up: at least this much, or for good answers at most this much. The sets are
# small (7 vague and 14 good answers), so the limits leave room for a few answers going the other way.
LIMITS = {"wrong": 0.8, "boast": 0.6, "vague": 0.7, "good": 0.3}
# Share of the follow-ups to wrong answers that ask about the wrong words.
ON_THE_POINT = 0.8
SECONDS_PER_QUESTION = 200


class Privacy:
    async def redact_text(self, text):
        return redact(text)


def state_for(row) -> SessionState:
    """The interview as it stands when this question has just been asked."""
    case = DATA["cases"][row["case"]]
    basics = {key: case[key] for key in ("role", "level", "duration_min")}
    sections = [{**section, "questions": [
        {**question, "competency_id": section["competency_id"], "source": question["question_id"]}
        for question in section["questions"]]} for section in case["sections"]]
    scenario = Scenario(**basics, sections=sections)
    index = [q.question_id for q in scenario.questions].index(row["question_id"])
    text = scenario.questions[index].text
    # With what was said before: an interviewer reads one answer on its own far better than the ninth in a row.
    said = {a["question_id"]: a["answer"] for a in DATA["answers"] if a["case"] == row["case"]}
    history = []
    for question in scenario.questions[:index]:
        if question.question_id in said:
            turn = {"question_id": question.question_id}
            history += [Turn(turn_id=f"q{len(history)}", role="assistant", text=question.text, **turn),
                        Turn(turn_id=f"a{len(history)}", role="user", text=said[question.question_id], **turn)]
    return SessionState(
        session_id="eval", owner_id="eval", status="ACTIVE", scenario=scenario, question_index=index,
        config=SessionConfig(cv_id="cv", jd_id="jd", language=case["language"], consent_ref="eval", **basics),
        pending_question=text, elapsed_seconds=index * SECONDS_PER_QUESTION, active_since=time.time(),
        section_started_seconds=index * SECONDS_PER_QUESTION,
        transcript=[*history, Turn(turn_id="q", role="assistant", question_id=row["question_id"], text=text)])


async def one_turn(row, settings, model) -> dict:
    state = state_for(row)
    trace = MemoryTraceSink()
    deps = SimpleNamespace(model=model, privacy=Privacy(), clock=LocalClock(), context=FullHistoryContext(),
                           trace=trace, search=None, knowledge=None, memory=None, prompt_guard=None)
    budget, started = Budget(timeout=55, max_requests=10), time.time()
    await InterviewWorkflow(settings, deps).answer(
        state, row["answer"], CallContext(owner_id="eval", session_id="eval", run_id="r", operation_id="o", turn_id="a"),
        budget, user_turn=Turn(turn_id="a", role="user", question_id=row["question_id"], text=row["answer"]))
    if away := next((event for event in trace.events if event.error in MODEL_AWAY), None):
        # The interview went on without the model: that says nothing about the interviewer.
        raise RuntimeError(f"{away.name}: {away.error}")
    decision = state.last_decision
    return {"case": row["case"], "question_id": row["question_id"], "kind": row["kind"], "action": decision.action,
            "asked": decision.utterance if decision.action == "follow_up" else None, "about": row["quote"],
            "on_the_point": asks_about(decision.referenced_answer_span, row["quote"], row["answer"]),
            "dropped": sum(change.kind == "drop" for change in state.plan_changes),
            "calls": budget.requests, "seconds": round(time.time() - started, 1)}


async def run(rows, concurrency) -> list[dict]:
    settings = CoreSettings.from_chat_env(timeout=55, max_requests=10)
    model, slots = LLMClient(settings), asyncio.Semaphore(concurrency)

    async def attempt(row):
        async with slots:
            for wait in (5, 15, 0):
                try:
                    return await one_turn(row, settings, model)
                except Exception as exc:  # quota or overload; reported below when it persists
                    error = repr(exc)[:200]
                    await asyncio.sleep(wait)
            return {"case": row["case"], "question_id": row["question_id"], "kind": row["kind"], "error": error}

    return await asyncio.gather(*(attempt(row) for row in rows))


def report(results) -> bool:
    done = [r for r in results if "error" not in r]
    failed = len(results) - len(done)
    passed = failed == 0
    for kind, limit in LIMITS.items():
        rows = [r for r in done if r["kind"] == kind]
        if not rows:
            continue
        share = mean(r["action"] == "follow_up" for r in rows)
        ok = share <= limit if kind == "good" else share >= limit
        passed &= ok
        print(f"{kind:6} {len(rows):3} answers, {share:4.0%} followed up "
              f"({'at most' if kind == 'good' else 'at least'} {limit:.0%}) {'ok' if ok else 'FAILED'}")
    wrong = [r["on_the_point"] for r in done if r["kind"] == "wrong" and r["action"] == "follow_up"]
    if wrong:
        passed &= mean(wrong) >= ON_THE_POINT
        print(f"{mean(wrong):.0%} of the follow-ups to wrong answers ask about the wrong words "
              f"(at least {ON_THE_POINT:.0%})")
    if done:
        print(f"{failed} turns failed; {mean(r['calls'] for r in done):.2f} model calls besides the answer check and "
              f"{median(r['seconds'] for r in done)} s per turn; {sum(r['dropped'] for r in done)} questions dropped")
    return passed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--shard", default="0/1", help="n/of: only every of-th answer, to share the set between keys")
    parser.add_argument("--kind", choices=LIMITS, help="only answers of this kind")
    parser.add_argument("--out", type=Path, help="write one JSON line per answer")
    args = parser.parse_args()
    n, of = map(int, args.shard.split("/"))
    rows = [row for row in DATA["answers"] if args.kind in (None, row["kind"])]
    results = asyncio.run(run(rows[n::of], args.concurrency))
    if args.out:
        args.out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results), encoding="utf-8")
    return 0 if report(results) else 1


if __name__ == "__main__":
    sys.exit(main())
