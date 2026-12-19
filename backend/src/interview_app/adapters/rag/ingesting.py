from interview_app.adapters.rag.embedding import add_document
from interview_app.adapters.rag.hidden_text import visible_text
from interview_app.utils.logging_config import get_logger
from sqlalchemy import text
from langchain_postgres import PGVector
from interview_app.utils.db_connect import create_vector_store, create_db_engine
import hashlib
from pathlib import Path
from textwrap import wrap
from types import SimpleNamespace
from dotenv import load_dotenv

from interview_core.errors import CoreError

load_dotenv()

logger = get_logger(__name__)


def _extract_pdf_chunks(path: Path) -> list[SimpleNamespace]:
    import pypdfium2 as pdfium

    chunks = []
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
            for part in wrap(content, width=1200, replace_whitespace=False,
                             break_long_words=True, break_on_hyphens=False):
                chunks.append(SimpleNamespace(text=f"Trang {page_number + 1}:\n{part}",
                                              hidden_text=hidden > 0))
    finally:
        pdf.close()
    if not chunks:
        raise CoreError("DOCUMENT_TEXT_UNAVAILABLE", status=422)
    return chunks

class IngestionPipeline:
    def __init__(self,engine, vector_store : PGVector):
        self.vector_store = vector_store
        self.engine = engine

    @staticmethod
    def _calculate_sha256(file_path: Path) -> str:
        return hashlib.sha256(file_path.read_bytes()).hexdigest()

    def _is_document_exists(self, source_sha256: str) -> bool:
            try:
                with self.engine.connect() as conn:
                    query = text("""
                        SELECT 1 
                        FROM langchain_pg_embedding 
                        WHERE cmetadata->>'source_sha256' = :hash 
                        LIMIT 1
                    """)
                    result = conn.execute(query, {"hash": source_sha256}).fetchone()
                    return result is not None
                
            except Exception as e:
                logger.warning(f"Failed to check document existence: {e}")
                return False

    def _owned_source_hashes(self, owner_id: str, source_id: str) -> set[str]:
        # A source ID identifies one uploaded document for one owner. A reused ID
        # with different bytes must not silently mix two versions in load_sources.
        with self.engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT DISTINCT cmetadata->>'source_sha256' AS source_sha256
                FROM langchain_pg_embedding
                WHERE cmetadata->>'owner_id' = :owner_id
                  AND cmetadata->>'source_id' = :source_id
            """), {"owner_id": owner_id, "source_id": source_id})
            return {row.source_sha256 for row in rows}

    def ingest_document(self, file_path: str | Path, document_type: str, known_names: list[str] | None = None,
                        *, owner_id: str | None = None, source_id: str | None = None):
        if (owner_id is None) != (source_id is None):
            raise ValueError("owner_id and source_id must be supplied together")
        if owner_id is not None and (not owner_id.strip() or not source_id.strip()):
            raise ValueError("owner_id and source_id must be nonempty")
        if document_type not in {"cv", "jd"}:
            raise ValueError("document_type must be 'cv' or 'jd'")
        path = Path(file_path).resolve()
        logger.info("Starting document ingestion")
        try:
            # Hash file path
            source_sha256 = self._calculate_sha256(path)

            # Check if the document already exists in the vectordatabase
            if owner_id is not None:
                existing = self._owned_source_hashes(owner_id, source_id)
                if existing and existing != {source_sha256}:
                    raise ValueError("source_id already refers to a different document")
                exists = bool(existing)
            else:
                exists = self._is_document_exists(source_sha256)
            if exists:
                logger.info(f"Document already exists (skipped): {path.name}")
                return []

            # Process the document
            if path.suffix.lower() == ".txt":
                content = path.read_text(encoding="utf-8-sig").strip()
                chunks = [SimpleNamespace(text=content[index:index + 1200])
                          for index in range(0, len(content), 1200)]
            elif path.suffix.lower() == ".pdf":
                chunks = _extract_pdf_chunks(path)
            else:
                from .parsing import load_document
                from .chunking import chunk_document
                chunks = chunk_document(load_document(path))

            ids = add_document(
                vector_store = self.vector_store,
                source_uri=path.as_uri(),
                filename=path.name,
                document_type=document_type,
                source_sha256=source_sha256,
                chunks=chunks,
                known_names=known_names,
                owner_id=owner_id,
                source_id=source_id,
            )
            logger.info("Document ingestion completed", extra={"document_filename": path.name, "chunk_count": len(ids)})
            return ids
        except Exception as e:
            logger.exception(f"Document ingestion failed: {e}")
            raise
