"""RAG knowledge harness for grading rubrics and confidential expected signals (UC-05, K3).

Implements the full K3 retrieval pipeline for grader agents (`rubric:read` only; never exposed
to the interviewer):

1. Ingestion: loads competency rubrics (`data/knowledge/rubrics/`) and question guidance
   (`data/knowledge/question_bank.json` or private catalog + guidance).
2. Semantic chunking: one chunk per competency rubric (levels 1-5 + description) and one
   chunk per bank question with `expected_signals`, preserving rich metadata (`competency_id`,
   `role`, `level`, `language`, `question_type`, `question_id`, `rubric_version`).
3. Embedding & vector store: L2-normalized vectors via any LangChain `Embeddings` backend
   (Gemini embeddings or the deterministic bilingual local embeddings for offline/CI runs),
   stored in `RubricVectorStore` with metadata filtering and cosine similarity scoring.
4. Two-stage retrieval: exact lookup by `question_id`/`competency_id` first (100% precision
   for banked items), followed by metadata-filtered vector RAG fallback for generated or
   paraphrased questions. Queries below `min_score` return `insufficient_knowledge` instead
   of hallucinating an unrelated rubric or reference answer.
"""

from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from hashlib import blake2b
from pathlib import Path
from typing import Any

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from interview_app.utils.logging_config import get_logger

from .competency_rubrics import CompetencyRubrics

logger = get_logger(__name__)

DEFAULT_KNOWLEDGE_DIR = Path(__file__).resolve().parents[5] / "data" / "knowledge"
DEFAULT_REFERENCE_MIN_SCORE = 0.20
DEFAULT_RUBRIC_MIN_SCORE = 0.20
DEFAULT_PGVECTOR_MIN_SCORE = 0.55
DEFAULT_PGVECTOR_COLLECTION = "rubric_knowledge_v1"

# Bilingual domain concept mapping so Vietnamese generated questions match English bank items
# (and vice versa) cleanly even with deterministic local embeddings.
_CONCEPT_ALIASES: dict[str, tuple[str, ...]] = {
    "index": ("chỉ mục", "chi muc", "indexing", "btree", "b-tree", "explain"),
    "transaction": ("giao dịch", "giao dich", "acid", "rollback", "commit", "isolation"),
    "status": ("mã trạng thái", "ma trang thai", "http status", "400", "422", "500", "200", "201"),
    "rest": ("put", "patch", "post", "get", "delete", "http", "endpoint", "api"),
    "idempotency": ("idempotent", "trùng lặp", "retry", "thanh toán", "payment", "gửi lại"),
    "database": ("cơ sở dữ liệu", "co so du lieu", "sql", "bảng", "table", "query", "truy vấn"),
    "schema": ("lược đồ", "luoc do", "migration", "cột", "column"),
    "concurrency": ("đồng thời", "dong thoi", "xung đột", "conflict", "lock", "etag", "optimistic"),
    "auth": ("xác thực", "xac thuc", "phân quyền", "phan quyen", "authentication", "authorization", "jwt"),
    "cache": ("bộ nhớ đệm", "bo nho dem", "caching", "redis", "ttl", "invalidation"),
    "queue": ("hàng đợi", "hang doi", "message queue", "worker", "async", "bất đồng bộ"),
    "testing": ("kiểm thử", "kiem thu", "unit test", "integration test", "coverage", "mock"),
    "git": ("branch", "merge", "rebase", "commit", "pull request", "conflict", "phiên bản"),
    "performance": ("hiệu năng", "hieu nang", "chậm", "slow", "tối ưu", "optimize", "latency", "độ trễ"),
    "security": ("bảo mật", "bao mat", "sql injection", "tham số", "parameterized", "xss", "csrf"),
    "reliability": ("độ tin cậy", "timeout", "circuit breaker", "failover", "rate limit"),
    "observability": ("logging", "metrics", "tracing", "giám sát", "monitoring", "alert"),
    "pipeline": ("etl", "elt", "ingestion", "streaming", "batch", "warehouse", "data quality"),
    "evaluation": ("đánh giá", "danh gia", "precision", "recall", "f1", "accuracy", "overfitting"),
}

_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "what", "when", "how", "why", "which",
    "you", "your", "are", "can", "would", "should", "does", "have", "into", "about", "there",
    "ban", "bạn", "của", "cua", "cho", "khi", "nào", "nao", "như", "nhu", "thế", "the", "với",
    "voi", "trong", "các", "cac", "một", "mot", "được", "duoc", "không", "khong", "hay", "hoặc",
    "hoac", "những", "nhung", "rằng", "rang", "trên", "tren", "dưới", "duoi", "sau", "trước",
    "truoc", "cần", "can", "nên", "nen", "vì", "vi", "sao", "để", "de", "ra", "vào", "vao",
    "là", "la", "có", "co", "và", "va", "thì", "thi", "làm", "lam", "bị", "bi", "từ", "tu",
})


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return stripped.replace("đ", "d").replace("Đ", "D")


def _normalize_text(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def _extract_features(text: str) -> list[tuple[str, float]]:
    """Extract normalized tokens, bigrams, and bilingual concept anchors."""
    norm = _normalize_text(text)
    ascii_norm = _strip_accents(norm)
    raw_tokens = [tok for tok in re.findall(r"[\w#+.-]+", norm) if len(tok) > 1]
    tokens = [tok for tok in raw_tokens if tok not in _STOPWORDS and _strip_accents(tok) not in _STOPWORDS]

    features: list[tuple[str, float]] = []
    for tok in tokens:
        features.append((f"w:{tok}", 1.0))
        ascii_tok = _strip_accents(tok)
        if ascii_tok != tok:
            features.append((f"a:{ascii_tok}", 0.85))
    for i in range(len(tokens) - 1):
        features.append((f"bi:{_strip_accents(tokens[i])}_{_strip_accents(tokens[i + 1])}", 1.15))

    # Concept anchors bridge VI/EN terminology without diluting out-of-domain rejection.
    padded_norm = f" {norm} "
    padded_ascii = f" {ascii_norm} "
    for canonical, aliases in _CONCEPT_ALIASES.items():
        terms = (canonical, *aliases)
        matched = False
        for term in terms:
            needle = _normalize_text(term)
            ascii_needle = _strip_accents(needle)
            if (f" {needle} " in padded_norm or f" {ascii_needle} " in padded_ascii
                    or (len(needle) >= 5 and (needle in norm or ascii_needle in ascii_norm))):
                matched = True
                break
        if matched:
            features.append((f"c:{canonical}", 1.8))
    return features


class BilingualGradingEmbeddings(Embeddings):
    """Deterministic L2-normalized bilingual embeddings for rubric & guidance RAG."""

    dimensions = 512

    def embed_query(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        counts: dict[str, float] = {}
        for feat, weight in _extract_features(text):
            counts[feat] = counts.get(feat, 0.0) + weight
        for feat, raw_weight in counts.items():
            # Sublinear term scaling keeps repeated boilerplate from dominating short questions.
            scaled = (1.0 + math.log(raw_weight)) if raw_weight > 1.0 else raw_weight
            digest = blake2b(feat.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dimensions
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vector[idx] += sign * scaled
        norm = math.sqrt(sum(val * val for val in vector))
        if norm == 0.0:
            return vector
        return [val / norm for val in vector]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=False))


@dataclass(frozen=True)
class RubricChunk:
    doc_id: str
    kind: str  # "question_guidance" | "competency_rubric"
    text: str
    metadata: dict[str, Any]
    payload: Any


@dataclass(frozen=True)
class RetrievalMatch:
    doc_id: str
    kind: str
    score: float
    metadata: dict[str, Any]
    payload: Any
    used_fallback: bool = False


@dataclass(frozen=True)
class RetrievalResult:
    method: str  # "exact" | "vector_rag" | "insufficient_knowledge"
    matched_id: str | None
    score: float
    payload: Any
    candidates: list[dict[str, Any]] = field(default_factory=list)


class RubricVectorStore:
    """In-memory vector store with metadata filtering for grading knowledge chunks."""

    def __init__(self, embeddings: Embeddings | None = None):
        self.embeddings = embeddings or BilingualGradingEmbeddings()
        self._chunks: list[RubricChunk] = []
        self._vectors: list[list[float]] = []

    def __len__(self) -> int:
        return len(self._chunks)

    def add_chunks(self, chunks: list[RubricChunk]) -> None:
        if not chunks:
            return
        vectors = self.embeddings.embed_documents([chunk.text for chunk in chunks])
        self._chunks.extend(chunks)
        self._vectors.extend(vectors)

    def similarity_search_with_score(
        self,
        query: str,
        *,
        k: int = 5,
        metadata_filter: dict[str, Any] | None = None,
    ) -> list[RetrievalMatch]:
        if not self._chunks or not query.strip():
            return []
        q_vec = self.embeddings.embed_query(query)
        scored: list[RetrievalMatch] = []
        for chunk, vec in zip(self._chunks, self._vectors, strict=False):
            if metadata_filter and not _matches_filter(chunk.metadata, metadata_filter):
                continue
            sim = max(0.0, _cosine(q_vec, vec))
            scored.append(RetrievalMatch(
                doc_id=chunk.doc_id,
                kind=chunk.kind,
                score=round(sim, 4),
                metadata=dict(chunk.metadata),
                payload=chunk.payload,
            ))
        scored.sort(key=lambda item: (-item.score, item.doc_id))
        return scored[:max(1, k)]


class PGVectorRubricStore:
    """PGVector-backed store (gemini-embedding-001) with lazy idempotent sync and local fallback."""

    def __init__(
        self,
        pgvector_store: Any,
        *,
        fallback: RubricVectorStore | None = None,
        collection_name: str = DEFAULT_PGVECTOR_COLLECTION,
        backend_label: str = "pgvector+gemini-embedding-001",
        rate_limit_wait: float = 15.0,
        max_rate_limit_retries: int = 2,
    ):
        self.store = pgvector_store
        self.fallback = fallback
        self.collection_name = getattr(pgvector_store, "collection_name", collection_name)
        self.backend_label = backend_label
        self._rate_limit_wait = rate_limit_wait
        self._max_rate_limit_retries = max_rate_limit_retries
        self._lock = threading.Lock()
        self._synced = False
        self._chunks: list[RubricChunk] = []
        self._payloads: dict[str, Any] = {}
        self._kinds: dict[str, str] = {}

    def __len__(self) -> int:
        return len(self._chunks)

    def _pg_id(self, chunk: RubricChunk) -> str:
        return f"{self.collection_name}:{chunk.kind}:{chunk.doc_id}"

    def add_chunks(self, chunks: list[RubricChunk]) -> None:
        if not chunks:
            return
        self._chunks.extend(chunks)
        for chunk in chunks:
            key = f"{chunk.kind}:{chunk.doc_id}"
            self._payloads[key] = chunk.payload
            self._kinds[key] = chunk.kind
        if self.fallback is not None:
            self.fallback.add_chunks(chunks)

    def _write_batches(self, docs: list[Document]) -> None:
        for offset in range(0, len(docs), 32):
            batch = docs[offset:offset + 32]
            ids = [doc.id for doc in batch]
            for attempt in range(self._max_rate_limit_retries + 1):
                try:
                    self.store.add_documents(batch, ids=ids)
                    break
                except Exception as exc:
                    limited = "429" in str(exc) or "RESOURCE_EXHAUSTED" in str(exc)
                    if not limited or attempt == self._max_rate_limit_retries:
                        raise
                    time.sleep(self._rate_limit_wait)

    def sync(self) -> int:
        """Idempotently index missing or changed chunks into PostgreSQL pgvector."""
        with self._lock:
            if self._synced:
                return 0
            docs = [
                Document(
                    id=self._pg_id(chunk),
                    page_content=chunk.text,
                    metadata={**chunk.metadata, "doc_id": chunk.doc_id},
                )
                for chunk in self._chunks
            ]
            if not docs:
                self._synced = True
                return 0
            existing: dict[str, Document] = {}
            get_by_ids = getattr(self.store, "get_by_ids", None)
            if callable(get_by_ids):
                for offset in range(0, len(docs), 200):
                    batch_ids = [doc.id for doc in docs[offset:offset + 200]]
                    for doc in get_by_ids(batch_ids) or ():
                        if doc.id:
                            existing[doc.id] = doc
            changed = [
                doc for doc in docs
                if doc.id not in existing
                or existing[doc.id].page_content != doc.page_content
                or existing[doc.id].metadata != doc.metadata
            ]
            if changed:
                self._write_batches(changed)
            self._synced = True
            logger.info(
                "Synced UC-05 PGVector rubric store (%s): %d indexed, %d total chunks",
                self.collection_name, len(changed), len(docs),
            )
            return len(changed)

    def similarity_search_with_score(
        self,
        query: str,
        *,
        k: int = 5,
        metadata_filter: dict[str, Any] | None = None,
    ) -> list[RetrievalMatch]:
        if not self._chunks or not query.strip():
            return []
        try:
            self.sync()
            pg_filter = {key: val for key, val in (metadata_filter or {}).items() if val is not None}
            hits = self.store.similarity_search_with_score(query, k=max(1, k), filter=pg_filter or None)
            matches: list[RetrievalMatch] = []
            for doc, distance in hits:
                meta = dict(getattr(doc, "metadata", {}) or {})
                kind = str(meta.get("kind") or "")
                doc_id = str(meta.get("doc_id") or meta.get("question_id") or meta.get("competency_id") or "")
                key = f"{kind}:{doc_id}"
                if key not in self._payloads:
                    continue
                # PGVector returns cosine distance (0 = identical, 1 = orthogonal); convert to similarity.
                similarity = max(0.0, min(1.0, 1.0 - float(distance)))
                matches.append(RetrievalMatch(
                    doc_id=doc_id,
                    kind=kind,
                    score=round(similarity, 4),
                    metadata=meta,
                    payload=self._payloads[key],
                ))
            matches.sort(key=lambda item: (-item.score, item.doc_id))
            return matches[:max(1, k)]
        except Exception as exc:  # noqa: BLE001
            logger.warning("PGVector rubric RAG search failed (%s); falling back to local store", exc)
            if self.fallback is not None:
                fallback_hits = self.fallback.similarity_search_with_score(
                    query, k=k, metadata_filter=metadata_filter,
                )
                return [
                    RetrievalMatch(
                        doc_id=m.doc_id,
                        kind=m.kind,
                        score=m.score,
                        metadata=m.metadata,
                        payload=m.payload,
                        used_fallback=True,
                    )
                    for m in fallback_hits
                ]
            return []


def _matches_filter(metadata: dict[str, Any], metadata_filter: dict[str, Any]) -> bool:
    for key, expected in metadata_filter.items():
        if expected is None:
            continue
        actual = metadata.get(key)
        if isinstance(expected, (set, frozenset, list, tuple)):
            if actual not in expected:
                return False
        elif actual != expected:
            return False
    return True


def format_reference_signals(signals: list[str], *, matched_question_id: str | None = None,
                             via_rag: bool = False) -> str:
    """Render confidential expected_signals as grader reference text."""
    lines = [f"- {item}" for item in signals if isinstance(item, str) and item.strip()]
    if not lines:
        return ""
    if via_rag and matched_question_id:
        header = (f"[Retrieved confidential reference signals via RAG from closest bank question "
                  f"{matched_question_id}; apply only points relevant to the asked question]")
        return header + "\n" + "\n".join(lines)
    return "\n".join(lines)


class RubricKnowledgeRAG:
    """Two-stage knowledge harness (exact lookup -> metadata-filtered vector RAG) for graders."""

    def __init__(
        self,
        *,
        questions: list[dict[str, Any]] | None = None,
        rubrics: CompetencyRubrics | None = None,
        embeddings: Embeddings | None = None,
        vector_store: Any | None = None,
        reference_min_score: float = DEFAULT_REFERENCE_MIN_SCORE,
        rubric_min_score: float = DEFAULT_RUBRIC_MIN_SCORE,
        fallback_min_score: float = DEFAULT_REFERENCE_MIN_SCORE,
    ):
        self.rubrics = rubrics or CompetencyRubrics()
        self.reference_min_score = reference_min_score
        self.rubric_min_score = rubric_min_score
        self.fallback_min_score = fallback_min_score
        self.vector_store = vector_store if vector_store is not None else RubricVectorStore(embeddings=embeddings)
        self._exact_references: dict[str, list[str]] = {}
        self._competencies_with_questions: set[str] = set()
        self._question_count = 0
        self._rubric_count = 0

        chunks: list[RubricChunk] = []
        for row in (questions or []):
            qid = str(row.get("question_id") or "").strip()
            text = str(row.get("text") or "").strip()
            signals = [s.strip() for s in (row.get("expected_signals") or []) if isinstance(s, str) and s.strip()]
            if not qid or not text or not signals:
                continue
            cid = str(row.get("competency_id") or "").strip()
            self._exact_references[qid] = signals
            if cid:
                self._competencies_with_questions.add(cid)
            # Chunking: one semantic chunk per question (question + signals summary + competency).
            chunk_text = " | ".join(part for part in (
                text,
                " ".join(signals),
                cid,
                str(row.get("role") or ""),
            ) if part)
            chunks.append(RubricChunk(
                doc_id=qid,
                kind="question_guidance",
                text=chunk_text,
                metadata={
                    "kind": "question_guidance",
                    "question_id": qid,
                    "competency_id": cid,
                    "role": str(row.get("role") or ""),
                    "level": str(row.get("level") or ""),
                    "language": str(row.get("language") or ""),
                    "question_type": str(row.get("type") or ""),
                },
                payload=signals,
            ))
            self._question_count += 1

        for cid, rubric in getattr(self.rubrics, "_rubrics", {}).items():
            levels = rubric.get("levels") or {}
            level_summary = " ".join(str(levels.get(str(n), "")) for n in range(1, 6))
            chunk_text = " | ".join(part for part in (
                cid,
                str(rubric.get("role") or ""),
                str(rubric.get("level") or ""),
                str(rubric.get("description") or ""),
                level_summary,
            ) if part)
            view = self.rubrics.grader_view(cid)
            if view is None:
                continue
            chunks.append(RubricChunk(
                doc_id=cid,
                kind="competency_rubric",
                text=chunk_text,
                metadata={
                    "kind": "competency_rubric",
                    "competency_id": cid,
                    "role": str(rubric.get("role") or ""),
                    "level": str(rubric.get("level") or ""),
                    "rubric_version": str(view.get("rubric_version") or ""),
                },
                payload=view,
            ))
            self._rubric_count += 1

        self.vector_store.add_chunks(chunks)

    @property
    def question_count(self) -> int:
        return self._question_count

    @property
    def rubric_count(self) -> int:
        return self._rubric_count

    @property
    def backend_name(self) -> str:
        if isinstance(self.vector_store, PGVectorRubricStore):
            return self.vector_store.backend_label
        emb = getattr(self.vector_store, "embeddings", None)
        if emb is None or isinstance(emb, BilingualGradingEmbeddings):
            return "local-bilingual"
        return type(emb).__name__

    @classmethod
    def load(
        cls,
        knowledge_dir: str | Path = DEFAULT_KNOWLEDGE_DIR,
        *,
        rubrics: CompetencyRubrics | None = None,
        embeddings: Embeddings | None = None,
        vector_store: Any | None = None,
        reference_min_score: float = DEFAULT_REFERENCE_MIN_SCORE,
        rubric_min_score: float = DEFAULT_RUBRIC_MIN_SCORE,
    ) -> "RubricKnowledgeRAG":
        folder = Path(knowledge_dir)
        questions: list[dict[str, Any]] = []
        bank_path = folder / "question_bank.json"
        if bank_path.exists():
            data = json.loads(bank_path.read_text(encoding="utf-8"))
            questions = list(data.get("questions") or [])
        if rubrics is None:
            rubrics_dir = folder / "rubrics"
            rubrics = CompetencyRubrics.load(rubrics_dir) if (rubrics_dir / "index.json").exists() else CompetencyRubrics()
        return cls(
            questions=questions,
            rubrics=rubrics,
            embeddings=embeddings,
            vector_store=vector_store,
            reference_min_score=reference_min_score,
            rubric_min_score=rubric_min_score,
        )

    @classmethod
    def from_env(cls, *, rubrics: CompetencyRubrics | None = None) -> "RubricKnowledgeRAG | None":
        """Load the grader RAG index from `INTERVIEW_KNOWLEDGE_DIR` or `data/knowledge/`.

        Uses PostgreSQL ``pgvector`` + ``gemini-embedding-001`` (via ``db_connect.create_vector_store``)
        when ``RUBRIC_RAG_BACKEND`` is ``pgvector`` or ``auto`` (default) with ``DATABASE_URL`` and
        ``GEMINI_EMBEDDING_API_KEY`` configured; falls back cleanly to local bilingual embeddings in
        offline/CI environments or on transient vector-store errors.
        """
        configured = os.getenv("INTERVIEW_KNOWLEDGE_DIR", "").strip()
        folder = Path(configured) if configured else DEFAULT_KNOWLEDGE_DIR
        if not (folder / "question_bank.json").exists() and not (folder / "rubrics" / "index.json").exists():
            return None

        backend_pref = os.getenv("RUBRIC_RAG_BACKEND", "auto").strip().lower()
        embedding_backend = os.getenv("INTERVIEW_EMBEDDING_BACKEND", "gemini").strip().lower()
        has_db = bool(os.getenv("DATABASE_URL", "").strip())
        has_gemini_key = bool(os.getenv("GEMINI_EMBEDDING_API_KEY", "").strip())
        use_pgvector = (
            backend_pref == "pgvector"
            or (backend_pref == "auto" and has_db and has_gemini_key and embedding_backend != "local-test")
        )

        vector_store: Any | None = None
        min_score = DEFAULT_REFERENCE_MIN_SCORE
        if use_pgvector:
            try:
                from interview_app.utils.db_connect import create_db_engine, create_vector_store

                collection = os.getenv("RUBRIC_RAG_COLLECTION", DEFAULT_PGVECTOR_COLLECTION).strip() or DEFAULT_PGVECTOR_COLLECTION
                model_name = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
                label = f"pgvector+{model_name}" if embedding_backend == "gemini" else f"pgvector+{embedding_backend}"
                pg_store = create_vector_store(create_db_engine(), collection)
                vector_store = PGVectorRubricStore(
                    pg_store,
                    fallback=RubricVectorStore(),
                    collection_name=collection,
                    backend_label=label,
                )
                min_score = float(os.getenv("RUBRIC_RAG_MIN_SCORE", str(DEFAULT_PGVECTOR_MIN_SCORE)))
            except Exception as exc:  # noqa: BLE001
                logger.warning("PGVector rubric RAG unavailable (%s); using local bilingual store", exc)
                vector_store = None

        try:
            index = cls.load(
                folder,
                rubrics=rubrics,
                vector_store=vector_store,
                reference_min_score=min_score,
                rubric_min_score=min_score,
            )
            logger.info(
                "Loaded UC-05 RubricKnowledgeRAG [%s] (%d question chunks, %d rubric chunks)",
                index.backend_name,
                index.question_count,
                index.rubric_count,
            )
            return index
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not initialize RubricKnowledgeRAG from %s: %s", folder, exc)
            return None

    def resolve_competency(self, competency_id: str | None) -> str | None:
        if not competency_id:
            return None
        resolved = self.rubrics.resolve(competency_id)
        if resolved is not None:
            return resolved
        return competency_id if competency_id in self._competencies_with_questions else None

    def retrieve_reference(
        self,
        question_text: str,
        *,
        bank_question_id: str | None = None,
        competency_id: str | None = None,
        top_k: int = 5,
    ) -> RetrievalResult:
        """Retrieve expected_signals: exact lookup by bank_question_id, else metadata-filtered vector RAG."""
        if bank_question_id and bank_question_id in self._exact_references:
            signals = self._exact_references[bank_question_id]
            return RetrievalResult(
                method="exact",
                matched_id=bank_question_id,
                score=1.0,
                payload=format_reference_signals(signals),
                candidates=[{"question_id": bank_question_id, "score": 1.0, "competency_id": competency_id}],
            )

        resolved_cid = self.resolve_competency(competency_id)
        if competency_id and resolved_cid is None:
            # Explicit unknown/out-of-domain competency: do not fabricate cross-domain signals.
            return RetrievalResult(method="insufficient_knowledge", matched_id=None, score=0.0, payload=None)

        metadata_filter: dict[str, Any] = {"kind": "question_guidance"}
        if resolved_cid:
            metadata_filter["competency_id"] = resolved_cid

        matches = self.vector_store.similarity_search_with_score(
            question_text,
            k=top_k,
            metadata_filter=metadata_filter,
        )
        candidates = [
            {
                "question_id": m.doc_id,
                "score": m.score,
                "competency_id": m.metadata.get("competency_id"),
                "language": m.metadata.get("language"),
            }
            for m in matches
        ]
        effective_min = (
            self.fallback_min_score
            if matches and matches[0].used_fallback
            else self.reference_min_score
        )
        if not matches or matches[0].score < effective_min:
            return RetrievalResult(
                method="insufficient_knowledge",
                matched_id=None,
                score=matches[0].score if matches else 0.0,
                payload=None,
                candidates=candidates,
            )

        best = matches[0]
        return RetrievalResult(
            method="vector_rag",
            matched_id=best.doc_id,
            score=best.score,
            payload=format_reference_signals(best.payload, matched_question_id=best.doc_id, via_rag=True),
            candidates=candidates,
        )

    def retrieve_rubric(
        self,
        competency_id: str | None,
        *,
        question_text: str = "",
        top_k: int = 3,
    ) -> RetrievalResult:
        """Retrieve a competency rubric: exact/alias lookup first, else semantic RAG fallback."""
        if competency_id:
            exact = self.rubrics.grader_view(competency_id)
            if exact is not None:
                matched_cid = exact.get("rubric_competency_id") or competency_id
                return RetrievalResult(
                    method="exact",
                    matched_id=matched_cid,
                    score=1.0,
                    payload=exact,
                    candidates=[{"competency_id": matched_cid, "score": 1.0}],
                )

        query = " ".join(part for part in (competency_id or "", question_text) if part).strip()
        if not query:
            return RetrievalResult(method="insufficient_knowledge", matched_id=None, score=0.0, payload=None)

        matches = self.vector_store.similarity_search_with_score(
            query,
            k=top_k,
            metadata_filter={"kind": "competency_rubric"},
        )
        candidates = [
            {"competency_id": m.doc_id, "score": m.score, "role": m.metadata.get("role")}
            for m in matches
        ]
        effective_min = (
            self.fallback_min_score
            if matches and matches[0].used_fallback
            else self.rubric_min_score
        )
        if not matches or matches[0].score < effective_min:
            return RetrievalResult(
                method="insufficient_knowledge",
                matched_id=None,
                score=matches[0].score if matches else 0.0,
                payload=None,
                candidates=candidates,
            )
        best = matches[0]
        return RetrievalResult(
            method="vector_rag",
            matched_id=best.doc_id,
            score=best.score,
            payload=best.payload,
            candidates=candidates,
        )
