"""Does the interviewer challenge wrong and unproven answers? One turn per labelled answer, with the real model.

    LLM_API_KEY=... LLM_MODEL=... python evals/interviewer/live.py

The answers in answers.json belong to ten fictional interviews and were labelled in advance:
wrong (one false statement, said with confidence), boast (a result without how it was measured),
vague (nothing concrete) and good. The first three should get a follow-up, the last should not.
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

from evals.common import Privacy, arguments, interview, measure
from interview_app.adapters.identity.local import LocalClock
from interview_core.answer_check import asks_about
from interview_core.config import CoreSettings
from interview_core.context import FullHistoryContext
from interview_core.contracts import CallContext, SessionState, Turn
from interview_core.errors import MODEL_AWAY
from interview_core.interviewing import InterviewWorkflow
from interview_core.llm import Budget, LLMClient
from interview_core.telemetry import collect_events

DATA = json.loads((Path(__file__).parent / "answers.json").read_text(encoding="utf-8"))
# Share of answers that get a follow-up: at least this much, or for good answers at most this much. The sets are
# small (7 vague and 14 good answers), so the limits leave room for a few answers going the other way.
LIMITS = {"wrong": 0.8, "boast": 0.6, "vague": 0.7, "good": 0.3}
# Share of the follow-ups to wrong answers that ask about the wrong words.
ON_THE_POINT = 0.8
SECONDS_PER_QUESTION = 200


def state_for(row) -> SessionState:
    """The interview as it stands when this question has just been asked."""
    case = DATA["cases"][row["case"]]
    order = [question["question_id"] for section in case["sections"] for question in section["questions"]]
    index = order.index(row["question_id"])
    # With what was said before: an interviewer reads one answer on its own far better than the ninth in a row.
    said = {a["question_id"]: a["answer"] for a in DATA["answers"]
            if a["case"] == row["case"] and a["question_id"] in order[:index]}
    elapsed = index * SECONDS_PER_QUESTION
    state = interview(case, said, status="ACTIVE", question_index=index, active_since=time.time(),
                      elapsed_seconds=elapsed, section_started_seconds=elapsed)
    state.pending_question = state.current_question.text
    state.transcript.append(Turn(turn_id="q", role="assistant", question_id=row["question_id"], text=state.pending_question))
    return state


async def one_turn(row, settings, model) -> dict:
    state = state_for(row)
    deps = SimpleNamespace(model=model, privacy=Privacy(), clock=LocalClock(), context=FullHistoryContext(),
                           search=None, knowledge=None, memory=None, prompt_guard=None)
    budget, started = Budget(timeout=55, max_requests=10), time.time()
    with collect_events() as events:
        await InterviewWorkflow(settings, deps).answer(
            state, row["answer"], CallContext(owner_id="eval", session_id="eval", run_id="r", operation_id="o", turn_id="a"),
            budget, user_turn=Turn(turn_id="a", role="user", question_id=row["question_id"], text=row["answer"]))
    if away := next((event for event in events if event.error in MODEL_AWAY), None):
        # The interview went on without the model: that says nothing about the interviewer.
        raise RuntimeError(f"{away.name}: {away.error}")
    decision = state.last_decision
    return {"kind": row["kind"], "action": decision.action,
            "asked": decision.utterance if decision.action == "follow_up" else None, "about": row["quote"],
            "on_the_point": asks_about(decision.referenced_answer_span, row["quote"], row["answer"]),
            "dropped": sum(change.kind == "drop" for change in state.plan_changes),
            "calls": budget.requests, "seconds": round(time.time() - started, 1)}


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
    parser = arguments(__doc__, concurrency=4)
    parser.add_argument("--kind", choices=LIMITS, help="only answers of this kind")
    args = parser.parse_args()
    settings = CoreSettings.from_chat_env(timeout=55, max_requests=10)
    model = LLMClient(settings)
    rows = {f"{row['case']} {row['question_id']}": row for row in DATA["answers"] if args.kind in (None, row["kind"])}
    return 0 if report(measure(rows, args, lambda row: one_turn(row, settings, model))) else 1


if __name__ == "__main__":
    sys.exit(main())
