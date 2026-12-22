import asyncio
import functools
import math
from collections import Counter
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from .contracts import (
    BankQuestion,
    CandidateMemory,
    CompetencyFramework,
    CompetencyProfile,
    CompetencyProfileDraft,
    OpeningTranslations,
    ReadmeSelection,
    Scenario,
    ScenarioReview,
    SectionAllocation,
    SourceBundle,
    SourceDocument,
)
from .errors import CoreError
from .investigation import MAX_STEPS, investigate
from .language import MAX_QUESTION_WORDS, has_vietnamese_diacritics, too_long_to_hear
from .live_planning import plan_live_code
from .llm import Budget, external
from .openers import (
    choose_openers,
    merge_openers,
    opening_questions,
    planner_allocation,
    recheck_questions,
    translation_problems,
    with_openers,
)
from .privacy import Redactor
from .prompting import structured
from .sources import (
    MAX_README_QUESTIONS,
    canonicalize_bank_translations,
    canonicalize_profile_refs,
    canonicalize_question_refs,
    check_allocation,
    interleave_by_source,
    plan_source_mix,
    profile_ref_issues,
    rejection_summary,
    repair_invalid_bank_sources,
    repository_usage_issue,
    source_balance_issues,
    source_kinds,
    use_anchor_types,
    validate_bank,
    validate_profile,
    validate_repository_documents,
    validate_scenario,
    validate_scenario_review,
    validate_sources,
)
from .story_planning import plan_stories
from .telemetry import record_event, trace_tool


class PreparationPayload(TypedDict):
    status: str


FOCUS_MAX_CHARS = 800
# README chunks are optional context: a slow GitHub/embedding lookup must not use up the session budget.
README_TIMEOUT_S = 20
# The investigator reads code while the profile and bank steps run, so most of this costs no extra wait.
INVESTIGATION_TIMEOUT_S = 60
# Bank anchors wanted per main question before rows in the other language are added.
BANK_ANCHORS_PER_QUESTION = 2
# One main question per 5 minutes, follow-ups included: 30/45/60 minutes -> 6/9/12 questions.
QUESTION_MINUTES = 5
MAX_QUESTIONS = 12
# Share of the main questions asked as the bank wrote them, before the personalized ones.
BANK_OPENER_SHARE = 0.4
# Soft multiplier for gaps_to_probe during slot allocation so gaps are prioritized without starving other competencies.
GAP_PRIORITY_MULTIPLIER = 1.5


def long_questions(planned) -> dict | None:
    """Detail for the planner when its questions are too long to be listened to."""
    long = {q.question_id: len(q.text.split()) for q in (planned.questions if planned else []) if too_long_to_hear(q.text)}
    return {'words': long, 'maximum': MAX_QUESTION_WORDS,
            'fix': 'Shorten these: ask for one thing, name the project or function in a few words, and drop the '
                   'introduction. Return the other questions unchanged.'} if long else None


def rejected_by_competency(scenario, details: dict, opening_ids: set[str]) -> Counter:
    """How many personalized questions of each competency a review rejected."""
    personalized = {q.question_id: q.competency_id for q in scenario.questions if q.question_id not in opening_ids}
    rejected = Counter(personalized[key] for key in {issue['question_id'] for issue in details.get('question_issues', [])}
                       if key in personalized)
    for key in details.get('unprobed_competency_ids', []):
        rejected[key] = max(1, rejected[key])
    return rejected


def question_focus(profile: CompetencyProfile, framework: CompetencyFramework, config) -> dict[str, str]:
    """Per-competency search text: what the JD asks for and what the CV shows, not just the role name."""
    topics = {item.competency_id: item.title or item.description for item in framework.competencies}
    focus = {}
    for requirement in profile.required_competencies:
        cid = requirement.competency_id
        parts = [config.role, config.level, topics.get(cid, ''),
                 *(r.source_ref.quote for r in profile.required_competencies if r.competency_id == cid),
                 *[e.source_ref.quote for e in profile.evidence_in_cv if e.competency_id == cid][:2]]
        focus[cid] = ' '.join(' '.join(part.split()) for part in dict.fromkeys(parts) if part)[:FOCUS_MAX_CHARS]
    return focus


def apply_memory_to_profile(
    profile: CompetencyProfile,
    memory: CandidateMemory | None,
    role: str,
) -> list[str]:
    """Focus weak competencies recorded in long-term memory when the target role matches."""
    if memory is None or not memory.weak_competencies:
        return []
    if memory.target_role and memory.target_role.strip().casefold() != role.strip().casefold():
        return []

    required_ids = {item.competency_id for item in profile.required_competencies}
    active_weak = [cid for cid in memory.weak_competencies if cid in required_ids]
    if not active_weak:
        return []

    weak_set = set(active_weak)
    non_weak_weights = [
        item.weight for item in profile.required_competencies if item.competency_id not in weak_set
    ]
    if non_weak_weights:
        max_other = max(non_weak_weights)
        for item in profile.required_competencies:
            if item.competency_id in weak_set:
                item.weight = max_other + item.weight

    for cid in active_weak:
        if cid not in profile.gaps_to_probe:
            profile.gaps_to_probe.append(cid)
    return active_weak


def allocate_scenario(
    profile: CompetencyProfile,
    duration_min: int,
    *,
    weak_competencies: list[str] | set[str] | None = None,
    question_limits: dict[str, int] | None = None,
) -> list[SectionAllocation]:
    weights = {item.competency_id: item.weight for item in profile.required_competencies}
    if len(weights) > 12:
        raise CoreError('SCENARIO_COMPETENCY_LIMIT')
    if any(not math.isfinite(weight) for weight in weights.values()):
        raise CoreError('INVALID_SCENARIO_WEIGHT')

    active_weak = [key for key in weights if weak_competencies and key in set(weak_competencies)]
    non_weak = [key for key in weights if key not in set(active_weak)]
    limits = question_limits or {}
    total_questions = max(len(weights), min(MAX_QUESTIONS, max(1, duration_min // QUESTION_MINUTES)))
    if active_weak and non_weak:
        # Enforce >= 60% questions on weak competencies while keeping >= 1 per non-weak
        # and not exceeding ~1 question per 2 minutes on short sessions (e.g. 10 min).
        min_for_60pct = (5 * len(non_weak) + 1) // 2
        time_cap = max(len(weights), min(MAX_QUESTIONS, duration_min // 2))
        total_questions = min(time_cap, max(total_questions, min_for_60pct))

    counts = dict.fromkeys(weights, 1)
    gaps = set(profile.gaps_to_probe)
    weak_set = set(active_weak)
    for _ in range(total_questions - len(counts)):
        weak_total = sum(counts[key] for key in active_weak)
        need_weak = bool(active_weak and non_weak and weak_total * 5 < total_questions * 3)
        raw_pool = active_weak if need_weak else list(weights)
        # Keep non-weak competencies within bank limits; weak competencies may use anchored variants to keep >= 60%.
        pool = [key for key in raw_pool if key in weak_set or counts[key] < limits.get(key, total_questions)]
        if not pool:
            break
        eligible = [
            key for key in pool if all(
                counts[other] > counts[key] for other in weights if weights[other] > weights[key]
            )
        ]
        if not eligible:
            if need_weak:
                eligible = [
                    key for key in pool
                    if all(counts[other] > counts[key] for other in active_weak if weights[other] > weights[key])
                ] or pool
            else:
                break
        chosen = max(
            eligible,
            key=lambda key: (
                key in weak_set,
                (weights[key] * (GAP_PRIORITY_MULTIPLIER if key in gaps else 1.0)) / (counts[key] + 1),
                key in gaps,
                weights[key],
            ),
        )
        counts[chosen] += 1

    total_questions = sum(counts.values())
    total_seconds = duration_min * 60
    shares = {key: divmod(total_seconds * count, total_questions) for key, count in counts.items()}
    seconds = {key: share[0] for key, share in shares.items()}
    remaining = total_seconds - sum(seconds.values())
    for key in sorted(shares, key=lambda key: -shares[key][1])[:remaining]:
        seconds[key] += 1
    return [
        SectionAllocation(competency_id=key, question_count=count, time_budget_min=seconds[key] / 60)
        for key, count in counts.items()
    ]


def plan_bank_openers(allocation: list[SectionAllocation], weights: dict[str, float],
                      bank_rows: dict[str, int],
                      *, gaps: set[str] | frozenset[str] = frozenset()) -> list[SectionAllocation]:
    """Mark about BANK_OPENER_SHARE of the questions as bank questions asked as written.

    Slots go one per section per round, heavier competencies first. Each needs its own bank
    question, so a competency never gets more slots than it has bank rows. While possible, every
    section (and always every competency in gaps) keeps at least one personalized question.
    """
    target = int(sum(item.question_count for item in allocation) * BANK_OPENER_SHARE + 0.5)
    order = sorted((item for item in allocation if bank_rows.get(item.competency_id, 0)),
                   key=lambda item: -weights.get(item.competency_id, 0))
    counts = {item.competency_id: 0 for item in allocation}
    assigned = 0
    for keep_personalized in (True, False):
        progressed = True
        while assigned < target and progressed:
            progressed = False
            for item in order:
                min_personalized = 1 if (keep_personalized or item.competency_id in gaps) else 0
                limit = min(item.question_count, bank_rows[item.competency_id]) - min_personalized
                if assigned < target and counts[item.competency_id] < limit:
                    counts[item.competency_id] += 1
                    assigned += 1
                    progressed = True
    return [item.model_copy(update={'bank_question_count': counts[item.competency_id]}) for item in allocation]


class PreparationWorkflow:
    def __init__(self, settings, dependencies):
        self.settings, self.d = settings, dependencies

    async def prepare(self, state, ctx, budget):
        redactor = Redactor(self.d.privacy)
        holder = {}

        async def invoke_tool(name, operation, *args):
            budget.tool_execution()
            async with trace_tool(name, session_id=ctx.session_id, run_id=ctx.run_id, sink=self.d.trace):
                return await external(operation(*args), budget)

        async def attach_readme(focus, required):
            """Add the README chunks chosen for these competencies; return the competencies they match.

            READMEs are optional. Any failure leaves the CV/JD plan unchanged with a warning.
            """
            port = getattr(self.d, 'readme', None)
            if port is None or not focus or budget.tools >= budget.max_tools:
                return [], [], 0, False

            async def select(*args):
                async with asyncio.timeout(README_TIMEOUT_S):
                    return await port.select_readme(*args)

            try:
                raw = ReadmeSelection.model_validate(
                    await invoke_tool('select_readme', select, ctx, state.config.cv_id, focus))
                documents = [SourceDocument.model_validate(item) for item in
                             await redactor.structure([d.model_dump(mode='json') for d in raw.documents])]
                documents = validate_repository_documents(documents, holder['bundle'])
            except Exception as exc:
                if isinstance(exc, CoreError) and exc.code == 'DEADLINE_EXCEEDED':
                    raise
                await record_event('error', 'readme_selection', session_id=ctx.session_id, run_id=ctx.run_id,
                                   status='error', error=getattr(exc, 'code', None) or type(exc).__name__,
                                   sink=self.d.trace)
                return [], ['README_UNAVAILABLE'], 0, False
            if not documents:
                return [], [], 0, False
            holder['bundle'].documents.extend(documents)
            state.chunks.extend(c for d in documents for c in d.chunks)
            state.source_scope.sources.extend(d.source for d in documents)
            kept = {c.ref.chunk_id for d in documents for c in d.chunks}
            matched = [key for key in required if any(chunk_id in kept for chunk_id in raw.matches.get(key, []))]
            # Without per-competency matches (e.g. ranking unavailable) one slot still asks about
            # the repository; the planner picks the README chunk that fits it best.
            return (matched, [], MAX_README_QUESTIONS, True) if matched else (list(required), [], 1, False)

        async def attach_code(required):
            """Add the code passages the investigator chose; return the competencies they test, best first."""
            task = holder.get('investigation')
            if task is None:
                return []
            # Leave the planner enough time, whatever the investigator is still doing.
            await asyncio.wait({task}, timeout=min(INVESTIGATION_TIMEOUT_S, max(1, budget.remaining - 60)))
            if not task.done():
                return []
            documents, findings = task.result()
            findings = {key: finding for key, finding in findings.items() if finding.competency_id in required}
            for document in documents:
                document.chunks = [c for c in document.chunks if c.ref.chunk_id in findings]
            documents = validate_repository_documents([d for d in documents if d.chunks], holder['bundle'])
            holder['bundle'].documents.extend(documents)
            state.chunks.extend(c for d in documents for c in d.chunks)
            state.source_scope.sources.extend(d.source for d in documents)
            state.code_findings = holder['code_findings'] = findings
            return list(dict.fromkeys(finding.competency_id for finding in findings.values()))

        async def opening_bank_questions(allocation, bank, rechecks):
            """Opening questions for the planned bank slots; rows in another language are translated
            in one small call. A row without a usable translation leaves its slot personalized."""
            language = state.config.language
            chosen = choose_openers(allocation, bank, language)
            for key, questions in rechecks.items():
                count = next(item.bank_question_count for item in allocation if item.competency_id == key)
                chosen[key] = [*questions, *chosen.get(key, [])][:count]
            pending = {row.question_id: row for rows in chosen.values() for row in rows if row.language != language}
            translations, warnings = {}, []
            data = {'config': {'language': language, 'role': state.config.role, 'level': state.config.level}}
            for attempt in range(2):
                if not pending:
                    break
                data['questions'] = [{'question_id': row.question_id, 'type': row.type, 'language': row.language,
                                      'text': row.text} for row in pending.values()]
                try:
                    if attempt:
                        budget.correction()
                    result = await structured(self.d.model, 'translate_openers', data, OpeningTranslations,
                                              self.settings, budget, redactor)
                except CoreError as exc:
                    if exc.code == 'DEADLINE_EXCEEDED':
                        raise
                    break
                received = {item.question_id: item.text.strip() for item in result.items
                            if item.question_id in pending}
                failed = translation_problems(pending, received, language)
                translations.update({key: text for key, text in received.items() if key not in failed})
                pending = {key: pending[key] for key in failed}
                data['validation_error'] = ('Missing, unchanged or not fully translated (with diacritics '
                                            f'for Vietnamese): {failed}')
            if pending:
                warnings.append('OPENING_TRANSLATION_FAILED')
            return opening_questions(chosen, translations, language), warnings

        async def rechecks_due(weak):
            """The coach's open weak points among these competencies, and the language of its questions."""
            coach = getattr(self.d, 'coach', None)
            if coach is None or not weak:
                return [], state.config.language
            try:
                plan = await external(coach.load(ctx.owner_id, state.config.role, state.config.level), budget)
            except Exception as exc:
                await record_event('error', 'coach_plan', session_id=ctx.session_id, run_id=ctx.run_id, status='error',
                                   error=getattr(exc, 'code', None) or type(exc).__name__, sink=self.d.trace)
                return [], state.config.language
            return ([focus for focus in plan.active if focus.competency_id in weak], plan.language) if plan else (
                [], state.config.language)

        async def load(payload):
            raw = SourceBundle.model_validate(await invoke_tool(
                'load_sources', self.d.source.load_sources, ctx, state.config.cv_id, state.config.jd_id))
            if raw.status != 'ready':
                if raw.status == 'pending':
                    state.warnings = ['SOURCE_PENDING']
                    return {'status': 'pending'}
                raise CoreError('SOURCE_UNAVAILABLE', status=503, retryable=raw.retryable)
            validate_sources(raw, state.config)
            bundle = SourceBundle.model_validate(await redactor.structure(raw.model_dump(mode='json')))
            state.source_scope = validate_sources(bundle, state.config)
            state.chunks = [c for d in bundle.documents for c in d.chunks]
            holder['bundle'] = bundle
            technical = state.config.kind == 'technical'
            if technical:
                framework = await invoke_tool(
                    'get_competencies', self.d.knowledge.get_competencies, ctx, state.config.role, state.config.level)
                holder['framework'] = CompetencyFramework.model_validate(framework)
            memory_port = getattr(self.d, 'memory', None)
            holder['memory'] = None
            holder['memory_warnings'] = []
            if memory_port is not None:
                try:
                    async with trace_tool('memory_read', session_id=ctx.session_id, run_id=ctx.run_id, sink=self.d.trace):
                        holder['memory'] = await external(memory_port.memory_read(ctx.owner_id), budget)
                except Exception:
                    holder['memory_warnings'] = ['MEMORY_UNAVAILABLE']
            if technical and getattr(self.d, 'code', None) is not None and hasattr(self.d.model, 'invoke_tools'):
                holder['investigation'] = asyncio.create_task(investigate(
                    state, holder['framework'], bundle.model_copy(deep=True), ctx,
                    Budget(max_requests=MAX_STEPS + 1, max_tools=40, timeout=INVESTIGATION_TIMEOUT_S),
                    self.settings, self.d))
            return {'status': 'loaded'}

        async def plan(payload):
            if payload['status'] == 'pending':
                return payload
            if state.config.kind != 'technical':
                plan_other = plan_stories if state.config.kind == 'behavioral' else plan_live_code
                warnings = await plan_other(state, holder['bundle'], holder['memory'], ctx, budget, self.settings,
                                            self.d, redactor)
                state.status, state.warnings = 'READY', [*holder['memory_warnings'], *warnings]
                return {'status': 'ready'}
            data = {'config': state.config.model_dump(exclude={'consent_ref', 'question_count'}), 'sources': holder['bundle'].model_dump(),
                    'framework': holder['framework'].model_dump()}
            for attempt in range(3):
                try:
                    draft = await structured(
                        self.d.model, 'profile', data, CompetencyProfileDraft, self.settings, budget, redactor,
                    )
                except CoreError as exc:
                    if exc.code == 'CONTEXT_BUDGET_EXCEEDED':
                        raise CoreError('SOURCE_CONTEXT_TOO_LARGE') from None
                    raise
                try:
                    profile = CompetencyProfile.model_validate(draft.model_dump())
                    canonicalize_profile_refs(profile, holder['bundle'])
                    profile_warnings = validate_profile(profile, holder['framework'], holder['bundle'], state.config)
                    state.profile = profile
                    break
                except CoreError as exc:
                    if exc.code not in {'INVALID_PROFILE_COMPETENCY', 'INVALID_PROFILE_TARGET', 'INVALID_PROFILE_EVIDENCE'} or attempt == 2:
                        raise
                    budget.correction()
                    data['validation_error'] = exc.code
                    data.pop('validation_detail', None)
                    if exc.code == 'INVALID_PROFILE_EVIDENCE':
                        data['validation_detail'] = profile_ref_issues(profile, holder['bundle'], holder['framework'])
            active_weak = apply_memory_to_profile(state.profile, holder.get('memory'), state.config.role)
            state.memory_weak_competencies = active_weak
            allocation = allocate_scenario(
                state.profile, state.config.duration_min, weak_competencies=active_weak,
            )
            required = [item.competency_id for item in allocation]
            await record_event(
                'skill',
                'scenario-planning',
                session_id=ctx.session_id,
                run_id=ctx.run_id,
                details={
                    'version': 'uc02-v1',
                    'role': state.config.role,
                    'level': state.config.level,
                    'language': state.config.language,
                    'duration_min': state.config.duration_min,
                    'competency_count': len(required),
                },
                sink=self.d.trace,
            )
            focus = question_focus(state.profile, holder['framework'], state.config)

            async def search(competency_ids, language=state.config.language):
                rows = await invoke_tool(
                    'search_questions',
                    functools.partial(self.d.knowledge.search_questions,
                                      focus={key: focus[key] for key in competency_ids if key in focus}),
                    ctx, competency_ids, state.config.level, language, 50,
                )
                if not isinstance(rows, list):
                    raise CoreError('INVALID_QUESTION_BANK')
                try:
                    questions = [BankQuestion.model_validate(
                        q.model_dump(include=set(BankQuestion.model_fields)) if isinstance(q, BankQuestion) else q
                    ) for q in rows]
                except ValidationError:
                    raise CoreError('INVALID_QUESTION_BANK') from None
                validate_bank(questions, state.config, competency_ids)
                await record_event(
                    'step',
                    'search_questions_summary',
                    session_id=ctx.session_id,
                    run_id=ctx.run_id,
                    details={
                        'competency_ids': list(competency_ids),
                        'level': state.config.level,
                        'language': language,
                        'returned_count': len(questions),
                    },
                    sink=self.d.trace,
                )
                return questions

            bank = await search(required)
            # Most catalog rows are English: when the session language has too few anchors for a
            # competency, add rows in the other language, which the planner translates (based_on).
            needed = {item.competency_id: item.question_count for item in allocation}
            have = Counter(q.competency_id for q in bank)
            thin = [key for key in required if have[key] < BANK_ANCHORS_PER_QUESTION * needed[key]]
            other = 'en' if state.config.language == 'vi' else 'vi'
            other_truncated = False
            known = {q.question_id for q in bank}
            if thin:
                budget.ensure_tools(1)
                other_rows = await search(thin, other)
                other_truncated = len(other_rows) >= 50
                new_other = [q for q in other_rows if q.question_id not in known]
                bank.extend(new_other)
                known.update(q.question_id for q in new_other)
            found = {q.competency_id for q in bank}
            unchecked = [key for key in required if key not in found]
            budget.ensure_tools(len(unchecked))
            missing = []
            for key in unchecked:
                results = await search([key])
                if not results and (other_truncated or key not in thin):
                    budget.ensure_tools(1)
                    results = await search([key], other)
                if results:
                    new_rows = [q for q in results if q.question_id not in known]
                    bank.extend(new_rows)
                    known.update(q.question_id for q in new_rows)
                else:
                    missing.append(key)
            validate_bank(bank, state.config, required)
            # Keep a sparse bank from forcing multiple questions with the same objective.
            question_limits = Counter(q.competency_id for q in bank)
            if any(q.competency_id in question_limits and q.question_count > question_limits[q.competency_id]
                   for q in allocation):
                allocation = allocate_scenario(
                    state.profile,
                    state.config.duration_min,
                    weak_competencies=active_weak,
                    question_limits=question_limits,
                )
            # The interview opens with bank questions the application chooses and words itself
            # (openers.py); the planner writes only the personalized questions.
            weights = {item.competency_id: item.weight for item in state.profile.required_competencies}
            allocation = plan_bank_openers(
                allocation, weights, Counter(q.competency_id for q in bank),
                gaps=set(state.profile.gaps_to_probe),
            )
            focuses, coach_language = await rechecks_due(active_weak)
            rechecks = recheck_questions(focuses, coach_language, bank)
            state.recheck_points = {focus.focus_id: focus.recheck_points for focus in focuses}
            allocation = [item.model_copy(update={'bank_question_count': min(item.question_count, max(
                item.bank_question_count, len(rechecks.get(item.competency_id, []))))}) for item in allocation]
            # After the bank search, so README lookup only uses tool budget the bank did not need.
            readme_competencies, readme_warnings, readme_slots, readme_matched = await attach_readme(
                {key: focus[key] for key in required if key in focus}, required)
            code_competencies = await attach_code(required)
            openers, opener_warnings = await opening_bank_questions(allocation, bank, rechecks)
            allocation = with_openers(allocation, openers)
            fixed_ids = {q.question_id for qs in openers.values() for q in qs if q.source != 'generated' or q.recheck}
            translated_ids = {q.question_id for qs in openers.values() for q in qs} - fixed_ids
            warnings = (
                holder.get('memory_warnings', [])
                + profile_warnings
                + [f'QUESTION_BANK_MISSING:{key}' for key in missing]
                + readme_warnings
                + opener_warnings
            )
            if state.config.duration_min < 2 * sum(item.question_count for item in allocation):
                warnings.append('SCENARIO_TIME_TIGHT')
            order = {item.competency_id: index for index, item in enumerate(allocation)}
            titles = {item.competency_id: item.name(state.config.language)
                      for item in holder['framework'].competencies}
            vietnamese = state.config.language == 'vi'
            short_titles = {item.competency_id: title for item in holder['framework'].competencies
                            if (title := item.titles.get(state.config.language) or item.title)
                            and has_vietnamese_diacritics(title) == vietnamese}

            def opener_inputs(current_allocation, current_openers):
                current_planned = planner_allocation(current_allocation)
                # A row already asked as an opener stays an anchor only where its competency has no other.
                opener_rows = {q.based_on or q.source for qs in current_openers.values() for q in qs}
                spare = Counter(q.competency_id for q in bank if q.question_id not in opener_rows)
                current_bank = [q for q in bank if q.question_id not in opener_rows or not spare[q.competency_id]]
                return current_planned, current_bank

            planned_allocation, planner_bank = opener_inputs(allocation, openers)
            data = {'config': state.config.model_dump(exclude={'consent_ref', 'question_count'}), 'profile': state.profile.model_dump(exclude={'other_requirements'}),
                    'chunks': [c.prompt_dump() for c in state.chunks],
                    'questions': [q.model_dump() for q in planner_bank],
                    'allocation': [item.model_dump(exclude={'bank_question_count'}) for item in planned_allocation],
                    'opening_questions': [{'question_id': q.question_id, 'competency_id': q.competency_id,
                                           'text': q.text} for questions in openers.values() for q in questions],
                    'missing_competency_ids': missing,
                    'competencies': [item.model_dump() for item in holder['framework'].competencies
                                     if item.competency_id in required]}
            mem = holder.get('memory')
            # The candidate's own note counts for the role it was written for, also with nothing weak yet.
            note = mem.candidate_note if mem is not None and (
                mem.target_role.strip().casefold() == state.config.role.strip().casefold()) else ''
            if mem is not None and (active_weak or note):
                data['memory_focus'] = {
                    'target_role': mem.target_role,
                    'weak_competencies': active_weak,
                    'improvement_plan': mem.improvement_plan,
                    **({'candidate_note': note} if note else {}),
                }
            if holder.get('code_findings'):
                data['code_findings'] = [
                    {'chunk_id': key, **finding.model_dump(include={'competency_id', 'observation', 'question_angle'})}
                    for key, finding in holder['code_findings'].items()]
            data['config']['require_grounded_questions'] = self.settings.require_grounded_questions
            kinds = source_kinds(holder['bundle'])
            cv_competencies = (
                {e.competency_id for e in state.profile.evidence_in_cv if e.strength == 'strong'}
                | (set(readme_competencies) if readme_matched else set())
                | set(code_competencies)
            )
            source_plan = plan_source_mix(
                allocation, kinds, readme_competencies, readme_slots, cv_competencies=cv_competencies,
                code_competencies=code_competencies,
            )
            if source_plan:
                data['source_plan'] = source_plan
            imbalanced, unused = False, []
            demoted, bank_fallback = set(), set()
            for attempt in range(4):
                planned = None
                if planned_allocation:
                    planned = await structured(self.d.model, 'planner', data, Scenario, self.settings, budget, redactor)
                    for question in planned.questions:
                        question.recheck = None
                    canonicalize_question_refs(planned, state.chunks)
                    canonicalize_bank_translations(planned, bank, state.config.language)
                    repair_invalid_bank_sources(planned, bank, language=state.config.language)
                    use_anchor_types(planned, bank)
                try:
                    if planned is not None:
                        check_allocation(planned, planned_allocation)
                    scenario = merge_openers(planned, openers, allocation, titles, state.config)
                    for section in scenario.sections:  # The planner sometimes copies a title in the other language.
                        if (section.title and has_vietnamese_diacritics(section.title) != vietnamese
                                and section.competency_id in short_titles):
                            section.title = short_titles[section.competency_id]
                    validate_scenario(
                        scenario, state.profile, bank, holder['bundle'], state.config,
                        allocation=allocation, missing_competency_ids=set(missing),
                        require_grounded_questions=self.settings.require_grounded_questions,
                    )
                    scenario.sections.sort(key=lambda section: order[section.competency_id])
                    # Another planner round for a soft goal is worth it only while it cannot
                    # exhaust the budget; otherwise the scenario is kept with a warning.
                    can_retry = (attempt < 3 and budget.requests + 4 <= budget.max_requests
                                 and budget.remaining > 45)
                    imbalance = source_balance_issues(scenario, kinds, cv_competencies=cv_competencies)
                    if imbalance and can_retry:
                        raise CoreError('SCENARIO_SOURCE_IMBALANCE', detail=imbalance)
                    imbalanced = bool(imbalance)
                    issues = {kind: issue for kind in ('code', 'readme') if (
                        issue := repository_usage_issue(kind, scenario, kinds, source_plan, state.chunks))}
                    unused = [f'SCENARIO_{kind.upper()}_UNUSED' for kind in issues]
                    if unused and can_retry:
                        raise CoreError(unused[0], detail=next(iter(issues.values())))
                    if can_retry and (long := long_questions(planned)):
                        raise CoreError('SCENARIO_QUESTION_TOO_LONG', detail=long)
                    interleave_by_source(scenario, kinds)
                    scenario.question_order = 'bank_first'
                except CoreError as exc:
                    rejection = exc
                else:
                    if planned is None and not translated_ids:
                        break  # Only bank questions as written: nothing a review could change.
                    referenced_bank = {q.based_on if q.source == 'generated' else q.source
                                       for q in scenario.questions}
                    cited_chunks = {(ref.source_id, ref.version, ref.chunk_id)
                                    for q in scenario.questions for ref in q.source_refs}
                    review = await structured(
                        self.d.model, 'scenario_review', {
                            'config': data['config'],
                            'scenario': scenario.model_dump(),
                            'allocation': [item.model_dump() for item in allocation],
                            'competencies': data['competencies'],
                            'gaps_to_probe': profile.gaps_to_probe,
                            'missing_competency_ids': missing,
                            'questions': [q.model_dump() for q in bank if q.question_id in referenced_bank],
                            'chunks': [c.prompt_dump() for c in state.chunks
                                       if (c.ref.source_id, c.ref.version, c.ref.chunk_id) in cited_chunks],
                        }, ScenarioReview, self.settings, budget, redactor,
                    )
                    try:
                        validate_scenario_review(
                            scenario, review, profile.gaps_to_probe, fixed_ids,
                            reviewable_fixed_ids=translated_ids,
                        )
                    except CoreError as exc:
                        rejection = exc
                    else:
                        break

                details = rejection.detail if isinstance(rejection.detail, dict) else {}
                await record_event(
                    'error', 'scenario_validation', session_id=ctx.session_id, run_id=ctx.run_id,
                    status='error', error=rejection.code,
                    details={'attempt': attempt + 1,
                             'reason': details.get('reason') if rejection.code == 'INVALID_QUESTION_SOURCE' else None,
                             'summary': rejection_summary(rejection)},
                    sink=self.d.trace,
                )
                bad_openers = (
                    set(details.get('rejected_opener_ids') or ())
                    if rejection.code == 'INVALID_SCENARIO_REVIEW' else set()
                )
                # Without a planner call or a demoted translated opener, another round would repeat itself.
                if attempt == 3 or (planned is None and not bad_openers):
                    raise rejection
                unsupported = Counter()
                if attempt and rejection.code == 'INVALID_SCENARIO_REVIEW':
                    # Rejected again: usually neither the CV nor the JD has anything on the competency, for
                    # example a backend JD for an AI role. No wording repairs that; a bank question needs no citation.
                    unsupported = rejected_by_competency(scenario, details, fixed_ids | translated_ids)
                if bad_openers or unsupported:
                    before = allocation
                    demoted.update(q.based_on for qs in openers.values() for q in qs if q.question_id in bad_openers)
                    openers = {
                        cid: [q for q in qs if q.question_id not in bad_openers]
                        for cid, qs in openers.items()
                    }
                    openers = {cid: qs for cid, qs in openers.items() if qs}
                    if unsupported:
                        wanted = [item.model_copy(update={'bank_question_count': min(
                            item.question_count, len(openers.get(item.competency_id, [])) + unsupported[item.competency_id])})
                            for item in allocation]
                        openers, _ = await opening_bank_questions(
                            wanted, [q for q in bank if q.question_id not in demoted], rechecks)
                    allocation = with_openers(allocation, openers)
                    bank_fallback |= {item.competency_id for item, old in zip(allocation, before, strict=True)
                                      if item.bank_question_count > old.bank_question_count}
                    fixed_ids = {q.question_id for qs in openers.values() for q in qs if q.source != 'generated' or q.recheck}
                    translated_ids = {q.question_id for qs in openers.values() for q in qs} - fixed_ids
                    planned_allocation, planner_bank = opener_inputs(allocation, openers)
                    data['questions'] = [q.model_dump() for q in planner_bank]
                    data['allocation'] = [item.model_dump(exclude={'bank_question_count'}) for item in planned_allocation]
                    data['opening_questions'] = [
                        {'question_id': q.question_id, 'competency_id': q.competency_id, 'text': q.text}
                        for questions in openers.values() for q in questions
                    ]
                    source_plan = plan_source_mix(
                        allocation, kinds, readme_competencies, readme_slots, cv_competencies=cv_competencies,
                        code_competencies=code_competencies,
                    )
                    if source_plan:
                        data['source_plan'] = source_plan
                    else:
                        data.pop('source_plan', None)
                budget.correction()
                data['validation_error'] = rejection.code
                if planned is not None:
                    data['rejected_scenario'] = planned.model_dump()
                else:
                    data.pop('rejected_scenario', None)
                data['validation_detail'] = rejection.detail

            if imbalanced:
                warnings.append('SCENARIO_SOURCE_IMBALANCE')
            warnings.extend(unused)
            warnings.extend(f'SCENARIO_BANK_FALLBACK:{key}' for key in sorted(bank_fallback))
            state.scenario = scenario
            state.scenario_topics = {
                item.competency_id: item.name(state.config.language) for item in holder['framework'].competencies
            }
            state.status, state.warnings = 'READY', list(dict.fromkeys(warnings))
            return {'status': 'ready'}

        graph = StateGraph(PreparationPayload)
        graph.add_node('load_sources', load)
        graph.add_node('plan', plan)
        graph.add_edge(START, 'load_sources')
        graph.add_edge('load_sources', 'plan')
        graph.add_edge('plan', END)
        try:
            return (await graph.compile().ainvoke({'status': 'new'}))['status']
        finally:
            if 'investigation' in holder:
                holder['investigation'].cancel()
