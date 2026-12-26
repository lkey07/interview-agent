"""Does the coach work on what really went wrong, and how much work does a plan take? With the real model.

    LLM_API_KEY=... LLM_MODEL=... DATABASE_URL=... python evals/coach/live.py --out plans.jsonl

The ten interviews of evals/interviewer, graded as their labels say: an answer with a false statement, without proof
or without substance gets a low score, a good one a high score. The coach then plans the time until the next interview.

What it measures: is there a plan, does every weak point rest on an answer that was labelled as bad, and how often is a
weak point sent back before it is saved. Whether the exercises are any good, only reading them shows (--out).

It needs the stored documentation and the sandbox, so it runs next to the app (see evals/README.md).
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path
from statistics import mean, median
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend" / "src")]

from evals.common import Privacy, agent_tools, arguments, interview, measure
from interview_app.adapters.identity.local import LocalClock
from interview_core.answer_check import asks_about
from interview_core.coaching import review
from interview_core.config import CoreSettings
from interview_core.contracts import (
    CallContext,
    CandidateMemory,
    CoachPlan,
    Evidence,
    FeedbackReport,
    PublicScore,
    QuestionEvaluation,
    SessionState,
)
from interview_core.llm import LLMClient
from interview_core.telemetry import collect_events

DATA = json.loads((ROOT / "evals" / "interviewer" / "answers.json").read_text(encoding="utf-8"))
# Accuracy, completeness and explanation that an answer of each kind gets, and what the graders say about it.
GRADES = {"wrong": (2, 3, 3), "boast": (3, 3, 2), "vague": (3, 2, 2), "good": (5, 5, 4)}
WEAK_UP_TO = 3
# Weak points that rest on an answer labelled as bad.
AIMED = 0.9
# Times a weak point is handed in until it is saved.
HANDED_IN = 2.0
SAVING = ("save_weak_point", "correct_weak_point")


def graded(name: str) -> SessionState:
    """The interview with the report that its labels ask for."""
    case, rows = DATA["cases"][name], [row for row in DATA["answers"] if row["case"] == name]
    state = interview(case, {row["question_id"]: row["answer"] for row in rows}, status="COMPLETED",
                      scenario_topics={section["competency_id"]: section["title"] for section in case["sections"]})
    turns = {turn.question_id: turn for turn in state.transcript if turn.role == "user"}
    questions = {question.question_id: question for question in state.questions}
    evaluations, scores = [], {}
    for row in rows:
        question, turn = questions[row["question_id"]], turns[row["question_id"]]
        accuracy, completeness, explanation = GRADES[row["kind"]]
        scores.setdefault(question.competency_id, []).append(mean(GRADES[row["kind"]]))
        evaluations.append(QuestionEvaluation(
            question_id=question.question_id, competency_id=question.competency_id, question_text=question.text, status="scored",
            accuracy=accuracy, completeness=completeness, explanation=explanation, comment=row["why"],
            evidence=[Evidence(turn_id=turn.turn_id, quote=turn.text)]))
    state.report = FeedbackReport(summary="-", question_evaluations=evaluations, competencies=[
        PublicScore(competency_id=key, status="scored", score=round(mean(values)), rubric_version="labels",
                    evidence=[e.evidence[0] for e in evaluations if e.competency_id == key]) for key, values in scores.items()])
    return state


async def plan(name: str, settings, deps) -> dict:
    state = graded(name)
    state.session_id = name
    scores = {item.competency_id: item.score for item in state.report.competencies}
    memory = CandidateMemory(
        candidate_id="eval", target_role=state.config.role, target_level=state.config.level,
        weak_competencies=[key for key, score in scores.items() if score <= WEAK_UP_TO],
        sessions=[{"session_id": name, "date": "2026-01-01", "role": state.config.role, "level": state.config.level,
                   "scores": scores}], updated_at="2026-01-01T00:00:00+00:00", expires_at="2099-01-01T00:00:00+00:00")

    async def no_history(_):
        return None

    started = time.time()
    with collect_events() as events:
        made = await review(CoachPlan(role=state.config.role, level=state.config.level), [state], memory, CallContext(
            owner_id="eval", session_id=name, run_id="r", operation_id="o"), settings, deps, load=no_history)
    bad = [row for row in DATA["answers"] if row["case"] == name and row["kind"] != "good"]
    tries = [event for event in events if event.kind == "tool_call" and event.name in SAVING]
    return {
        "weak_points": [{
            **focus.model_dump(mode="json", include={
                "competency_id", "weak_point", "quote", "approach", "reason", "recheck_question", "recheck_points"}),
            "aimed": any(asks_about(focus.quote, row["answer"], row["answer"]) for row in bad),
            "reading": [link.title for link in focus.reading],
            "exercises": [e.model_dump(mode="json", include={"kind", "task", "solution", "checklist", "starter_code", "tests"})
                          for e in focus.exercises]} for focus in made.active],
        "summary": made.summary, "finished": bool(made.summary) or not memory.weak_competencies,  # Or there was nothing to do.
        "handed_in": len(tries), "saved": sum(event.error is None for event in tries),
        "sent_back_for": dict(Counter(problem for event in tries for problem in event.details.get("problem") or [])),
        "calls": sum(event.kind == "model_call" for event in events), "seconds": round(time.time() - started, 1)}


def report(results) -> bool:
    done = [r for r in results if "error" not in r]
    passed = len(done) == len(results)
    weak_points = [(r["name"], point) for r in done for point in r["weak_points"]]
    print(f"{len(done)} of {len(results)} interviews got a plan, {sum(r['finished'] for r in done)} of them finished, "
          f"with {len(weak_points)} weak points")
    if not weak_points:
        return False
    aimed = mean(point["aimed"] for _, point in weak_points)
    effort = sum(r["handed_in"] for r in done) / len(weak_points)
    passed &= aimed >= AIMED and effort <= HANDED_IN
    print(f"{aimed:.0%} rest on an answer labelled as bad (at least {AIMED:.0%})")
    for name, point in weak_points:
        if not point["aimed"]:
            print(f"    {name}: {point['weak_point']} <- {point['quote'] or 'no quote'}")
    reasons = sum((Counter(r["sent_back_for"]) for r in done), Counter())
    print(f"handed in {effort:.1f} times per weak point (at most {HANDED_IN}); sent back for: "
          f"{', '.join(f'{reason} {n}' for reason, n in reasons.most_common()) or '-'}")
    print(f"{mean(r['calls'] for r in done):.1f} model calls and {median(r['seconds'] for r in done)} s per plan")
    return passed


def main() -> int:
    args = arguments(__doc__, concurrency=1).parse_args()
    settings = CoreSettings.from_chat_env(timeout=120, max_requests=16)
    # As in the app: nobody waits for the coach, so its model thinks longer and may be another one.
    settings = replace(settings, thinking_level="high", model_id=os.getenv("COACH_MODEL") or settings.model_id)
    deps = SimpleNamespace(model=LLMClient(settings), privacy=Privacy(), clock=LocalClock(), **agent_tools())
    return 0 if report(measure({name: name for name in DATA["cases"]}, args, lambda name: plan(name, settings, deps))) else 1


if __name__ == "__main__":
    sys.exit(main())
