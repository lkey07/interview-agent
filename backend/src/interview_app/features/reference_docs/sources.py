"""Which documentation is indexed and how each project lays out its files.

All are the projects' own documentation, under licences that allow reuse with attribution. Every
passage keeps the link to its page, and the report shows that link.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class DocSource:
    name: str
    licence: str
    archive: str
    # Archive path without its top folder, or the address of a page in an llms-full.txt -> the page's
    # public URL, or None to leave it out.
    page_url: Callable[[str], str | None]


def _pages(pattern: str, url: str) -> Callable[[str], str | None]:
    expression = re.compile(pattern)

    def page_url(path: str) -> str | None:
        match = expression.fullmatch(path)
        return url.format(*match.groups()) if match else None
    return page_url


def _github(repository: str, branch: str) -> str:
    return f"https://codeload.github.com/{repository}/zip/refs/heads/{branch}"


def _docker_url(path: str) -> str | None:
    if re.search(r"release-notes|previous-versions|/api/|samples/", path):
        return None
    match = re.fullmatch(r"content/(?:manuals|(get-started|guides|reference))/(.+?)(?:/?_?index)?\.md", path)
    return f"https://docs.docker.com/{match[1] + '/' if match[1] else ''}{match[2]}/" if match else None


def _sbert_url(path: str) -> str | None:
    match = re.fullmatch(r"((?:docs/(?!publications|migration_guide|pretrained-models/)|examples/).+)\.(?:md|rst)", path)
    return f"https://www.sbert.net/{match[1]}.html" if match else None


SOURCES = {source.name: source for source in (
    DocSource("python", "PSF-2.0", "https://docs.python.org/3/archives/python-3.15-docs-text.zip",
              _pages(r"((?:library|reference|tutorial|howto|faq)/.+)\.txt", "https://docs.python.org/3.15/{}.html")),
    DocSource("postgresql", "PostgreSQL", "https://ftp.postgresql.org/pub/source/v17.5/postgresql-17.5-docs.tar.gz",
              _pages(r"doc/src/sgml/html/((?!release|features-|errcodes|biblio|bookindex|contrib-|catalog-|view-).+\.html)",
                     "https://www.postgresql.org/docs/17/{}")),
    DocSource("sqlite", "Public Domain", "https://www.sqlite.org/2026/sqlite-doc-3550000.zip",
              _pages(r"((?:lang|pragma|wal|lockingv3|isolation|transactional|atomiccommit|queryplanner|optoverview|fts5|"
                     r"datatype3|foreignkeys|withoutrowid|partialindex|expridx|faq|quirks|howtocorrupt|whentouse)"
                     r"[a-z_]*)\.html", "https://www.sqlite.org/{}.html")),
    DocSource("git", "GPL-2.0", "https://codeload.github.com/git/git/zip/refs/tags/v2.52.0",
              _pages(r"Documentation/((?:git-[a-z-]+|giteveryday|gittutorial|gitworkflows|gitfaq|gitglossary))\.adoc",
                     "https://git-scm.com/docs/{}")),
    DocSource("fastapi", "MIT", _github("fastapi/fastapi", "master"),
              _pages(r"docs/en/docs/((?:tutorial|advanced|how-to|deployment|async).*?)(?:/index)?\.md",
                     "https://fastapi.tiangolo.com/{}/")),
    DocSource("react", "CC-BY-4.0", _github("reactjs/react.dev", "main"),
              _pages(r"src/content/((?:learn|reference)/.+?)(?:/index)?\.md", "https://react.dev/{}")),
    DocSource("mdn", "CC-BY-SA-2.5", _github("mdn/content", "main"),
              _pages(r"files/en-us/(web/(?:http|javascript|accessibility|performance|security|css/guides).*?)/index\.md",
                     "https://developer.mozilla.org/en-US/docs/{}")),
    DocSource("docker", "Apache-2.0", _github("docker/docs", "main"), _docker_url),
    DocSource("scikit-learn", "BSD-3-Clause", _github("scikit-learn/scikit-learn", "main"),
              _pages(r"doc/((?:modules|common_pitfalls|computing|glossary).*)\.rst",
                     "https://scikit-learn.org/stable/{}.html")),
    DocSource("pytest", "MIT", _github("pytest-dev/pytest", "main"),
              _pages(r"doc/en/((?:how-to|explanation|reference)/(?!plugin_list).+)\.rst", "https://docs.pytest.org/en/stable/{}.html")),
    # Its repository is over 1 GB, so this is the one file in which the site offers all of its pages.
    DocSource("langchain", "MIT", "https://docs.langchain.com/llms-full.txt",
              _pages(r"https://docs\.langchain\.com/(oss/python/(?:langchain|langgraph|concepts|integrations/(?!providers/))(?!.*(?:changelog|/frontend/)).+"
                     r"|langsmith/evaluat(?!or-spend).+)", "https://docs.langchain.com/{}")),
    DocSource("sentence-transformers", "Apache-2.0", _github("huggingface/sentence-transformers", "main"), _sbert_url),
    DocSource("transformers", "Apache-2.0", _github("huggingface/transformers", "main"),
              _pages(r"docs/source/en/((?:(?:tasks|quantization|main_classes)/.+|(?!add_new|contributing|community|index|modeling_rules|pr_checks|models_timeline)[^/]+))\.md",
                     "https://huggingface.co/docs/transformers/{}")),
)}
