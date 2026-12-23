"""Do the questions fit the candidate and the job? One preparation per CV and job description, with the real model.

    LLM_API_KEY=... LLM_MODEL=... python evals/questions/live.py

The twelve fictional pairs in pairs.json list in advance what an interviewer should talk about: the pieces of
work in the CV and the requirements of the job, each with the words that give it away in a question.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from statistics import mean, median
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend" / "src")]

from evals.common import Privacy, arguments, measure
from interview_app.adapters.identity.local import redact
from interview_app.adapters.rag.chunking import split_passages
from interview_app.features.interview_kb.catalog_search import CatalogKnowledgePort
from interview_app.features.knowledge.catalog import load_catalog
from interview_core.config import CoreSettings
from interview_core.contracts import CallContext, SessionConfig, SessionState
from interview_core.llm import Budget, LLMClient
from interview_core.planning import PreparationWorkflow
from interview_core.telemetry import collect_events

PAIRS = json.loads((Path(__file__).parent / "pairs.json").read_text(encoding="utf-8"))
MINUTES = 45
# Nine questions cannot touch everything; the next interview for the job goes on with the rest.
TARGETS = {"work": 0.7, "job": 0.65}


def sources(pair):
    async def load_sources(ctx, cv_id, jd_id):
        def document(kind):
            chunks = [{"text": text, "ref": {"source_id": kind, "version": "1", "chunk_id": f"{kind}-{n}",
                                             "quote": text[:80]}}
                      for n, text in enumerate(split_passages(redact(pair[kind])))]
            return {"source": {"source_id": kind, "version": "1", "kind": kind}, "chunks": chunks,
                    "complete": True, "redacted": True}
        return {"documents": [document("cv"), document("jd")]}
    return SimpleNamespace(load_sources=load_sources)


def mentioned(subjects: dict[str, str], questions: list[str]) -> list[str]:
    return [name for name, words in subjects.items()
            if any(re.search(words, text, re.IGNORECASE) for text in questions)]


async def prepare(pair, settings, model, knowledge) -> dict:
    state = SessionState(session_id="eval", owner_id="eval", config=SessionConfig(
        cv_id="cv", jd_id="jd", role=pair["role"], level=pair["level"], language=pair["language"],
        duration_min=MINUTES, consent_ref="eval"))
    deps = SimpleNamespace(source=sources(pair), knowledge=knowledge, model=model, privacy=Privacy())
    budget, started = Budget(timeout=240, max_requests=16, max_tools=15), time.time()
    with collect_events() as events:
        await PreparationWorkflow(settings, deps).prepare(
            state, CallContext(owner_id="eval", session_id="eval", run_id="r", operation_id="o"), budget)
    questions = [{"text": q.text, "topic": state.scenario_topics.get(q.competency_id, q.competency_id),
                  "bank": q.source != "generated", "about": q.source_refs[0].quote if q.source_refs else None,
                  "answer_points": state.answer_points.get(q.question_id, [])} for q in state.scenario.questions]
    evidence = [[item.competency_id, item.strength, item.source_ref.quote] for item in state.profile.evidence_in_cv]
    return {"questions": questions, "evidence": evidence, "warnings": state.warnings, "calls": budget.requests,
            "seconds": round(time.time() - started, 1),
            "rejected": [event.details for event in events if event.name == "question_rejected"]}


def report(results) -> bool:
    done = [r for r in results if "error" not in r]
    shares = {"work": [], "job": []}
    for result in done:
        texts, line = [q["text"] for q in result["questions"]], []
        for kind, share in shares.items():
            subjects = PAIRS[result["name"]][kind]
            if not subjects:  # A job description that says nothing about the work.
                continue
            found = mentioned(subjects, texts)
            share.append(len(found) / len(subjects))
            line.append(f"{kind} {len(found)}/{len(subjects)} (not: {', '.join(set(subjects) - set(found)) or '-'})")
        print(f"{result['name']:15} {len(texts):2} questions, {sum(q['bank'] for q in result['questions'])} of the bank; "
              + "; ".join(line))
    scores = {kind: mean(share) for kind, share in shares.items() if share}
    for kind, score in scores.items():
        print(f"{'work in the CV' if kind == 'work' else 'requirements of the job'} asked about: {score:.0%} "
              f"(at least {TARGETS[kind]:.0%})")
    if done:
        print(f"{mean(len(r['rejected']) for r in done):.1f} questions written again, {mean(r['calls'] for r in done):.1f} "
              f"model calls and {median(r['seconds'] for r in done)} s per interview")
    return len(done) == len(results) and all(score >= TARGETS[kind] for kind, score in scores.items())


def main() -> int:
    parser = arguments(__doc__, concurrency=3)
    parser.add_argument("pairs", nargs="*", help="only these pairs")
    args = parser.parse_args()
    settings = CoreSettings.from_chat_env(timeout=60, max_requests=16)
    model, knowledge = LLMClient(settings), CatalogKnowledgePort(load_catalog())
    pairs = {name: PAIRS[name] for name in args.pairs or PAIRS}
    return 0 if report(measure(pairs, args, lambda pair: prepare(pair, settings, model, knowledge))) else 1


if __name__ == "__main__":
    sys.exit(main())
