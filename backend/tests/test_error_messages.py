"""Every error a person can meet is explained in both languages of the interface."""

import re
from pathlib import Path

from interview_core.errors import MESSAGES, CoreError

ROOT = Path(__file__).resolve().parents[2]


def test_both_languages_explain_the_same_errors():
    english = (ROOT / "frontend/src/lib/i18n/messages.ts").read_text(encoding="utf-8")
    codes = set(re.findall(r"^  ([A-Z_]+):", english, re.MULTILINE))
    assert codes - {"BACKEND_UNAVAILABLE"} == set(MESSAGES)  # The frontend itself says that the backend is away.


def test_every_explained_error_still_exists():
    code = "".join(path.read_text(encoding="utf-8") for path in (ROOT / "backend/src").rglob("*.py") if path.name != "errors.py")
    assert [name for name in MESSAGES if f"'{name}'" not in code and f'"{name}"' not in code] == []


def test_an_error_without_a_text_leaves_the_wording_to_the_page():
    assert CoreError("INVALID_SOURCE_BUNDLE").public()["message"] is None
