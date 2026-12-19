"""Confidential grading references: read only by grader agents, never by the interviewer.

The guidance file maps a bank ``question_id`` to the signals a good answer contains
(``{"<question_id>": {"expected_signals": [...], "follow_up_hints": [...]}}``). It is
private, so it is kept out of git and the image: ``INTERVIEW_QUESTION_GUIDANCE_PATH``
points to a file shared separately (mounted read-only in Docker).
"""

import json
import os
from pathlib import Path

from interview_app.utils.logging_config import get_logger

logger = get_logger(__name__)

GUIDANCE_PATH_ENV = "INTERVIEW_QUESTION_GUIDANCE_PATH"


class QuestionGuidance:
    """Look up the expected answer signals of a bank question (rubric:read material)."""

    def __init__(self, signals: dict[str, list[str]] | None = None,
                 hints: dict[str, list[str]] | None = None):
        self._signals = signals or {}
        # follow_up_hints are rubric:read material too; only the interview-kb server serves them.
        self._hints = hints or {}

    def __len__(self) -> int:
        return len(self._signals)

    @classmethod
    def load(cls, path: str | Path) -> "QuestionGuidance":
        """Read a guidance file; a missing or malformed file raises instead of grading blind."""
        path = Path(path)
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"Cannot read question guidance file {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError(f"Question guidance file {path} must map question_id to guidance")
        signals, hints = {}, {}
        for question_id, row in data.items():
            items = row.get("expected_signals") if isinstance(row, dict) else None
            if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
                raise ValueError(f"Question guidance for {question_id!r} needs an expected_signals list")
            cleaned = [" ".join(item.split()) for item in items if item.strip()]
            if cleaned:
                signals[str(question_id).strip()] = cleaned
            follow_ups = row.get("follow_up_hints") or []
            if isinstance(follow_ups, list):
                kept = [" ".join(item.split()) for item in follow_ups if isinstance(item, str) and item.strip()]
                if kept:
                    hints[str(question_id).strip()] = kept
        return cls(signals, hints)

    @classmethod
    def from_env(cls) -> "QuestionGuidance":
        """Load the file named by the environment; unset means grading without references."""
        path = os.getenv(GUIDANCE_PATH_ENV, "").strip()
        if not path:
            logger.warning("%s is not set; graders run without reference answers", GUIDANCE_PATH_ENV)
            return cls()
        guidance = cls.load(path)
        logger.info("Loaded grading guidance for %d bank questions", len(guidance))
        return guidance

    def as_dict(self) -> dict[str, list[str]]:
        return {qid: list(items) for qid, items in self._signals.items()}

    def expected_signals(self, bank_question_id: str) -> list[str]:
        return list(self._signals.get(bank_question_id, ()))

    def follow_up_hints(self, bank_question_id: str) -> list[str]:
        return list(self._hints.get(bank_question_id, ()))

    def get_reference_answer(self, bank_question_id: str | None) -> str | None:
        if not bank_question_id:
            return None
        signals = self._signals.get(bank_question_id)
        return "\n".join(f"- {item}" for item in signals) if signals else None

    __call__ = get_reference_answer
