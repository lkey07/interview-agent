"""Keyword search over documentation passages.

The agent writes the English keywords itself and can search again, so this needs no embeddings: it
ranks by how many of the rarer terms a passage contains, with terms in the title counting more.
"""

import asyncio

from sqlalchemy import text
from sqlalchemy.engine import Engine

from interview_core.contracts import ReferencePassage

# Ranking needs the stored terms of a passage, which is slow for the thousands that contain a common
# word. So the index first picks 50 by which terms they contain; only those are ranked exactly.
_SEARCH = text("""
    WITH wanted AS MATERIALIZED (
        SELECT quote_literal(lexeme)::tsquery AS query,
               ln(1 + (SELECT count(*) FROM reference_passages)::float
                      / (1 + (SELECT count(*) FROM reference_passages p WHERE p.terms @@ quote_literal(lexeme)::tsquery)))
                   AS rarity
        FROM unnest(tsvector_to_array(to_tsvector('english', :query))) lexeme
    ), contained AS (
        SELECT p.id, w.rarity FROM wanted w JOIN reference_passages p ON p.terms @@ w.query
        WHERE CAST(:source AS text) IS NULL OR p.source = :source
    ), titled AS (
        SELECT p.id, w.rarity FROM wanted w JOIN reference_passages p ON p.title_terms @@ w.query
        WHERE CAST(:source AS text) IS NULL OR p.source = :source
    ), candidates AS (
        SELECT id FROM (SELECT * FROM contained UNION ALL SELECT * FROM titled) hits
        GROUP BY id ORDER BY sum(rarity) DESC, id LIMIT 50
    )
    SELECT p.source, p.title, p.url, p.body,
           sum(w.rarity * (1 + 2 * ts_rank('{0.1, 0.2, 0.4, 1.0}', p.terms, w.query, 1))) AS score
    FROM candidates JOIN reference_passages p USING (id) JOIN wanted w ON p.terms @@ w.query
    GROUP BY p.id
    ORDER BY score DESC, p.id
    LIMIT :limit
""")


class ReferenceDocs:
    """Search over the reference_passages table; the agents use it through interview-kb."""

    def __init__(self, engine: Engine):
        self.engine = engine

    def _search(self, query: str, source: str | None, limit: int) -> list[ReferencePassage]:
        with self.engine.connect() as db:
            rows = db.execute(_SEARCH, {"query": query, "source": source, "limit": limit}).mappings().all()
        return [ReferencePassage(source=row["source"], title=row["title"], url=row["url"], text=row["body"])
                for row in rows]

    async def search(self, query: str, source: str | None = None, limit: int = 5) -> list[ReferencePassage]:
        return await asyncio.to_thread(self._search, query, source, limit)

    def _sources(self) -> list[str]:
        with self.engine.connect() as db:
            return list(db.execute(text("SELECT DISTINCT source FROM reference_passages ORDER BY 1")).scalars())

    async def sources(self) -> list[str]:
        """Names of the indexed documentation; empty until ``python -m ...reference_docs.load`` ran."""
        return await asyncio.to_thread(self._sources)
