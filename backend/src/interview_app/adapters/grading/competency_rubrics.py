"""Per-competency rubrics of the knowledge base (data/knowledge/rubrics/, spec 2.1).

Each competency has a file ``<competency_id>.json`` with five level descriptions and two
calibration answers (levels 2 and 4); ``index.json`` holds the rubric version, how to apply a
rubric, and aliases of legacy competency ids. Rubrics are rubric:read material: only grader
agents read them (directly or through ``get_rubric`` of the interview-kb MCP server), never the
interviewer.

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
    """Look up the rubric of a competency by id (aliases resolved)."""

    def __init__(self, rubrics: dict[str, dict[str, Any]] | None = None, *, version: str | None = None,
                 aliases: dict[str, str] | None = None, how_to_apply: str = ""):
        self._rubrics = rubrics or {}
        self.version = version
        self.aliases = aliases or {}
        self.how_to_apply = how_to_apply

    def __len__(self) -> int:
        return len(self._rubrics)

    @classmethod
    def load(cls, folder: str | Path) -> "CompetencyRubrics":
        folder = Path(folder)
        index_path = folder / "index.json"
        try:
            index = json.loads(index_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"Cannot read rubric index {index_path}: {exc}") from exc
        rubrics: dict[str, dict[str, Any]] = {}
        for path in sorted(folder.glob("*.json")):
            if path.name == "index.json":
                continue
            try:
                rubric = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ValueError(f"Cannot read rubric {path}: {exc}") from exc
            levels = rubric.get("levels") if isinstance(rubric, dict) else None
            if (not isinstance(levels, dict) or sorted(levels) != list(LEVELS)
                    or not all(isinstance(levels[k], str) and levels[k].strip() for k in LEVELS)):
                raise ValueError(f"Rubric {path} needs a description for every level 1-5")
            rubrics[str(rubric.get("competency_id") or path.stem)] = rubric
        aliases = {str(k): str(v) for k, v in (index.get("aliases") or {}).items()}
        broken = sorted(alias for alias, target in aliases.items() if target not in rubrics)
        if broken:
            logger.warning("Rubric aliases %s point to missing rubrics; they are ignored", broken)
            aliases = {alias: target for alias, target in aliases.items() if alias not in broken}
        return cls(rubrics, version=index.get("rubric_version"), aliases=aliases,
                   how_to_apply=str(index.get("how_to_apply") or ""))

    @classmethod
    def from_env(cls) -> "CompetencyRubrics":
        configured = os.getenv(RUBRIC_DIR_ENV, "").strip()
        if configured:
            rubrics = cls.load(configured)
        elif (DEFAULT_DIR / "index.json").exists():
            rubrics = cls.load(DEFAULT_DIR)
        else:
            logger.warning("%s is not set and %s is missing; graders use the generic 1-5 scale",
                           RUBRIC_DIR_ENV, DEFAULT_DIR)
            return cls()
        logger.info("Loaded %d competency rubrics (%s)", len(rubrics), rubrics.version)
        return rubrics

    def resolve(self, competency_id: str | None) -> str | None:
        if not competency_id:
            return None
        key = self.aliases.get(competency_id, competency_id)
        return key if key in self._rubrics else None

    def get(self, competency_id: str | None) -> dict[str, Any] | None:
        key = self.resolve(competency_id)
        return self._rubrics.get(key) if key else None

    def grader_view(self, competency_id: str | None) -> dict[str, Any] | None:
        """What a grader needs: level descriptions and the two calibration answers."""
        rubric = self.get(competency_id)
        if rubric is None:
            return None
        examples = rubric.get("examples") or {}
        question = examples.get("question") or {}
        return {
            "rubric_competency_id": rubric.get("competency_id"),
            "rubric_version": rubric.get("rubric_version") or self.version,
            "levels": {k: rubric["levels"][k] for k in LEVELS},
            "calibration_examples": {
                "question": question.get("text") or "",
                **{level: {"answer": (examples.get(level) or {}).get("answer", ""),
                           "why": (examples.get(level) or {}).get("why", "")}
                   for level in ("2", "4") if (examples.get(level) or {}).get("answer")},
            },
        }

    def level_text(self, competency_id: str | None, score: int | None) -> str | None:
        rubric = self.get(competency_id)
        if rubric is None or score is None:
            return None
        return rubric["levels"].get(str(score))

    __call__ = grader_view
