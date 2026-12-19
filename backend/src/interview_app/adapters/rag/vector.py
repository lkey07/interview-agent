"""PGVector ingestion and scoped retrieval adapted from feature/improve-retrieval.

The vector store is created lazily so health and consent can report a useful
status before PostgreSQL and embedding credentials are configured.
"""

import os

from langchain_core.documents import Document

from interview_core.contracts import EvidenceChunk
from interview_core.errors import CoreError


class VectorUnavailable(RuntimeError):
    pass


class VectorGateway:
    def __init__(self, vectorstore=None):
        self._vectorstore = vectorstore

    def get(self):
        if self._vectorstore is None:
            if not os.getenv("DATABASE_URL") or not os.getenv("GEMINI_EMBEDDING_API_KEY"):
                raise VectorUnavailable("Cần DATABASE_URL và GEMINI_EMBEDDING_API_KEY để nạp CV/JD vào pgvector.")
            try:
                from interview_app.utils.db_connect import (
                    create_db_engine,
                    create_vector_store,
                )

                self._vectorstore = create_vector_store(
                    create_db_engine(), os.getenv("INTERVIEW_VECTOR_COLLECTION", "interview_sources_gemini")
                )
            except Exception as exc:
                raise VectorUnavailable("Không kết nối được PostgreSQL/pgvector hoặc dịch vụ embedding.") from exc
        return self._vectorstore

    async def index_bundle(self, owner_id, intake_id, bundle):
        vectorstore = self.get()
        documents = [
            Document(
                page_content=chunk.text,
                metadata={
                    "application_id": intake_id,
                    "owner_id": owner_id,
                    "document_type": doc.source.kind,
                    "source_id": doc.source.source_id,
                    "version": doc.source.version,
                    "chunk_id": chunk.ref.chunk_id,
                },
            )
            for doc in bundle.documents
            for chunk in doc.chunks
        ]
        try:
            return vectorstore.add_documents(documents)
        except Exception as exc:
            if getattr(exc, "status_code", None) == 401:
                raise VectorUnavailable("GEMINI_EMBEDDING_API_KEY bị từ chối. Hãy kiểm tra khóa và khởi động lại backend.") from exc
            raise VectorUnavailable("Không thể tạo embedding hoặc lưu CV/JD vào pgvector.") from exc

    async def delete_ids(self, ids):
        if ids:
            self.get().delete(ids=ids)

    async def search(self, query, metadata_filter, limit):
        try:
            vectorstore = self.get()
            return vectorstore.similarity_search_with_relevance_scores(query, k=limit, filter=metadata_filter)
        except Exception as exc:
            raise CoreError("RETRIEVAL_UNAVAILABLE", status=503, retryable=True) from exc


class ScopedProfileSearch:
    """ProfileSearchPort: verify owner, source version and exact chunk text."""

    def __init__(self, source, vector):
        self.source, self.vector = source, vector

    async def search(self, ctx, scope, query: str, limit: int) -> list[EvidenceChunk]:
        if limit < 1 or not query.strip():
            return []
        # Per-answer retrieval covers the CV and JD; README chunks were chosen during preparation
        # and stay attached to the questions that cite them (see RetrievedContext).
        cv_jd = [source for source in scope.sources if source.kind in {"cv", "jd"}]
        by_kind = {source.kind: source for source in cv_jd}
        if len(cv_jd) != 2 or set(by_kind) != {"cv", "jd"}:
            raise CoreError("RETRIEVAL_SCOPE_MISMATCH", status=422)
        bundle = await self.source.load_sources(ctx, by_kind["cv"].source_id, by_kind["jd"].source_id)
        known = {
            (doc.source.source_id, doc.source.version, chunk.ref.chunk_id): chunk
            for doc in bundle.documents
            for chunk in doc.chunks
        }
        if any(doc.source.version != by_kind[doc.source.kind].version for doc in bundle.documents):
            raise CoreError("RETRIEVAL_SCOPE_MISMATCH", status=422)
        intake_id = by_kind["cv"].source_id[:-3]
        ranked = []
        for kind in ("cv", "jd"):
            item = by_kind[kind]
            results = await self.vector.search(
                query,
                {
                    "application_id": intake_id,
                    "owner_id": ctx.owner_id,
                    "document_type": kind,
                    "source_id": item.source_id,
                    "version": item.version,
                },
                limit,
            )
            for document, score in results:
                metadata = document.metadata
                key = (metadata.get("source_id"), metadata.get("version"), metadata.get("chunk_id"))
                canonical = known.get(key)
                if (
                    canonical is None
                    # EvidenceChunk strips surrounding whitespace when loading stored text.
                    or document.page_content.strip() != canonical.text
                    or metadata.get("owner_id") != ctx.owner_id
                    or metadata.get("application_id") != intake_id
                    or metadata.get("document_type") != kind
                ):
                    raise CoreError("RETRIEVAL_SCOPE_MISMATCH", status=502)
                ranked.append((float(score) if score is not None else 0.0, canonical))
        ranked.sort(key=lambda pair: pair[0], reverse=True)
        return [chunk for _, chunk in ranked[:limit]]
