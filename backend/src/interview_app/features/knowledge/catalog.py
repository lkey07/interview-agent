"""The question bank and the competency framework of ``data/knowledge``, as the interviewer sees them.

``INTERVIEW_QUESTION_CATALOG_DIR`` names another folder with the same two files (tests and evals). The bank
also holds what a good answer says; only graders read that (adapters/grading/rubric.py).
"""
import json
import os
from pathlib import Path
from typing import Literal

from pydantic import Field

from interview_core.contracts import (
    BankQuestion,
    CompetencyDefinition,
    CompetencyFramework,
)

CATALOG_DIR_ENV = "INTERVIEW_QUESTION_CATALOG_DIR"
DEFAULT_DIR = Path(__file__).resolve().parents[5] / "data" / "knowledge"
FRAMEWORKS_FILE = "competency_frameworks.json"
QUESTIONS_FILE = "question_bank.json"
GRADERS_ONLY = {"expected_signals", "follow_up_hints"}


class CatalogQuestion(BankQuestion):
    role: str = Field(min_length=1)
    difficulty: Literal["easy", "medium", "hard"]


class CatalogCompetency(CompetencyDefinition):
    role: str = Field(min_length=1)


def unbanked_framework(level) -> CompetencyFramework:
    """For a role the catalogue does not have: both topics come from the job description."""
    return CompetencyFramework(version="unbanked-v1", competencies=[
        CompetencyDefinition(
            competency_id="jd_knowledge", level=level,
            titles={"vi": "Kiến thức theo mô tả công việc", "en": "Knowledge the job description asks for"},
            description="What someone in this position has to know according to the job description."),
        CompetencyDefinition(
            competency_id="jd_application", level=level,
            titles={"vi": "Vận dụng và xử lý tình huống", "en": "Applying it to real situations"},
            description="Using this knowledge in the situations of the job."),
    ])


class KnowledgeCatalog:
    def __init__(self, version, competencies, questions):
        self.version = version
        self.competencies = {c.competency_id: c for c in competencies}
        self.questions = {q.question_id: q for q in questions}
        if not version or len(self.competencies) != len(competencies) or len(self.questions) != len(questions):
            raise ValueError("Missing version or duplicate catalog IDs")
        for c in competencies:
            if not c.competency_id or not c.description:
                raise ValueError("Invalid competency")
        for q in questions:
            c = self.competencies.get(q.competency_id)
            if (not q.text or not q.question_id or q.question_id == "generated" or c is None
                    or (q.role, q.level, q.bank_version) != (c.role, c.level, version)):
                raise ValueError(f"Invalid catalog question {q.question_id}")


def catalog_dir() -> Path:
    return Path(os.getenv(CATALOG_DIR_ENV, "").strip() or DEFAULT_DIR)


def read_bank(path) -> tuple[str, list[dict]]:
    """The version of a bank file and its questions, the Vietnamese version of a question as one of its own."""
    bank = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = []
    for row in bank["questions"]:
        vietnamese = row.pop("text_vi", None)
        rows.append(row)
        if vietnamese:
            rows.append({**row, "question_id": row["question_id"].removesuffix("-EN") + "-VI", "language": "vi",
                         "text": vietnamese})
    return bank["version"], rows


def load_catalog(directory=None):
    """Read the catalog folder; a missing or malformed catalog raises instead of running empty."""
    root = Path(directory) if directory else catalog_dir()
    try:
        framework = json.loads((root / FRAMEWORKS_FILE).read_text(encoding="utf-8"))
        version, rows = read_bank(root / QUESTIONS_FILE)
        return KnowledgeCatalog(
            framework["version"], [CatalogCompetency.model_validate(c) for c in framework["competencies"]],
            [CatalogQuestion(bank_version=version, **{k: v for k, v in row.items() if k not in GRADERS_ONLY})
             for row in rows],
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"Cannot read question catalog in {root}: {exc}") from exc
