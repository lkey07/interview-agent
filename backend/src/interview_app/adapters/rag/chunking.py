"""Cut a CV or JD into passages that keep lines whole and sections together."""

import re
from textwrap import wrap

PASSAGE_CHARS = 1200
_MARKDOWN_HEADING = re.compile(r"^#{1,6}\s+")


def _is_heading(line: str) -> bool:
    return bool(_MARKDOWN_HEADING.match(line)) or (len(line) <= 60 and line.isupper())


def split_passages(text: str, size: int = PASSAGE_CHARS) -> list[str]:
    """Passages of at most ``size`` characters, cut between lines and preferably before a heading."""
    passages: list[list[str]] = [[]]
    length = 0
    lines = [part for line in text.splitlines()
             for part in (wrap(line, size, break_on_hyphens=False) if len(line) > size else [line.rstrip()])]
    for line in lines:
        if passages[-1] and (length + len(line) + 1 > size or (_is_heading(line) and length >= size // 2)):
            # A heading at the very end belongs to what follows it.
            moved = [passages[-1].pop()] if len(passages[-1]) > 1 and _is_heading(passages[-1][-1]) else []
            passages.append(moved)
            length = sum(len(item) + 1 for item in moved)
        passages[-1].append(line)
        length += len(line) + 1
    joined = ("\n".join(_MARKDOWN_HEADING.sub("", line) for line in passage).strip() for passage in passages)
    return [re.sub(r"\n{3,}", "\n\n", passage) for passage in joined if passage]
