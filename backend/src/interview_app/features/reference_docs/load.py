"""Download the documentation and index it: ``python -m interview_app.features.reference_docs.load [name ...]``.

Run it again to refresh. Each source is replaced in one transaction, so searches always see a
complete copy, and a source that fails to download keeps its previous version.
"""

import io
import os
import re
import sys
import tarfile
import zipfile
from collections.abc import Iterator
from html.parser import HTMLParser
from urllib.request import Request, urlopen

from sqlalchemy import create_engine, text

from interview_app.adapters.rag.chunking import split_passages

from .sources import SOURCES, DocSource

MAX_ARCHIVE_BYTES = 200_000_000
MAX_PAGE_BYTES = 2_000_000
MIN_PASSAGE_CHARS = 80
_UNDERLINED = re.compile(r"^(?P<title>\S.*)\n(?P<line>([=\-*~^\"'+#])\3{2,})[ ]*$", re.MULTILINE)
_OVERLINE = re.compile(r"(?:\A|(?<=\n\n))([=\-*~^\"'+#])\1{2,}[ ]*\n(?=\S)")
_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
# MDN macros such as {{jsxref("Array.prototype.sort()", "sort()")}}: keep the label.
_MACRO = re.compile(r'\{\{\s*\w+\(\s*"([^"]*)"(?:\s*,\s*"([^"]*)")?[^}]*\}\}|\{\{[^}]*\}\}')
# A page in an llms-full.txt: its title, then its address.
_PAGE_START = re.compile(r"^# .+\nSource: (\S+)\n", re.MULTILINE)
_TITLE = re.compile(r"^title:\s*[\"']?(.+?)[\"']?\s*$", re.MULTILINE)


class _Html(HTMLParser):
    """Readable text of a documentation page, with headings marked as in Markdown."""

    BLOCKS = frozenset(["p", "div", "li", "tr", "dt", "dd", "pre", "table", "ul", "ol", "dl", "h1", "h2", "h3", "h4", "h5"])

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.skipped = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head") or (tag == "div" and dict(attrs).get("class") in ("navheader", "navfooter", "toc")) or self.skipped and tag == "div":
            self.skipped += 1
        elif tag in self.BLOCKS:
            self.parts.append("\n# " if tag in ("h1", "h2", "h3", "h4", "h5") else "\n")

    def handle_endtag(self, tag):
        if self.skipped and tag in ("script", "style", "head", "div"):
            self.skipped -= 1
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skipped:
            self.parts.append(data)


def to_markdown(raw: str, path: str) -> str:
    """One page as text whose headings start with ``#``; code blocks are kept."""
    if path.endswith(".html"):
        parser = _Html()
        parser.feed(raw)
        return re.sub(r"\n\s*\n+", "\n\n", "".join(parser.parts)).replace("\xa0", " ")
    if path.endswith(".md"):
        raw = _MACRO.sub(lambda match: match[2] or match[1] or "", raw)
        front = _FRONT_MATTER.match(raw)
        title = _TITLE.search(front[1]) if front else None
        return (f"# {title[1]}\n\n" if title else "") + (raw[front.end():] if front else raw)
    return _UNDERLINED.sub(lambda match: "# " + match["title"], _OVERLINE.sub("", raw))


def page_passages(raw: str, path: str) -> Iterator[tuple[str, str]]:
    """(title, text) of every section, long sections cut between lines."""
    page, section, lines, fenced = "", "", [], False

    def flush():
        title = " › ".join(dict.fromkeys(part for part in (page, section) if part))
        for body in split_passages("\n".join(lines)):
            if len(body) >= MIN_PASSAGE_CHARS:
                yield title[:300], body

    for line in to_markdown(raw, path).splitlines():
        fenced ^= line.lstrip().startswith("```")
        heading = None if fenced else re.match(r"#{1,4}\s+(.+)", line)  # "# comment" inside code is not one.
        if heading:
            yield from flush()
            lines = []
            section = re.sub(r"\s*\{[^}]*\}\s*$|[`*¶]", "", heading[1]).strip()
            page = page or section
        else:
            lines.append(line)
    yield from flush()


def read_pages(source: DocSource, data: bytes) -> Iterator[tuple[str, str, str]]:
    """(path, url, text) of the pages of an archive that belong to the documentation."""
    if source.archive.endswith("llms-full.txt"):
        everything = data.decode("utf-8", "replace")
        starts = list(_PAGE_START.finditer(everything))
        for start, after in zip(starts, [*starts[1:], None]):
            if url := source.page_url(start[1]):
                page = everything[start.start():after.start() if after else None]
                yield f"{start[1]}.md", url, page.replace(f"\nSource: {start[1]}\n", "\n", 1)
        return
    if source.archive.endswith(".tar.gz"):
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            for member in archive:
                path = member.name.partition("/")[2]
                if member.isfile() and member.size <= MAX_PAGE_BYTES and (url := source.page_url(path)):
                    yield path, url, archive.extractfile(member).read().decode("utf-8", "replace")
        return
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for info in archive.infolist():
            path = info.filename.partition("/")[2]
            if not info.is_dir() and info.file_size <= MAX_PAGE_BYTES and (url := source.page_url(path)):
                yield path, url, archive.read(info).decode("utf-8", "replace")


def load(engine, source: DocSource, data: bytes) -> int:
    rows = [{"source": source.name, "title": title.replace("\0", ""), "url": url, "body": body.replace("\0", "")}
            for path, url, raw in read_pages(source, data) for title, body in page_passages(raw, path)]
    if not rows:
        raise ValueError(f"No documentation pages found for {source.name}; its layout may have changed")
    with engine.begin() as db:
        db.execute(text("DELETE FROM reference_passages WHERE source = :source"), {"source": source.name})
        db.execute(text("INSERT INTO reference_passages (source, title, url, body) VALUES (:source, :title, :url, :body)"),
                   rows)
    return len(rows)


def download(url: str) -> bytes:
    with urlopen(Request(url, headers={"User-Agent": "interview-agent"}), timeout=120) as response:
        data = response.read(MAX_ARCHIVE_BYTES + 1)
    if len(data) > MAX_ARCHIVE_BYTES:
        raise ValueError(f"{url} is larger than expected")
    return data


def main(names: list[str]) -> int:
    unknown = set(names) - SOURCES.keys()
    if unknown:
        print(f"Unknown: {', '.join(sorted(unknown))}. Choose from: {', '.join(SOURCES)}")
        return 2
    engine, failed = create_engine(os.environ["DATABASE_URL"]), 0
    for source in (SOURCES[name] for name in names or SOURCES):
        try:
            print(f"{source.name}: {load(engine, source, download(source.archive))} passages", flush=True)
        except Exception as exc:
            failed += 1
            print(f"{source.name}: failed, previous version kept ({type(exc).__name__}: {exc})", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
