"""Find a model-written quote inside the text it claims to quote.

Models copy quotes loosely: they join lines, drop bullet markers and markdown emphasis,
straighten typographic quotes, change case, or skip a middle part with an ellipsis. A
quote is still evidence when only that formatting differs, so ``locate_quote`` returns the
exact substring of the original text that the quote corresponds to. Callers store that
substring, which keeps every later ``quote in text`` check strict.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from .prompt_guard import unwrap_candidate_response

# Characters that carry no wording: markdown emphasis and inline code markers.
_DROP = frozenset('*`')
_FOLD = {
    '“': '"', '”': '"', '„': '"', '«': '"', '»': '"', '″': '"',
    '‘': "'", '’': "'", '‚': "'", '′': "'",
    '–': '-', '—': '-', '−': '-', '‐': '-', '‑': '-',
}
# A list marker or markdown heading at the start of a line, e.g. "- ", "• ", "2. ", "## ".
_LINE_MARKER = re.compile(r'(?m)^[ \t]*(?:[-*•+·]|\d{1,2}[.)]|#{1,6})[ \t]+')
_ELLIPSIS = re.compile(r'\s*(?:\[\s*(?:\.{3,}|…)\s*\]|\(\s*(?:\.{3,}|…)\s*\)|\.{3,}|…)\s*')
_EDGE = ' "\'.,;:!?-'
MIN_FRAGMENT_CHARS = 4
_WORD = re.compile(r'\w+')


def _normalize(text: str) -> tuple[str, list[int]]:
    """Comparable form of ``text`` plus, for each of its characters, the index it came from."""
    skip = set()
    for match in _LINE_MARKER.finditer(text):
        skip.update(range(match.start(), match.end()))
    out: list[str] = []
    origin: list[int] = []
    for index, char in enumerate(text):
        if index in skip or char in _DROP:
            continue
        if char.isspace():
            if out and out[-1] != ' ':
                out.append(' ')
                origin.append(index)
            continue
        for piece in unicodedata.normalize('NFD', _FOLD.get(char, char)):
            for lowered in piece.lower():
                out.append(lowered)
                origin.append(index)
    return ''.join(out), origin


def _span(origin: list[int], text: str, start: int, end: int) -> str:
    first, last = origin[start], origin[end - 1] + 1
    # Keep combining marks that follow the last character (decomposed source text).
    while last < len(text) and unicodedata.combining(text[last]):
        last += 1
    return text[first:last].strip()


def locate_quote(quote: str | None, text: str | None) -> str | None:
    """The exact substring of ``text`` that ``quote`` copies, or None when it is not there."""
    if not quote or not text:
        return None
    quote = unwrap_candidate_response(quote).strip()
    if quote and quote in text:
        return quote
    # Models read the text as JSON and sometimes copy the backslash that JSON puts before a quotation mark.
    if '\\"' not in text:
        quote = quote.replace('\\"', '"')
    norm_text, origin = _normalize(text)
    fragments = []
    for part in _ELLIPSIS.split(quote):
        norm, _ = _normalize(part)
        norm = norm.strip(_EDGE)
        if norm:
            fragments.append(norm)
    if not fragments:
        return None
    if len(fragments) > 1 and any(
            sum(not unicodedata.combining(c) for c in f) < MIN_FRAGMENT_CHARS for f in fragments):
        # Tiny pieces around an ellipsis would match almost anywhere.
        return None
    start = norm_text.find(fragments[0])
    while start != -1:
        position, end = start + len(fragments[0]), start + len(fragments[0])
        for fragment in fragments[1:]:
            found = norm_text.find(fragment, position)
            if found == -1:
                return None
            position = end = found + len(fragment)
        exact = _span(origin, text, start, end)
        if exact:
            return exact
        start = norm_text.find(fragments[0], start + 1)
    return None


def locate_in_any(quote: str | None, texts: list[str]) -> str | None:
    """The exact words in one of the texts, such as the answers to a question and its follow-ups. A quote may join
    words of several texts with an ellipsis; then its longest piece stands for it."""
    if exact := next((found for text in texts if (found := locate_quote(quote, text))), None):
        return exact
    if not locate_quote(quote, '\n'.join(texts)):
        return None
    pieces = [locate_quote(piece, text) for piece in _ELLIPSIS.split(quote) for text in texts]
    return max(filter(None, pieces), key=len, default=None)


def closest_words(quote: str, texts: list[str], least: int = 6) -> str | None:
    """The longest run of words that ``quote`` shares with one of the texts: what was really said when a model copied
    with slips. None when too little is shared, as in a paraphrase."""
    copied, best = [word.casefold() for word in _WORD.findall(quote)], ''
    for text in texts:
        said = list(_WORD.finditer(text))
        run = SequenceMatcher(None, copied, [word.group().casefold() for word in said], autojunk=False).find_longest_match()
        if run.size >= max(least, len(copied) // 3):
            best = max(best, text[said[run.b].start():said[run.b + run.size - 1].end()], key=len)
    return best or None
