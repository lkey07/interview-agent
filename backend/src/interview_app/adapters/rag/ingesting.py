"""Take an uploaded CV and JD: read them, remove what an AI must not see, and store them as passages."""

import asyncio
import hashlib
import time
import unicodedata
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from uuid import uuid4

import pypdfium2 as pdfium
from fastapi import Request
from langchain_core.documents import Document
from starlette.datastructures import UploadFile

from interview_app.adapters.rag.chunking import split_passages
from interview_app.adapters.rag.docx_text import docx_text
from interview_app.adapters.rag.github_ingestion.links import document_links
from interview_app.adapters.rag.hidden_text import visible_text
from interview_app.adapters.rag.redaction import detect_names, redact_pii
from interview_app.utils.logging_config import get_logger
from interview_core.errors import CoreError
from interview_core.prompt_guard import neutralize_injection

logger = get_logger(__name__)

MAX_BYTES = 5 * 1024 * 1024


def _pdf_passages(path: Path) -> list[SimpleNamespace]:
    passages = []
    pdf = pdfium.PdfDocument(path)
    try:
        for page_number in range(len(pdf)):
            page = pdf[page_number]
            try:
                text_page = page.get_textpage()
                try:
                    content, hidden = visible_text(page, text_page)
                finally:
                    text_page.close()
            finally:
                page.close()
            passages += [SimpleNamespace(text=f"Trang {page_number + 1}:\n{part}", hidden_text=hidden > 0)
                         for part in split_passages(content)]
    finally:
        pdf.close()
    return passages


def read_passages(path: Path) -> list[SimpleNamespace]:
    try:
        if path.suffix.lower() == ".pdf":
            passages = _pdf_passages(path)
        else:
            content = path.read_text(encoding="utf-8-sig") if path.suffix.lower() == ".txt" else docx_text(path)
            passages = [SimpleNamespace(text=part, hidden_text=False) for part in split_passages(content)]
    except Exception as exc:  # Damaged, or protected with a password: trying again does not help.
        raise CoreError("DOCUMENT_TEXT_UNAVAILABLE", status=422) from exc
    if not passages:
        raise CoreError("DOCUMENT_TEXT_UNAVAILABLE", status=422)
    return passages


def screened(path: Path, kind: str, owner_id: str, source_id: str) -> list[Document]:
    """The passages of a file as they are stored: no sentence aimed at an AI, no personal data."""
    passages = read_passages(path)
    version = hashlib.sha256(path.read_bytes()).hexdigest()
    names = detect_names(passages[0].text) if kind == "cv" else []
    now, documents = time.time(), []
    for index, passage in enumerate(passages):
        # NFC so LLM quotes (always NFC) match Vietnamese text extracted as NFD.
        text, injected = neutralize_injection(unicodedata.normalize("NFC", passage.text))
        redacted = redact_pii(text, names)
        documents.append(Document(page_content=redacted.text, metadata={
            "owner_id": owner_id,
            "source_id": source_id,
            "document_type": kind,
            "version": version,
            "chunk_index": index,
            "chunk_id": f"{version[::12]}_{index}",
            "redacted_fields": sorted(redacted.counts),
            # The PDF reader drops text that a person cannot see.
            "injection_detected": injected or passage.hidden_text,
            "ingested_at": now,
        }))
    return documents


class DocumentIntake:
    def __init__(self, vector_store, github):
        self.vector_store = vector_store
        self.github = github

    @staticmethod
    async def read_file(value, kind):
        if not isinstance(value, UploadFile):
            raise CoreError(f"{kind.upper()}_REQUIRED", status=400)
        suffix = Path(value.filename or "").suffix.lower()
        if suffix not in {".pdf", ".docx", ".txt"}:
            raise CoreError("UNSUPPORTED_DOCUMENT_TYPE", status=400)
        data = await value.read(MAX_BYTES + 1)
        if not data or len(data) > MAX_BYTES:
            raise CoreError("INVALID_DOCUMENT_SIZE", status=400)
        return data, suffix

    async def ingest(self, principal, request: Request):
        form = await request.form()
        cv = await self.read_file(form.get("cv"), "cv")
        jd_file = form.get("jd")
        jd_text = form.get("jd_text")
        if (jd_file is None) == (jd_text is None):
            raise CoreError("JD_REQUIRED", status=400)
        if jd_file is not None:
            jd = await self.read_file(jd_file, "jd")
        elif isinstance(jd_text, str) and jd_text.strip():
            data = jd_text.strip().encode("utf-8")
            if len(data) > MAX_BYTES:
                raise CoreError("INVALID_DOCUMENT_SIZE", status=400)
            jd = data, ".txt"
        else:
            raise CoreError("JD_REQUIRED", status=400)

        intake_id = f"intake-{uuid4().hex}"
        cv_id, jd_id = f"{intake_id}-cv", f"{intake_id}-jd"
        documents, cv_links = [], ""
        with TemporaryDirectory(prefix="intake-") as directory:
            for kind, source_id, (content, suffix) in (("cv", cv_id, cv), ("jd", jd_id, jd)):
                path = Path(directory) / f"{kind}{suffix}"
                path.write_bytes(content)
                if kind == "cv":
                    cv_links = await asyncio.to_thread(document_links, path)
                documents += await asyncio.to_thread(screened, path, kind, principal.owner_id, source_id)
        try:
            await asyncio.to_thread(self.vector_store.add_documents, documents)  # Both, or neither.
        except Exception as exc:
            logger.exception("Could not store the uploaded documents")
            raise CoreError("DOCUMENT_INGESTION_FAILED", status=503, retryable=True) from exc

        # README intake is optional when the CV contains no GitHub repository.
        try:
            await asyncio.to_thread(self.github.ingest_cv, principal.owner_id, cv_id, cv_links)
        except Exception:
            pass
        return {"cv_id": cv_id, "jd_id": jd_id}
