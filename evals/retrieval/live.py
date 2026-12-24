"""Does the question bank find the right questions? Recall@5 with the real embeddings.

    GEMINI_EMBEDDING_API_KEY=... python evals/retrieval/live.py

The bank here is a fictional one of 168 questions. Each query has the words of a CV and a job description, as
the planner searches, and lists the questions an expert would pick. Free keys embed 100 texts a minute, so
this takes about three minutes.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "backend" / "src"))

from langchain_core.vectorstores import InMemoryVectorStore
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from interview_app.adapters.rag.question_bank import VectorKnowledgePort
from interview_app.features.knowledge.catalog import load_catalog

TARGET = 0.8


class Store(InMemoryVectorStore):
    """What the search uses of PGVector, without a database."""

    def similarity_search(self, query, k=4, filter=None, **kwargs):
        def fits(doc):
            return all(doc.metadata[key] in value["$in"] if isinstance(value, dict) else doc.metadata[key] == value
                       for key, value in filter.items())
        return super().similarity_search(query, k, filter=fits, **kwargs)


async def missed(port, query) -> list[str]:
    """The questions an expert would pick that are not among the first five."""
    topic = query["competency_id"]
    while True:
        before = port.fallback_count
        rows = await port.search_questions(None, [topic], query["level"], query["language"], 5,
                                           question_type=query["question_type"], focus={topic: query["focus"]})
        if port.fallback_count == before:
            found = {row.question_id for row in rows}
            return [key for key in query["relevant_question_ids"] if key not in found]
        await asyncio.sleep(60)  # Out of quota for this minute: word overlap was used, not the embeddings.


async def main() -> int:
    port = VectorKnowledgePort(Store(GoogleGenerativeAIEmbeddings(
        model=os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001"),
        google_api_key=os.environ["GEMINI_EMBEDDING_API_KEY"])), load_catalog(HERE))
    scores = []
    for query in json.loads((HERE / "queries.json").read_text(encoding="utf-8")):
        if wanted := query["relevant_question_ids"]:
            lost = await missed(port, query)
            scores.append(1 - len(lost) / len(wanted))
            if lost:
                print(f"{query['query_id']} ({query['notes']}): not found {', '.join(lost)}")
    print(f"Recall@5 over {len(scores)} queries: {mean(scores):.2f} (at least {TARGET})")
    return 0 if mean(scores) >= TARGET else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
