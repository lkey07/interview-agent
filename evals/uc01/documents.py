"""Shared DOCX text extraction for UC-01 evaluation fixtures, including table layouts."""

from docx import Document


def read_docx_text(path) -> str:
    document = Document(path)
    parts = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.extend(paragraph.text for paragraph in cell.paragraphs if paragraph.text.strip())
    return "\n".join(parts)
