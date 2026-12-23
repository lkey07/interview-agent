"""Preparing an interview: reading the CV and the job description, then choosing what each question is about.

A technical interview has three kinds of questions: about the candidate's own work, about this job, and
general ones from the question bank. The application chooses the topics and how many of each; a model reads
the documents and words the questions about the candidate and the job (question_writing).
"""

import asyncio
import functools
import math
from collections import Counter
from collections.abc import Sequence
from itertools import zip_longest
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from .contracts import (
    BankQuestion,
    CandidateMemory,
    CodeFinding,
    CompetencyFramework,
    CompetencyProfile,
    CompetencyProfileDraft,
    EvidenceChunk,
    OpeningTranslations,
    Question,
    ReadmeSelection,
    Requirement,
    Scenario,
    Section,
    SourceBundle,
    SourceDocument,
    SourceRef,
)
from .errors import CoreError
from .investigation import MAX_STEPS, investigate
from .job_lines import choose_job_lines, is_job_line
from .live_planning import plan_live_code
from .llm import Budget, external
from .openers import (
    bank_key,
    choose_openers,
    opening_questions,
    recheck_questions,
    translation_problems,
)
from .privacy import Redactor
from .prompting import structured
from .question_writing import Slot, write_questions
from .sources import (
    build_profile,
    locate,
    validate_bank,
    validate_repository_documents,
    validate_sources,
    whole_lines,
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
# One main question per 5 minutes, follow-ups included: 30/45/60 minutes -> 6/9/12 questions.
QUESTION_MINUTES = 5
MAX_QUESTIONS = 12
# Share of the questions on the catalogue's topics that are asked as the bank wrote them.
BANK_SHARE = 0.4
# How many questions of earlier interviews the writer hears about, the latest first.
EARLIER_QUESTIONS = 24
MAX_CODE_QUESTIONS = 2
QUESTIONS_PER_CV_LINE = 2
# With fewer topics of the catalogue, lines of the job description fill the interview.
FEW_TOPICS = 3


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
    others = [item.weight for item in profile.required_competencies if item.competency_id not in active_weak]
    if active_weak and others:
        for item in profile.required_competencies:
            if item.competency_id in active_weak:
                item.weight = max(others) + item.weight
    return active_weak


def job_line_count(total: int, topics: int) -> int:
    """How many questions go to lines of the job description that no topic covers: a third, and half when
    few topics would have to fill the interview."""
    return min(total // (2 if topics < FEW_TOPICS else 3), max(1, total - topics))


def allocate_questions(weights: dict[str, float], total: int, *, most: int = 0,
                       weak: set[str] | frozenset[str] = frozenset()) -> dict[str, int]:
    """Questions per topic, the heaviest topic first: one each, the others in proportion to the weights.

    Topics the candidate was weak at get at least 60 % of them; the interview may then have up to ``most``.
    """
    weights = dict(sorted(weights.items(), key=lambda item: -item[1]))
    focus = [key for key in weights if key in weak]
    others = len(weights) - len(focus)
    total = max(total, len(weights))
    if focus and others:
        total = max(total, min(most, (5 * others + 1) // 2))
    counts = dict.fromkeys(weights, 1)
    for _ in range(total - len(counts)):
        short = focus and others and sum(counts[key] for key in focus) < total * 0.6
        key = max(focus if short else weights, key=lambda key: weights[key] / (2 * counts[key] + 1))
        counts[key] += 1
    return counts


def share_bank_questions(counts: dict[str, int], bank_rows: dict[str, int], shown: set[str]) -> dict[str, int]:
    """How many questions of each topic come from the bank: about BANK_SHARE of all.

    Every topic keeps questions written for this interview as long as possible, one that the CV shows work
    on (``shown``) longest. ``counts`` has the heaviest topic first.
    """
    bank = dict.fromkeys(counts, 0)
    for _ in range(int(sum(counts.values()) * BANK_SHARE + 0.5)):
        left = {key: counts[key] - bank[key] - (key in shown) for key in reversed(counts)
                if bank[key] < min(counts[key], bank_rows.get(key, 0))}
        if not left:
            break
        bank[max(left, key=left.get)] += 1
    return bank


def own_work(profile: CompetencyProfile, cv: list[EvidenceChunk]) -> dict[str | None, list[str]]:
    """The lines of the CV about the candidate's work, for each competency they show and in the order of the CV;
    under None those that show none of them. When no line shows work, the lines that mention a competency."""
    strong = [item for item in profile.evidence_in_cv if item.strength == 'strong']
    found: dict[str | None, list[str]] = {}
    for chunk in cv:
        quotes = [(item.competency_id, item.source_ref.quote) for item in strong or profile.evidence_in_cv
                  if item.source_ref.chunk_id == chunk.ref.chunk_id]
        for key, quote in sorted(quotes, key=lambda item: chunk.text.index(item[1])):
            lines = found.setdefault(key, [])
            if (line := whole_lines(quote, chunk.text)) not in lines:
                lines.append(line)
    return found


def question_slots(open_counts: dict[str, int], shown: dict[str | None, list[str]], requirements: dict[str, list[str]],
                   code: list[tuple[CodeFinding, EvidenceChunk]], covers: dict[str, str],
                   earlier: Sequence[SourceRef] = ()) -> list[Slot]:
    """What each question written for this interview is about.

    About half are about the candidate's own work, spread over the topics where it shows and over the lines
    of the CV. The others are about this job. What ``earlier`` interviews asked about comes last.
    """
    def file_of(ref: SourceRef) -> str:
        return ref.chunk_id.rpartition(':')[0]

    def times_asked(line: str) -> int:
        return sum(ref.quote in line for ref in earlier)

    files = {file_of(ref) for ref in earlier} - {''}
    code = sorted(code, key=lambda item: file_of(item[1].ref) in files)
    left, asked, used = dict(open_counts), Counter(), Counter()
    wanted = math.ceil(sum(left.values()) / 2)
    chosen: list[tuple[str, str, dict]] = []
    for finding, chunk in code:  # The best passages first.
        key = finding.competency_id
        if len(chosen) < min(MAX_CODE_QUESTIONS, max(1, wanted // 2)) and left.get(key):
            chosen.append((key, 'code', {'code': chunk.text, 'ref': chunk.ref, 'observation': finding.observation,
                                         'question_angle': finding.question_angle}))
            left[key] -= 1
            asked[key] += 1
    lines = [(0, key, line) for key in left for line in shown.get(key, [])]
    # Work that shows none of the topics comes after that, wherever there is room for it.
    lines += [(1, key, line) for line in shown.get(None, []) for key in left if not is_job_line(key)]
    while len(chosen) < wanted and (
            fitting := [item for item in lines if left[item[1]] and used[item[2]] < QUESTIONS_PER_CV_LINE]):
        _, key, line = min(fitting, key=lambda item: (used[item[2]], times_asked(item[2]), item[0], asked[item[1]]))
        chosen.append((key, 'cv', {'evidence': line, 'requirements': requirements[key]}))
        left[key] -= 1
        asked[key] += 1
        used[line] += 1
    chosen += [(key, 'job', {'requirements': requirements[key]}) for key, count in left.items() for _ in range(count)]
    chosen.sort(key=lambda item: ('cv', 'code', 'job').index(item[1]))
    return [Slot(slot=number, competency_id=key, competency=covers[key], source=source, **about)
            for number, (key, source, about) in enumerate(chosen, 1)]


def ordered_sections(topics: list[str], lines: list[str], bank: dict[str, list[Question]],
                     written: dict[str, dict[str, list[Question]]], duration_min: int) -> list[Section]:
    """The interview in the order it is held: topic by topic, those of the catalogue in turn with lines of the
    job description. A topic starts with the candidate's own work, in turn with bank questions, and ends with
    the situations of this job."""
    def alternate(one, other):
        return [item for pair in zip_longest(one, other) for item in pair if item is not None]

    found = {}
    for key in alternate(topics, lines):
        own = written.get(key, {})
        found[key] = alternate(own.get('own', []), bank.get(key, [])) + own.get('job', [])
    total = sum(map(len, found.values()))
    return [Section(competency_id=key, time_budget_min=duration_min * len(questions) / total, questions=questions)
            for key, questions in found.items() if questions]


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

        async def attach_readme(focus) -> list[str]:
            """Add what the READMEs of the candidate's repositories say about these topics. They only help to
            understand the CV, so any failure leaves the interview as it is."""
            port = getattr(self.d, 'readme', None)
            if port is None or not focus or budget.tools >= budget.max_tools:
                return []

            async def select(*args):
                async with asyncio.timeout(README_TIMEOUT_S):
                    return await port.select_readme(*args)

            try:
                raw = ReadmeSelection.model_validate(
                    await invoke_tool('select_readme', select, ctx, state.config.cv_id, focus))
                documents = [SourceDocument.model_validate(item) for item in
                             await redactor.structure([d.model_dump(mode='json') for d in raw.documents])]
                add_documents(documents)
            except Exception as exc:
                if isinstance(exc, CoreError) and exc.code == 'DEADLINE_EXCEEDED':
                    raise
                await record_event('error', 'readme_selection', session_id=ctx.session_id, run_id=ctx.run_id,
                                   status='error', error=getattr(exc, 'code', None) or type(exc).__name__,
                                   sink=self.d.trace)
                return ['README_UNAVAILABLE']
            return []

        async def attach_code(topics):
            """Add the code passages the investigator chose for these topics."""
            task = holder.get('investigation')
            if task is None:
                return
            # Leave enough time to write the questions, whatever the investigator is still doing.
            await asyncio.wait({task}, timeout=min(INVESTIGATION_TIMEOUT_S, max(1, budget.remaining - 60)))
            if not task.done():
                return
            documents, findings = task.result()
            findings = {key: finding for key, finding in findings.items() if finding.competency_id in topics}
            for document in documents:
                document.chunks = [c for c in document.chunks if c.ref.chunk_id in findings]
            add_documents([d for d in documents if d.chunks])
            state.code_findings = findings

        def passages(kind) -> list[EvidenceChunk]:
            return [chunk for document in holder['bundle'].documents if document.source.kind == kind
                    for chunk in document.chunks]

        def add_documents(documents):
            documents = validate_repository_documents(documents, holder['bundle'])
            holder['bundle'].documents.extend(documents)
            state.chunks.extend(c for d in documents for c in d.chunks)
            state.source_scope.sources.extend(d.source for d in documents)

        async def bank_questions(wanted, bank, rechecks):
            """This many questions of the bank for each topic, the coach's own first; rows in another language
            are translated in one small call. A row without a usable translation is left out."""
            language = state.config.language
            chosen = choose_openers(wanted, bank, language)
            for key, questions in rechecks.items():
                chosen[key] = [*questions, *chosen.get(key, [])][:wanted[key]]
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

        async def earlier_questions() -> list[Question]:
            """What this candidate was asked before. Without it the interview may only repeat a question."""
            store = getattr(self.d, 'store', None)
            if store is None:
                return []
            try:
                return await external(store.asked_questions(ctx.owner_id, state.config.kind), budget)
            except Exception as exc:
                await record_event('error', 'earlier_questions', session_id=ctx.session_id, run_id=ctx.run_id,
                                   status='error', error=getattr(exc, 'code', None) or type(exc).__name__,
                                   sink=self.d.trace)
                return []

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
            holder['earlier'] = await earlier_questions()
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
                                            self.d, redactor, holder['earlier'])
                state.status, state.warnings = 'READY', [*holder['memory_warnings'], *warnings]
                return {'status': 'ready'}
            state.warnings = [*holder['memory_warnings'], *await read_documents(), *await plan_questions()]
            state.status = 'READY'
            return {'status': 'ready'}

        async def read_documents() -> list[str]:
            """Fill the profile: what the job needs and what the CV shows about it; returns the warnings."""
            data = {'role': state.config.role, 'level': state.config.level, 'framework': holder['framework'].model_dump(),
                    'cv': [chunk.text for chunk in passages('cv')],
                    'job_description': [chunk.text for chunk in passages('jd')]}
            for _ in range(3):
                try:
                    draft = await structured(
                        self.d.model, 'profile', data, CompetencyProfileDraft, self.settings, budget, redactor,
                    )
                except CoreError as exc:
                    if exc.code == 'CONTEXT_BUDGET_EXCEEDED':
                        raise CoreError('SOURCE_CONTEXT_TOO_LARGE') from None
                    raise
                state.profile, warnings, problems = build_profile(
                    draft, holder['framework'], holder['bundle'], state.config)
                if not problems:
                    break
                data['validation_error'] = problems
            if not state.profile.required_competencies:
                raise CoreError('INVALID_PROFILE_EVIDENCE')
            return warnings

        async def search(competency_ids, focus, language) -> list[BankQuestion]:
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
            # Stories of the past have their own kind of interview.
            questions = [q for q in questions if q.type != 'behavioral']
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

        async def plan_questions() -> list[str]:
            """Fill the scenario; returns the warnings."""
            config, language, profile, memory = state.config, state.config.language, state.profile, holder['memory']
            framework = holder['framework'].competencies

            # The topics and how many questions each gets.
            weak = apply_memory_to_profile(profile, memory, config.role)
            weights = {item.competency_id: item.weight for item in profile.required_competencies}
            total = min(MAX_QUESTIONS, max(1, config.duration_min // QUESTION_MINUTES))
            lines = choose_job_lines(profile.other_requirements, job_line_count(total, len(weights)),
                                     jd_id=config.jd_id, memory=memory, preferred_too=len(weights) < FEW_TOPICS)
            counts = allocate_questions(weights, total - len(lines), weak=set(weak),
                                        most=min(MAX_QUESTIONS, config.duration_min // 2) - len(lines))
            topics = list(counts)
            state.memory_weak_competencies = [
                *weak, *(key for key in lines if memory is not None and key in memory.weak_competencies)]

            focus = question_focus(profile, holder['framework'], config)
            earlier = holder['earlier']
            known = {bank_key(question.bank_question_id) for question in earlier if question.bank_question_id}
            found = await search(topics, focus, language)
            have = Counter(q.competency_id for q in found if bank_key(q.question_id) not in known)
            if thin := [key for key in topics if have[key] < counts[key]]:
                # A question the bank has only in the other language is translated.
                here = {bank_key(q.question_id) for q in found}
                found += [q for q in await search(thin, focus, 'en' if language == 'vi' else 'vi')
                          if bank_key(q.question_id) not in here]
            warnings = [f'QUESTION_BANK_MISSING:{key}'
                        for key in topics if not any(q.competency_id == key for q in found)]
            # A topic whose bank questions were all asked gets questions written for this interview instead.
            bank = [q for q in found if bank_key(q.question_id) not in known]
            rows = Counter(q.competency_id for q in bank)
            readme_warnings, _ = await asyncio.gather(attach_readme(focus), attach_code(topics))

            # The questions of the bank, and those of the coach about earlier weak points.
            shown = own_work(profile, passages('cv'))
            coded = {finding.competency_id for finding in state.code_findings.values()}
            wanted = share_bank_questions(counts, rows, {*shown, *coded})
            counts |= dict.fromkeys(lines, 1)
            focuses, coach_language = await rechecks_due(state.memory_weak_competencies)
            state.recheck_points = {item.focus_id: item.recheck_points for item in focuses}
            rechecks = recheck_questions(focuses, coach_language, config.level)
            wanted = {key: min(count, max(wanted.get(key, 0), len(rechecks.get(key, []))))
                      for key, count in counts.items()}
            from_bank, bank_warnings = await bank_questions(wanted, bank, rechecks)
            warnings += readme_warnings + bank_warnings

            # The questions about this candidate and this job.
            technical = sorted((line for line in profile.other_requirements if line.importance != 'none'),
                               key=lambda line: line.importance != 'core')
            requirements = {item.competency_id: [item.source_ref.quote, *(
                line.quote for line in technical if line.competency_id == item.competency_id)]
                for item in profile.required_competencies} | {key: [line.quote] for key, line in lines.items()}
            covers = {item.competency_id: f'{item.name(language)}: {item.description}' for item in framework}
            covers |= {key: line.quote for key, line in lines.items()}
            chunks = {chunk.ref.chunk_id: chunk for chunk in state.chunks}
            code = [(finding, chunks[chunk_id]) for chunk_id, finding in state.code_findings.items()]
            slots = question_slots({key: count - len(from_bank.get(key, [])) for key, count in counts.items()},
                                   shown, requirements, code, covers,
                                   [ref for question in earlier for ref in question.source_refs])
            note = memory.candidate_note if memory is not None and (
                memory.target_role.strip().casefold() == config.role.strip().casefold()) else ''
            wishes = '\n'.join(filter(None, [note, memory.improvement_plan if weak else '']))
            written = await write_questions(
                slots, {kind: passages(kind) for kind in ('cv', 'readme', 'jd')}, language=language,
                about={'role': config.role, 'level': config.level, **({'wishes': wishes} if wishes else {})},
                already_asked=[*(q.text for questions in from_bank.values() for q in questions),
                               *(q.text for q in earlier[:EARLIER_QUESTIONS])],
                ctx=ctx, budget=budget, settings=self.settings, dependencies=self.d, redactor=redactor) if slots else {}
            lost = Counter(topics[0] if slot.competency_id in lines else slot.competency_id
                           for slot in slots if slot.slot not in written)
            if lost:
                used = {q.question_id for questions in from_bank.values() for q in questions}
                left = [q for q in bank if q.question_id not in used]
                enough = Counter(q.competency_id for q in left)
                # A question from an earlier interview is better than none.
                left += [q for q in found
                         if bank_key(q.question_id) in known and enough[q.competency_id] < lost[q.competency_id]]
                spare, _ = await bank_questions(lost, left, {})
                for key, questions in spare.items():
                    from_bank.setdefault(key, []).extend(questions)
                    warnings.append(f'SCENARIO_BANK_FALLBACK:{key}')

            titles = {item.competency_id: item.name(language) for item in framework}
            earlier = {item.competency_id: item.title for target in (memory.job_targets if memory else [])
                       for item in target.requirements}
            titles |= {key: earlier.get(key) or line.quote[:100] for key, line in lines.items()}
            own: dict[str, dict[str, list[Question]]] = {}
            for slot in slots:
                if item := written.get(slot.slot):
                    question = Question(question_id=f'written-{slot.slot}', competency_id=slot.competency_id,
                                        source='generated', source_refs=item.refs, text=item.text)
                    state.answer_points[question.question_id] = item.answer_points
                    own.setdefault(slot.competency_id, {}).setdefault(
                        'job' if slot.source == 'job' else 'own', []).append(question)
                    if slot.competency_id in lines and item.topic:
                        titles[slot.competency_id] = item.topic[:100]
            sections = ordered_sections(topics, list(lines), from_bank, own, config.duration_min)
            if not sections:
                raise CoreError('INVALID_MODEL_OUTPUT')
            asked = {section.competency_id for section in sections}
            for section in sections:
                section.title = titles[section.competency_id]
            for key, line in lines.items():
                if key in asked:
                    profile.other_requirements.remove(line)
                    profile.required_competencies.append(Requirement(
                        competency_id=key, weight=min(weights.values()), source_ref=locate(line.quote, passages('jd'))))
            state.scenario = Scenario(role=config.role, level=config.level, duration_min=config.duration_min,
                                      sections=sections)
            state.scenario_topics = {key: title for key, title in titles.items() if key in asked or key not in lines}
            if config.duration_min < 2 * len(state.scenario.questions):
                warnings.append('SCENARIO_TIME_TIGHT')
            await record_event(
                'step', 'question_plan', session_id=ctx.session_id, run_id=ctx.run_id,
                details={'topics': len(asked & set(topics)), 'job_lines': len(asked & set(lines)),
                         'from_bank': sum(map(len, from_bank.values())),
                         **Counter(slot.source for slot in slots if slot.slot in written),
                         'not_written': [slot.competency for slot in slots if slot.slot not in written]},
                sink=self.d.trace,
            )
            return warnings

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
