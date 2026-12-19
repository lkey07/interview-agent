from contextlib import nullcontext

from .context import profile_documents
from .contracts import ClaimCheck, EvidenceChunk, SourceRef
from .errors import CoreError
from .llm import external
from .privacy import Redactor
from .prompt_guard import wrap_candidate_response
from .prompting import structured
from .quotes import locate_quote
from .sources import valid_ref
from .telemetry import trace_tool


async def retrieve_scoped_chunks(
    query: str,
    state,
    ctx,
    budget,
    dependencies,
    *,
    limit: int = 5,
    consume_tool_budget: bool = True,
) -> list[EvidenceChunk]:
    """Retrieve CV/JD chunks within the session's source scope, redact PII, and merge into state."""
    if not dependencies.search:
        return []
    redactor = Redactor(dependencies.privacy)
    if consume_tool_budget:
        budget.tool_execution()
    # The agent loop already traces calls that use its tool budget.
    trace = trace_tool('search_profile_evidence', session_id=ctx.session_id, run_id=ctx.run_id,
                       sink=getattr(dependencies, 'trace', None)) if consume_tool_budget else nullcontext()
    async with trace:
        raw = await external(dependencies.search.search(ctx, state.source_scope, query, limit), budget)
    if len(raw) > limit:
        raise CoreError('INVALID_RETRIEVAL_LIMIT')
    chunks = [
        EvidenceChunk.model_validate(await redactor.structure(EvidenceChunk.model_validate(c).model_dump()))
        for c in raw
    ]
    allowed = {(s.source_id, s.version) for s in state.source_scope.sources}
    if any((c.ref.source_id, c.ref.version) not in allowed for c in chunks):
        raise CoreError('RETRIEVAL_SCOPE_MISMATCH')
    existing = {(c.ref.source_id, c.ref.version, c.ref.chunk_id): c for c in state.chunks}
    for chunk in chunks:
        key = (chunk.ref.source_id, chunk.ref.version, chunk.ref.chunk_id)
        if key in existing and existing[key].text != chunk.text:
            raise CoreError('RETRIEVAL_CHUNK_CHANGED')
        existing[key] = chunk
    state.chunks = list(existing.values())
    return chunks


async def verify_claim(request, state, ctx, budget, settings, dependencies, *, consume_tool_budget: bool = True):
    canonical = {t.turn_id: t.text for t in state.transcript if t.role == 'user'}
    if request.turn_id not in canonical or request.claim not in canonical[request.turn_id]:
        raise CoreError('INVALID_CLAIM')
    redactor = Redactor(dependencies.privacy)

    async def evaluate(chunks):
        check = await structured(dependencies.model, 'verification', {'claim': request.model_dump(),
            'language': state.config.language,
            'chunks': [c.prompt_dump() for c in chunks],
            'transcript': [
                {**t.model_dump(), 'text': wrap_candidate_response(t.text)} if t.role == 'user' else t.model_dump()
                for t in state.transcript if t.turn_id == request.turn_id
            ]},
            ClaimCheck, settings, budget, redactor)
        if (check.claim, check.turn_id) != (request.claim, request.turn_id):
            raise CoreError('INVALID_CLAIM')
        if check.status != 'insufficient_evidence' and not check.evidence:
            raise CoreError('INVALID_CLAIM_EVIDENCE')
        for ref in check.evidence:
            if isinstance(ref, SourceRef):
                if not valid_ref(ref, chunks):
                    # Same chunk, loosely copied quote: keep the chunk's own wording.
                    chunk = next((c for c in chunks if (c.ref.source_id, c.ref.chunk_id)
                                  == (ref.source_id, ref.chunk_id)), None)
                    exact = locate_quote(ref.quote, chunk.text) if chunk else None
                    if exact is None:
                        raise CoreError('INVALID_CLAIM_EVIDENCE')
                    ref.quote, ref.version = exact, chunk.ref.version
            elif ref.turn_id not in canonical:
                raise CoreError('INVALID_CLAIM_EVIDENCE')
            else:
                exact = locate_quote(ref.quote, canonical[ref.turn_id])
                if exact is None:
                    raise CoreError('INVALID_CLAIM_EVIDENCE')
                ref.quote = exact
        if check.status == 'supported' and not any(isinstance(ref, SourceRef) for ref in check.evidence):
            # The candidate's own words cannot support their claim; only the CV/JD can.
            check = check.model_copy(update={
                'status': 'insufficient_evidence',
                'evidence': [],
                'reason': ('Không có đoạn CV/JD nào xác nhận claim này.' if state.config.language == 'vi'
                           else 'No CV/JD passage confirms this claim.'),
            })
        return check

    check = None
    if state.chunks:
        try:
            check = await evaluate(state.chunks)
        except CoreError as exc:
            if exc.code != 'CONTEXT_BUDGET_EXCEEDED':
                raise
        # With the whole CV and JD just examined, a search could only return the same passages.
        if check is not None and (check.status != 'insufficient_evidence' or profile_documents(state)):
            return check
    if not dependencies.search:
        return check or ClaimCheck(claim=request.claim, turn_id=request.turn_id,
            status='insufficient_evidence', reason='Retrieval unavailable')
    chunks = await retrieve_scoped_chunks(
        request.query,
        state,
        ctx,
        budget,
        dependencies,
        limit=5,
        consume_tool_budget=consume_tool_budget,
    )
    if not chunks:
        return check or ClaimCheck(claim=request.claim, turn_id=request.turn_id,
            status='insufficient_evidence', reason='No retrieved evidence')
    return await evaluate(chunks)
