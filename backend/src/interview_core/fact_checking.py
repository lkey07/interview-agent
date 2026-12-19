"""The fact checker agent: verifies technical statements in the answers before they are graded.

It decides what deserves checking and gathers evidence with tools: official documentation, the
candidate's own repository, and Python run in the isolated sandbox. A conclusion counts only with a
verbatim quote from something a tool returned, so graders and candidates can follow it.
"""

import asyncio
import re
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import quote as url_quote

from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field, field_validator

from .agent_loop import InvalidToolUse, declare_tool, run_agent
from .answers import answers_question, is_dont_know_turn, is_skip_turn
from .contracts import CodeFinding, FactCheck, FactSource
from .investigation import CODE_TOOLS, MAX_READ_LINES, CodeBrowser
from .language import has_vietnamese_diacritics
from .llm import Budget
from .privacy import Redactor
from .prompting import prompt, structured
from .quotes import locate_quote
from .telemetry import record_event, span

TIMEOUT_S = 50
MAX_STEPS = 6
MAX_CHECKS = 8
SCRIPT_CHARS = 4_000


class _SearchDocs(BaseModel):
    keywords: str = Field(min_length=2, max_length=200, description='English keywords, as the documentation words it.')
    source: str | None = Field(default=None, description='One documentation, or null for all.')

    @field_validator('keywords', mode='before')
    @classmethod
    def join_list(cls, value):
        return ' '.join(map(str, value)) if isinstance(value, list) else value


class _RunPython(BaseModel):
    code: str = Field(min_length=1, max_length=SCRIPT_CHARS, description=(
        'Python 3.12 script that prints what you need to see. Standard library only, no network or files.'))


class _Evidence(BaseModel):
    evidence_id: str
    quote: str = Field(min_length=3, max_length=500, description='Copied verbatim from that evidence.')


class _Check(BaseModel):
    question_id: str
    claim: str = Field(min_length=3, max_length=600, description='Copied verbatim from the candidate\'s answer.')
    verdict: Literal['correct', 'incorrect']
    explanation: str = Field(min_length=1, max_length=500, description=(
        'One or two sentences in the interview language: what the evidence shows about this statement.'))
    evidence: list[_Evidence] = Field(min_length=1, max_length=2)


class _Review(BaseModel):
    index: int
    proving_quotes: list[int] = Field(description='Numbers of the quotes that prove the verdict; empty if none does.')


class _Reviews(BaseModel):
    reviews: list[_Review]


class _Report(BaseModel):
    checks: list[_Check] = Field(max_length=MAX_CHECKS)


_SEARCH_DOCS = declare_tool('search_docs', 'Search official documentation.', _SearchDocs)
_RUN_PYTHON = declare_tool('run_python', 'Run a short Python script in an isolated sandbox.', _RunPython)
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

    @property
    def tools(self) -> list:
        return [*([_SEARCH_DOCS] if self.doc_sources else []),
                *([_RUN_PYTHON] if getattr(self.d, 'coding_sandbox', None) is not None else []),
                *(CODE_TOOLS if self.code else []), _REPORT]

    def _keep(self, found: _Found) -> str:
        evidence_id = f'e{len(self.evidence) + 1}'
        self.evidence[evidence_id] = found
        return evidence_id

    async def use(self, name: str, args: dict) -> tuple[Any, bool]:
        if name == 'search_docs':
            return await self._search(_SearchDocs.model_validate(args)), False
        if name == 'run_python':
            code = _RunPython.model_validate(args).code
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

    async def _search(self, args: _SearchDocs) -> dict:
        if args.source and args.source not in self.doc_sources:
            raise InvalidToolUse(f'Unknown source. Choose from: {", ".join(self.doc_sources)}, or null.')
        passages = await self.d.reference.search(args.keywords, args.source, 4)
        return {'passages': [
            {'evidence_id': self._keep(_Found('docs', f'{passage.source} · {passage.title}', passage.text, passage.url)),
             'source': passage.source, 'title': passage.title, 'text': passage.text} for passage in passages]}

    def _report(self, checks: list[_Check]) -> tuple[dict, bool]:
        rejected = []
        for index, check in enumerate(checks):
            try:
                accepted = self._accept(check)
            except InvalidToolUse as exc:
                rejected.append({'index': index, 'problem': str(exc)})
            else:
                # A corrected report repeats accepted statements, sometimes cut a little differently.
                if not any(other.turn_id == accepted.turn_id and (other.claim in accepted.claim or accepted.claim in other.claim)
                           for other in self.checks):
                    self.checks.append(accepted)
        return {'accepted': len(self.checks), 'rejected': rejected}, not rejected

    def _accept(self, check: _Check) -> FactCheck:
        turn_id, claim = next(((turn.turn_id, exact) for turn in self.answers.get(check.question_id, [])
                               if (exact := locate_quote(check.claim, turn.text))), (None, None))
        if claim is None:
            raise InvalidToolUse('claim must be copied verbatim from an answer to that question.')
        if self.language == 'vi' and not has_vietnamese_diacritics(check.explanation):
            raise InvalidToolUse('Write explanation in Vietnamese with full diacritics.')
        sources = []
        for item in check.evidence:
            found = self.evidence.get(item.evidence_id)
            if found is None:
                raise InvalidToolUse(f'Unknown evidence_id {item.evidence_id}.')
            # Tool output showed "12: code"; the stored file has no line numbers.
            exact = locate_quote(re.sub(r'(?m)^\s*\d+: ?', '', item.quote) if found.kind == 'code' else item.quote, found.text)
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
        return FactCheck(question_id=check.question_id, turn_id=turn_id, claim=claim, verdict=check.verdict,
                         explanation=check.explanation, sources=sources)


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


async def check_facts(state, questions, ctx, settings, dependencies) -> list[FactCheck]:
    """Verify the answers of a finished interview. Optional: any failure only means fewer verified facts."""
    answers: dict[str, list] = {}
    for turn in state.transcript:
        if answers_question(turn) and turn.text.strip() and not is_skip_turn(turn) and not is_dont_know_turn(turn):
            answers.setdefault(turn.question_id, []).append(turn)
    asked = [question for question in questions if question.question_id in answers]
    if not asked or not hasattr(getattr(dependencies, 'model', None), 'invoke_tools'):
        return []
    checks: list[FactCheck] = []
    budget = Budget(max_requests=MAX_STEPS + 3, max_tools=30, timeout=TIMEOUT_S, request_timeout=20)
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
                doc_sources=await reference.sources() if reference is not None else [],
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
            messages = prompt('fact_checker', brief)
            messages.append(HumanMessage(content=(
                f'Start now: choose the statements to check in each of the {len(asked)} answers and call tools for all '
                'of them in this one response.')))
            await run_agent(dependencies.model, messages, checker.tools, checker.use, budget=budget,
                            redact=dependencies.privacy.redact_text, max_steps=MAX_STEPS)
            checks = await _keep_proven(checker.checks, {question.question_id: question.text for question in asked},
                                        budget, settings, dependencies)
    except Exception as exc:
        await record_event('error', 'check_facts', session_id=ctx.session_id, run_id=ctx.run_id, status='error',
                           error=getattr(exc, 'code', None) or type(exc).__name__, sink=getattr(dependencies, 'trace', None))
    await record_event('step', 'fact_checks', session_id=ctx.session_id, run_id=ctx.run_id, details={
        'verdicts': [check.verdict for check in checks], 'sources': [s.kind for check in checks for s in check.sources]},
        sink=getattr(dependencies, 'trace', None))
    return checks
