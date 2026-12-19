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
    def __init__(self, keep_last_n_turns: int = 4):
        self.keep_last_n_turns = keep_last_n_turns

    async def build(self, state, ctx, budget, *, include_chunks=True, keep_last_n_turns: int | None = None):
        question = state.current_question
        keep_n = self.keep_last_n_turns if keep_last_n_turns is None else keep_last_n_turns
        if not include_chunks:
            transcript = [turn for turn in state.transcript if turn.question_id == question.question_id]
        elif state.checkpoint is None:
            transcript = list(state.transcript)
        else:
            compacted_turn = state.last_compacted_turn or (
                state.checkpoint.meta.compacted_up_to_turn if state.checkpoint.meta else 0
            )
            user_turns = [turn for turn in state.transcript if turn.role == 'user']
            if 0 < compacted_turn <= len(user_turns):
                compacted_id = user_turns[compacted_turn - 1].turn_id
                cut_idx = next(
                    (i + 1 for i, turn in enumerate(state.transcript) if turn.turn_id == compacted_id),
                    len(state.transcript),
                )
            else:
                cut_idx = len(state.transcript)
            start_idx = max(0, cut_idx - max(0, keep_n))
            transcript = state.transcript[start_idx:]
        turn_ids = {turn.turn_id for turn in transcript}

        static_data = {
            'config': state.config.model_dump(exclude={'consent_ref'}),
        }
        if include_chunks and state.checkpoint is not None:
            static_data['checkpoint'] = state.checkpoint.model_dump(mode='json')
            static_data['do_not_repeat'] = list(state.checkpoint.do_not_repeat)

        documents = profile_documents(state) if include_chunks else {}
        chunks = state.chunks[:5]
        if documents:
            static_data['untrusted_documents'] = {
                kind: {'source_id': passages[0].ref.source_id, 'version': passages[0].ref.version,
                       'passages': [{'chunk_id': c.ref.chunk_id, 'text': c.text} for c in passages]}
                for kind, passages in documents.items()}
            # Only what the current question cites beyond them, such as a passage of code.
            cited = {ref.chunk_id for ref in question.source_refs}
            shown = {c.ref.chunk_id for passages in documents.values() for c in passages}
            chunks = [c for c in state.chunks if c.ref.chunk_id in cited - shown]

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
            'claim_checks': [c.model_dump() for c in state.claim_checks if c.turn_id in turn_ids],
        }

        return prompt_messages('interviewer', static_data, dynamic_data)
