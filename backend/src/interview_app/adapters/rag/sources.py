"""Read the CV and JD of an interview as DocumentIntake stored them."""

import asyncio

from sqlalchemy import text

from interview_core.contracts import (
    CallContext,
    EvidenceChunk,
    SourceBundle,
    SourceDocument,
    SourceRef,
    SourceVersion,
)
from interview_core.errors import CoreError


def stored_passage(content: str, metadata: dict) -> EvidenceChunk:
    return EvidenceChunk(text=content, ref=SourceRef(
        source_id=metadata["source_id"], version=metadata["version"], chunk_id=metadata["chunk_id"], quote=content[:160]))


def stored_document(engine, owner_id: str, source_id: str, kind: str) -> SourceDocument | None:
    with engine.connect() as db:
        rows = db.execute(text("""
            SELECT document, cmetadata FROM langchain_pg_embedding
            WHERE cmetadata->>'owner_id' = :owner_id AND cmetadata->>'source_id' = :source_id
              AND cmetadata->>'document_type' = :kind
            ORDER BY CAST(cmetadata->>'chunk_index' AS integer)
        """), {"owner_id": owner_id, "source_id": source_id, "kind": kind}).all()
    if not rows:
        return None
    chunks = [stored_passage(content, metadata) for content, metadata in rows]
    return SourceDocument(
        source=SourceVersion(source_id=source_id, version=chunks[0].ref.version, kind=kind),
        chunks=chunks, complete=True, redacted=True,
        redacted_fields=sorted({field for _, metadata in rows for field in metadata["redacted_fields"]}),
        injection_detected=any(metadata["injection_detected"] for _, metadata in rows))


class IngestedSourcePort:
    """SourcePort backed by the stored passages."""

    def __init__(self, engine):
        self.engine = engine

    async def load_sources(self, ctx: CallContext, cv_id: str, jd_id: str) -> SourceBundle:
        try:
            documents = [await asyncio.to_thread(stored_document, self.engine, ctx.owner_id, source_id, kind)
                         for source_id, kind in ((cv_id, "cv"), (jd_id, "jd"))]
        except Exception as exc:
            raise CoreError("SOURCE_STORE_UNAVAILABLE", status=503, retryable=True) from exc
        if None in documents:
            raise CoreError("SOURCE_UNAVAILABLE", status=503)
        return SourceBundle(documents=documents)
