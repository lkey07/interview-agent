"""Read owner-scoped, redacted CV/JD chunks produced by IngestionPipeline."""

import asyncio
import json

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


class IngestedSourcePort:
    """SourcePort backed by Tài's pgvector ingestion rows.

    Only rows ingested with owner_id and source_id are eligible. Legacy rows
    without those fields are deliberately invisible to session preparation.
    """

    def __init__(self, engine):
        self.engine = engine

    def _read_document(self, owner_id: str, source_id: str, kind: str):
        with self.engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT document, cmetadata
                FROM langchain_pg_embedding
                WHERE cmetadata->>'owner_id' = :owner_id
                  AND cmetadata->>'source_id' = :source_id
                  AND cmetadata->>'document_type' = :kind
            """), {"owner_id": owner_id, "source_id": source_id, "kind": kind}).mappings().all()

        if not rows:
            return None
        chunks_by_index = {}
        versions = set()
        counts = set()
        redacted_fields = set()
        injection_detected = False
        for row in rows:
            metadata = row["cmetadata"]
            if isinstance(metadata, str):
                try:
                    metadata = json.loads(metadata)
                except json.JSONDecodeError:
                    return None
            if not isinstance(metadata, dict) or metadata.get("redacted") is not True:
                return None
            version = metadata.get("version")
            index = metadata.get("chunk_index")
            count = metadata.get("chunk_count")
            chunk_id = metadata.get("chunk_id")
            body = row["document"]
            if (not isinstance(version, str) or not version
                    or not isinstance(index, int) or isinstance(index, bool) or index < 0
                    or not isinstance(count, int) or isinstance(count, bool) or count < 1
                    or not isinstance(chunk_id, str) or not chunk_id
                    or not isinstance(body, str) or not body.strip()
                    or metadata.get("source_sha256") != version):
                return None
            versions.add(version)
            counts.add(count)
            redacted_fields.update(metadata.get("redacted_fields", []))
            injection_detected = injection_detected or metadata.get("injection_detected") is True
            if index in chunks_by_index:
                return None
            chunks_by_index[index] = (chunk_id, body)

        if (len(versions) != 1 or len(counts) != 1
                or set(chunks_by_index) != set(range(next(iter(counts))))):
            return None
        version = next(iter(versions))
        source = SourceVersion(source_id=source_id, version=version, kind=kind)
        chunks = [
            EvidenceChunk(
                ref=SourceRef(source_id=source_id, version=version,
                              chunk_id=chunks_by_index[index][0],
                              quote=chunks_by_index[index][1][:160]),
                text=chunks_by_index[index][1],
            )
            for index in sorted(chunks_by_index)
        ]
        if len({chunk.ref.chunk_id for chunk in chunks}) != len(chunks):
            return None
        return SourceDocument(source=source, chunks=chunks, complete=True, redacted=True,
                              redacted_fields=sorted(redacted_fields),
                              injection_detected=injection_detected)

    async def load_sources(self, ctx: CallContext, cv_id: str, jd_id: str) -> SourceBundle:
        if not ctx.owner_id or not cv_id or not jd_id or cv_id == jd_id:
            raise CoreError("INVALID_SOURCE_SCOPE", status=422)
        try:
            cv = await asyncio.to_thread(self._read_document, ctx.owner_id, cv_id, "cv")
            jd = await asyncio.to_thread(self._read_document, ctx.owner_id, jd_id, "jd")
        except CoreError:
            raise
        except Exception as exc:
            raise CoreError("SOURCE_STORE_UNAVAILABLE", status=503, retryable=True) from exc
        if cv is None or jd is None:
            return SourceBundle(status="unavailable", code="SOURCE_INCOMPLETE_OR_NOT_FOUND")
        return SourceBundle(status="ready", documents=[cv, jd])
