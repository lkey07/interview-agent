"""Checks the answers of a technical interview while its last question is still being answered.

Looking up facts takes longer than anything else in the grading, and by then most answers have been settled for
minutes. The results wait in memory: after a restart, or when an answer was taken back, it is checked at the end."""

import asyncio
from uuid import uuid4

from .answer_parts import check_parts
from .answers import answers_question
from .contracts import CallContext, FactCheck, PartCoverage
from .fact_checking import check_facts
from .observability import observe

KEEP_S = 3600


def _said(state) -> dict[str, list[str]]:
    said: dict[str, list[str]] = {}
    for turn in state.transcript:
        if answers_question(turn):
            said.setdefault(turn.question_id, []).append(turn.text)
    return said


class EarlyChecks:
    def __init__(self, settings, dependencies):
        self.settings, self.d = settings, dependencies
        self._started: dict[str, tuple[dict[str, list[str]], asyncio.Task]] = {}

    def start(self, state) -> None:
        """Check everything said so far, once, when only the last question is left."""
        if (state.status != 'ACTIVE' or state.config.kind != 'technical' or state.live or state.design
                or state.question_index != len(state.questions) - 1 or state.session_id in self._started):
            return
        state = state.model_copy(deep=True)
        said = _said(state)
        said.pop(state.current_question.question_id, None)
        if said:
            self._started[state.session_id] = said, asyncio.create_task(self._ahead(state, set(said)))
            asyncio.get_running_loop().call_later(KEEP_S, self._started.pop, state.session_id, None)

    async def _ahead(self, state, question_ids: set[str]):
        run_id = f'early-{uuid4()}'
        ctx = CallContext(owner_id=state.owner_id, session_id=state.session_id, run_id=run_id, operation_id=run_id)
        async with observe(self.d.runs, state.owner_id, state.session_id, 'early_checks'):
            return await self._check(state, question_ids, ctx)

    async def _check(self, state, question_ids: set[str], ctx) -> tuple[list[FactCheck] | None, list[PartCoverage]]:
        from .assessment import grade_questions
        questions = [question for question in grade_questions(state) if question.question_id in question_ids]
        return await asyncio.gather(check_facts(state, questions, ctx, self.settings, self.d),
                                    check_parts(state, questions, self.settings, self.d))

    async def finish(self, state, ctx) -> tuple[list[FactCheck], list[PartCoverage]]:
        """What is known about every answer of a finished interview; only what changed since is still checked."""
        now, known, ahead = _said(state), set(), []
        said, work = self._started.get(state.session_id, ({}, None))
        if work and not (work.done() and (work.exception() or work.result()[0] is None)):  # Else it failed.
            known = {key for key, texts in said.items() if now.get(key) == texts}
            ahead = [asyncio.shield(work)]  # A grading that is given up and tried again finds the work where it was.
        (facts, parts), *earlier = await asyncio.gather(self._check(state, now.keys() - known, ctx), *ahead)
        for early_facts, early_parts in earlier:
            facts = [*(item for item in early_facts or [] if item.question_id in known), *(facts or [])]
            parts = [*(item for item in early_parts if item.question_id in known), *parts]
        return facts or [], parts
