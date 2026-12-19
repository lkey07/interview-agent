"""Metrics and offline vector-store helpers for UC-02 Scenario Planning evaluations."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import threading
from collections import Counter
from pathlib import Path
from typing import Any

from evals.uc02.dataset import FORBIDDEN_KEYS

LEVEL_ORDER = {"intern": 0, "junior": 1, "middle": 2, "senior": 3}


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na > 0 and nb > 0 else 0.0


class DiskCachedEmbeddings:
    """Thread-safe JSON disk cache around a LangChain Embeddings instance."""

    def __init__(self, inner: Any, cache_path: Path | str, *, namespace: str = "default") -> None:
        self.inner = inner
        self.cache_path = Path(cache_path)
        self.namespace = namespace
        self._lock = threading.Lock()
        self.cache_hits = 0
        self.cache_misses = 0
        self._vectors: dict[str, list[float]] = {}
        self._load()

    def _load(self) -> None:
        if not self.cache_path.is_file():
            return
        try:
            raw = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(raw, dict):
            for key, vec in raw.items():
                if isinstance(key, str) and isinstance(vec, list):
                    self._vectors[key] = [float(x) for x in vec]

    def _flush_locked(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.cache_path.with_name(f"{self.cache_path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(self._vectors), encoding="utf-8")
        os.replace(tmp, self.cache_path)

    def _key(self, kind: str, text: str) -> str:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return f"{self.namespace}:{kind}:{digest}"

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        keys = [self._key("d", t) for t in texts]
        missing_texts: list[str] = []
        missing_keys: list[str] = []
        seen_missing: set[str] = set()
        with self._lock:
            for text, key in zip(texts, keys, strict=True):
                if key in self._vectors:
                    self.cache_hits += 1
                else:
                    self.cache_misses += 1
                    if key not in seen_missing:
                        seen_missing.add(key)
                        missing_texts.append(text)
                        missing_keys.append(key)

        if missing_texts:
            computed = self.inner.embed_documents(missing_texts)
            if len(computed) != len(missing_keys):
                raise RuntimeError("Embedding backend returned unexpected vector count")
            with self._lock:
                for key, vec in zip(missing_keys, computed, strict=True):
                    self._vectors[key] = [float(x) for x in vec]
                self._flush_locked()

        with self._lock:
            return [self._vectors[key] for key in keys]

    def embed_query(self, text: str) -> list[float]:
        key = self._key("q", text)
        with self._lock:
            cached = self._vectors.get(key)
            if cached is not None:
                self.cache_hits += 1
                return cached
            self.cache_misses += 1

        vec = [float(x) for x in self.inner.embed_query(text)]
        with self._lock:
            self._vectors[key] = vec
            self._flush_locked()
            return vec


class InMemoryEmbeddingVectorStore:
    """Offline PGVector-compatible store backed by a LangChain Embeddings instance."""

    collection_name = "uc02_eval_knowledge"

    def __init__(self, embeddings):
        self.embeddings = embeddings
        self._docs: dict[str, Any] = {}
        self._vectors: dict[str, list[float]] = {}

    def get_by_ids(self, ids: list[str]) -> list[Any]:
        return [self._docs[i] for i in ids if i in self._docs]

    def add_documents(self, docs: list[Any], ids: list[str] | None = None) -> list[str]:
        doc_ids = ids or [doc.id for doc in docs]
        texts = [doc.page_content for doc in docs]
        vectors = self.embeddings.embed_documents(texts) if texts else []
        for doc_id, doc, vec in zip(doc_ids, docs, vectors, strict=True):
            self._docs[doc_id] = doc
            self._vectors[doc_id] = vec
        return list(doc_ids)

    def delete(self, ids: list[str] | None = None) -> None:
        for doc_id in ids or ():
            self._docs.pop(doc_id, None)
            self._vectors.pop(doc_id, None)

    @staticmethod
    def _matches(metadata: dict[str, Any], flt: dict[str, Any] | None) -> bool:
        if not flt:
            return True
        for key, value in flt.items():
            if isinstance(value, dict) and "$in" in value:
                if metadata.get(key) not in value["$in"]:
                    return False
            elif metadata.get(key) != value:
                return False
        return True

    def similarity_search_with_score(self, query: str, *, k: int = 5, filter: dict[str, Any] | None = None):
        qvec = self.embeddings.embed_query(query)
        scored = []
        for doc_id, doc in self._docs.items():
            if not self._matches(doc.metadata, filter):
                continue
            sim = _cosine_similarity(qvec, self._vectors[doc_id])
            # Distance-like score (smaller = closer) matching pgvector convention
            scored.append((doc, max(0.0, 1.0 - sim), -sim))
        scored.sort(key=lambda item: (item[2], item[0].id))
        return [(doc, dist) for doc, dist, _ in scored[:k]]

    def similarity_search(self, query: str, *, k: int = 5, filter: dict[str, Any] | None = None):
        return [doc for doc, _ in self.similarity_search_with_score(query, k=k, filter=filter)]


def recall_at_k(retrieved_ids: list[str], relevant_ids: list[str], k: int = 5) -> float:
    if not relevant_ids:
        return 1.0
    top = set(retrieved_ids[:k])
    rel = set(relevant_ids)
    return len(top & rel) / len(rel)


def count_confidential_leaks(payload: Any) -> list[str]:
    leaks: list[str] = []

    def walk(value: Any, path: str = "") -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if key in FORBIDDEN_KEYS:
                    leaks.append(f"{path}.{key}".lstrip("."))
                walk(item, f"{path}.{key}".lstrip("."))
        elif isinstance(value, list):
            for idx, item in enumerate(value):
                walk(item, f"{path}[{idx}]")

    walk(payload)
    return leaks


async def evaluate_retrieval_queries(
    port,
    queries: list[dict],
    *,
    k: int = 5,
    use_focus: bool = True,
    delay_seconds: float = 0.0,
) -> dict:
    """Measure Recall@k, metadata filter accuracy, and confidential-field isolation."""
    per_query = []
    positive_recalls: list[float] = []
    by_lang: dict[str, list[float]] = {}
    by_role: dict[str, list[float]] = {}
    filter_mismatches = 0
    empty_violations = 0
    leaks: list[str] = []

    last_missed = False
    for idx, item in enumerate(queries):
        if idx > 0 and delay_seconds > 0 and last_missed:
            await asyncio.sleep(delay_seconds)
        cid = item["competency_id"]
        focus = {cid: item["focus"]} if use_focus and item.get("focus") else None
        emb = getattr(getattr(port, "store", None), "embeddings", None)
        misses_before = getattr(emb, "cache_misses", None)
        rows = await port.search_questions(
            None,
            [cid],
            item["level"],
            item["language"],
            k,
            question_type=item.get("question_type"),
            focus=focus,
        )
        misses_after = getattr(emb, "cache_misses", None)
        last_missed = misses_before is None or misses_after is None or misses_after > misses_before
        retrieved_ids = [r.question_id for r in rows]
        leaks.extend(count_confidential_leaks([r.model_dump() for r in rows]))

        for row in rows:
            if (
                row.competency_id != cid
                or row.level != item["level"]
                or row.language != item["language"]
                or (item.get("question_type") is not None and row.type != item["question_type"])
            ):
                filter_mismatches += 1

        relevant = item["relevant_question_ids"]
        if not relevant:
            if retrieved_ids:
                empty_violations += 1
            per_query.append({
                "query_id": item["query_id"],
                "kind": "empty",
                "retrieved_ids": retrieved_ids,
                "passed": len(retrieved_ids) == 0,
            })
            continue

        score = recall_at_k(retrieved_ids, relevant, k=k)
        positive_recalls.append(score)
        by_lang.setdefault(item["language"], []).append(score)
        by_role.setdefault(item["role"], []).append(score)
        per_query.append({
            "query_id": item["query_id"],
            "kind": "positive",
            "role": item["role"],
            "competency_id": cid,
            "language": item["language"],
            "relevant_ids": relevant,
            "retrieved_ids": retrieved_ids,
            "recall_at_k": round(score, 4),
            "missed_ids": [qid for qid in relevant if qid not in set(retrieved_ids[:k])],
        })

    mean_recall = sum(positive_recalls) / len(positive_recalls) if positive_recalls else 0.0
    return {
        "k": k,
        "use_focus": use_focus,
        "total_queries": len(queries),
        "positive_queries": len(positive_recalls),
        "recall_at_5": round(mean_recall, 4),
        "recall_by_language": {
            lang: round(sum(vals) / len(vals), 4) for lang, vals in sorted(by_lang.items())
        },
        "recall_by_role": {
            role: round(sum(vals) / len(vals), 4) for role, vals in sorted(by_role.items())
        },
        "filter_mismatches": filter_mismatches,
        "empty_filter_violations": empty_violations,
        "confidential_leaks": len(leaks),
        "failed_queries": [q for q in per_query if q["kind"] == "positive" and q["recall_at_k"] < 1.0],
        "queries": per_query,
    }


def evaluate_scenario_metrics(
    scenario,
    profile,
    bank_by_id: dict[str, Any],
    *,
    unbanked_competencies: set[str] | None = None,
) -> dict:
    """Evaluate AC1-AC6 quantitative metrics on one generated Scenario."""
    questions = scenario.questions
    unbanked = unbanked_competencies or set()
    valid_sources = 0
    level_matches = 0
    unbanked_valid = True
    target_rank = LEVEL_ORDER[scenario.level]

    for q in questions:
        anchor_id = q.based_on if q.source == "generated" else q.source
        if q.competency_id in unbanked:
            is_valid = q.source == "generated" and q.based_on is None
            unbanked_valid = unbanked_valid and is_valid
            if is_valid:
                valid_sources += 1
            level_matches += 1
            continue

        anchor = bank_by_id.get(anchor_id) if anchor_id else None
        if anchor is not None and anchor.competency_id == q.competency_id:
            valid_sources += 1
            if abs(LEVEL_ORDER[anchor.level] - target_rank) <= 1:
                level_matches += 1

    required = {r.competency_id: r.weight for r in profile.required_competencies}
    counts = Counter(q.competency_id for q in questions)
    coverage_ok = all(counts[cid] >= 1 for cid in required)
    weight_monotonic_ok = not any(
        counts[a] < counts[b] for a in required for b in required if required[a] > required[b]
    )
    total_time = sum(s.time_budget_min for s in scenario.sections)
    time_delta_pct = abs(total_time - scenario.duration_min) / scenario.duration_min * 100.0
    leaks = count_confidential_leaks(scenario.model_dump())

    max_count = max(counts.values()) if counts else 0
    min_count = min(counts.values()) if counts else 0
    return {
        "question_count": len(questions),
        "valid_source_rate": round(valid_sources / len(questions), 4) if questions else 0.0,
        "competency_coverage_ok": coverage_ok,
        "weight_monotonic_ok": weight_monotonic_ok,
        "time_budget_total_min": round(total_time, 4),
        "time_delta_pct": round(time_delta_pct, 4),
        "time_within_10pct": time_delta_pct <= 10.0,
        "level_accuracy": round(level_matches / len(questions), 4) if questions else 0.0,
        "unbanked_valid": unbanked_valid,
        "confidential_leaks": len(leaks),
        "max_to_min_question_ratio": round(max_count / min_count, 4) if min_count else 0.0,
        "counts_by_competency": dict(counts),
    }
