"""The investigator agent: reads the candidate's repositories and finds code worth asking about.

It works on an in-memory snapshot of each repository at one commit. Nothing is executed. The agent
chooses what to open; the application checks that every passage it reports really exists.
"""

import asyncio
import json
import re
import textwrap
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote
from uuid import uuid4

from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field, ValidationError

from .contracts import (
    CodeFinding,
    EvidenceChunk,
    SourceDocument,
    SourceRef,
    SourceVersion,
)
from .llm import external
from .prompt_guard import neutralize_injection
from .prompting import prompt
from .telemetry import record_event, span

MAX_STEPS = 8
MAX_FINDINGS = 4
MAX_LISTED_FILES = 150
MAX_READ_LINES = 200
MAX_SEARCH_HITS = 30
MAX_TOOL_CHARS = 12_000
# What the agent may read in total before it has to report.
MAX_CONTEXT_CHARS = 120_000
MIN_EXCERPT_LINES = 3
MAX_EXCERPT_LINES = 40
MAX_EXCERPT_CHARS = 2_400


@dataclass(frozen=True)
class CodeRepository:
    """Readable text files of one repository at a pinned commit."""
    source_id: str
    name: str
    url: str
    commit_sha: str
    files: dict[str, str]


class _ListFiles(BaseModel):
    repository: str
    folder: str = Field(default='', description='Only list files below this folder. Empty for the root.')


class _ReadFile(BaseModel):
    repository: str
    path: str
    start_line: int = Field(default=1, ge=1)
    end_line: int | None = Field(default=None, ge=1, description=f'At most {MAX_READ_LINES} lines per call.')


class _SearchCode(BaseModel):
    text: str = Field(min_length=2, max_length=100, description='Literal text, case-insensitive.')
    repository: str | None = Field(default=None, description='Null searches every repository.')


class _ReportFindings(BaseModel):
    findings: list[CodeFinding] = Field(max_length=MAX_FINDINGS)


def _noop(**_kwargs: Any) -> str:
    return ''


TOOLS = [StructuredTool.from_function(func=_noop, name=name, description=description, args_schema=schema)
         for name, description, schema in (
    ('list_files', 'List files with their line counts.', _ListFiles),
    ('read_file', 'Read a file, or part of it, with line numbers.', _ReadFile),
    ('search_code', 'Find lines that contain a text.', _SearchCode),
    ('report_findings', 'Submit the passages worth asking about. Ends the investigation when all are valid.',
     _ReportFindings),
)]


class InvalidToolUse(Exception):
    """A tool call the agent can correct; the message is shown to it."""


class Investigator:
    def __init__(self, repositories: list[CodeRepository], competency_ids: set[str], settings, dependencies):
        self.repositories = {repository.name: repository for repository in repositories}
        self.competency_ids = competency_ids
        self.settings, self.d = settings, dependencies
        # Kept on the instance, so a timeout still leaves what was reported before it.
        self.findings: list[CodeFinding] = []

    async def run(self, brief: dict, ctx, budget) -> None:
        brief = {**brief, 'repositories': [
            {'name': repository.name, 'files': self._list(repository, '')} for repository in self.repositories.values()]}
        messages = prompt('investigator', json.loads(await self._redact(json.dumps(brief, ensure_ascii=False))))
        read = 0
        for step in range(MAX_STEPS):
            if step == MAX_STEPS - 2 or read > MAX_CONTEXT_CHARS:
                messages.append(HumanMessage(content='Stop reading. Call report_findings now with what you have.'))
            reply = await external(self.d.model.invoke_tools(messages, TOOLS, budget), budget)
            messages.append(reply)
            calls = list(getattr(reply, 'tool_calls', None) or [])
            if not calls:
                return
            done = False
            for call in calls:
                name = call.get('name', '')
                async with span('tool_call', name if name in {tool.name for tool in TOOLS} else 'unknown_tool') as handle:
                    try:
                        budget.tool_execution()
                        output, finished = self._use(name, call.get('args') or {})
                        done = done or finished
                    except (InvalidToolUse, ValidationError) as exc:
                        handle.fail('INVALID_TOOL_USE')
                        output = {'error': str(exc)[:500]}
                content = await self._redact(json.dumps(output, ensure_ascii=False)[:MAX_TOOL_CHARS])
                read += len(content)
                messages.append(ToolMessage(tool_call_id=call.get('id') or str(uuid4()), content=content))
            if done:
                return

    async def _redact(self, text: str) -> str:
        return await self.d.privacy.redact_text(text)

    def _use(self, name: str, args: dict) -> tuple[Any, bool]:
        if name == 'list_files':
            parsed = _ListFiles.model_validate(args)
            return {'files': self._list(self._repository(parsed.repository), parsed.folder)}, False
        if name == 'read_file':
            return self._read(_ReadFile.model_validate(args)), False
        if name == 'search_code':
            return self._search(_SearchCode.model_validate(args)), False
        if name == 'report_findings':
            return self._report(_ReportFindings.model_validate(args).findings)
        raise InvalidToolUse(f'Unknown tool {name}.')

    def _repository(self, name: str) -> CodeRepository:
        if name not in self.repositories:
            raise InvalidToolUse(f'Unknown repository. Choose from: {", ".join(self.repositories)}.')
        return self.repositories[name]

    def _lines(self, repository: str, path: str) -> list[str]:
        files = self._repository(repository).files
        if path not in files:
            raise InvalidToolUse(f'No readable file {path} in {repository}. Use list_files.')
        return files[path].split('\n')  # As GitHub numbers lines; splitlines() also breaks on form feeds.

    @staticmethod
    def _list(repository: CodeRepository, folder: str) -> list[str]:
        prefix = folder.strip('/') + '/' if folder.strip('/') else ''
        # Shallow files first: they show how the project is organised.
        paths = sorted((path for path in repository.files if path.startswith(prefix)),
                       key=lambda path: (path.count('/'), path))
        listed = [f'{path} ({len(repository.files[path].split(chr(10)))} lines)' for path in paths[:MAX_LISTED_FILES]]
        if len(paths) > MAX_LISTED_FILES:
            listed.append(f'... {len(paths) - MAX_LISTED_FILES} more; list a folder to see them')
        return listed

    def _read(self, args: _ReadFile) -> dict:
        lines = self._lines(args.repository, args.path)
        end = min(len(lines), args.end_line or len(lines), args.start_line + MAX_READ_LINES - 1)
        return {'path': args.path, 'total_lines': len(lines),
                'content': '\n'.join(f'{number}: {lines[number - 1]}' for number in range(args.start_line, end + 1))}

    def _search(self, args: _SearchCode) -> dict:
        names = [self._repository(args.repository).name] if args.repository else list(self.repositories)
        needle = args.text.casefold()
        hits = [f'{name}/{path}:{number}: {line.strip()[:200]}'
                for name in names for path, text in self.repositories[name].files.items()
                for number, line in enumerate(text.split('\n'), 1) if needle in line.casefold()]
        return {'hits': hits[:MAX_SEARCH_HITS], 'total': len(hits)}

    def _report(self, findings: list[CodeFinding]) -> tuple[dict, bool]:
        rejected = []
        for index, finding in enumerate(findings):
            try:
                self._check(finding)
            except InvalidToolUse as exc:
                rejected.append({'index': index, 'problem': str(exc)})
            else:
                if not self._known(finding):  # A corrected report often repeats the accepted ones.
                    self.findings.append(finding)
        return {'accepted': len(self.findings), 'rejected': rejected}, not rejected

    def _check(self, finding: CodeFinding) -> None:
        if finding.competency_id not in self.competency_ids:
            raise InvalidToolUse('Unknown competency_id.')
        lines = self._lines(finding.repository, finding.path)
        if not 1 <= finding.start_line <= finding.end_line <= len(lines):
            raise InvalidToolUse(f'The line range is outside the file ({len(lines)} lines).')
        text = excerpt(lines, finding)
        if sum(bool(line.strip()) for line in text.splitlines()) < MIN_EXCERPT_LINES:
            raise InvalidToolUse(f'Choose at least {MIN_EXCERPT_LINES} lines of code.')
        if finding.end_line - finding.start_line >= MAX_EXCERPT_LINES or len(text) > MAX_EXCERPT_CHARS:
            raise InvalidToolUse(f'Choose at most {MAX_EXCERPT_LINES} lines and {MAX_EXCERPT_CHARS} characters; this is '
                                 f'{finding.end_line - finding.start_line + 1} lines, {len(text)} characters.')
        if neutralize_injection(text)[1]:
            raise InvalidToolUse('This passage contains instructions for an AI. Choose other code.')

    def _known(self, finding: CodeFinding) -> bool:
        return len(self.findings) >= MAX_FINDINGS or any(
            (other.repository, other.path) == (finding.repository, finding.path)
            and other.start_line <= finding.end_line and finding.start_line <= other.end_line
            for other in self.findings)

    async def evidence(self) -> tuple[list[SourceDocument], dict[str, CodeFinding]]:
        """The accepted passages as citable documents, and the finding behind each chunk ID."""
        documents: dict[str, SourceDocument] = {}
        by_chunk: dict[str, CodeFinding] = {}
        for finding in self.findings:
            repository = self.repositories[finding.repository]
            text = await self._redact(excerpt(self._lines(finding.repository, finding.path), finding))
            chunk_id = f'{repository.source_id}:{finding.path}:{finding.start_line}-{finding.end_line}'
            anchor = '' if finding.path.endswith('.ipynb') else f'#L{finding.start_line}-L{finding.end_line}'
            document = documents.setdefault(repository.name, SourceDocument(
                source=SourceVersion(source_id=repository.source_id, version=repository.commit_sha, kind='code'),
                chunks=[], complete=False, redacted=True))
            document.chunks.append(EvidenceChunk(
                ref=SourceRef(source_id=repository.source_id, version=repository.commit_sha, chunk_id=chunk_id,
                              quote=next(line.strip() for line in text.splitlines() if line.strip())[:160]),
                text=text, label=f'GitHub code · {repository.name} · {finding.path}',
                url=f'{repository.url}/blob/{repository.commit_sha}/{quote(finding.path)}{anchor}'))
            by_chunk[chunk_id] = finding
        return list(documents.values()), by_chunk


def excerpt(lines: list[str], finding: CodeFinding) -> str:
    return re.sub(r'[ \t]+$', '', textwrap.dedent('\n'.join(lines[finding.start_line - 1:finding.end_line])),
                  flags=re.MULTILINE).strip('\n')


async def investigate(state, framework, bundle, ctx, budget, settings, dependencies
                      ) -> tuple[list[SourceDocument], dict[str, CodeFinding]]:
    """Read the repositories linked in the CV. Optional: any failure only means fewer code questions."""
    investigator = None
    try:
        async with span('step', 'investigate_code'), asyncio.timeout(budget.remaining):
            repositories = await dependencies.code.load_repositories(ctx, state.config.cv_id)
            if not repositories:
                return [], {}
            investigator = Investigator(repositories, {c.competency_id for c in framework.competencies},
                                        settings, dependencies)
            text = {d.source.kind: '\n'.join(c.text for c in d.chunks) for d in bundle.documents}
            await investigator.run({
                'role': state.config.role, 'level': state.config.level,
                'competencies': [{'competency_id': c.competency_id, 'title': c.title, 'description': c.description}
                                 for c in framework.competencies],
                'job_description': text.get('jd', '')[:3000], 'cv': text.get('cv', '')[:4000],
            }, ctx, budget)
    except Exception as exc:
        await record_event('error', 'investigate_code', session_id=ctx.session_id, run_id=ctx.run_id, status='error',
                           error=getattr(exc, 'code', None) or type(exc).__name__, sink=dependencies.trace)
    return await investigator.evidence() if investigator else ([], {})
