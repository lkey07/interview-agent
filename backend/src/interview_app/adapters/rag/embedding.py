import time
import unicodedata

from dotenv import load_dotenv
from langchain_core.documents import Document
from langchain_postgres import PGVector

from interview_app.adapters.rag.redaction import detect_names, redact_pii
from interview_app.utils.logging_config import get_logger
from interview_core.prompt_guard import neutralize_injection

load_dotenv()
logger = get_logger(__name__)


def convert(source_uri, filename, document_type, source_sha256, chunks, known_names=None,
            *, owner_id=None, source_id=None) -> list[Document]:
    docs = []
    if document_type == "cv":
        known_names = [*(known_names or []), *detect_names(chunks[0].text)]
    for i, chunk in enumerate(chunks):
        # Loại chỉ dẫn nhắm vào AI rồi che PII trước khi text đi vào embedding và vector database.
        # NFC so LLM quotes (always NFC) match Vietnamese text extracted as NFD.
        text, injected = neutralize_injection(unicodedata.normalize("NFC", chunk.text))
        redacted = redact_pii(text, known_names)
        metadata = {
            "source_uri": source_uri,
            "filename": filename,
            "document_type": document_type,
            "source_sha256": source_sha256,
            "chunk_index": i,
            "chunk_id": f"{source_sha256[::12]}_{i}",
            "pii_redacted": redacted.redacted,
            "redacted_fields": sorted(redacted.counts),
            # hidden_text is set by the PDF reader when it dropped text the reader cannot see.
            "injection_detected": injected or getattr(chunk, "hidden_text", False),
        }
        if owner_id is not None and source_id is not None:
            metadata.update(owner_id=owner_id, source_id=source_id, ingested_at=time.time(),
                            version=source_sha256, chunk_count=len(chunks), redacted=True,
                            application_id=source_id[:-3])
        docs.append(Document(page_content=redacted.text, metadata=metadata))
    return docs

def validate_input(document_type, chunks):
    if document_type not in {"cv", "jd"}:
        raise ValueError("document_type must be 'cv' or 'jd'")
    if not chunks:
        raise ValueError("Cannot add a document without chunks")


def add_document(vector_store : PGVector, source_uri : str, filename : str, document_type : str, source_sha256 : str, chunks : list, known_names : list[str] | None = None,
                 *, owner_id: str | None = None, source_id: str | None = None) -> list[str]:

    validate_input(document_type, chunks)

    if (owner_id is None) != (source_id is None):
        raise ValueError("owner_id and source_id must be supplied together")
    docs = convert(source_uri, filename, document_type, source_sha256, chunks, known_names,
                   owner_id=owner_id, source_id=source_id)
    redacted_chunks = sum(1 for d in docs if d.metadata["pii_redacted"])
    logger.info("PII redaction completed", extra={"redacted_chunks": redacted_chunks, "total_chunks": len(docs)})

    try: 
        ids = vector_store.add_documents(docs)
        logger.info("Document chunks added to vector store", extra= {"source_uri" : source_uri, "chunk_count": len(ids)})
        return ids
    
    except Exception:
        logger.exception("Failed to add document to vector store")
        raise
