"""Reviewed records for the interviewer's retrieval collection.

The questions and competency frameworks are private (issue #39): they are kept out of git and
the image, and ``INTERVIEW_QUESTION_CATALOG_DIR`` points to the folder shared separately
(mounted read-only in Docker) that holds ``catalog_frameworks.json`` and ``catalog_questions.json``.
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
FRAMEWORKS_FILE = "catalog_frameworks.json"
QUESTIONS_FILE = "catalog_questions.json"


class CatalogQuestion(BankQuestion):
    origin_id: str = Field(min_length=1)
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


def load_catalog(directory=None):
    """Read the private catalog folder; a missing or malformed catalog raises instead of running empty."""
    directory = directory or os.getenv(CATALOG_DIR_ENV, "").strip()
    if not directory:
        raise ValueError(f"{CATALOG_DIR_ENV} is not set; point it to the private question catalog folder")
    root = Path(directory)
    try:
        framework = json.loads((root / FRAMEWORKS_FILE).read_text(encoding="utf-8-sig"))
        questions = json.loads((root / QUESTIONS_FILE).read_text(encoding="utf-8-sig"))
        return KnowledgeCatalog(
            framework["version"], [CatalogCompetency.model_validate(c) for c in framework["competencies"]],
            [CatalogQuestion.model_validate(q) for q in questions],
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"Cannot read question catalog in {root}: {exc}") from exc
