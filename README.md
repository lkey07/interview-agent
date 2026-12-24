# Interview Agent

An AI platform for practising technical interviews. Upload a CV and a job description, go through a multi-turn interview in **English or Vietnamese**, and get a graded report in which every score is backed by quotes from your own answers.

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1.x-1C3C3C)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=next.js&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-336791?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

## Features

- **Personalised interview plan:** about a third of the questions go into the candidate's own work, line by line of the CV. A third are small situations from this employer's work, including requirements the question bank has no topic for. The rest come from a 1,567-question bank (English and Vietnamese) covering 9 roles and 4 levels. A second AI reader checks every written question before it is asked. The next interview for the same job starts with what went badly and goes on with the lines of the job description not asked yet.
- **Code investigator agent:** reads the candidate's public GitHub repositories before the interview. It explores files with tools, traces the logic and picks passages worth discussing. The candidate, the interviewer and the graders all see the same code, pinned to a commit.
- **Adaptive interviewer agent:** keeps a working assessment of each skill and revises its own question plan after every answer, adding, dropping or reordering questions within limits enforced in code. It probes vague answers and checks claims against the CV. Supports pause and resume.
- **Real-time voice:** the interview runs like a call. Questions are read aloud, words appear while the candidate speaks, and the answer is sent after a silence that gets longer when the sentence sounds unfinished. The candidate can interrupt the interviewer, and coughs or its own echo do not count. Audio goes straight from the browser to Gemini Live with one-use tokens; other speech services and typing are the fallback.
- **Three kinds of interview:** technical questions, behavioural questions about real situations (STAR), and live coding.
- **3D interview rooms:** each kind of interview has its own interviewer, room and colour: an office above the city for technical questions, a warmer lounge for behavioural ones and a studio for live coding, all lit by the candidate's own time of day. The same people, rooms and colours carry through the rest of the app, from the home page to the report. Everything is modelled in code with three.js, without any 3D model files. Lips follow the sound of the voice in any language, and the interviewer nods, takes notes and looks away to think, driven by the state of the call without extra model calls. Weak computers, browsers without WebGL and people who prefer less motion get a picture of the same room.
- **Live coding by voice:** modelled on the coding rounds of large companies. The candidate clarifies a problem with deliberate gaps, agrees on an approach, then writes Python in a real editor while thinking aloud. A small model call only reads what was said; the application decides when to answer, stay silent, give the next hint or move on. Hidden tests, including large inputs, run in the sandbox, and code enforces upper limits on the grade for hints, failed tests, untested code and silence.
- **Two languages:** the interface switches between Vietnamese and English, and an interview in English gets an English room. A missing translation fails the type check.
- **Code sandbox:** WASI Python inside a container with no internet access. Live coding, the fact checker and the coach run code in it.
- **Fact checker agent:** before grading, verifies technical statements with tools. It searches 50,000 passages of official documentation, runs Python in the sandbox and reads more of the candidate's code. Every conclusion needs a verbatim quote and links to its source.
- **Grading council:** two graders score independently, and a third decides only where they differ, which gives the same median with fewer calls. A moderator writes the feedback and flags large disagreements for human review.
- **Long-term coach agent:** after each interview it names the weak points behind the low scores, quotes the answers that show them, and writes exercises with links to official documentation. Code exercises are only given once their solution passes its tests in the sandbox. The next interview asks about every weak point again and the independent graders score it; when practice did not help, the coach has to switch to another way of working on it.
- **Progress tracking:** editable long-term memory, per-skill progress charts, and a practice schedule exported as `.ics`.
- **Guardrails and observability:** PII redaction before LLM calls, prompt-injection detection, and an admin dashboard for traces, tokens, cost and latency.

## Architecture

```mermaid
flowchart LR
    UI[Next.js web app] --> API[FastAPI + LangGraph]
    API --> LLM[Gemini or OpenAI-compatible LLM]
    API --> KB[interview-kb MCP server]
    API --> DB[(PostgreSQL + pgvector)]
    KB --> DB
    DB <-->|job queue| SB[Isolated coding worker]
```

- **Separated privileges:** the interviewer never sees expected answers, rubrics or hidden tests. The question bank sits behind an MCP server with scoped tokens and an audit log.
- **Ports and adapters:** `interview_core` holds the agent workflow and contracts; `interview_app` holds the API, storage, retrieval and grading adapters.

## Evaluation

Measured on fictional CVs, answers and personas. Suites and results are in [`evals/`](evals/).

| Area | Result |
|---|---|
| PII redaction | 120 of 120 values removed across 20 CVs |
| Reading the CV | F1 of 0.99 for the skills a CV shows evidence of (20 labelled CVs) |
| Questions that fit | One 45-minute interview (9 questions) touches 76% of the work in the CV and 75% of the requirements of the job (12 fictional pairs of CV and job description) |
| Question retrieval | Recall@5 of 0.88 with live Gemini embeddings (24 queries) |
| Questioning wrong answers | 27 to 31 of 31 false statements followed up in four live runs, late in a conversation (15 of 31 without the separate answer check) |
| Grading accuracy | Mean absolute error of 0.13–0.16 on a 1–5 scale (45 reference answers, 2 runs) |
| Question bank access control | 6 of 6 unauthorised calls blocked, 5 of 5 injection attempts resisted |

## Getting started

You need Docker with Compose v2, Python 3 and a [Gemini API key](https://aistudio.google.com/).

**1. Configure.** Run `cp .env.example .env`, then set:

```dotenv
LLM_API_KEY=<your key>
GEMINI_EMBEDDING_API_KEY=<your key>
LOCAL_TOKEN_SECRET=<long random string>
ADMIN_PASSWORD=<your password>
INTERVIEW_QUESTION_GUIDANCE_PATH=/app/private/question_guidance.json
```

**2. Build the runtime question catalog.** The app reads it from `private/`, which is not committed. Save the script below as `build_catalog.py` in the repository root and run `python build_catalog.py`.

<details>
<summary><code>build_catalog.py</code></summary>

```python
import json, pathlib
src, out = pathlib.Path("data/knowledge"), pathlib.Path("private/catalog")
out.mkdir(parents=True, exist_ok=True)
load = lambda name: json.loads((src / name).read_text(encoding="utf-8"))
dump = lambda path, data: path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
bank = load("question_bank.json")
dump(out / "catalog_frameworks.json", load("competency_frameworks.json"))
dump(out / "catalog_questions.json", [
    {**{k: v for k, v in q.items() if k not in ("expected_signals", "follow_up_hints")},
     "bank_version": bank["version"], "origin_id": q["question_id"]} for q in bank["questions"]])
dump(out.parent / "question_guidance.json", {
    q["question_id"]: {k: q[k] for k in ("expected_signals", "follow_up_hints")} for q in bank["questions"]})
```

</details>

**3. Start.**

```bash
docker compose up -d --build
```

Open <http://localhost:3000> and sign in with `ADMIN_EMAIL` and `ADMIN_PASSWORD`. Registering new accounts also needs the `MAIL_*` SMTP settings. All options are described in [`.env.example`](.env.example).

## Database

The backend applies pending [Alembic](https://alembic.sqlalchemy.org/) migrations when it starts, also on databases created before migrations were introduced. To add one, run `alembic revision -m "what changes"` in `backend/`. Interviews and the CV text they use are deleted after 90 days, agent traces after 30.

## Reference documentation

The fact checker can search the official docs of Python, PostgreSQL, SQLite, Git, FastAPI, React, MDN, Docker, scikit-learn, pytest, LangChain, Sentence Transformers and Transformers. Load them once (about a minute, 110 MB in PostgreSQL), and again to refresh:

```bash
docker compose exec backend python -m interview_app.features.reference_docs.load
```

Without them the app still works; statements are then only checked by running Python and reading the candidate's code.

## Tests

```bash
pip install -e "./backend[test,gemini,rag]"
python -m pytest backend/tests
python evals/run_evals.py --suite all
```

UI tests run the built web app in a browser, on a desktop and a phone size, against a stub backend (no AI key needed):

```bash
cd frontend && npm ci && npx playwright install chromium
npm run build && npm run test:e2e
```

## Project structure

```text
backend/    Agent core, API, retrieval, grading and MCP server
frontend/   Next.js web app
sandbox/    Isolated worker that runs submitted code
skills/     Rules for the graders and the feedback writer
data/       Question bank, competency frameworks and rubrics
evals/      Evaluation suites and results
docs/       Design notes (in Vietnamese)
```
