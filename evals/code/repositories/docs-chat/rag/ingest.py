from pathlib import Path

from pypdf import PdfReader

from .store import add_chunks

CHUNK_SIZE = 1000


def read_pdf(path: Path) -> str:
    return "".join(page.extract_text() for page in PdfReader(path).pages)


def split(text: str) -> list[str]:
    return [text[start:start + CHUNK_SIZE] for start in range(0, len(text), CHUNK_SIZE)]


def ingest(folder: str) -> int:
    total = 0
    for path in Path(folder).glob("*.pdf"):
        chunks = split(read_pdf(path))
        add_chunks([f"{path.stem}-{number}" for number in range(len(chunks))], chunks, path.name)
        total += len(chunks)
    return total
