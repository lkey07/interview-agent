"""Read the source code of the repositories linked in a CV, at a pinned commit.

One zip download per repository replaces many API calls: it does not count against the REST rate
limit, and the investigator can then list, search and read without further requests. The archive
stays in memory and is never unpacked to disk or executed.
"""

import asyncio
import io
import json
import logging
import re
import zipfile
from pathlib import PurePosixPath
from urllib.parse import quote

from interview_core.investigation import CodeRepository

from .evidence import repository_name
from .fetch import GitHubReadmeClient
from .links import GitHubRepo, parse_github_repo

logger = logging.getLogger(__name__)

MAX_REPOSITORIES = 3
MAX_ARCHIVE_BYTES = 40_000_000
MAX_FILE_BYTES = 200_000
MAX_NOTEBOOK_BYTES = 5_000_000  # Outputs (images) make notebooks large; only their code is kept.
MAX_TOTAL_CHARS = 5_000_000
MAX_FILES = 800
MAX_LINE_CHARS = 1_000  # Longer lines mean minified or generated code.

_EXTENSIONS = frozenset(
    ['.py', '.ipynb', '.js', '.jsx', '.mjs', '.ts', '.tsx', '.vue', '.svelte', '.java', '.kt', '.scala', '.go', '.rs', '.rb', '.php', '.cs', '.fs', '.c', '.h', '.cc', '.cpp', '.hpp', '.swift', '.m', '.dart', '.ex', '.exs', '.lua', '.r', '.jl', '.sql', '.sh', '.ps1', '.tf', '.proto', '.graphql', '.prisma', '.sol'])
_NAMES = frozenset({'Dockerfile', 'Makefile', 'docker-compose.yml', 'docker-compose.yaml'})
_SKIPPED_FOLDERS = frozenset(
    ['node_modules', 'vendor', 'dist', 'build', 'out', 'target', '.git', '.next', '.venv', 'venv', 'env', 'site-packages', '__pycache__', 'third_party', 'bower_components', 'migrations', 'coverage', '.idea', '.vscode'])
_PRIVATE_KEY = re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----', re.DOTALL)
_SECRETS = (
    re.compile(r'sk-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{35}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}|'
               r'(?:AKIA|ASIA)[0-9A-Z]{16}|hf_[A-Za-z0-9]{30,}|xox[abprs]-[A-Za-z0-9-]{10,}|'
               r'eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]{10,}'),
    re.compile(r'''(?i)((?:password|passwd|pwd|secret|token|api_?key|access_?key|private_?key)\w*['"]?\s*'''
               r'''[:=]\s*['"])([^'"\s]{6,})(?=['"])'''),
    re.compile(r'(?<=://)([^/\s:@]+:)([^/\s:@]+)(?=@)'),
)


def mask_secrets(text: str) -> str:
    """Candidates do commit credentials by accident; they must not reach a model provider."""
    text = _PRIVATE_KEY.sub(lambda match: '[SECRET]' + '\n' * match.group().count('\n'), text)
    text = _SECRETS[0].sub('[SECRET]', text)
    for pattern in _SECRETS[1:]:
        text = pattern.sub(r'\1[SECRET]', text)
    return text


def notebook_code(raw: str) -> str:
    cells = json.loads(raw).get('cells', [])
    parts = [f'# %% cell {number}\n' + ''.join(cell.get('source') or [])
             for number, cell in enumerate(cells, 1) if cell.get('cell_type') == 'code']
    return '\n\n'.join(parts)


def _wanted(path: PurePosixPath) -> bool:
    return ((path.suffix.lower() in _EXTENSIONS or path.name in _NAMES)
            and not _SKIPPED_FOLDERS & set(path.parts[:-1])
            and not path.name.endswith(('.min.js', '.min.css', '.d.ts', '_pb2.py')))


def read_archive(data: bytes) -> dict[str, str]:
    """Path -> text of the source files in a GitHub zip archive."""
    files: dict[str, str] = {}
    total = 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for info in archive.infolist():
            # GitHub puts everything below one "<repository>-<commit>" folder.
            path = PurePosixPath(*PurePosixPath(info.filename).parts[1:])
            if info.is_dir() or not _wanted(path):
                continue
            notebook = path.suffix.lower() == '.ipynb'
            limit = MAX_NOTEBOOK_BYTES if notebook else MAX_FILE_BYTES
            with archive.open(info) as stream:
                raw = stream.read(limit + 1)  # The declared size may be wrong, so the read is bounded.
            if len(raw) > limit:
                continue
            try:
                text = raw.decode('utf-8-sig').replace('\r\n', '\n')
                text = notebook_code(text) if notebook else text
            except (ValueError, AttributeError, TypeError):
                continue
            if not text.strip() or any(len(line) > MAX_LINE_CHARS for line in text.split('\n')):
                continue
            if len(files) >= MAX_FILES or total + len(text) > MAX_TOTAL_CHARS:
                break
            files[str(path)] = mask_secrets(text)
            total += len(text)
    return files


class GitHubCodeReader:
    """CodePort over the repositories recorded for the owner's CV at intake."""

    def __init__(self, repository, github: GitHubReadmeClient | None = None):
        self.repository = repository
        self.github = github or GitHubReadmeClient()

    def _load(self, source_id: str, repo: GitHubRepo, commit: str | None) -> CodeRepository | None:
        try:
            commit = commit or self.github.head_commit(repo)
            data = self.github.download(
                f'https://codeload.github.com/{quote(repo.owner)}/{quote(repo.name)}/zip/{commit}',
                user_agent='interview-agent', limit=MAX_ARCHIVE_BYTES)
            if data is None or len(data) > MAX_ARCHIVE_BYTES:
                return None
            files = read_archive(data)
        except Exception as exc:
            logger.warning('Could not read the code of %s: %s', repo.url, getattr(exc, 'code', type(exc).__name__))
            return None
        if not files:
            return None
        return CodeRepository(source_id=source_id, name=repository_name(repo.url),
                              url=repo.url, commit_sha=commit, files=files)

    async def load_repositories(self, ctx, cv_id: str, commits: dict[str, str] | None = None) -> list[CodeRepository]:
        rows = await asyncio.to_thread(self.repository.list_repositories, ctx.owner_id, cv_id)
        wanted = [(source_id.replace('readme-', 'code-', 1), parse_github_repo(url)) for source_id, url in rows]
        wanted = [item for item in wanted if item[0] in commits] if commits else wanted[:MAX_REPOSITORIES]
        loaded = await asyncio.gather(*(asyncio.to_thread(self._load, source_id, repo, (commits or {}).get(source_id))
                                        for source_id, repo in wanted))
        # The name is how the agent refers to a repository, so a repeated one is left out.
        return list({item.name: item for item in reversed(loaded) if item}.values())[::-1]
