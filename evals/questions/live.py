"""Do the questions fit the candidate and the job? One preparation per CV and job description, with the real model.

    LLM_API_KEY=... LLM_MODEL=... INTERVIEW_QUESTION_CATALOG_DIR=... python evals/questions/live.py

The twelve fictional pairs in pairs.json list in advance what an interviewer should talk about: the pieces of
work in the CV and the requirements of the job, each with the words that give it away in a question.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from pathlib import Path
from statistics import mean, median
from types import SimpleNamespace

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
for _path in (ROOT_DIR / "backend" / "src", ROOT_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from interview_app.adapters.identity.local import redact
from interview_app.adapters.rag.chunking import split_passages
from interview_app.features.interview_kb.catalog_search import CatalogKnowledgePort
from interview_app.features.knowledge.catalog import load_catalog
from interview_core.config import CoreSettings
from interview_core.contracts import CallContext, SessionConfig, SessionState
from interview_core.llm import Budget, LLMClient
from interview_core.planning import PreparationWorkflow
from interview_core.telemetry import MemoryTraceSink

PAIRS = json.loads((Path(__file__).parent / "pairs.json").read_text(encoding="utf-8"))
MINUTES = 45
# Nine questions cannot touch everything; the next interview for the job goes on with the rest.
TARGETS = {"work": 0.7, "job": 0.65}


class Privacy:
    async def redact_text(self, text):
        return redact(text)


def sources(pair):
    async def load_sources(ctx, cv_id, jd_id):
        def document(kind):
            chunks = [{"text": text, "ref": {"source_id": kind, "version": "1", "chunk_id": f"{kind}-{n}",
                                             "quote": text[:80]}}
                      for n, text in enumerate(split_passages(redact(pair[kind])))]
            return {"source": {"source_id": kind, "version": "1", "kind": kind}, "chunks": chunks,
                    "complete": True, "redacted": True}
        return {"status": "ready", "documents": [document("cv"), document("jd")]}
    return SimpleNamespace(load_sources=load_sources)


def mentioned(subjects: dict[str, str], questions: list[str]) -> list[str]:
    return [name for name, words in subjects.items()
            if any(re.search(words, text, re.IGNORECASE) for text in questions)]


async def prepare(key, settings, model, knowledge) -> dict:
    pair, trace = PAIRS[key], MemoryTraceSink()
    state = SessionState(session_id=key, owner_id="eval", config=SessionConfig(
        cv_id="cv", jd_id="jd", role=pair["role"], level=pair["level"], language=pair["language"],
        duration_min=MINUTES, consent_ref="eval"))
    deps = SimpleNamespace(source=sources(pair), knowledge=knowledge, model=model, privacy=Privacy(), trace=trace)
    budget, started = Budget(timeout=240, max_requests=16, max_tools=15), time.time()
    await PreparationWorkflow(settings, deps).prepare(
        state, CallContext(owner_id="eval", session_id=key, run_id="r", operation_id="o"), budget)
    questions = [{"text": q.text, "topic": state.scenario_topics.get(q.competency_id, q.competency_id),
                  "bank": q.source != "generated", "about": q.source_refs[0].quote if q.source_refs else None,
                  "answer_points": state.answer_points.get(q.question_id, [])} for q in state.scenario.questions]
    evidence = [[item.competency_id, item.strength, item.source_ref.quote] for item in state.profile.evidence_in_cv]
    return {"pair": key, "questions": questions, "evidence": evidence, "warnings": state.warnings, "calls": budget.requests,
            "seconds": round(time.time() - started, 1),
            "rejected": [event.details for event in trace.events if event.name == "question_rejected"]}


async def run(keys, concurrency) -> list[dict]:
    settings = CoreSettings.from_chat_env(timeout=60, max_requests=16)
    model, slots, knowledge = LLMClient(settings), asyncio.Semaphore(concurrency), CatalogKnowledgePort(load_catalog())

    async def attempt(key):
        async with slots:
            for wait in (5, 15, 0):
                try:
                    return await prepare(key, settings, model, knowledge)
                except Exception as exc:  # quota or overload; reported below when it persists
                    error = repr(exc)[:300]
                    await asyncio.sleep(wait)
            return {"pair": key, "error": error}

    return await asyncio.gather(*(attempt(key) for key in keys))


def report(results) -> bool:
    done = [r for r in results if "error" not in r]
    shares = {"work": [], "job": []}
    for result in done:
        texts, line = [q["text"] for q in result["questions"]], []
        for kind, share in shares.items():
            subjects = PAIRS[result["pair"]][kind]
            if not subjects:  # A job description that says nothing about the work.
                continue
            found = mentioned(subjects, texts)
            share.append(len(found) / len(subjects))
            line.append(f"{kind} {len(found)}/{len(subjects)} (not: {', '.join(set(subjects) - set(found)) or '-'})")
        print(f"{result['pair']:15} {len(texts):2} questions, {sum(q['bank'] for q in result['questions'])} of the bank; "
              + "; ".join(line))
    for result in results:
        if "error" in result:
            print(f"{result['pair']:15} FAILED {result['error']}")
    scores = {kind: mean(share) for kind, share in shares.items() if share}
    for kind, score in scores.items():
        print(f"{'work in the CV' if kind == 'work' else 'requirements of the job'} asked about: {score:.0%} "
              f"(at least {TARGETS[kind]:.0%})")
    if done:
        print(f"{mean(len(r['rejected']) for r in done):.1f} questions written again, {mean(r['calls'] for r in done):.1f} "
              f"model calls and {median(r['seconds'] for r in done)} s per interview")
    return len(done) == len(results) and all(score >= TARGETS[kind] for kind, score in scores.items())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pairs", nargs="*", help="only these pairs")
    parser.add_argument("--concurrency", type=int, default=3)
    parser.add_argument("--shard", default="0/1", help="n/of: only every of-th pair, to share the set between keys")
    parser.add_argument("--out", type=Path, help="write one JSON line per interview")
    args = parser.parse_args()
    n, of = map(int, args.shard.split("/"))
    results = asyncio.run(run((args.pairs or list(PAIRS))[n::of], args.concurrency))
    if args.out:
        args.out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results), encoding="utf-8")
    return 0 if report(results) else 1


if __name__ == "__main__":
    sys.exit(main())
