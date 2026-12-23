"""Whole interviews through the running app: is every answer handled, and does the report tell good from bad?

    docker compose up -d
    LLM_API_KEY=... LLM_MODEL=... ADMIN_EMAIL=... ADMIN_PASSWORD=... python evals/interviews/live.py fe_vi ds_en

The names are pairs of a CV and a job description from evals/questions/pairs.json. A model plays the candidate
and answers each question in one of six ways, also when the interviewer asks further. The interviews stay in the
account of the administrator, who may start any number of them; APP_URL is http://localhost:8000 unless set.
An interview takes about ten minutes.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
import uuid
from itertools import cycle, islice
from pathlib import Path
from statistics import mean, median, quantiles

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend" / "src")]

import httpx
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from evals.common import arguments, measure
from interview_core.config import CoreSettings
from interview_core.llm import Budget, LLMClient

PAIRS = json.loads((ROOT / "evals" / "questions" / "pairs.json").read_text(encoding="utf-8"))
WAYS = {
    "good": "Give a strong, specific answer with your reasoning and one concrete example.",
    "vague": "Stay vague: general words, no mechanism and no example. Asked further, you stay vague.",
    "wrong": "Answer fluently but with one clear technical mistake, stated with confidence. Asked further, you defend it.",
    "partial": "Answer only the first part of the question correctly and leave out the rest.",
    "unknown": "Say honestly that you do not know this and have not done it.",
    "boast": "Claim that you personally achieved something impressive, with a number. Asked further, you cannot say how.",
}
# How much better a good answer has to score than a wrong, vague or unknown one, on average.
GAP = 1.0


class Said(BaseModel):
    answer: str = Field(description="What the candidate says, word for word.")


class App:
    def __init__(self):
        self.url = os.getenv("APP_URL", "http://localhost:8000")
        self.token = httpx.post(f"{self.url}/api/v1/auth/login", json={
            "email": os.environ["ADMIN_EMAIL"], "password": os.environ["ADMIN_PASSWORD"]}).raise_for_status().json()["token"]

    async def call(self, method: str, path: str, **body) -> httpx.Response:
        async with httpx.AsyncClient(base_url=self.url, timeout=320) as client:
            return await client.request(method, path, **body, headers={
                "Authorization": f"Bearer {self.token}", "Idempotency-Key": uuid.uuid4().hex})

    async def do(self, method: str, path: str, **body) -> dict:
        reply = await self.call(method, path, **body)
        if reply.is_error:
            raise RuntimeError(f"{path.rsplit('/', 1)[-1]}: {reply.status_code} {reply.json().get('code')}")
        return reply.json()

    async def start(self, pair) -> dict:
        """Upload, prepare and start, as the pages of the app do."""
        await self.do("POST", "/api/v1/consent", json={"accepted": True})
        documents = await self.do("POST", "/api/v1/intake", data={"jd_text": pair["jd"]},
                                  files={"cv": ("cv.txt", pair["cv"].encode(), "text/plain")})
        view = await self.do("POST", "/core/v1/sessions", json={
            **documents, "role": pair["role"], "level": pair["level"], "language": pair["language"],
            "duration_min": 45, "consent_ref": "eval"})
        at = f"/core/v1/sessions/{view['session_id']}"
        view = await self.do("POST", f"{at}/prepare", json={"expected_revision": view["revision"]})
        return await self.do("POST", f"{at}/start", json={
            "expected_revision": view["revision"], "scenario_digest": view["scenario_preview"]["scenario_digest"]})

    async def answer(self, view, text: str) -> dict:
        body = {"answer": text, "client_turn_id": uuid.uuid4().hex, "answer_to_question_id": view["question_id"],
                "expected_revision": view["revision"]}
        for wait in (4, 8, 0):  # A candidate whose answer did not get through sends it again.
            try:
                return await self.do("POST", f"/core/v1/sessions/{view['session_id']}/turns", json=body)
            except RuntimeError as exc:
                error = exc
                await asyncio.sleep(wait)
        raise error

    async def report(self, view) -> dict:
        at = f"/core/v1/sessions/{view['session_id']}"
        await self.call("POST", f"{at}/finish", json={"expected_revision": view["revision"]})
        for _ in range(60):
            reply = await self.call("GET", f"{at}/report")
            if reply.status_code == 200:
                return reply.json()
            await asyncio.sleep(5)
        raise RuntimeError(f"no report: {reply.status_code}")


async def candidate(model, pair, way: str, said: list[str]) -> str:
    language = "Vietnamese and call yourself 'em'" if pair["language"] == "vi" else "English"
    reply = await model.structured([
        SystemMessage(f"You play the candidate for {pair['role']} ({pair['level']}) in a practice interview, so that the "
                      f"interviewer can be tested. Your CV:\n{pair['cv']}"),
        HumanMessage("\n".join(said) + f"\n\n{WAYS[way]} Speak {language}, 2 to 4 sentences, no lists."),
    ], Said, Budget(max_requests=6, timeout=90))
    return reply.answer


async def interview(first_way: int, pair, app: App, model) -> dict:
    view, turns, ways, error = await app.start(pair), [], islice(cycle(WAYS), first_way, None), None
    result = {"session_id": view["session_id"], "turns": turns}
    try:
        while view["status"] == "ACTIVE":
            asked, further = view, bool(turns) and view["question_id"] == turns[-1]["question_id"]
            way = turns[-1]["way"] if further else next(ways)
            said = [f"{role}: {text}" for turn in turns if turn["question_id"] == view["question_id"]
                    for role, text in (("Interviewer", turn["asked"]), ("You", turn["answer"]))]
            answer = await candidate(model, pair, way, [*said, f"Interviewer: {view['utterance']}"])
            started = time.time()
            view = await app.answer(view, answer)
            turns.append({"question_id": asked["question_id"], "way": way, "further": further, "asked": asked["utterance"],
                          "answer": answer, "action": view["action"], "seconds": round(time.time() - started, 1)})
        result["report"] = await app.report(view)
    except Exception as exc:  # What was said so far is worth keeping, and starting again would repeat it all.
        error = repr(exc)[:300]
    return {**result, "stopped": error}


def report(results) -> bool:
    done = [r for r in results if "error" not in r]
    for r in results:
        if r.get("stopped"):
            print(f"{r['name']} STOPPED after {len(r['turns'])} answers: {r['stopped']}")
    seconds = [turn["seconds"] for r in done for turn in r["turns"]]
    if len(seconds) < 2:
        return False
    points = {}
    for way in WAYS:
        asked = [turn for r in done for turn in r["turns"] if turn["way"] == way and not turn["further"]]
        scores = [mean((q["accuracy"], q["completeness"], q["explanation"]))
                  for r in done if "report" in r for q in r["report"]["question_evaluations"] if q["status"] == "scored"
                  and any(turn["question_id"] == q["question_id"] and turn["way"] == way for turn in r["turns"])]
        if scores:
            points[way] = mean(scores)
        if asked:
            print(f"{way:8} {len(asked):3} answers, {mean(turn['action'] in ('follow_up', 'clarify') for turn in asked):4.0%} "
                  f"asked further, {f'{points[way]:.1f} points' if way in points else 'not graded'}")
    print(f"{len(done)} interviews, {len(seconds)} answers: {median(seconds):.1f} s until the next question, "
          f"{quantiles(seconds, n=20)[-1]:.1f} s in the slowest 5%")
    return all("report" in r for r in results) and "good" in points and all(
        points["good"] - points[way] >= GAP for way in ("wrong", "vague", "unknown") if way in points)


def main() -> int:
    parser = arguments(__doc__, concurrency=2)
    parser.add_argument("pairs", nargs="+", choices=PAIRS, metavar="pair")
    args = parser.parse_args()
    app, model = App(), LLMClient(CoreSettings.from_chat_env(timeout=90))
    # Every interview begins with another way, so that each way meets early and late questions.
    chosen = {name: (n, PAIRS[name]) for n, name in enumerate(args.pairs)}
    return 0 if report(measure(chosen, args, lambda item: interview(*item, app, model))) else 1


if __name__ == "__main__":
    sys.exit(main())
