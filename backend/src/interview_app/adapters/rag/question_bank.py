"""Retrieve framework and question records from the active private catalog."""
import asyncio
import threading
import time
from itertools import zip_longest

from langchain_core.documents import Document

from interview_app.features.knowledge.catalog import load_catalog
from interview_app.utils.logging_config import get_logger
from interview_core.contracts import (
    BankQuestion,
    CompetencyDefinition,
    CompetencyFramework,
)
from interview_core.errors import CoreError

logger = get_logger(__name__)


class VectorKnowledgePort:
    def __init__(self, vector_store, catalog=None, *, rate_limit_wait: float = 65.0, max_rate_limit_retries: int = 5):
        self.store = vector_store
        self.catalog = catalog or load_catalog()
        self._lock = threading.Lock()
        self._ready = False
        self._rate_limit_wait = rate_limit_wait
        self._max_rate_limit_retries = max_rate_limit_retries
        self.fallback_count = 0
        self.documents = {}
        # UC-11: questions an administrator approved through the interview-kb review queue. They
        # live in the database, not in the private catalog files, and are indexed next to them.
        self.overlay = {}
        self.semantic = True  # similar_questions ranks by embedding distance
        # PGVector uses a primary key shared across collections.
        self.namespace = getattr(vector_store, "collection_name", "interview_knowledge_v2")
        for kind, records in [("competency", self.catalog.competencies), ("question", self.catalog.questions)]:
            for key, row in records.items():
                doc = self._document(kind, key, row)
                self.documents[doc.id] = doc

    def _document(self, kind, key, row):
        metadata = {"kind": kind, "role": row.role, "level": row.level,
                        "competency_id": row.competency_id, "bank_version": self.catalog.version}
        if kind == "question":
            metadata.update(question_id=key, language=row.language, difficulty=row.difficulty,
                            question_type=row.type)
            content = row.text
        else:
            content = row.description
        doc_id = f"{self.namespace}:{self.catalog.version}:{kind}:{key}"
        return Document(id=doc_id, page_content=content, metadata=metadata)

    def question(self, question_id):
        return self.catalog.questions.get(question_id) or self.overlay.get(question_id)

    def _write(self, docs):
        total_batches = (len(docs) + 31) // 32
        for batch_num, offset in enumerate(range(0, len(docs), 32), 1):
            batch = docs[offset:offset + 32]
            for attempt in range(self._max_rate_limit_retries + 1):
                try:
                    self.store.add_documents(batch, ids=[doc.id for doc in batch])
                    break
                except Exception as exc:
                    limited = "429" in str(exc) or "RESOURCE_EXHAUSTED" in str(exc)
                    if not limited or attempt == self._max_rate_limit_retries:
                        raise
                    logger.warning(
                        "Knowledge indexing rate limited (batch %d/%d); retrying in %.0fs",
                        batch_num, total_batches, self._rate_limit_wait,
                    )
                    time.sleep(self._rate_limit_wait)

    def _apply_overlay(self, questions):
        wanted = {}
        for q in questions:
            if q.question_id in self.catalog.questions:
                raise ValueError(f"Approved question {q.question_id} collides with a catalog id")
            wanted[q.question_id] = q
        docs = {doc.id: doc for doc in (self._document("question", key, q) for key, q in wanted.items())}
        old_ids = {self._document("question", key, q).id for key, q in self.overlay.items()}
        with self._lock:
            # Unlist first: a document missing from ``documents`` can no longer be returned.
            removed = sorted(old_ids - docs.keys())
            for doc_id in removed:
                self.documents.pop(doc_id, None)
            current = {doc.id: doc for doc in self.store.get_by_ids(list(docs))} if docs else {}
            changed = [doc for key, doc in docs.items() if key not in current
                       or current[key].metadata != doc.metadata or current[key].page_content != doc.page_content]
            if changed:
                self._write(changed)
            # List only after the store holds them, so a search never expects a missing document.
            self.documents.update(docs)
            self.overlay = wanted
        if removed:
            try:
                self.store.delete(ids=removed)
            except Exception:
                logger.warning("Could not delete %d retired questions from the vector store", len(removed))
        return {"indexed": len(changed), "removed": len(removed), "active": len(wanted)}

    async def apply_overlay(self, questions):
        """Make the approved questions searchable (and retired ones unsearchable)."""
        try:
            return await asyncio.to_thread(self._apply_overlay, list(questions))
        except ValueError:
            raise
        except Exception as exc:
            raise CoreError("QUESTION_BANK_UNAVAILABLE", status=503, retryable=True) from exc

    def _similar(self, text, competency_id, level, k):
        search = getattr(self.store, "similarity_search_with_score", None)
        if search is None:
            return []
        hits = search(text, k=k, filter={"kind": "question", "competency_id": competency_id, "level": level,
                                             "bank_version": self.catalog.version})
        return [(doc.metadata.get("question_id"), float(score)) for doc, score in hits
                if doc.id in self.documents]

    async def similar_questions(self, text, competency_id, level, k=3):
        """(question_id, cosine distance) of the closest bank questions, nearest first."""
        try:
            return await asyncio.to_thread(self._similar, text, competency_id, level, k)
        except Exception:
            logger.warning("Near-duplicate search failed; reviewers see no similar questions")
            return []

    def _index(self):
        with self._lock:
            if self._ready:
                return
            current = {doc.id: doc for doc in self.store.get_by_ids(list(self.documents))}
            changed = [doc for key, doc in self.documents.items() if key not in current
                       or current[key].metadata != doc.metadata or current[key].page_content != doc.page_content]
            self._write(changed)
            self._ready = True

    async def ensure_index(self):
        if self._ready:
            return
        try:
            await asyncio.to_thread(self._index)
        except Exception as exc:
            raise CoreError("QUESTION_BANK_UNAVAILABLE", status=503, retryable=True) from exc

    async def _retrieve(self, query, filters, limit):
        await self.ensure_index()
        filters = dict(filters, bank_version=self.catalog.version)
        eligible = {
            doc.id: doc for doc in self.documents.values()
            if all(doc.metadata.get(key) == value for key, value in filters.items())
        }
        if not eligible:
            return []
        id_field = "question_id" if filters["kind"] == "question" else "competency_id"
        filters[id_field] = {"$in": [doc.metadata[id_field] for doc in eligible.values()]}
        hits = None
        last_exc = None
        for attempt in range(3):
            try:
                hits = await asyncio.to_thread(self.store.similarity_search, query, k=limit, filter=filters)
                break
            except Exception as exc:
                last_exc = exc
                limited = "429" in str(exc) or "RESOURCE_EXHAUSTED" in str(exc)
                if not limited:
                    raise CoreError("QUESTION_BANK_UNAVAILABLE", status=503, retryable=True) from exc
                if attempt < 2:
                    wait_s = min(self._rate_limit_wait, 2.0 * (attempt + 1))
                    logger.warning(
                        "Knowledge retrieval rate limited (attempt %d/3); retrying in %.1fs",
                        attempt + 1, wait_s,
                    )
                    if wait_s > 0:
                        await asyncio.sleep(wait_s)
        if hits is None:
            self.fallback_count += 1
            logger.warning(
                "Knowledge retrieval rate limited after retries (%s); falling back to catalog metadata ranking",
                type(last_exc).__name__ if last_exc else "429",
            )
            query_terms = {tok for tok in query.casefold().split() if len(tok) >= 3}
            ranked = sorted(
                eligible.values(),
                key=lambda d: (
                    -sum(1 for tok in query_terms if tok in d.page_content.casefold()),
                    d.id,
                ),
            )
            return ranked[: min(len(eligible), limit)]
        found = set()
        for hit in hits:
            expected = eligible.get(hit.id)
            if (expected is None or hit.metadata != expected.metadata or hit.page_content != expected.page_content
                    or hit.id in found):
                raise CoreError("INVALID_QUESTION_BANK", status=502)
            found.add(hit.id)
        expected = min(len(eligible), limit)
        if len(hits) != expected:
            # Another process may have retired an approved question a moment ago (its document
            # is gone) before this process synced; such a gap is not a broken index.
            overlay_ids = {doc_id for doc_id, doc in eligible.items()
                           if doc.metadata.get("question_id") in self.overlay}
            if not (len(hits) < expected and expected - len(hits) <= len(overlay_ids - found)):
                raise CoreError("QUESTION_BANK_UNAVAILABLE", status=503, retryable=True)
        return hits

    async def get_competencies(self, ctx, role, level):
        name = role.strip().casefold()
        if name in {"backend developer", "backend junior"}:
            name = "backend engineer"
        if name == "ai engineer intern":
            name = "ai engineer"
        rows = [c for c in self.catalog.competencies.values() if c.role.casefold() == name and c.level == level]
        if not rows:
            return CompetencyFramework(version="unbanked-v1", competencies=[
                CompetencyDefinition(competency_id="jd_knowledge", level=level,
                                     title="Kiến thức theo mô tả công việc", description=f"Kiến thức cho vị trí {role} theo JD."),
                CompetencyDefinition(competency_id="jd_application", level=level,
                                     title="Vận dụng và xử lý tình huống", description=f"Vận dụng yêu cầu JD cho vị trí {role}."),
            ])
        await self.ensure_index()
        return CompetencyFramework(version=self.catalog.version, competencies=[
            CompetencyDefinition.model_validate(c.model_dump(exclude={"role"})) for c in rows])

    async def search_questions(self, ctx, competency_ids, level, language, limit, *, difficulty=None,
                               question_type=None, focus=None):
        """``focus`` maps a competency to JD requirement and CV evidence text that ranks its questions."""
        if limit < 1:
            raise CoreError("INVALID_QUESTION_LIMIT", status=422)
        groups = []
        for key in dict.fromkeys(competency_ids):
            c = self.catalog.competencies.get(key)
            if c is None:
                if key in {"jd_knowledge", "jd_application"}:
                    continue
                raise CoreError("UNKNOWN_COMPETENCY", status=422)
            if c.level != level:
                raise CoreError("UNKNOWN_COMPETENCY", status=422)
            filters = {"kind": "question", "role": c.role, "competency_id": key, "level": level, "language": language}
            if difficulty is not None:
                filters["difficulty"] = difficulty
            if question_type is not None:
                filters["question_type"] = question_type
            query = f"{c.title or key}. {c.description}"
            if (focus or {}).get(key):
                query = f"{query} {focus[key]}"
            hits = await self._retrieve(query, filters, limit)
            groups.append([BankQuestion.model_validate(self.question(h.metadata["question_id"]).model_dump(
                include=set(BankQuestion.model_fields))) for h in hits])
        return [q for round_ in zip_longest(*groups) for q in round_ if q is not None][:limit]
