"""The text of a Word file as a reader sees it, one line per paragraph.

Made for CVs: two columns are usually a table with one cell per column, and contact details often sit in text boxes
or in the page header.
"""

from collections.abc import Iterator
from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml.ns import qn

# Settings; a text box again, for old versions of Word; and moved text at its old place.
_SKIPPED = {qn("w:pPr"), "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback", qn("w:moveFrom")}
_BREAKS = {qn("w:tab"): "\t", qn("w:ptab"): "\t", qn("w:br"): "\n", qn("w:cr"): "\n", qn("w:noBreakHyphen"): "-"}


def docx_text(path: Path) -> str:
    """Headings start with "# " and list items with "- "."""
    document = Document(str(path))
    marks = {style.style_id: mark for style in document.styles if style.type == WD_STYLE_TYPE.PARAGRAPH
             for mark, names in (("# ", ("Title", "Heading")), ("- ", ("List",))) if (style.name or "").startswith(names)}
    lines = []
    for section in document.sections[:1]:
        first = [section.first_page_header] if section.different_first_page_header_footer else []
        for header in (*first, section.header):
            if not header.is_linked_to_previous:
                lines += _lines(header._element, marks)
    return "\n".join([*lines, *_lines(document.element.body, marks)])


def _lines(node, marks: dict[str, str]) -> Iterator[str]:
    for child in node:
        if child.tag in _SKIPPED:
            continue
        if child.tag == qn("w:tbl"):
            for row in child.iter(qn("w:tr")):
                if next(row.iterancestors(qn("w:tbl"))) is child:  # Rows of a table inside a cell come with that cell.
                    yield from _row(row, marks)
        elif child.tag == qn("w:p"):
            if text := _text(child).strip():
                properties = child.find(qn("w:pPr"))
                listed = properties is not None and properties.find(qn("w:numPr")) is not None
                yield marks.get(child.style, "- " if listed else "") + text
            for box in child.iter(qn("w:txbxContent")):
                if next(box.iterancestors(qn("w:p"))) is child and not any(
                        parent.tag in _SKIPPED for parent in box.iterancestors()):
                    yield from _lines(box, marks)
        else:
            yield from _lines(child, marks)


def _row(row, marks: dict[str, str]) -> Iterator[str]:
    cells = [lines for cell in row.iter(qn("w:tc")) if next(cell.iterancestors(qn("w:tr"))) is row
             if (lines := list(_lines(cell, marks)))]
    if cells and all(len(cell) == 1 for cell in cells[:-1]):
        # What belongs together, such as "Address | 12 Main Street" or "2021 - 2023 | Company A".
        yield " | ".join([cells[0][0], *(cell[0].removeprefix("# ") for cell in cells[1:])])
        yield from cells[-1][1:]
    else:
        for cell in cells:
            yield from cell


def _text(node) -> str:
    """The words of a paragraph without those Word hides or shows elsewhere."""
    parts = []
    for child in node:
        if child.tag == qn("w:t"):
            parts.append(child.text or "")
        elif child.tag in _BREAKS:
            parts.append(_BREAKS[child.tag])
        elif child.tag not in _SKIPPED and child.tag != qn("w:txbxContent") and not _hidden(child):
            parts.append(_text(child))
    return "".join(parts)


def _hidden(run) -> bool:
    mark = run.find(f"{qn('w:rPr')}/{qn('w:vanish')}")
    return mark is not None and mark.get(qn("w:val")) not in {"0", "false", "off"}
