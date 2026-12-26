"""What the measurements with a real model have in common."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path

from sqlalchemy import create_engine

from interview_app.adapters.identity.local import redact
from interview_app.features.coding.sandbox import PostgresCodingSandboxAdapter
from interview_app.features.interview_kb.catalog_search import CatalogKnowledgePort
from interview_app.features.interview_kb.wiring import build_kb_runtime
from interview_app.features.knowledge.catalog import load_catalog
from interview_core.contracts import Scenario, SessionConfig, SessionState, Turn


class Privacy:
    async def redact_text(self, text):
        return redact(text)


def agent_tools() -> dict:
    """What the agents look things up with: the stored documentation, through interview-kb as in the app, and the
    sandbox. Both are in the database of the running app."""
    engine, catalog = create_engine(os.environ["DATABASE_URL"]), load_catalog()
    kb = build_kb_runtime(knowledge=CatalogKnowledgePort(catalog), engine=engine, catalog=catalog, url="")
    return {"reference": kb.reference, "coding_sandbox": PostgresCodingSandboxAdapter(engine)}


def interview(case: dict, answers: dict[str, str], **state) -> SessionState:
    """An interview in which these questions were answered: ``answers`` has the text for each question id."""
    basics = {key: case[key] for key in ("role", "level", "duration_min")}
    scenario = Scenario(**basics, sections=[{**section, "questions": [
        {**question, "competency_id": section["competency_id"], "source": question["question_id"]}
        for question in section["questions"]]} for section in case["sections"]])
    transcript = []
    for question in scenario.questions:
        if question.question_id in answers:
            for role, text in (("assistant", question.text), ("user", answers[question.question_id])):
                transcript.append(Turn(turn_id=f"t{len(transcript)}", role=role, question_id=question.question_id, text=text))
    return SessionState(
        session_id="eval", owner_id="eval", scenario=scenario, transcript=transcript, **state,
        config=SessionConfig(cv_id="cv", jd_id="jd", language=case["language"], consent_ref="eval", **basics))


def arguments(doc: str, *, concurrency: int) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=doc, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--concurrency", type=int, default=concurrency)
    parser.add_argument("--shard", default="0/1", help="n/of: only every of-th item, to share the set between keys")
    parser.add_argument("--out", type=Path, help="write one JSON line per item")
    return parser


def measure(items: dict, args, work) -> list[dict]:
    """What ``work`` finds out about each item of this shard, or the error that three tries ended with."""
    n, of = map(int, args.shard.split("/"))

    async def one(name, item, slots):
        async with slots:
            for wait in (5, 15, 0):
                try:
                    return {"name": name, **await work(item)}
                except Exception as exc:  # Quota or overload.
                    error = repr(exc)[:300]
                    await asyncio.sleep(wait)
            print(f"{name} FAILED {error}", flush=True)
            return {"name": name, "error": error}

    async def every():
        slots = asyncio.Semaphore(args.concurrency)
        return await asyncio.gather(*(one(name, item, slots) for name, item in list(items.items())[n::of]))

    results = asyncio.run(every())
    if args.out:
        args.out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results), encoding="utf-8")
    return results
