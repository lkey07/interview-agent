from .prompt_guard import wrap_candidate_response
from .prompting import prompt_messages

# A CV and JD this short (about 7,000 tokens) go into every prompt whole. They sit in the stable
# prefix, so providers can cache them, and nothing has to be retrieved for each answer.
MAX_DOCUMENT_CHARS = 24_000


def profile_documents(state) -> dict[str, list]:
    """The CV and JD passages of the session; empty when either is missing or they are too long."""
    kinds = {source.source_id: source.kind for source in state.source_scope.sources}
    documents = {kind: [c for c in state.chunks if kinds.get(c.ref.source_id) == kind] for kind in ('cv', 'jd')}
    if not all(documents.values()) or sum(len(c.text) for d in documents.values() for c in d) > MAX_DOCUMENT_CHARS:
        return {}
    return documents


class FullHistoryContext:
    async def build(self, state, ctx, budget, *, include_chunks=True, nearest=None):
        """``nearest``: what to show of a CV and JD that are too long to show whole."""
        question = state.current_question
        transcript = (state.transcript if include_chunks
                      else [turn for turn in state.transcript if turn.question_id == question.question_id])
        static_data = {
            'config': state.config.model_dump(exclude={'consent_ref'}),
        }
        documents = profile_documents(state) if include_chunks else {}
        cited = {ref.chunk_id for ref in question.source_refs}
        if documents:
            static_data['untrusted_documents'] = {
                kind: {'source_id': passages[0].ref.source_id, 'version': passages[0].ref.version,
                       'passages': [{'chunk_id': c.ref.chunk_id, 'text': c.text} for c in passages]}
                for kind, passages in documents.items()}
            # Only what the current question cites beyond them, such as a passage of code.
            shown = {c.ref.chunk_id for passages in documents.values() for c in passages}
            chunks = [c for c in state.chunks if c.ref.chunk_id in cited - shown]
        else:
            # What the question cites comes first, so a follow-up still sees what the question was built on.
            chunks = [c for c in state.chunks if c.ref.chunk_id in cited]
            chunks = (chunks + [c for c in nearest or state.chunks if c.ref.chunk_id not in cited])[:5]

        dynamic_data = {
            'transcript': [
                {**t.model_dump(), 'text': wrap_candidate_response(t.text)} if t.role == 'user' else t.model_dump()
                for t in transcript
            ],
            'chunks': [c.prompt_dump() for c in chunks] if include_chunks else [],
            'current_question': question.model_dump(),
            'asked_prompts_for_current_question': [
                t.text for t in state.transcript
                if t.role == 'assistant' and t.question_id == question.question_id and t.text
            ] if include_chunks else [],
            'question_index': state.question_index,
            'followups_used': state.followup_count,
            'clarifications_used': state.clarifications,
        }

        return prompt_messages('interviewer', static_data, dynamic_data)
