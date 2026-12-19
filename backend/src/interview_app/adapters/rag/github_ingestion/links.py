"""Accept only GitHub repository URLs; never fetch arbitrary URLs from a CV."""

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

_CANDIDATE = re.compile(r"(?i)(?:https?://)?(?:www\.)?github\.com/[^\s<>'\"\])}]+")
_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38}[A-Za-z0-9])?")
_PROFILE = re.compile(r"(?i)(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/?(?=[\s?#<>'\"\])},;|]|\.?$|\.\s)")
# github.com pages that look like a profile.
_NOT_USERS = {"about", "features", "login", "join", "marketplace", "orgs", "pricing", "search", "settings", "topics"}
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


def extract_github_profiles(text: str) -> list[str]:
    """Usernames of GitHub profile links, in order."""
    users = (match.group(1) for match in _PROFILE.finditer(text))
    return [user for user in dict.fromkeys(users) if user.lower() not in _NOT_USERS]


def _pdf_links(path: Path) -> list[str]:
    from ctypes import byref, c_int, create_string_buffer

    import pypdfium2 as pdfium
    from pypdfium2 import raw

    links = []
    pdf = pdfium.PdfDocument(path)
    try:
        for page in pdf:
            position, link = c_int(0), raw.FPDF_LINK()
            while raw.FPDFLink_Enumerate(page, byref(position), byref(link)):
                action = raw.FPDFLink_GetAction(link)
                if not action or raw.FPDFAction_GetType(action) != raw.PDFACTION_URI:
                    continue
                size = raw.FPDFAction_GetURIPath(pdf, action, None, 0)
                buffer = create_string_buffer(size)
                raw.FPDFAction_GetURIPath(pdf, action, buffer, size)
                links.append(buffer.value.decode("utf-8", "replace"))
    finally:
        pdf.close()
    return links


def document_links(path: Path) -> str:
    """GitHub links of a CV file, including those behind linked words such as "GitHub".

    Read from the file itself: the stored CV text has lost link targets, and profile links are
    masked in it. Only github.com links are returned, one per line.
    """
    try:
        if path.suffix.lower() == ".pdf":
            import pypdfium2 as pdfium
            pdf = pdfium.PdfDocument(path)
            try:
                text = "\n".join(page.get_textpage().get_text_range() for page in pdf)
            finally:
                pdf.close()
            candidates = [*_pdf_links(path), text]
        elif path.suffix.lower() == ".docx":
            with zipfile.ZipFile(path) as archive:
                parts = [archive.read(name)[:2_000_000].decode("utf-8", "replace") for name in archive.namelist()
                         if name in ("word/document.xml", "word/_rels/document.xml.rels")]
            candidates = [re.sub(r"</?w:[^>]*>", "", part) for part in parts]
        else:
            candidates = [path.read_text(encoding="utf-8-sig")]
    except Exception:
        return ""  # Links only add code questions; the CV itself is read elsewhere.
    text = "\n".join(candidates)
    repos = [repo.url for repo in extract_github_repos(text)]
    return "\n".join(repos + [f"https://github.com/{user}" for user in extract_github_profiles(text)])
