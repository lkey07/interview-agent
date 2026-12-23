"""Per-competency rubrics of the knowledge base (data/knowledge/rubrics/).

Each competency has a file ``<competency_id>.json`` with five level descriptions and two
calibration answers (levels 2 and 4). Rubrics are rubric:read material: only grader agents read
them (directly or through ``get_rubric`` of the interview-kb MCP server), never the interviewer.

``INTERVIEW_RUBRIC_DIR`` names the folder; unset, the repository's ``data/knowledge/rubrics`` is
used when present. A folder that is named but missing or malformed fails at start-up instead of
grading against the generic scale without saying so.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from interview_app.utils.logging_config import get_logger

logger = get_logger(__name__)

RUBRIC_DIR_ENV = "INTERVIEW_RUBRIC_DIR"
DEFAULT_DIR = Path(__file__).resolve().parents[5] / "data" / "knowledge" / "rubrics"
LEVELS = ("1", "2", "3", "4", "5")


class CompetencyRubrics:
    """Look up the rubric of a competency by id."""

    def __init__(self, rubrics: dict[str, dict[str, Any]] | None = None):
        self._rubrics = rubrics or {}

    def __len__(self) -> int:
        return len(self._rubrics)

    @classmethod
    def load(cls, folder: str | Path) -> CompetencyRubrics:
        rubrics: dict[str, dict[str, Any]] = {}
        for path in sorted(Path(folder).glob("*.json")):
            try:
                rubric = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ValueError(f"Cannot read rubric {path}: {exc}") from exc
            levels = rubric.get("levels") if isinstance(rubric, dict) else None
            if (not isinstance(levels, dict) or sorted(levels) != list(LEVELS)
                    or not all(isinstance(levels[k], str) and levels[k].strip() for k in LEVELS)):
                raise ValueError(f"Rubric {path} needs a description for every level 1-5")
            rubrics[str(rubric.get("competency_id") or path.stem)] = rubric
        if not rubrics:
            raise ValueError(f"No rubrics in {folder}")
        return cls(rubrics)

    @classmethod
    def from_env(cls) -> CompetencyRubrics:
        configured = os.getenv(RUBRIC_DIR_ENV, "").strip()
        if not configured and not DEFAULT_DIR.is_dir():
            logger.warning("%s is not set and %s is missing; graders use the generic 1-5 scale",
                           RUBRIC_DIR_ENV, DEFAULT_DIR)
            return cls()
        rubrics = cls.load(configured or DEFAULT_DIR)
        logger.info("Loaded %d competency rubrics", len(rubrics))
        return rubrics

    def grader_view(self, competency_id: str | None) -> dict[str, Any] | None:
        """What a grader needs: level descriptions and the two calibration answers."""
        rubric = self._rubrics.get(competency_id)
        if rubric is None:
            return None
        examples = rubric.get("examples") or {}
        question = examples.get("question") or {}
        return {
            "rubric_competency_id": rubric.get("competency_id"),
            "rubric_version": rubric.get("rubric_version"),
            "levels": {k: rubric["levels"][k] for k in LEVELS},
            "calibration_examples": {
                "question": question.get("text") or "",
                **{level: {"answer": (examples.get(level) or {}).get("answer", ""),
                           "why": (examples.get(level) or {}).get("why", "")}
                   for level in ("2", "4") if (examples.get(level) or {}).get("answer")},
            },
        }
