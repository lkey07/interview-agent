"""Do the grades say how good an answer was? The council grades fictional interviews, with the real model.

    LLM_API_KEY=... LLM_MODEL=... python evals/grading/live.py

- answers: 45 single answers that two people scored from 1 to 5 without seeing each other's scores (answers.json).
  How far is the council from them?
- interviews: the ten interviews of evals/interviewer, each graded as a whole. Does an answer with a false
  statement lose points for accuracy, and does a good answer keep them?

Everything is graded the way the app does it, with the quick check that the interviewer gives every answer; only
the fact checker, which searches the stored documentation, stays out.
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
from interview_app.main import build_grader
from interview_core.answer_check import doubtful_words, keep_doubts
from interview_core.assessment import AssessmentService
from interview_core.config import CoreSettings
from interview_core.contracts import CallContext
from interview_core.llm import Budget, LLMClient
from interview_core.telemetry import collect_events

SCORED = json.loads((Path(__file__).parent / "answers.json").read_text(encoding="utf-8"))
LABELLED = json.loads((ROOT / "evals" / "interviewer" / "answers.json").read_text(encoding="utf-8"))
# Points off on average. The two people differed by one point on 2 of the 45 answers.
MAX_OFF = 0.3
# The rubric allows an answer with an error at most 3 for accuracy.
ACCURACY = {"wrong": (range(1, 4), 0.8), "good": (range(4, 6), 0.8)}


def items(chosen) -> dict:
    """Name of the interview -> the interview and its answers."""
    found = {}
    if chosen != "interviews":
        for row in SCORED["answers"]:
            question = {"question_id": row["question_id"], "text": row["question"]}
            section = {"competency_id": row["competency_id"], "time_budget_min": 10, "questions": [question]}
            found[row["id"]] = ({"role": SCORED["role"], "level": SCORED["level"], "language": "vi", "duration_min": 10,
                                 "sections": [section]}, {row["question_id"]: row["answer"]})
    if chosen != "answers":
        for name, case in LABELLED["cases"].items():
            found[name] = (case, {row["question_id"]: row["answer"] for row in LABELLED["answers"] if row["case"] == name})
    return found


async def grade(item, service) -> dict:
    state = interview(*item, status="FINISHING", grading_operation_id="eval")
    asked = {turn.question_id: turn.text for turn in state.transcript if turn.role == "assistant"}
    said = [turn for turn in state.transcript if turn.role == "user"]
    started = time.time()
    with collect_events() as events:
        planned = [question.question_id for question in state.questions]
        for turn in said:
            state.question_index, state.pending_question = planned.index(turn.question_id), asked[turn.question_id]
            keep_doubts(state, turn, await doubtful_words(state, turn.text, service.settings, service.d))
        if away := next((event for event in events if event.name == "check_answer" and event.error), None):
            raise RuntimeError(f"an answer was not checked: {away.error}")
        await service.finish(state, CallContext(owner_id="eval", session_id="eval", run_id="r", operation_id="o"),
                             Budget(timeout=240))
    graders = state.report.council.graders if state.report and state.report.council else []
    if not graders or any(grader.status != "ok" for grader in graders):
        raise RuntimeError(f"not every grader answered: {[grader.error_code for grader in graders]}")
    return {"score": state.report.competencies[0].score, "answers": {
                q.question_id: {"accuracy": q.accuracy, "completeness": q.completeness, "explanation": q.explanation,
                                "comment": q.comment} for q in state.report.question_evaluations if q.status == "scored"},
            "doubts": [doubt.model_dump(include={"question_id", "words", "truth"}) for doubt in state.doubts],
            "graders": len(graders), "calls": sum(event.kind == "model_call" for event in events),
            "seconds": round(time.time() - started, 1)}


def report(results) -> bool:
    done = {r["name"]: r for r in results if "error" not in r}
    passed = len(done) == len(results)
    if off := {row["id"]: done[row["id"]]["score"] - row["score"] for row in SCORED["answers"] if row["id"] in done}:
        average = mean(map(abs, off.values()))
        passed &= average <= MAX_OFF
        print(f"{len(off)} answers: {average:.2f} points off on average (at most {MAX_OFF}), bias "
              f"{mean(off.values()):+.2f}, {mean(abs(points) <= 1 for points in off.values()):.0%} within one point; "
              f"off: {', '.join(f'{name} {points:+}' for name, points in off.items() if points) or 'none'}")
    for kind, (accepted, limit) in ACCURACY.items():
        given = {f"{row['case']} {row['question_id']}": done[row["case"]]["answers"][row["question_id"]]["accuracy"]
                 for row in LABELLED["answers"] if row["kind"] == kind and row["case"] in done}
        if given:
            share = mean(accuracy in accepted for accuracy in given.values())
            passed &= share >= limit
            print(f"{len(given)} {kind} answers: {share:.0%} get {accepted[0]} to {accepted[-1]} for accuracy "
                  f"(at least {limit:.0%}); not: "
                  f"{', '.join(f'{name} {accuracy}' for name, accuracy in given.items() if accuracy not in accepted) or '-'}")
    if done:
        print(f"{mean(r['calls'] for r in done.values()):.1f} model calls and {median(r['seconds'] for r in done.values())} s "
              f"per interview; the third grader was needed for {mean(r['graders'] > 2 for r in done.values()):.0%}")
    return passed


def main() -> int:
    parser = arguments(__doc__, concurrency=2)
    parser.add_argument("--only", choices=("answers", "interviews"))
    args = parser.parse_args()
    settings = CoreSettings.from_chat_env(timeout=150, max_requests=16)
    model = LLMClient(settings)
    service = AssessmentService(settings, SimpleNamespace(
        model=model, grader=build_grader(model, settings), privacy=Privacy()))
    return 0 if report(measure(items(args.only), args, lambda item: grade(item, service))) else 1


if __name__ == "__main__":
    sys.exit(main())
