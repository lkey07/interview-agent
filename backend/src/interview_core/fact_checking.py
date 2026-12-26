"""The fact checker agent: verifies technical statements in the answers before they are graded.

It first picks the statements that deserve checking, and the documentation is searched for each of them.
Then it gathers what is still missing with tools: official documentation, the candidate's own repository,
and Python run in the isolated sandbox. A conclusion counts only with a
verbatim quote from something a tool returned, so graders and candidates can follow it.
"""

import asyncio
import re
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import quote as url_quote

from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field, field_validator, model_validator

from .agent_loop import InvalidToolUse, declare_tool, run_agent
from .answers import answers_question, is_dont_know_turn, is_skip_turn
from .contracts import CodeFinding, FactCheck, FactSource
from .investigation import CODE_TOOLS, MAX_READ_LINES, CodeBrowser
from .language import has_vietnamese_diacritics, has_vietnamese_prose
from .llm import Budget
from .privacy import Redactor
from .prompting import prompt, structured
from .quotes import locate_quote
from .telemetry import span

TIMEOUT_S = 50
REQUEST_S = 10
MAX_STEPS = 6
MAX_CHECKS = 8
MAX_STATEMENTS = 6
PASSAGES_PER_SEARCH = 2
SCRIPT_CHARS = 4_000


# Links and roles of Markdown and reStructuredText. A quote is copied, and later shown, as it reads.
_MARKUP = re.compile(r'!?\[([^\]\[]+)\]\([^)\s]*\)|:[a-z:]+:`~?([^`<]+?)(?:\s*<[^`]*>)?`|`([^`<]+?)\s*<[^`>]*>`__?')


def _as_read(text: str) -> str:
    return _MARKUP.sub(lambda match: match[1] or match[2] or match[3], text)


class SearchDocs(BaseModel):
    keywords: str = Field(min_length=2, max_length=200, description='English keywords, as the documentation words it.')
    source: str | None = Field(default=None, description='One documentation, or null for all.')

    @field_validator('keywords', mode='before')
    @classmethod
    def join_list(cls, value):
        return ' '.join(map(str, value)) if isinstance(value, list) else value


class RunPython(BaseModel):
    code: str = Field(min_length=1, max_length=SCRIPT_CHARS, description=(
        'Python 3.12 script that prints what you need to see. Standard library only, no network or files.'))


class _Statement(BaseModel):
    question_id: str
    statement: str = Field(min_length=3, max_length=600, description='Copied verbatim from that answer: one claim.')
    in_english: str = Field(min_length=3, max_length=400, description='What the candidate says there, in English, unchanged.')
    fact: str = Field(min_length=3, max_length=400, description=(
        'In English, one sentence: what is true about exactly this point, as documentation would put it.'))
    searches: list[str] = Field(min_length=1, max_length=2, description=(
        'English search terms for that sentence, three to six words each, in two different wordings.'))
    documentation: list[str] = Field(default_factory=list, max_length=2, description=(
        'The one or two names from "documentation" that cover this subject; empty if none does.'))


class _Statements(BaseModel):
    statements: list[_Statement] = Field(max_length=MAX_STATEMENTS)


class _Evidence(BaseModel):
    evidence_id: str
    quote: str = Field(min_length=3, max_length=500, description='Copied verbatim from that evidence.')


class _Check(BaseModel):
    question_id: str
    claim: str = Field(min_length=3, max_length=600, description='Copied verbatim from the candidate\'s answer.')
    verdict: Literal['correct', 'incorrect', 'unsettled'] = Field(description=(
        'unsettled: the evidence neither confirms nor contradicts the statement. It is then not reported.'))
    explanation: str = Field(min_length=1, max_length=500, description=(
        'One or two sentences in the interview language: what the evidence shows about this statement.'))
    evidence: list[_Evidence] = Field(max_length=2, description=(
        'What confirms or contradicts the statement. Empty only when the verdict is unsettled.'))

    @model_validator(mode='before')
    @classmethod
    def without_evidence(cls, data):
        # Light models leave out what the schema calls optional, so it does not; one check without it is refused alone.
        return {'evidence': [], **data} if isinstance(data, dict) else data


class _Review(BaseModel):
    index: int
    proving_quotes: list[int] = Field(description='Numbers of the quotes that prove the verdict; empty if none does.')


class _Reviews(BaseModel):
    reviews: list[_Review]


class _Report(BaseModel):
    checks: list[_Check] = Field(max_length=MAX_CHECKS)


SEARCH_DOCS = declare_tool('search_docs', 'Search official documentation.', SearchDocs)
RUN_PYTHON = declare_tool('run_python', 'Run a short Python script in an isolated sandbox.', RunPython)
_REPORT = declare_tool('report_fact_checks', 'Submit the verified statements. Ends the work when all are valid.', _Report)


@dataclass(frozen=True)
class _Found:
    """Something a tool returned, kept so that quotes from it can be checked."""
    kind: Literal['docs', 'code', 'run']
    title: str
    text: str
    url: str | None = None
    script: str = ''


class FactChecker:
    def __init__(self, answers: dict[str, list], language: str, ctx, dependencies, *,
                 code: CodeBrowser | None, doc_sources: list[str], about_code: set[str] = frozenset()):
        self.answers = answers  # question_id -> the candidate's turns
        self.language, self.ctx, self.d = language, ctx, dependencies
        self.code, self.doc_sources, self.about_code = code, doc_sources, about_code
        self.evidence: dict[str, _Found] = {}
        self.checks: list[FactCheck] = []
        self.open: list[_Statement] = []  # Picked, and without a verdict yet.
        self.searched_again = False

    @property
    def tools(self) -> list:
        return [*([SEARCH_DOCS] if self.doc_sources else []),
                *([RUN_PYTHON] if getattr(self.d, 'coding_sandbox', None) is not None else []),
                *(CODE_TOOLS if self.code else []), _REPORT]

    def _keep(self, found: _Found) -> str:
        evidence_id = f'e{len(self.evidence) + 1}'
        self.evidence[evidence_id] = found
        return evidence_id

    async def use(self, name: str, args: dict) -> tuple[Any, bool]:
        if name == 'search_docs':
            return await self._search(SearchDocs.model_validate(args)), False
        if name == 'run_python':
            code = RunPython.model_validate(args).code
            output = await self.d.coding_sandbox.run_script(self.ctx, code)
            return {'evidence_id': self._keep(_Found('run', 'Python', output, script=code)), 'output': output}, False
        if name == 'report_fact_checks':
            return self._report(_Report.model_validate(args).checks)
        return self.read_file(args) if name == 'read_file' else self.code.use(name, args), False

    def read_file(self, args: dict) -> dict:
        output, repository = self.code.use('read_file', args), self.code.repository(args['repository'])
        return {**output, 'evidence_id': self._keep(_Found(
            'code', f'{repository.name} · {args["path"]}', repository.files[args['path']],
            f'{repository.url}/blob/{repository.commit_sha}/{url_quote(args["path"])}'))}

    async def _search(self, args: SearchDocs) -> dict:
        if args.source and args.source not in self.doc_sources:
            raise InvalidToolUse(f'Unknown source. Choose from: {", ".join(self.doc_sources)}, or null.')
        return {'passages': self._shown(await self.d.reference.search(self.ctx, args.keywords, args.source, 4))}

    def _shown(self, passages) -> list[dict]:
        return [{'evidence_id': self._keep(_Found('docs', f'{passage.source} · {passage.title}', body, passage.url)),
                 'source': passage.source, 'title': passage.title, 'text': body}
                for passage in passages for body in [_as_read(passage.text)]]

    async def look_up(self, statements: list[_Statement]) -> list[dict]:
        """What the documentation has on every statement, searched for one statement at a time."""
        def covering(item: _Statement) -> list[str]:
            return [name for name in item.documentation if name in self.doc_sources]

        # Nothing here settles a statement that no documentation covers: a search everywhere finds passages with the
        # same words about something else, and all conclusions from those were dropped in the end.
        self.open = [item for item in statements if (covering(item) or item.question_id in self.about_code) and any(
            locate_quote(item.statement, turn.text) for turn in self.answers.get(item.question_id, []))]

        async def passages(item: _Statement) -> dict:
            # Also in the words of the candidate: "fact" only leads to what speaks against a statement that looks wrong.
            found = await asyncio.gather(*(self.d.reference.search(self.ctx, keywords[:200], source, PASSAGES_PER_SEARCH)
                                           for source in covering(item) for keywords in [item.in_english, *item.searches]))
            unique = {(passage.url, passage.text): passage for group in found for passage in group}
            return {'question_id': item.question_id, 'statement': item.statement, 'searched_for': item.fact,
                    'passages': self._shown(unique.values())}
        return await asyncio.gather(*(passages(item) for item in self.open))

    def _report(self, checks: list[_Check]) -> tuple[dict, bool]:
        rejected = []
        unsettled = []
        for index, check in enumerate(checks):
            if check.verdict == 'unsettled':
                unsettled.append(check)
                continue
            try:
                accepted = self._accept(check)
            except InvalidToolUse as exc:
                rejected.append({'index': index, 'problem': str(exc)})
            else:
                # A corrected report repeats accepted statements, sometimes cut a little differently.
                if not any(other.turn_id == accepted.turn_id and (other.claim in accepted.claim or accepted.claim in other.claim)
                           for other in self.checks):
                    self.checks.append(accepted)
        result = {'accepted': len(self.checks), 'rejected': rejected}

        def about(item, check):
            return item.question_id == check.question_id and bool(
                locate_quote(item.statement, check.claim) or locate_quote(check.claim, item.statement))

        self.open = [item for item in self.open if not any(about(item, check) for check in self.checks)]
        silent = [item.statement for item in self.open if not any(about(item, check) for check in checks)]
        if silent:
            # Small models report one easy statement, or nothing, and call it done.
            return {**result, 'without_verdict': silent, 'instruction': (
                'Read the passages of these statements again. Now report only these, with one verdict for each; '
                'everything accepted is stored.')}, False
        if unsettled and self.doc_sources and not self.searched_again:
            self.searched_again = True
            return {**result, 'unsettled': [check.claim for check in unsettled], 'instruction': (
                'Search once more for each of these, one search_docs call per statement with other words, all in one '
                'response. Then report a verdict for every one again.')}, False
        return result, not rejected

    def _accept(self, check: _Check) -> FactCheck:
        turn_id, claim = next(((turn.turn_id, exact) for turn in self.answers.get(check.question_id, [])
                               if (exact := locate_quote(check.claim, turn.text))), (None, None))
        if claim is None:
            raise InvalidToolUse('claim must be copied verbatim from an answer to that question.')
        if self.language == 'vi' and not has_vietnamese_diacritics(check.explanation):
            raise InvalidToolUse('Write explanation in Vietnamese with full diacritics.')
        if self.language == 'en' and has_vietnamese_prose(check.explanation):
            raise InvalidToolUse('Write explanation in English, the interview language.')
        if not check.evidence:
            raise InvalidToolUse('Quote the evidence, or report the statement as unsettled.')
        sources = []
        for item in check.evidence:
            found = self.evidence.get(item.evidence_id)
            if found is None:
                raise InvalidToolUse(f'Unknown evidence_id {item.evidence_id}.')
            # Tool output showed "12: code"; the stored file has no line numbers. Line breaks come back as "\\n".
            quote = item.quote if found.kind != 'docs' else item.quote.replace('\\n', '\n')
            exact = locate_quote(re.sub(r'(?m)^\s*\d+: ?', '', quote) if found.kind == 'code' else quote, found.text)
            if exact is None:
                raise InvalidToolUse(f'The quote is not in {item.evidence_id}. Copy it verbatim.')
            if found.kind == 'run' and locate_quote(exact, found.script):
                raise InvalidToolUse('That output is text you wrote in the script, which proves nothing. '
                                     'Let Python compute it, or use the documentation.')
            url = found.url
            if found.kind == 'code' and not url.endswith('.ipynb'):
                line = found.text[:found.text.index(exact)].count('\n') + 1
                url += f'#L{line}-L{line + exact.count(chr(10))}'
            sources.append(FactSource(kind=found.kind, title=found.title, url=url, quote=exact))
        if check.verdict == 'correct' and check.question_id in self.about_code and all(s.kind == 'docs' for s in sources):
            raise InvalidToolUse('This answer is about specific code. General documentation cannot confirm it: '
                                 'cite the code or a run, or leave it out.')
        ids = rf"\b(?:{'|'.join(self.evidence)})\b"
        explanation = re.sub(rf'\s*\([^()]*{ids}[^()]*\)', '', check.explanation)
        if re.search(ids, explanation):
            raise InvalidToolUse('The candidate does not know evidence IDs. Leave them out of explanation.')
        return FactCheck(question_id=check.question_id, turn_id=turn_id, claim=claim, verdict=check.verdict,
                         explanation=explanation, sources=sources)


def surroundings(checker: FactChecker, finding: CodeFinding | None) -> dict:
    """The file around the passage the question showed: a setting elsewhere in it can decide the answer."""
    if finding is None or checker.code is None or finding.repository not in checker.code.repositories:
        return {}
    return {'shown_lines': f'{finding.start_line}-{finding.end_line}', 'file': checker.read_file({
        'repository': finding.repository, 'path': finding.path, 'start_line': max(1, finding.end_line - MAX_READ_LINES // 2 - 50)})}


async def _keep_proven(checks: list[FactCheck], questions: dict[str, str], budget, settings, dependencies) -> list[FactCheck]:
    """A second look at the quotes alone: the checker tends to cite passages that are merely on the topic."""
    if not checks:
        return []
    reply = await structured(dependencies.model, 'fact_review', {'conclusions': [
        {'index': index, 'question': questions[check.question_id], 'statement': check.claim, 'verdict': check.verdict,
         'quotes': [{'number': number, 'from': source.title, 'text': source.quote}
                    for number, source in enumerate(check.sources)]}
        for index, check in enumerate(checks)]}, _Reviews, settings, budget, Redactor(dependencies.privacy))
    proving = {review.index: set(review.proving_quotes) for review in reply.reviews}
    kept = [check.model_copy(update={'sources': [
        source for number, source in enumerate(check.sources) if number in proving.get(index, ())]})
        for index, check in enumerate(checks)]
    return [check for check in kept if check.sources]


async def check_facts(state, questions, ctx, settings, dependencies) -> list[FactCheck] | None:
    """Verify the answers to these questions. Optional: any failure only means fewer verified facts, None if it left none."""
    answers: dict[str, list] = {}
    for turn in state.transcript:
        if answers_question(turn) and turn.text.strip() and not is_skip_turn(turn) and not is_dont_know_turn(turn):
            answers.setdefault(turn.question_id, []).append(turn)
    asked = [question for question in questions if question.question_id in answers]
    if not asked or not hasattr(getattr(dependencies, 'model', None), 'invoke_tools'):
        return []
    answers = {question.question_id: answers[question.question_id] for question in asked}
    checks: list[FactCheck] = []
    budget = Budget(max_requests=MAX_STEPS + 4, max_tools=30, timeout=TIMEOUT_S, request_timeout=REQUEST_S)
    try:
        async with span('step', 'check_facts'), asyncio.timeout(TIMEOUT_S):
            commits = {source.source_id: source.version for source in state.source_scope.sources if source.kind == 'code'}
            repositories = []
            if any(question.code for question in asked) and commits and getattr(dependencies, 'code', None) is not None:
                repositories = await dependencies.code.load_repositories(ctx, state.config.cv_id, commits)
            reference = getattr(dependencies, 'reference', None)
            checker = FactChecker(
                answers, state.config.language, ctx, dependencies,
                code=CodeBrowser(repositories) if repositories else None,
                doc_sources=await reference.sources(ctx) if reference is not None else [],
                about_code={question.question_id for question in asked if question.code})
            if len(checker.tools) == 1:
                return []
            about = {question.question_id: state.code_findings[ref.chunk_id] for question in state.questions
                     for ref in question.source_refs if ref.chunk_id in state.code_findings}
            brief = {
                'language': state.config.language, 'role': state.config.role, 'level': state.config.level,
                'documentation': checker.doc_sources, 'repositories': [repository.name for repository in repositories],
                'answers': [{
                    'question_id': question.question_id, 'question': question.text,
                    **({'code': question.code} if question.code else {}),
                    **surroundings(checker, about.get(question.question_id)),
                    'answer': [turn.text for turn in answers[question.question_id]]} for question in asked]}
            if checker.doc_sources:
                doubted = [{'question_id': doubt.question_id, 'statement': doubt.words} for doubt in state.doubts if doubt.question_id in answers]
                chosen = await structured(
                    dependencies.model, 'fact_statements', {**brief, **({'doubted': doubted} if doubted else {})},
                    _Statements, settings, budget, Redactor(dependencies.privacy))
                brief['statements'] = await checker.look_up(chosen.statements)
                if chosen.statements and not checker.open:
                    return []
            messages = prompt('fact_checker', brief)
            messages.append(HumanMessage(content=(
                f'Start now with report_fact_checks: one verdict for each of the {len(checker.open)} statements, with the '
                'quote that settles it.'
                if checker.open else
                f'Start now: choose the statements to check in each of the {len(asked)} answers and call tools for all '
                'of them in this one response.')
                + f" Write every explanation in {'Vietnamese' if state.config.language == 'vi' else 'English'}."))
            try:
                async with asyncio.timeout(budget.remaining - REQUEST_S):  # The rest is for the review.
                    await run_agent(dependencies.model, messages, checker.tools, checker.use, budget=budget,
                                    redact=dependencies.privacy.redact_text, max_steps=MAX_STEPS)
            except Exception:
                if not checker.checks:
                    raise
            # With requests of its own: a loop that broke off has often used all of them on busy models.
            checks = await _keep_proven(checker.checks, {question.question_id: question.text for question in asked},
                                        Budget(max_requests=3, timeout=budget.remaining, request_timeout=REQUEST_S),
                                        settings, dependencies)
    except Exception:
        return checks or None  # The span keeps the reason; the grading goes on without.
    return checks
