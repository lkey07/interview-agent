"""ContextPort that retrieves CV/JD evidence for each answer when the documents are too long to send whole."""

from interview_core.context import FullHistoryContext, profile_documents
from interview_core.errors import CoreError
from interview_core.telemetry import record_event


def _key(chunk):
    return chunk.ref.source_id, chunk.ref.version, chunk.ref.chunk_id


class RetrievedContext:
    def __init__(self, search, keep_last_n_turns: int = 4):
        self.search = search
        self.fallback = FullHistoryContext(keep_last_n_turns=keep_last_n_turns)

    async def build(self, state, ctx, budget, *, keep_last_n_turns: int | None = None):
        if profile_documents(state):
            return await self.fallback.build(state, ctx, budget, keep_last_n_turns=keep_last_n_turns)
        recent = next((turn.text for turn in reversed(state.transcript) if turn.role == "user"), "")
        hits = []
        if recent and state.source_scope.sources:
            try:
                hits = await self.search.search(ctx, state.source_scope, recent[:500], 5)
            except CoreError as exc:
                if exc.code != "RETRIEVAL_UNAVAILABLE":
                    raise
                # Per-answer retrieval only refreshes context. When embeddings are rate limited,
                # keep the CV/JD chunks selected during preparation instead of rejecting the turn.
                await record_event("error", "context_retrieval_fallback", session_id=ctx.session_id,
                                   run_id=ctx.run_id, status="error", error=exc.code)
                hits = []
        # The chunks the current question cites come first, so a follow-up still sees the
        # passage the question was built on (e.g. a README section retrieval does not cover).
        question = getattr(state, "current_question", None)
        cited_keys = {(ref.source_id, ref.version, ref.chunk_id)
                      for ref in (question.source_refs if question else [])}
        cited = [chunk for chunk in state.chunks if _key(chunk) in cited_keys]
        chunks = cited + [chunk for chunk in (hits or state.chunks) if _key(chunk) not in cited_keys]
        if chunks != list(state.chunks):
            state = state.model_copy(deep=True)
            state.chunks = chunks
        return await self.fallback.build(state, ctx, budget, keep_last_n_turns=keep_last_n_turns)
