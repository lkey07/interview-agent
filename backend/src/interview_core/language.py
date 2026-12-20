"""Small language checks for user-facing Vietnamese and English interview text."""

import re
import unicodedata
from collections.abc import Sequence

_QUOTED_SPAN_RE = re.compile(r'"[^"]*"|“[^”]*”')
_VI_UNIQUE_CHARS = frozenset('đĐăĂơƠưƯ')
_VI_UNIQUE_MARKS = frozenset({'\u0309', '\u0323', '\u031b', '\u0306'})
_VI_COMBINING_MARKS = frozenset({'\u0300', '\u0301', '\u0303', '\u0309', '\u0323', '\u0302', '\u0306', '\u031b'})


def has_vietnamese_diacritics(value: str) -> bool:
    """Detect marked Vietnamese letters, including đ/Đ and combining forms."""
    return any(
        char.lower() == 'đ'
        or any(unicodedata.combining(part) for part in unicodedata.normalize('NFD', char))
        for char in value
    )


def _has_uniquely_vietnamese_char(text: str) -> bool:
    for char in text:
        if char in _VI_UNIQUE_CHARS:
            return True
        marks = [part for part in unicodedata.normalize('NFD', char) if unicodedata.combining(part)]
        if len(marks) >= 2 or any(mark in _VI_UNIQUE_MARKS for mark in marks):
            return True
    return False


def _has_vietnamese_mark(word: str) -> bool:
    return any(
        char.lower() == 'đ'
        or any(part in _VI_COMBINING_MARKS for part in unicodedata.normalize('NFD', char))
        for char in word
    )


def has_vietnamese_prose(value: str, *, excluded_spans: Sequence[str] = ()) -> bool:
    """Detect Vietnamese prose while ignoring quoted spans and single English loanwords."""
    cleaned = value
    for span in excluded_spans:
        if span:
            cleaned = cleaned.replace(span, ' ')
    cleaned = _QUOTED_SPAN_RE.sub(' ', cleaned)
    if _has_uniquely_vietnamese_char(cleaned):
        return True
    diacritic_words = sum(1 for word in cleaned.split() if _has_vietnamese_mark(word))
    return diacritic_words >= 2


# Interviews are spoken: a listener has to keep the whole question in mind. Bank questions have about 20
# words; Vietnamese counts syllables, so the same question has more of them.
MAX_QUESTION_WORDS = {'vi': 40, 'en': 32}


def too_long_to_hear(question: str) -> bool:
    return len(question.split()) > MAX_QUESTION_WORDS['vi' if has_vietnamese_diacritics(question) else 'en']
