"""Read GitHub repositories mentioned by an owned CV and index their READMEs."""

import logging
import re
import time
from dataclasses import dataclass

from langchain_core.documents import Document

from .evidence import is_question_worthy, title_depth
from .fetch import GitHubReadmeClient, ReadmeFetchError
from .links import (
    GitHubRepo,
    extract_github_profiles,
    extract_github_repos,
    parse_github_repo,
    scan_github_links,
)
from .markdown import chunk_readme
from .storage import ReadmeRepository

logger = logging.getLogger(__name__)

# Embedding a README is one batch request; a short burst limit or overload usually clears within
# seconds, while a per-minute quota 429 needs a longer cooldown (or the provider's retryDelay).
EMBEDDING_ATTEMPTS = 3
EMBEDDING_RETRY_DELAY_S = 2.0
RATE_LIMIT_RETRY_DELAY_S = 20.0
MAX_RATE_LIMIT_DELAY_S = 65.0
_RETRY_DELAY_RE = re.compile(r"retry[_ ]?delay['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", re.IGNORECASE)


def _embedding_retry_wait(exc: Exception, attempt: int, base_delay: float, rate_limit_delay: float) -> float:
    text = str(exc)
    if "429" in text or "RESOURCE_EXHAUSTED" in text.upper():
        match = _RETRY_DELAY_RE.search(text)
        if match:
            return min(max(float(match.group(1)) + 1.0, rate_limit_delay), MAX_RATE_LIMIT_DELAY_S)
        return min(rate_limit_delay * attempt, MAX_RATE_LIMIT_DELAY_S)
    return base_delay * 2 ** (attempt - 1)


@dataclass(frozen=True)
class RepoIngestionResult:
    repo_url: str
    source_id: str | None
    status: str
    chunk_count: int = 0
    error_code: str | None = None
    message: str | None = None


@dataclass(frozen=True)
class CvIngestionResult:
    cv_id: str
    repositories: tuple[RepoIngestionResult, ...]
    message: str | None = None


class GitHubIngestionService:
    def __init__(self, repository: ReadmeRepository, vector_store,
                 github: GitHubReadmeClient | None = None,
                 embedding_retry_delay: float = EMBEDDING_RETRY_DELAY_S,
                 rate_limit_retry_delay: float = RATE_LIMIT_RETRY_DELAY_S):
        self.repository = repository
        self.vector_store = vector_store
        self.github = github or GitHubReadmeClient()
        self.embedding_retry_delay = embedding_retry_delay
        self.rate_limit_retry_delay = rate_limit_retry_delay

    def ingest_cv(self, owner_id: str, cv_id: str, links: str = "") -> CvIngestionResult:
        """Read the already-indexed owner's CV, then process only repos linked there.

        ``links``: GitHub links found in the file itself (links.document_links). A CV that links only
        a profile gets the profile's own recent repositories.
        """
        cv_text = self.repository.load_cv_text(owner_id, cv_id)
        repos, invalid = scan_github_links(cv_text + "\n" + links)
        if not repos:
            repos = [repo for user in extract_github_profiles(links)[:1]
                     for repo in self.github.recent_repositories(user, cv_text)]
        errors = tuple(RepoIngestionResult(link, None, "failed", error_code="INVALID_GITHUB_URL",
                                           message="Link GitHub trong CV không dẫn đến repo hợp lệ.")
                       for link in invalid)
        if not repos and not errors:
            return CvIngestionResult(cv_id, (), "CV không có link GitHub dẫn đến repo hợp lệ.")
        return CvIngestionResult(cv_id, tuple(self._ingest_repo(owner_id, cv_id, repo) for repo in repos)
                                 + errors)

    def ingest_link(self, owner_id: str, cv_id: str, repo_url: str) -> RepoIngestionResult:
        """Process a single link after verifying that it occurs in the owned CV."""
        cv_text = self.repository.load_cv_text(owner_id, cv_id)
        try:
            repo = parse_github_repo(repo_url)
        except ValueError:
            return RepoIngestionResult(repo_url, None, "failed", error_code="INVALID_GITHUB_URL",
                                       message="Link GitHub không dẫn đến một repo hợp lệ.")
        if repo.url.lower() not in {item.url.lower() for item in extract_github_repos(cv_text)}:
            return RepoIngestionResult(repo.url, None, "failed", error_code="REPO_NOT_IN_CV",
                                       message="Repo này không có trong CV của phiên.")
        return self._ingest_repo(owner_id, cv_id, repo)

    def _ingest_repo(self, owner_id: str, cv_id: str, repo: GitHubRepo) -> RepoIngestionResult:
        existing = self.repository.existing_source(owner_id, cv_id, repo.url)
        if existing and existing["status"] == "ready":
            count = len(self.repository.list_chunks_for_source(existing["source_id"]))
            return RepoIngestionResult(repo.url, existing["source_id"], "ready", count)
        try:
            readme = self.github.fetch(repo)
        except ReadmeFetchError as exc:
            if existing:
                try:
                    self.vector_store.delete(ids=[chunk.chunk_id for chunk in
                                                  self.repository.list_chunks_for_source(existing["source_id"])])
                except Exception:
                    pass  # The failed source is excluded from all scoped reads.
            source_id = self.repository.save_failure(owner_id, cv_id, repo.url, exc.code, str(exc))
            return RepoIngestionResult(repo.url, source_id, "failed", error_code=exc.code,
                                       message=str(exc))
        chunks = chunk_readme(readme.markdown)
        if not chunks:
            code = "README_HAS_NO_TEXT"
            message = "README không có nội dung văn bản để lập chỉ mục."
            source_id = self.repository.save_failure(owner_id, cv_id, repo.url, code, message)
            return RepoIngestionResult(repo.url, source_id, "failed", error_code=code, message=message)
        old_ids = (self.repository.list_chunks_for_source(existing["source_id"]) if existing else [])
        if old_ids:
            self.vector_store.delete(ids=[chunk.chunk_id for chunk in old_ids])
        source_id, ids = self.repository.save_pending(owner_id, cv_id, readme, chunks)
        depth = title_depth(chunks)
        worthy = [(chunk_id, chunk) for chunk_id, chunk in zip(ids, chunks)
                  if is_question_worthy(chunk, depth=depth)]
        documents = [
            Document(
                page_content=chunk.embedding_text or chunk.original_text,
                metadata={
                    "owner_id": owner_id,
                    "cv_id": cv_id,
                    "source_id": source_id,
                    "chunk_id": chunk_id,
                    "document_type": "readme",
                    "ingested_at": time.time(),
                    "commit_sha": readme.commit_sha,
                    "repo_url": repo.url,
                    "source_url": self.repository_url(readme, chunk),
                    "content_type": chunk.content_type,
                },
            )
            for chunk_id, chunk in worthy
        ]
        embed_ids = [chunk_id for chunk_id, _ in worthy]
        if documents:
            for attempt in range(1, EMBEDDING_ATTEMPTS + 1):
                try:
                    self.vector_store.add_documents(documents, ids=embed_ids)
                    break
                except Exception as exc:
                    logger.warning("README embedding failed for %s (attempt %d/%d): %s",
                                   repo.url, attempt, EMBEDDING_ATTEMPTS, " ".join(str(exc).split())[:300])
                    if attempt == EMBEDDING_ATTEMPTS:
                        code = "README_EMBEDDING_FAILED"
                        message = "Đã đọc README nhưng không tạo được embedding; có thể thử lại."
                        self.repository.set_status(source_id, "failed", code, message)
                        return RepoIngestionResult(repo.url, source_id, "failed", error_code=code, message=message)
                    time.sleep(_embedding_retry_wait(
                        exc, attempt, self.embedding_retry_delay, self.rate_limit_retry_delay
                    ))
        self.repository.set_status(source_id, "ready")
        return RepoIngestionResult(repo.url, source_id, "ready", len(chunks))

    @staticmethod
    def repository_url(readme, chunk):
        from .markdown import citation_url
        return citation_url(readme.repo.url, readme.commit_sha, readme.path, chunk)
