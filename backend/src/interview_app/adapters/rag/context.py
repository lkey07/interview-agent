"""ContextPort that looks up the passages nearest to each answer when the CV and JD are too long to send whole."""

import asyncio

from interview_app.adapters.rag.sources import stored_passage
from interview_core.context import FullHistoryContext, profile_documents
from interview_core.telemetry import record_error


class RetrievedContext(FullHistoryContext):
    def __init__(self, vector_store):
        self.vector_store = vector_store

    async def build(self, state, ctx, budget):
        nearest = None
        answer = next((turn.text for turn in reversed(state.transcript) if turn.role == "user"), "")
        if answer.strip() and not profile_documents(state):
            try:
                hits = await asyncio.to_thread(self.vector_store.similarity_search, answer[:500], k=5, filter={
                    "owner_id": ctx.owner_id, "source_id": {"$in": [state.config.cv_id, state.config.jd_id]}})
                nearest = [stored_passage(hit.page_content, hit.metadata) for hit in hits]
            except Exception as exc:
                # The passages chosen during preparation still serve when the search is rate limited.
                record_error("context_retrieval_fallback", exc)
        return await super().build(state, ctx, budget, nearest=nearest)
