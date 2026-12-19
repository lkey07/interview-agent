"""Fetch one repository's README at a pinned commit.

The GitHub REST API is tried first. Without a token it allows 60 requests an hour per IP and
each README needs three, so a few CV uploads exhaust it. When the API refuses (rate limit) or is
unreachable, the README is read without the API: the default branch's commit comes from git's
smart-HTTP ref advertisement on github.com, and the file at that exact commit from
raw.githubusercontent.com. Neither counts against the API limit, and the result is still pinned.
"""

import base64
import json
import os
import re
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .links import GitHubRepo

MAX_README_BYTES = 1_000_000
# The ref advertisement starts with HEAD; repositories with many refs send much more.
MAX_REFS_BYTES = 64_000
# Root README names, in the order GitHub itself prefers them.
README_NAMES = ("README.md", "readme.md", "Readme.md", "README.MD", "README.markdown",
                "README.rst", "README.txt", "README")
_HEAD_REF = re.compile(rb"([0-9a-f]{40}) HEAD(?:\x00|\n)")
# Codes worth retrying without the API; any other failure is already a definite answer.
_API_REFUSED = {"GITHUB_RATE_LIMITED", "GITHUB_UNAVAILABLE"}
# Definite answers from the fallback that are more useful than the API's transient error.
_DEFINITE = {"REPOSITORY_UNAVAILABLE", "README_NOT_FOUND", "README_TOO_LARGE", "README_INVALID_ENCODING"}


class ReadmeFetchError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class FetchedReadme:
    repo: GitHubRepo
    path: str
    commit_sha: str
    markdown: str


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


def _decode(raw: bytes) -> str:
    if len(raw) > MAX_README_BYTES:
        raise ReadmeFetchError("README_TOO_LARGE", "README vượt giới hạn xử lý.")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeError as exc:
        raise ReadmeFetchError("README_INVALID_ENCODING", "README không phải văn bản UTF-8 hợp lệ.") from exc


class GitHubReadmeClient:
    def __init__(self, token: str | None = None, timeout: float = 10):
        self.token = token if token is not None else os.getenv("GITHUB_TOKEN")
        self.timeout = timeout
        self.opener = build_opener(_NoRedirect)

    def _get(self, path: str, *, missing_code: str, kind: type = dict):
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "nhom-14-readme-ingestion",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = Request("https://api.github.com" + path, headers=headers)
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                data = response.read(MAX_README_BYTES * 2 + 1)
                if len(data) > MAX_README_BYTES * 2:
                    raise ReadmeFetchError("README_TOO_LARGE", "README vượt giới hạn xử lý.")
                result = json.loads(data)
                if not isinstance(result, kind):
                    raise ValueError("Unexpected JSON type")
                return result
        except HTTPError as exc:
            if exc.code == 401:
                raise ReadmeFetchError("GITHUB_AUTH_FAILED", "GitHub từ chối token truy cập.") from exc
            if exc.code == 404:
                message = ("Không tìm thấy README trong repo." if missing_code == "README_NOT_FOUND"
                           else "Repo không tồn tại hoặc tài khoản không có quyền truy cập.")
                raise ReadmeFetchError(missing_code, message) from exc
            if exc.code in {403, 429}:
                raise ReadmeFetchError("GITHUB_RATE_LIMITED", "GitHub từ chối hoặc giới hạn yêu cầu; hãy thử lại sau.") from exc
            raise ReadmeFetchError("GITHUB_UNAVAILABLE", f"GitHub trả về lỗi HTTP {exc.code}.") from exc
        except (TimeoutError, URLError) as exc:
            raise ReadmeFetchError("GITHUB_UNAVAILABLE", "Không kết nối được GitHub; hãy thử lại sau.") from exc
        except (ValueError, UnicodeError) as exc:
            raise ReadmeFetchError("GITHUB_INVALID_RESPONSE", "Phản hồi từ GitHub không hợp lệ.") from exc

    def recent_repositories(self, user: str, cv_text: str, limit: int = 3) -> list[GitHubRepo]:
        """The user's own public repositories, those the CV names first, then the most recently pushed."""
        try:
            rows = self._get(f"/users/{quote(user)}/repos?per_page=100&sort=pushed", missing_code="REPOSITORY_UNAVAILABLE",
                             kind=list)
        except ReadmeFetchError:
            return []
        own = [row["name"] for row in rows if isinstance(row, dict) and isinstance(row.get("name"), str)
               and row.get("language") and not row.get("fork") and not row.get("archived")]
        words = " ".join(re.findall(r"[a-z0-9]+", cv_text.casefold()))
        own.sort(key=lambda name: " ".join(re.findall(r"[a-z0-9]+", name.casefold())) not in words)
        return [GitHubRepo(owner=user, name=name) for name in own[:limit]]

    def fetch(self, repo: GitHubRepo) -> FetchedReadme:
        try:
            return self._fetch_api(repo)
        except ReadmeFetchError as exc:
            if exc.code not in _API_REFUSED:
                raise
            try:
                return self._fetch_without_api(repo)
            except ReadmeFetchError as fallback:
                if fallback.code in _DEFINITE:
                    raise fallback from exc
                raise exc from fallback

    def _fetch_api(self, repo: GitHubRepo) -> FetchedReadme:
        base = f"/repos/{quote(repo.owner)}/{quote(repo.name)}"
        repository = self._get(base, missing_code="REPOSITORY_UNAVAILABLE")
        branch = repository.get("default_branch")
        if not isinstance(branch, str) or not branch:
            raise ReadmeFetchError("GITHUB_INVALID_RESPONSE", "Không xác định được nhánh mặc định của repo.")
        commit = self._get(base + "/commits/" + quote(branch, safe=""), missing_code="REPOSITORY_UNAVAILABLE")
        commit_sha = commit.get("sha")
        if not isinstance(commit_sha, str) or not re_full_sha(commit_sha):
            raise ReadmeFetchError("GITHUB_INVALID_RESPONSE", "GitHub không cung cấp commit hợp lệ.")
        readme = self._get(base + "/readme?ref=" + commit_sha, missing_code="README_NOT_FOUND")
        path = readme.get("path")
        content = readme.get("content")
        if (not isinstance(path, str) or not path or path.startswith("/") or ".." in path.split("/")
                or readme.get("encoding") != "base64" or not isinstance(content, str)):
            raise ReadmeFetchError("GITHUB_INVALID_RESPONSE", "Nội dung README từ GitHub không hợp lệ.")
        try:
            raw = base64.b64decode("".join(content.split()), validate=True)
        except ValueError as exc:
            raise ReadmeFetchError("README_INVALID_ENCODING", "README không phải văn bản UTF-8 hợp lệ.") from exc
        return FetchedReadme(repo=repo, path=path, commit_sha=commit_sha, markdown=_decode(raw))

    # -- without the REST API -------------------------------------------------------------------

    def download(self, url: str, *, user_agent: str, limit: int) -> bytes | None:
        """The response body, or None for 404. Redirects are not followed."""
        request = Request(url, headers={"User-Agent": user_agent})
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                return response.read(limit + 1)
        except HTTPError as exc:
            if exc.code == 404:
                return None
            if exc.code in {301, 302, 307, 308, 401, 403}:
                # github.com answers 401 for a private or missing repository and redirects a moved one.
                raise ReadmeFetchError("REPOSITORY_UNAVAILABLE",
                                       "Repo không tồn tại, đã đổi tên hoặc không công khai.") from exc
            raise ReadmeFetchError("GITHUB_UNAVAILABLE", f"GitHub trả về lỗi HTTP {exc.code}.") from exc
        except (TimeoutError, URLError) as exc:
            raise ReadmeFetchError("GITHUB_UNAVAILABLE", "Không kết nối được GitHub; hãy thử lại sau.") from exc

    def head_commit(self, repo: GitHubRepo) -> str:
        """The default branch's commit, from git's ref advertisement (what `git ls-remote` reads)."""
        url = (f"https://github.com/{quote(repo.owner)}/{quote(repo.name)}.git/info/refs"
               "?service=git-upload-pack")
        # github.com serves the smart protocol to git clients.
        refs = self.download(url, user_agent="git/2.43.0 (nhom-14-readme-ingestion)", limit=MAX_REFS_BYTES)
        if refs is None:
            raise ReadmeFetchError("REPOSITORY_UNAVAILABLE", "Repo không tồn tại hoặc không công khai.")
        match = _HEAD_REF.search(refs[:MAX_REFS_BYTES])
        if not match:
            raise ReadmeFetchError("GITHUB_INVALID_RESPONSE", "Không xác định được commit mới nhất của repo.")
        return match.group(1).decode("ascii")

    def _fetch_without_api(self, repo: GitHubRepo) -> FetchedReadme:
        commit_sha = self.head_commit(repo)
        base = f"https://raw.githubusercontent.com/{quote(repo.owner)}/{quote(repo.name)}/{commit_sha}/"
        for name in README_NAMES:
            raw = self.download(base + quote(name), user_agent="nhom-14-readme-ingestion",
                                 limit=MAX_README_BYTES)
            if raw is not None:
                return FetchedReadme(repo=repo, path=name, commit_sha=commit_sha, markdown=_decode(raw))
        raise ReadmeFetchError("README_NOT_FOUND", "Không tìm thấy README trong repo.")


def re_full_sha(value: str) -> bool:
    return len(value) == 40 and all(char in "0123456789abcdefABCDEF" for char in value)
