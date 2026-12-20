"""Export the knowledge base the app uses into data/knowledge/ (spec 2.1 and 7.1).

    python scripts/export_knowledge.py

The app keeps reading its own sources; this script writes the submission copy so the two never
drift apart by hand:

- competency_frameworks.json  from private/catalog/catalog_frameworks.json
- question_bank.json          from private/catalog/catalog_questions.json joined with
                              private/question_guidance.json (expected_signals, follow_up_hints;
                              spec 2.1 lists them as bank metadata, at runtime only the grader
                              reads them, through scope rubric:read in UC-11)
- coding_exercises.json       from backend/src/interview_app/features/coding/bank.py
                              (statement, public tests and the deterministic hidden tests;
                              written compact, the hidden tests make it large)

Rubrics (data/knowledge/rubrics/, scripts/draft_rubrics.py) and the company policy are not exported.
The script ends by checking that every gold-scored answer of evals/uc06/data answers a bank
question (spec 2.2).
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))
OUT = ROOT / "data" / "knowledge"
PRIVATE = ROOT / "private"


def write(name: str, payload: dict, *, compact: bool = False) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) if compact else \
        json.dumps(payload, ensure_ascii=False, indent=2)
    (OUT / name).write_bytes((text + "\n").encode("utf-8"))
    print(f"wrote data/knowledge/{name}")


def frameworks() -> None:
    data = json.loads((PRIVATE / "catalog" / "catalog_frameworks.json").read_text(encoding="utf-8"))
    competencies = [
        {key: item[key] for key in ("competency_id", "role", "level", "title", "titles", "description") if key in item}
        for item in data["competencies"]
    ]
    roles = Counter(item["role"] for item in competencies)
    write("competency_frameworks.json", {
        "version": data.get("version"),
        "source": "private/catalog/catalog_frameworks.json",
        "roles": dict(sorted(roles.items())),
        "competencies": competencies,
    })


def question_bank() -> None:
    raw = json.loads((PRIVATE / "catalog" / "catalog_questions.json").read_text(encoding="utf-8"))
    questions = raw if isinstance(raw, list) else raw.get("questions", [])
    guidance = json.loads((PRIVATE / "question_guidance.json").read_text(encoding="utf-8-sig"))
    fields = ("question_id", "role", "level", "competency_id", "type", "language", "difficulty", "text")
    rows = []
    for q in questions:
        row = {key: q.get(key) for key in fields}
        extra = guidance.get(q["question_id"]) or {}
        row["expected_signals"] = list(extra.get("expected_signals") or [])
        row["follow_up_hints"] = list(extra.get("follow_up_hints") or [])
        rows.append(row)
    missing = [q["question_id"] for q in rows if not q["expected_signals"]]
    if missing:
        raise SystemExit(f"{len(missing)} questions have no expected_signals, e.g. {missing[:5]}")
    with_hints = sum(1 for q in rows if q["follow_up_hints"])
    write("question_bank.json", {
        "source": "private/catalog/catalog_questions.json + private/question_guidance.json",
        "version": questions[0].get("bank_version") if questions else None,
        "count": len(rows),
        "by_role": dict(sorted(Counter(q["role"] for q in rows).items())),
        "by_type": dict(sorted(Counter(q["type"] for q in rows).items())),
        "by_language": dict(sorted(Counter(q["language"] for q in rows).items())),
        "grader_only_fields": {
            "fields": ["expected_signals", "follow_up_hints"],
            "runtime_access": "the app reads them from private/question_guidance.json; the interviewer never "
                              "sees them, only the grader through the interview-kb MCP server with scope "
                              "rubric:read (UC-11)",
            "questions_with_follow_up_hints": with_hints,
        },
        "questions": rows,
    })


def coding_exercises() -> None:
    from interview_app.features.coding import bank

    problems = []
    for slug in bank.PROBLEM_ORDER:
        problem = bank.PROBLEMS[slug]
        tests = list(bank.cases(slug))
        problems.append({
            "id": problem["id"], "slug": slug, "title": problem["title"], "difficulty": problem["difficulty"],
            "roles": list(problem["roles"]), "topics": list(problem["topics"]),
            "statement": problem["statement"], "constraints": problem["constraints"], "hints": problem["hints"],
            "method_name": problem["method_name"], "params": problem["params"], "starter": problem["starter"],
            "public_tests": [{"input": t["input"], "expected": t["expected"]} for t in tests if t["is_public"]],
            "hidden_tests": [{"input": t["input"], "expected": t["expected"]} for t in tests if not t["is_public"]],
        })
    write("coding_exercises.json", {
        "source": "backend/src/interview_app/features/coding/bank.py",
        "version": bank.VERSION,
        "count": len(problems),
        "public_tests_per_problem": bank.PUBLIC_TEST_COUNT,
        "hidden_tests_per_problem": bank.PRIVATE_TEST_COUNT,
        "note": "Hidden tests are graded in the sandbox and served to graders only through get_hidden_tests "
                "(scope rubric:read); the copy here is the submission record.",
        "problems": problems,
    }, compact=True)


def check_gold_answers() -> None:
    """Spec 2.2: the gold-scored answers (at least 40) answer questions of the bank."""
    gold_path = ROOT / "evals" / "uc06" / "data" / "scored_answers.json"
    items = json.loads(gold_path.read_text(encoding="utf-8"))["items"]
    bank = {q["question_id"] for q in json.loads((OUT / "question_bank.json").read_text(encoding="utf-8"))["questions"]}
    outside = sorted({item["question_id"] for item in items if item["question_id"] not in bank})
    inside = sum(1 for item in items if item["question_id"] in bank)
    print(f"gold answers on bank questions: {inside}/{len(items)}")
    if outside or inside < 40:
        raise SystemExit(f"gold answers must answer bank questions (spec 2.2); not in the bank: {outside}")


if __name__ == "__main__":
    frameworks()
    question_bank()
    coding_exercises()
    check_gold_answers()
