"""Choose the few README chunks worth asking about in one interview session.

A README is mostly setup commands, badges and boilerplate; only a small part (overview,
features, architecture, design decisions, results) supports interview questions. Sending every
chunk would crowd the planner's context, so selection runs in two steps:

1. Rules drop chunks that never make a good question (install/run/license/contributing
   sections, command-only code, badge or image lines, headings without text).
2. A vector search per competency ranks the rest, using the same focus text that searches the
   question bank. A short overview chunk of each matching repository is kept for context.

Totals are capped per competency, per repository and overall.
"""

import asyncio
import re
import unicodedata
from dataclasses import dataclass

from interview_core.contracts import (
    EvidenceChunk,
    ReadmeSelection,
    SourceDocument,
    SourceRef,
    SourceVersion,
)

from .storage import StoredChunk


@dataclass(frozen=True)
class SelectionLimits:
    per_competency: int = 2
    per_repository: int = 4
    max_chunks: int = 8
    # About 2,500 tokens: room for README context inside the planner's input budget.
    max_chars: int = 9000
    # Without search results (embeddings unavailable), keep only a few rule-preferred chunks.
    fallback_chunks: int = 4
    # Candidates fetched per competency before the rules and caps are applied.
    search_k: int = 12
    min_letters: int = 40


def fold(text: str) -> str:
    """Lowercase without Vietnamese diacritics, so "Cài đặt" and "cai dat" compare equal."""
    text = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    return "".join(char for char in text if not unicodedata.combining(char))


def _terms(*patterns: str) -> re.Pattern:
    return re.compile(r"(?<![a-z0-9])(?:" + "|".join(patterns) + r")(?![a-z0-9])")


# Sections about operating the repository, not about the work in it. Matched on any heading level.
_SKIP_HEADING = _terms(
    r"install\w*", r"set ?up", r"getting started", r"get started", r"quick ?start", r"prerequisites?",
    r"system requirements?", r"requirements? to run", r"how to (?:run|use|start|build|install|setup)",
    r"run(?:ning)?", r"usage", r"build(?:ing)? from source", r"local development",
    r"environment variables?", r"env(?:ironment)? (?:setup|config\w*)", r"\.env",
    r"licen[cs]e", r"copyright", r"contribut\w*", r"code of conduct", r"acknowledg\w*", r"credits?",
    r"(?:special )?thanks", r"sponsors?", r"donat\w*", r"support(?: us)?", r"contact(?: us)?",
    r"authors?", r"maintainers?", r"team members?", r"changelog", r"release notes", r"star history",
    r"badges?", r"table of contents", r"contents", r"toc", r"screenshots?",
    # Vietnamese, folded
    r"cai dat", r"thiet lap", r"khoi chay", r"khoi dong", r"cach chay", r"chay (?:du an|ung dung|chuong trinh|local|thu)",
    r"huong dan (?:cai dat|chay|su dung|khoi chay)", r"cach su dung", r"yeu cau (?:he thong|cai dat|moi truong)",
    r"bien moi truong", r"giay phep", r"ban quyen", r"dong gop", r"(?:loi )?cam on", r"lien he",
    r"tac gia", r"thanh vien(?: nhom)?", r"muc luc", r"nhat ky thay doi", r"anh chup man hinh",
)

# Sections that usually explain decisions a candidate can be asked to justify.
_PREFERRED_HEADING = _terms(
    r"overview", r"introduction", r"about", r"description", r"summary", r"motivation", r"problem",
    r"goals?", r"features?", r"architecture", r"design", r"system", r"how it works", r"workflow",
    r"flow", r"pipeline", r"tech(?:nology|nologies)? stack", r"technolog\w*", r"built with", r"stack",
    r"components?", r"modules?", r"structure", r"data(?:base|set)?", r"schema", r"models?",
    r"algorithms?", r"api", r"endpoints?", r"evaluation", r"results?", r"benchmarks?",
    r"performance", r"metrics?", r"challenges?", r"lessons?(?: learned)?", r"limitations?",
    r"security", r"testing", r"deployment", r"ci ?/ ?cd", r"caching", r"scalab\w*",
    r"gioi thieu", r"tong quan", r"mo ta", r"muc tieu", r"van de", r"tinh nang", r"chuc nang",
    r"kien truc", r"thiet ke", r"he thong", r"cach hoat dong", r"nguyen ly", r"luong", r"quy trinh",
    r"cong nghe", r"thanh phan", r"cau truc", r"co so du lieu", r"du lieu", r"mo hinh", r"thuat toan",
    r"danh gia", r"ket qua", r"hieu nang", r"thach thuc", r"kho khan", r"bai hoc", r"han che",
    r"bao mat", r"kiem thu", r"trien khai",
)

_OVERVIEW_HEADING = _terms(
    r"overview", r"introduction", r"about", r"description", r"summary",
    r"gioi thieu", r"tong quan", r"mo ta",
)

_SHELL_FENCES = {"bash", "sh", "shell", "zsh", "fish", "console", "terminal", "powershell", "pwsh",
                 "ps", "ps1", "cmd", "bat", "batch", "env", "dotenv"}
_COMMAND = re.compile(
    r"^(?:\$|>|PS[^>]*>|#)?\s*(?:sudo\s+)?"
    r"(?:npm|npx|yarn|pnpm|bun|pip3?|pipx|python3?|py|uv|poetry|conda|virtualenv|docker(?:-compose)?|"
    r"kubectl|helm|minikube|terraform|git|gh|cd|ls|mkdir|cp|mv|rm|cat|echo|"
    r"export|set|setx|source|curl|wget|make|cmake|go|cargo|rustup|mvn|mvnw|gradle|"
    r"java|javac|node|deno|dotnet|php|composer|bundle|gem|rails|flask|django-admin|uvicorn|gunicorn|"
    r"streamlit|alembic|brew|apt(?:-get)?|yum|dnf|pacman|choco|winget|scoop|chmod|chown|ollama|ng|"
    r"expo|flutter|dart|ssh|scp|\.[\\/]\S+|venv\S*)(?:\s|$)",
    re.IGNORECASE,
)
_ENV_LINE = re.compile(r"^\s*(?:export\s+)?[A-Z][A-Z0-9_]*\s*=")
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)|<img\b[^>]*>", re.IGNORECASE)
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_TAG = re.compile(r"<[^>]+>")
_URL = re.compile(r"https?://\S+")


def _visible_letters(text: str) -> int:
    text = _URL.sub(" ", _TAG.sub(" ", _LINK.sub(r"\1", _IMAGE.sub(" ", text))))
    text = re.sub(r"(?m)^\s*(?:#{1,6}\s.*|```.*|~~~.*)$", " ", text)  # heading and fence lines
    return sum(char.isalpha() for char in text)


def _code_lines(text: str) -> tuple[str, list[str]]:
    lines = text.splitlines()
    fence = ""
    if lines and lines[0].strip().startswith(("```", "~~~")):
        info = lines[0].strip().lstrip("`~").strip()
        fence = info.split(maxsplit=1)[0].lower() if info else ""
        lines = lines[1:]
    if lines and re.match(r"^\s*(```|~~~)\s*$", lines[-1]):
        lines = lines[:-1]
    return fence, [line for line in lines if line.strip() and not line.strip().startswith("//")]


def is_command_block(text: str) -> bool:
    """Code that only installs, configures or runs something: a shell session or an .env file."""
    fence, lines = _code_lines(text)
    if fence in _SHELL_FENCES:
        return True
    if not lines:
        return True
    commands = sum(bool(_COMMAND.match(line.strip()) or _ENV_LINE.match(line)) for line in lines)
    return commands / len(lines) >= 0.6


def title_depth(chunks: list[StoredChunk]) -> int:
    """1 when every headed chunk of one README sits under the same top heading: the README title.

    The title is usually the project name ("Run Tracker", "License Manager"), so the section
    rules must not read it as a section heading.
    """
    tops = {chunk.heading_path[0] for chunk in chunks if chunk.heading_path}
    return 1 if len(tops) == 1 else 0


def _sections(chunk: StoredChunk, depth: int) -> list[str]:
    return [fold(title) for title in chunk.heading_path[depth:]]


def is_question_worthy(chunk: StoredChunk, *, min_letters: int = SelectionLimits.min_letters,
                       depth: int = 0) -> bool:
    """depth: leading headings to ignore (see title_depth)."""
    if any(_SKIP_HEADING.search(title) for title in _sections(chunk, depth)):
        return False
    if chunk.content_type == "code" and is_command_block(chunk.original_text):
        return False
    return _visible_letters(chunk.embedding_text or chunk.original_text) >= min_letters


def preference(chunk: StoredChunk, depth: int = 0) -> int:
    """Higher for chunks that tend to support design questions; used when search is unavailable."""
    score = 0
    if any(_PREFERRED_HEADING.search(title) for title in _sections(chunk, depth)):
        score += 2
    if chunk.content_type in {"mermaid", "table", "tree"}:
        score += 1
    if chunk.content_type == "code":
        score -= 1
    return score


def _overview(chunks: list[StoredChunk], depth: int) -> StoredChunk | None:
    """A repository's introduction: an overview section, else its first prose or list chunk."""
    prose = [chunk for chunk in chunks if chunk.content_type in {"prose", "list"}]
    return next((chunk for chunk in prose
                 if any(_OVERVIEW_HEADING.search(title) for title in _sections(chunk, depth))),
                prose[0] if prose else None)


def select_chunks(chunks: list[StoredChunk], hits: dict[str, list[str]],
                  limits: SelectionLimits = SelectionLimits()) -> tuple[list[StoredChunk], dict[str, list[str]]]:
    """Return the chosen chunks in README order and, per competency, the chunk IDs it matched.

    hits: competency_id -> chunk IDs ordered by similarity to that competency's focus.
    """
    depth = {source_id: title_depth([chunk for chunk in chunks if chunk.source_id == source_id])
             for source_id in {chunk.source_id for chunk in chunks}}
    eligible = {chunk.chunk_id: chunk for chunk in chunks
                if is_question_worthy(chunk, min_letters=limits.min_letters, depth=depth[chunk.source_id])}
    position = {chunk.chunk_id: index for index, chunk in enumerate(chunks)}
    by_repo: dict[str, list[StoredChunk]] = {}
    for chunk in eligible.values():
        by_repo.setdefault(chunk.source_id, []).append(chunk)
    chosen: dict[str, StoredChunk] = {}
    per_repo: dict[str, int] = {}

    def add(chunk: StoredChunk, max_chunks: int = limits.max_chunks) -> bool:
        if chunk.chunk_id in chosen:
            return True
        if (len(chosen) >= max_chunks or per_repo.get(chunk.source_id, 0) >= limits.per_repository
                or sum(len(item.original_text) for item in chosen.values()) + len(chunk.original_text)
                > limits.max_chars):
            return False
        chosen[chunk.chunk_id] = chunk
        per_repo[chunk.source_id] = per_repo.get(chunk.source_id, 0) + 1
        return True

    ranked = {key: [chunk_id for chunk_id in dict.fromkeys(ids) if chunk_id in eligible]
              for key, ids in hits.items()}
    matches: dict[str, list[str]] = {key: [] for key in ranked}
    if any(ranked.values()):
        # Context first: what each repository with a relevant chunk is about.
        for source_id in dict.fromkeys(eligible[ids[0]].source_id for ids in ranked.values() if ids):
            overview = _overview(by_repo[source_id], depth[source_id])
            if overview is not None:
                add(overview)
        # Then the best match of every competency before the second match of any.
        cursor = dict.fromkeys(ranked, 0)
        for _ in range(limits.per_competency):
            for key, ids in ranked.items():
                while cursor[key] < len(ids):
                    chunk = eligible[ids[cursor[key]]]
                    cursor[key] += 1
                    if add(chunk):
                        matches[key].append(chunk.chunk_id)
                        break
    else:
        for source_id, repo_chunks in by_repo.items():
            overview = _overview(repo_chunks, depth[source_id])
            if overview is not None:
                add(overview, limits.fallback_chunks)
        score = {chunk.chunk_id: preference(chunk, depth[chunk.source_id]) for chunk in eligible.values()}
        for chunk in sorted((chunk for chunk in eligible.values() if score[chunk.chunk_id] > 0),
                            key=lambda chunk: (-score[chunk.chunk_id], position[chunk.chunk_id])):
            add(chunk, limits.fallback_chunks)
    ordered = sorted(chosen.values(), key=lambda chunk: position[chunk.chunk_id])
    return ordered, {key: ids for key, ids in matches.items() if ids}


def repository_name(repo_url: str) -> str:
    # Only the repository name: the owner segment is usually the candidate's GitHub username.
    return repo_url.rstrip("/").rsplit("/", 1)[-1] or "repository"


def plain_heading(title: str) -> str:
    """A README heading as readable text: "**2. Architecture**" -> "2. Architecture".

    Links keep their text, inline images and HTML tags go, and emphasis markers are dropped
    (only paired ** / __ and outer * / _, so names like user_id keep their underscore).
    """
    title = _LINK.sub(r"\1", _IMAGE.sub(" ", title))
    title = _TAG.sub(" ", title).replace("**", "").replace("__", "").replace("`", "")
    return " ".join(title.strip("*_ #").split())


def to_documents(chunks: list[StoredChunk]) -> list[SourceDocument]:
    documents: dict[str, SourceDocument] = {}
    for chunk in chunks:
        text = chunk.original_text.strip()
        if not text:
            continue
        document = documents.setdefault(chunk.source_id, SourceDocument(
            source=SourceVersion(source_id=chunk.source_id, version=chunk.commit_sha, kind="readme"),
            chunks=[], complete=False, redacted=True,
        ))
        section = " › ".join(title for title in map(plain_heading, chunk.heading_path) if title)
        label = f"GitHub README · {repository_name(chunk.repo_url)}" + (f" · {section}" if section else "")
        document.chunks.append(EvidenceChunk(
            ref=SourceRef(source_id=chunk.source_id, version=chunk.commit_sha, chunk_id=chunk.chunk_id,
                          quote=text[:160].strip()),
            text=text,
            label=label,
            url=chunk.source_url,
        ))
    return list(documents.values())


class ReadmeEvidence:
    """ReadmePort over the README snapshots indexed for the session's CV."""

    def __init__(self, repository, vector_store, limits: SelectionLimits = SelectionLimits(),
                 *, search_concurrency: int = 4, search_timeout: float = 8.0):
        self.repository = repository
        self.vector_store = vector_store
        self.limits = limits
        self.search_concurrency = search_concurrency
        # Well under the planner's README deadline, so a slow embedding service costs only the
        # ranking (rules still pick chunks) instead of every README chunk.
        self.search_timeout = search_timeout

    async def _search(self, owner_id: str, cv_id: str, source_ids: list[str],
                      focus: dict[str, str]) -> dict[str, list[str]]:
        gate = asyncio.Semaphore(self.search_concurrency)
        metadata_filter = {"owner_id": owner_id, "cv_id": cv_id, "document_type": "readme",
                           "source_id": {"$in": source_ids}}

        async def one(query: str) -> list[str]:
            async with gate:
                documents = await asyncio.to_thread(
                    self.vector_store.similarity_search, query, k=self.limits.search_k, filter=metadata_filter)
            return [document.metadata.get("chunk_id") for document in documents]

        keys = [key for key, query in focus.items() if query.strip()]
        try:
            results = await asyncio.wait_for(asyncio.gather(*(one(focus[key]) for key in keys)),
                                             self.search_timeout)
        except Exception:
            # Ranking is an improvement, not a requirement: on an error or a hang (e.g. a slow
            # embedding service), fall back to the rules alone.
            return {}
        return dict(zip(keys, results))

    async def select_readme(self, ctx, cv_id: str, focus: dict[str, str]) -> ReadmeSelection:
        # Verifies the session's owner and CV, the stored README hash and every chunk offset.
        chunks = await self.repository.list_session_chunks(ctx.owner_id, ctx.session_id)
        if not chunks:
            return ReadmeSelection()
        hits = await self._search(ctx.owner_id, cv_id, sorted({chunk.source_id for chunk in chunks}), focus)
        chosen, matches = select_chunks(chunks, hits, self.limits)
        return ReadmeSelection(documents=to_documents(chosen), matches=matches)
