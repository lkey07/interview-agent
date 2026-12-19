"""README ingestion for GitHub repositories mentioned in an uploaded CV."""

from .links import (
           GitHubRepo,
           extract_github_repos,
           parse_github_repo,
           scan_github_links,
)
from .markdown import ReadmeChunk, chunk_readme

__all__ = ["GitHubRepo", "ReadmeChunk", "chunk_readme", "extract_github_repos",
           "parse_github_repo", "scan_github_links"]
