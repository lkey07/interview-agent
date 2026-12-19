"""Structure-aware README chunks with exact offsets into the saved Markdown."""

import bisect
import html
import re
from dataclasses import dataclass
from urllib.parse import quote

from markdown_it import MarkdownIt


_PARSER = MarkdownIt().enable("table")
_TREE_LINE = re.compile(r"^(?:[│| ]{0,80})[├└]──\s+\S", re.MULTILINE)
_IMAGE_ONLY = re.compile(r"(?is)^\s*(?:!\[[^]]*\]\([^)]*\)|<img\b[^>]*>)\s*$")
_EDGE = re.compile(r"^(.+?)\s*(-->|-\.->|==>|-->>|->>)\s*(.+)$")
_NODE = re.compile(r"^\s*([\w.-]+)(?:\[\((.*?)\)\]|\[(.*?)\]|\((.*?)\))?\s*$")


@dataclass(frozen=True)
class ReadmeChunk:
    content_type: str
    original_text: str
    embedding_text: str | None
    heading_path: tuple[str, ...]
    start_offset: int
    end_offset: int
    line_start: int
    line_end: int
    block_line_start: int
    block_line_end: int


@dataclass(frozen=True)
class _Block:
    kind: str
    start: int
    end: int
    heading: tuple[str, ...]
    token_start: int
    token_end: int


def _offsets(markdown: str) -> list[int]:
    positions = [0]
    for line in markdown.splitlines(keepends=True):
        positions.append(positions[-1] + len(line))
    return positions


def _trim(markdown: str, start: int, end: int) -> tuple[int, int]:
    while start < end and markdown[start].isspace():
        start += 1
    while end > start and markdown[end - 1].isspace():
        end -= 1
    return start, end


def _blocks(markdown: str, tokens: list, offsets: list[int]) -> list[_Block]:
    blocks = []
    heading: list[str] = []
    pending_heading: tuple[int, int, tuple[str, ...]] | None = None
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.level != 0 or token.map is None:
            index += 1
            continue
        if token.type == "heading_open":
            if pending_heading:
                blocks.append(_Block("prose", pending_heading[0], pending_heading[1],
                                     pending_heading[2], index, index))
            level = int(token.tag[1])
            title = tokens[index + 1].content.strip()
            heading = heading[:level - 1] + [title]
            pending_heading = (offsets[token.map[0]], offsets[token.map[1]], tuple(heading))
            index += 1
            continue
        if token.type.endswith("_close"):
            index += 1
            continue
        if token.nesting == 1:
            close_index = index + 1
            while close_index < len(tokens):
                if tokens[close_index].level == 0 and tokens[close_index].nesting == -1:
                    break
                close_index += 1
        else:
            close_index = index
        start, end = offsets[token.map[0]], offsets[token.map[1]]
        if token.type == "table_open":
            kind = "table"
        elif token.type == "fence":
            info = token.info.strip().split(maxsplit=1)[0].lower() if token.info.strip() else ""
            kind = "mermaid" if info == "mermaid" else "tree" if _TREE_LINE.search(token.content) else "code"
        elif token.type == "code_block":
            kind = "tree" if _TREE_LINE.search(token.content) else "code"
        elif token.type in {"bullet_list_open", "ordered_list_open"}:
            kind = "list"
        elif token.type == "paragraph_open" and _TREE_LINE.search(markdown[start:end]):
            kind = "tree"
        elif token.type == "html_block" and re.search(r"(?i)<table\b", markdown[start:end]):
            kind = "table"
        else:
            kind = "prose"
        if pending_heading:
            if kind == "prose" and not markdown[pending_heading[1]:start].strip():
                start = pending_heading[0]
            else:
                blocks.append(_Block("prose", pending_heading[0], pending_heading[1],
                                     pending_heading[2], index, index))
            pending_heading = None
        if not _IMAGE_ONLY.fullmatch(markdown[start:end]):
            blocks.append(_Block(kind, start, end, tuple(heading), index, close_index))
        index = close_index + 1
    if pending_heading:
        blocks.append(_Block("prose", pending_heading[0], pending_heading[1],
                             pending_heading[2], len(tokens) - 1, len(tokens) - 1))
    return blocks


def _table_rows(tokens: list, block: _Block, offsets: list[int]) -> tuple[list[str], list[tuple[int, int, list[str]]]]:
    rows = []
    in_head = False
    for token in tokens[block.token_start:block.token_end + 1]:
        if token.type == "thead_open":
            in_head = True
        elif token.type == "thead_close":
            in_head = False
        elif token.type == "tr_open" and token.map:
            rows.append([offsets[token.map[0]], offsets[token.map[1]], [], in_head])
        elif token.type == "inline" and rows:
            rows[-1][2].append(token.content.strip())
    header = next((row[2] for row in rows if row[3]), [])
    body = [(row[0], row[1], row[2]) for row in rows if not row[3]]
    return header, body


def _html_table_rows(markdown: str, block: _Block) -> tuple[list[str], list[tuple[int, int, list[str]]]]:
    raw = markdown[block.start:block.end]
    header = []
    body = []
    for row in re.finditer(r"(?is)<tr\b[^>]*>.*?</tr\s*>", raw):
        cells = [html.unescape(re.sub(r"(?s)<[^>]+>", "", cell.group(1))).strip()
                 for cell in re.finditer(r"(?is)<t[dh]\b[^>]*>(.*?)</t[dh]\s*>", row.group())]
        if not cells:
            continue
        if not header and re.search(r"(?i)<th\b", row.group()):
            header = cells
        else:
            body.append((block.start + row.start(), block.start + row.end(), cells))
    return header, body


def _describe_table(header: list[str], rows: list[list[str]], heading: tuple[str, ...]) -> str:
    prefix = " / ".join(heading)
    descriptions = []
    for row in rows:
        cells = [f"{(header[i] if i < len(header) and header[i] else f'Cột {i + 1}')}: {value}"
                 for i, value in enumerate(row) if value]
        if cells:
            descriptions.append("; ".join(cells))
    return (prefix + ". " if prefix else "") + "Bảng: " + ". ".join(descriptions)


def _node_name(value: str) -> str:
    value = re.sub(r"^\|[^|]+\|", "", value.strip())
    match = _NODE.fullmatch(value)
    if not match:
        return value
    label = next((item for item in match.groups()[1:] if item), None)
    return f"{label} ({match.group(1)})" if label else match.group(1)


def _describe_mermaid(text: str, heading: tuple[str, ...]) -> str:
    statements = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(("```", "%%", "flowchart ", "graph ", "sequenceDiagram", "subgraph ")) or line == "end":
            continue
        edge = _EDGE.fullmatch(line)
        if edge:
            statements.append(f"{_node_name(edge.group(1))} nối đến {_node_name(edge.group(3))}")
        else:
            statements.append(line)
    prefix = " / ".join(heading)
    return (prefix + ". " if prefix else "") + "Sơ đồ Mermaid: " + "; ".join(statements)


def _supported_mermaid(text: str) -> bool:
    lines = [line.strip() for line in text.splitlines()
             if line.strip() and not line.strip().startswith("```")]
    return bool(lines and (lines[0].startswith(("flowchart ", "graph "))
                           or lines[0] == "sequenceDiagram"))


def _tree_entries(text: str) -> list[tuple[int, int, str]]:
    parents: list[str] = []
    entries = []
    offset = 0
    for line_with_ending in text.splitlines(keepends=True):
        line = line_with_ending.rstrip("\r\n")
        line_offset = offset
        offset += len(line_with_ending)
        if not line.strip() or line.lstrip().startswith("```"):
            continue
        match = re.match(r"^([│| ]*)([├└]──)\s+(.+)$", line)
        if match:
            depth = len(match.group(1)) // 4 + 1
            label = match.group(3).strip()
            parents = parents[:depth]
        else:
            depth = 0
            label = line.strip()
            if label in {"text", "plaintext"}:
                continue
            parents = []
        name, _, comment = label.partition(" # ")
        name = name.strip()
        if not name:
            continue
        path = "/".join(part.rstrip("/") for part in parents[:depth] + [name])
        entries.append((line_offset, offset, f"{path}: {comment.strip()}" if comment else path))
        parents = parents[:depth] + [name]
    return entries


def _describe_tree(text: str, heading: tuple[str, ...], start: int = 0,
                   end: int | None = None) -> str:
    prefix = " / ".join(heading)
    end = len(text) if end is None else end
    entries = [entry for line_start, line_end, entry in _tree_entries(text)
               if line_start < end and line_end > start]
    return (prefix + ". " if prefix else "") + "Cây thư mục: " + "; ".join(entries)


def _line_segments(markdown: str, start: int, end: int, max_chars: int,
                   *, sentence_first: bool = False) -> list[tuple[int, int]]:
    """Split at line boundaries; only an oversized line is split at words."""
    parts = []
    cursor = start
    while cursor < end:
        target = min(end, cursor + max_chars)
        if target < end:
            sentence_boundaries = ([cursor + match.end() for match in re.finditer(
                r"(?<=[.!?])\s+", markdown[cursor:target])]
                if sentence_first else [])
            boundary = sentence_boundaries[-1] if sentence_boundaries else -1
            if boundary >= cursor + max_chars // 3:
                target = boundary
                boundary = -1
            else:
                boundary = markdown.rfind("\n", cursor + 1, target + 1)
            if boundary >= cursor + max_chars // 3:
                target = boundary + 1
            elif target == cursor + max_chars:
                boundary = markdown.rfind(" ", cursor + 1, target + 1)
                if boundary >= cursor + max_chars // 3:
                    target = boundary + 1
        trimmed = _trim(markdown, cursor, target)
        if trimmed[0] < trimmed[1]:
            parts.append(trimmed)
        cursor = target
    return parts


def _whole_line_segments(markdown: str, start: int, end: int,
                         max_chars: int) -> list[tuple[int, int]]:
    """Keep diagram/tree lines intact even when one line exceeds the target."""
    segments = []
    group_start = start
    cursor = start
    for line in markdown[start:end].splitlines(keepends=True):
        line_end = cursor + len(line)
        is_fence = line.lstrip().startswith("```")
        if cursor > group_start and line_end - group_start > max_chars and not is_fence:
            segments.append(_trim(markdown, group_start, cursor))
            group_start = cursor
        cursor = line_end
    if cursor > group_start:
        segments.append(_trim(markdown, group_start, cursor))
    return [segment for segment in segments if segment[0] < segment[1]]


def _list_segments(markdown: str, tokens: list, block: _Block,
                   offsets: list[int], max_chars: int) -> list[tuple[int, int]]:
    if block.end - block.start <= max_chars:
        return [(block.start, block.end)]
    items = [(offsets[token.map[0]], offsets[token.map[1]])
             for token in tokens[block.token_start:block.token_end + 1]
             if token.type == "list_item_open" and token.level == 1 and token.map]
    if not items:
        return _line_segments(markdown, block.start, block.end, max_chars)
    result = []
    start = items[0][0]
    end = start
    for item_start, item_end in items:
        if end > start and item_end - start > max_chars:
            result.append((start, end))
            start = item_start
        end = item_end
    result.append((start, end))
    return result


def _make(markdown: str, offsets: list[int], block: _Block, start: int, end: int,
          embedding_text: str | None = None) -> ReadmeChunk:
    start, end = _trim(markdown, start, end)
    line_start = bisect.bisect_right(offsets, start)
    line_end = bisect.bisect_right(offsets, end - 1)
    block_start = bisect.bisect_right(offsets, block.start)
    block_end = bisect.bisect_right(offsets, block.end - 1)
    return ReadmeChunk(block.kind, markdown[start:end], embedding_text, block.heading,
                       start, end, line_start, line_end, block_start, block_end)


def chunk_readme(markdown: str, *, max_chars: int = 1800) -> list[ReadmeChunk]:
    """Chunk Markdown by structure while preserving exact original source slices."""
    if max_chars < 200:
        raise ValueError("max_chars must be at least 200")
    offsets = _offsets(markdown)
    tokens = _PARSER.parse(markdown)
    chunks: list[ReadmeChunk] = []
    for block in _blocks(markdown, tokens, offsets):
        if block.kind == "table":
            header, rows = _table_rows(tokens, block, offsets)
            if not rows and tokens[block.token_start].type == "html_block":
                header, rows = _html_table_rows(markdown, block)
            if rows:
                group: list[tuple[int, int, list[str]]] = []
                for row in rows:
                    candidate = group + [row]
                    if group and len(_describe_table(header, [item[2] for item in candidate], block.heading)) > max_chars:
                        start = block.start if not chunks or chunks[-1].block_line_start != bisect.bisect_right(offsets, block.start) else group[0][0]
                        chunks.append(_make(markdown, offsets, block, start, group[-1][1],
                                            _describe_table(header, [item[2] for item in group], block.heading)))
                        group = [row]
                    else:
                        group = candidate
                if group:
                    start = block.start if not chunks or chunks[-1].block_line_start != bisect.bisect_right(offsets, block.start) else group[0][0]
                    chunks.append(_make(markdown, offsets, block, start, group[-1][1],
                                        _describe_table(header, [item[2] for item in group], block.heading)))
                continue
        if block.kind in {"mermaid", "tree"}:
            block_text = markdown[block.start:block.end]
            if len(markdown[block.start:block.end]) <= max_chars:
                segments = [(block.start, block.end)]
            else:
                segments = _whole_line_segments(markdown, block.start, block.end, max_chars)
            for start, end in segments:
                raw = markdown[start:end]
                description = (_describe_mermaid(raw, block.heading)
                               if block.kind == "mermaid" and _supported_mermaid(block_text)
                               else None if block.kind == "mermaid"
                               else _describe_tree(block_text, block.heading,
                                                   start - block.start, end - block.start))
                # A converter that cannot obtain meaningful content falls back to raw Markdown.
                if description is not None and description.endswith(("Sơ đồ Mermaid: ", "Cây thư mục: ")):
                    description = None
                chunks.append(_make(markdown, offsets, block, start, end, description))
            continue
        segments = (_list_segments(markdown, tokens, block, offsets, max_chars)
                    if block.kind == "list" else _line_segments(
                        markdown, block.start, block.end, max_chars,
                        sentence_first=block.kind == "prose"))
        for start, end in segments:
            chunks.append(_make(markdown, offsets, block, start, end))
    return chunks


def citation_url(repo_url: str, commit_sha: str, readme_path: str, chunk: ReadmeChunk) -> str:
    return (f"{repo_url}/blob/{commit_sha}/{quote(readme_path, safe='/')}?plain=1"
            f"#L{chunk.line_start}-L{chunk.line_end}")
