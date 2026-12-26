"""Download the documentation and index it: ``python -m interview_app.features.reference_docs.load [name ...]``.

Run it again to refresh. Each source is replaced in one transaction, so searches always see a
complete copy, and a source that fails to download keeps its previous version.
"""

import html
import io
import os
import posixpath
import re
import sys
import tarfile
import zipfile
from collections.abc import Callable, Iterator
from html.parser import HTMLParser
from urllib.request import Request, urlopen

from sqlalchemy import create_engine, text

from interview_app.adapters.rag.chunking import split_passages

from .sources import SOURCES, DocSource

MAX_ARCHIVE_BYTES = 400_000_000
MAX_PAGE_BYTES = 2_000_000
MIN_PASSAGE_CHARS = 80
_UNDERLINED = re.compile(r"^(?P<title>\S.*)\n(?P<line>([=\-*~^\"'+#])\3{2,})[ ]*$", re.MULTILINE)
_OVERLINE = re.compile(r"(?:\A|(?<=\n\n))([=\-*~^\"'+#])\1{2,}[ ]*\n(?=\S)")
_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---[ ]*\n", re.DOTALL)
# MDN macros such as {{jsxref("Array.prototype.sort()", "sort()")}} and those of Hugo, such as
# {{< glossary_tooltip text="Pods" term_id="pod" >}}: keep the label.
_MACRO = re.compile(r'\{\{\s*\w+\(\s*"([^"]*)"(?:\s*,\s*"([^"]*)")?[^}]*\}\}|\{\{<\s*glossary_tooltip[^>]*?text="([^"]*)"[^>]*>\}\}|\{\{[^}]*\}\}')
# Comments such as licences and version histories, a script above the text of a page, and lines that only
# tell the site of the project what to include or how to show the text around them.
_NOT_TEXT = re.compile(r"^<!--.*?-->[ ]*\n?|\A\s*<script\b.*?</script>|^[ ]*\{% (?:include\w*|(?:end)?capture)\b.*?%\}|^(?:[ ]*:::|\[!INCLUDE|\{:)[^\n]*\n?",
                       re.DOTALL | re.MULTILINE)
# Where a page of Microsoft shows the text of another file, often only the name of a product.
_INCLUDE = re.compile(r"\[!INCLUDE ?\[[^\]]*\] ?\(([^)~]+\.md)\)\]", re.IGNORECASE)
# Links of the .NET documentation by the name of a class or method.
_XREF = re.compile(r"<xref:([\w.]+)[^>]*>")
# Comments, labels and directives of one line above the title of a reStructuredText page.
_ABOVE_TITLE = re.compile(r"\A(?:[ ]*\.\. .*\n(?:[ ]{2,}.*\n)*\n*)+")
# The mark beside a heading that links to it.
_HEADING_LINK = re.compile(r'<a\b[^>]*class="(?:headerlink|id_link)"[^>]*>.*?</a>')
# AsciiDoc: anchors, attributes and block marks, and links with a label.
_ADOC_MARK = re.compile(r"^(?:\[[^\n]*\]|:[\w-]+:.*|={4,}|\+|include::.*)$\n?", re.MULTILINE)
_ADOC_LINK = re.compile(r"(?:xref:|link:|https?://)[^\s\[\]]+\[([^\]]*)\]")
# A declaration of a Go package with the comment above it.
_GO_DOC = re.compile(r"^((?://.*\n)+)((?:package|func|type|var|const) .*(?:(?<=[{(])\n(?:.*\n)*?[)}])?)", re.MULTILINE)
_GO_NAME = re.compile(r"(?:func (?:\(\w* ?\*?(\w+)[^)]*\) )?|type |var |const |package )(\w+)")
# A Java class or a member of it with the comment above it.
_JAVA_DOC = re.compile(r"^( {4})?/\*\*\n((?:(?!\*/).)*)\*/\s*(?:@[^\n]*\n\s*)*([^@\s][^;{]*)[;{]", re.DOTALL | re.MULTILINE)
_JAVA_NAME = re.compile(r"\b(?:class|interface|enum|record) (\w+)|(\w+)\s*\(|(\w+)\s*(?:=.*)?$", re.DOTALL)
_JAVA_TAG = re.compile(r"\{@(\w+)\s*((?:[^{}]|\{[^{}]*\})*)\}")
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


def _go_docs(raw: str, path: str) -> str:
    """What a Go file says about its package and everything it exports; Go keeps its documentation in the source."""
    parts = [f"# Go package {path.removeprefix('src/').rpartition('/')[0]}"]
    for comment, declaration in _GO_DOC.findall(raw):
        name = _GO_NAME.match(declaration)
        if name and (declaration.startswith("package ") or name[2][0].isupper()):
            body = declaration if declaration.startswith("type ") else declaration.partition("\n")[0].rstrip(" {(")
            said = re.sub(r"(?m)^// ?", "", comment)
            parts.append(f"## {f'{name[1]}.' if name[1] else ''}{name[2]}\n\n{said}\n```go\n{body}\n```")
    return "\n\n".join(parts) if len(parts) > 1 else ""


def _java_text(comment: str) -> str:
    """A Javadoc comment as it reads, with what a method returns and throws but not its parameters."""
    def inline(match):
        if match[1] in ("link", "linkplain"):
            target, _, label = re.sub(r"\s+", " ", match[2]).partition(" ")
            return html.escape(label or target.lstrip("#").replace("#", "."))
        if match[1] == "inheritDoc":
            return ""
        return html.escape(match[2].partition(":\n")[2] if match[1] == "snippet" else match[2])

    text, *tags = re.split(r"^@", re.sub(r"(?m)^ *\* ?", "", comment), flags=re.MULTILINE)
    said = [re.sub(r"\A(\w+)", lambda match: match[1].capitalize() + "s:" if match[1] == "return" else "Throws", tag)
            for tag in tags if tag.startswith(("return", "throws"))]
    notes = [tag.partition(" ")[2] or tag.partition("\n")[2] for tag in tags if tag.startswith(("implNote", "implSpec", "apiNote"))]
    parser = _Html()
    parser.feed(_JAVA_TAG.sub(inline, "\n".join([text, *notes, *said])))
    return "".join(parser.parts)


def _java_docs(raw: str, path: str) -> str:
    """What a Java file says about its class and everything it exports, as Javadoc shows it."""
    package, _, name = path.partition("/classes/")[2].removesuffix(".java").rpartition("/")
    parts = [f"# Java {package.replace('/', '.')}.{name}"]
    in_interface = re.search(rf"^public (?:\w+ )*@?interface {name}\b", raw, re.MULTILINE)
    for indent, comment, declaration in _JAVA_DOC.findall(raw):
        found = _JAVA_NAME.search(declaration)
        if found and (re.match(r"public|protected", declaration) or indent and in_interface and not declaration.startswith("private")):
            member = next(filter(None, found.groups()))
            title = f"{name}.{member}" if indent else name
            parts.append(f"## {title}\n\n{_java_text(comment)}\n```java\n{re.sub(chr(92) + 's+', ' ', declaration).strip()}\n```")
    return "\n\n".join(parts) if len(parts) > 1 else ""


def to_markdown(raw: str, path: str) -> str:
    """One page as text whose headings start with ``#``; code blocks are kept."""
    raw = raw.removeprefix("\ufeff")
    if path.endswith(".go"):
        return _go_docs(raw, path)
    if path.endswith(".java"):
        return _java_docs(raw, path)
    if path.endswith(".adoc") and re.search(r"^= \S", raw, re.MULTILINE):
        raw = re.sub(r"^-{4,}$", "```", _ADOC_LINK.sub(r"\1", _ADOC_MARK.sub("", raw)), flags=re.MULTILINE)
        return re.sub(r"^=+(?= \S)", lambda match: "#" * len(match[0]), raw, flags=re.MULTILINE)
    if path.endswith(".html"):
        parser = _Html()
        article = re.search(r"<article\b.*</article>", raw, re.DOTALL)  # Beside it are menus.
        parser.feed(_HEADING_LINK.sub("", article[0] if article else raw))
        return re.sub(r"\n\s*\n+", "\n\n", "".join(parser.parts)).replace("\xa0", " ")
    if path.endswith((".md", ".mdx")):
        raw = _XREF.sub(r"\1", _MACRO.sub(lambda match: match[2] or match[1] or match[3] or "", raw))
        front = _FRONT_MATTER.match(raw)
        title = _TITLE.search(front[1]) if front else None
        body = _NOT_TEXT.sub("", raw[front.end():] if front else raw)
        if not title and not re.search(r"^# \S", body, re.MULTILINE):  # Pages of single commands have no title at all.
            return f"# {path.rpartition('/')[2].rpartition('.')[0]}\n\n{body}"
        return (f"# {title[1]}\n\n" if title else "") + body
    return _UNDERLINED.sub(lambda match: "# " + match["title"], _OVERLINE.sub("", _ABOVE_TITLE.sub("", raw)))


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


def _with_includes(raw: str, path: str, read: Callable[[str], str]) -> str:
    """A page with the text of the files it includes, except the banners that list versions."""
    def included(match):
        if "applies-" in match[1]:
            return ""
        file = posixpath.normpath(posixpath.join(posixpath.dirname(path), match[1]))
        try:
            text = read(file).removeprefix("\ufeff")
        except KeyError:
            return match[0]
        front = _FRONT_MATTER.match(text)
        return _with_includes(text[front.end():] if front else text, file, read).strip()
    return _INCLUDE.sub(included, raw)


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
        top = os.path.commonprefix(archive.namelist()).rpartition("/")[0]  # Archives of whole sites have no top folder.
        folder = f"{top.partition('/')[0]}/" if top else ""

        def read(path):
            return archive.read(folder + path).decode("utf-8", "replace")

        for info in archive.infolist():
            path = info.filename.removeprefix(folder)
            if not info.is_dir() and info.file_size <= MAX_PAGE_BYTES and (url := source.page_url(path)):
                yield path, url, _with_includes(read(path), path, read)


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
