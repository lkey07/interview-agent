"""Accept only GitHub repository URLs; never fetch arbitrary URLs from a CV."""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit


_CANDIDATE = re.compile(r"(?i)(?:https?://)?(?:www\.)?github\.com/[^\s<>'\"\])}]+")
_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38}[A-Za-z0-9])?")
_REPO = re.compile(r"[A-Za-z0-9_.-]+")


@dataclass(frozen=True)
class GitHubRepo:
    owner: str
    name: str

    @property
    def url(self) -> str:
        return f"https://github.com/{self.owner}/{self.name}"


def parse_github_repo(value: str) -> GitHubRepo:
    """Resolve a GitHub link to its one repository, ignoring paths inside it."""
    value = value.strip().rstrip(".,;:!?")
    if not value.lower().startswith(("http://", "https://")):
        value = "https://" + value
    parts = urlsplit(value)
    if parts.scheme not in {"https", "http"} or parts.hostname not in {"github.com", "www.github.com"}:
        raise ValueError("INVALID_GITHUB_URL")
    if parts.username or parts.password or parts.port:
        raise ValueError("INVALID_GITHUB_URL")
    segments = parts.path.strip("/").split("/")
    if len(segments) < 2:
        raise ValueError("GITHUB_REPOSITORY_URL_REQUIRED")
    owner, name = segments[:2]
    name = re.sub(r"(?i)\.git$", "", name)
    if not _NAME.fullmatch(owner) or not _REPO.fullmatch(name) or name in {".", ".."}:
        raise ValueError("INVALID_GITHUB_URL")
    return GitHubRepo(owner=owner, name=name)


def scan_github_links(cv_text: str) -> tuple[list[GitHubRepo], list[str]]:
    """Return repositories and malformed repo candidates; ignore profile URLs."""
    found: dict[str, GitHubRepo] = {}
    invalid = []
    for match in _CANDIDATE.finditer(cv_text):
        value = match.group().rstrip("`")
        try:
            repo = parse_github_repo(value)
        except ValueError as exc:
            if str(exc) != "GITHUB_REPOSITORY_URL_REQUIRED" and value not in invalid:
                invalid.append(value)
            continue
        found.setdefault(repo.url.lower(), repo)
    return list(found.values()), invalid


def extract_github_repos(cv_text: str) -> list[GitHubRepo]:
    """Return unique repositories in CV order. GitHub profile links are ignored."""
    return scan_github_links(cv_text)[0]
