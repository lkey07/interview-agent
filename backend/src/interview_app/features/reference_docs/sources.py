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


def _go_url(path: str) -> str | None:
    if match := re.fullmatch(r"doc/go_(spec|mem)\.html", path):
        return f"https://go.dev/ref/{match[1]}"
    match = re.fullmatch(r"src/(context|database/sql|encoding/json|errors|io|net/http|os/signal|runtime|sync|sync/atomic|testing|time)"
                         r"/(?!h2_bundle|.*_test\.go)\w+\.go", path)
    return f"https://pkg.go.dev/{match[1]}" if match else None


def _typescript_url(path: str) -> str | None:
    if match := re.fullmatch(r"packages/tsconfig-reference/copy/en/options/([a-z]\w+)\.md", path):
        return f"https://www.typescriptlang.org/tsconfig/#{match[1]}"
    match = re.fullmatch(r"packages/documentation/copy/en/(handbook-v2|modules-reference|project-config|reference)/"
                         r"(?!diagrams|Advanced Types|The Handbook)(?:Type Manipulation/)?(.+)\.md", path)
    if not match:
        return None
    page = match[2].lower().replace(" ", "-").replace(".", "-")
    if match[1] == "handbook-v2":  # Pages whose address is not their name.
        page = "2/" + {"basics": "basic-types", "more-on-functions": "functions", "object-types": "objects",
                       "keyof-type-operator": "keyof-types", "typeof-type-operator": "typeof-types",
                       "_creating-types-from-types": "types-from-types"}.get(page, page)
    return f"https://www.typescriptlang.org/docs/handbook/{'modules/' if match[1] == 'modules-reference' else ''}{page}.html"


SOURCES = {source.name: source for source in (
    DocSource("python", "PSF-2.0", "https://docs.python.org/3/archives/python-3.15-docs-text.zip",
              _pages(r"((?:library|reference|tutorial|howto|faq)/.+)\.txt", "https://docs.python.org/3.15/{}.html")),
    DocSource("postgresql", "PostgreSQL", "https://ftp.postgresql.org/pub/source/v17.5/postgresql-17.5-docs.tar.gz",
              _pages(r"doc/src/sgml/html/((?!release|features-|errcodes|biblio|bookindex|contrib-|catalog-|view-).+\.html)",
                     "https://www.postgresql.org/docs/17/{}")),
    DocSource("sql-server", "CC-BY-4.0", _github("MicrosoftDocs/sql-docs", "main"),
              _pages(r"docs/((?:relational-databases/(?:(?:indexes|performance|in-memory-oltp|json|logs|partitions|statistics|stored-procedures"
                     r"|tables|triggers|user-defined-functions|views)/)?|t-sql/(?:data-types|functions|language-elements|queries|statements)/)"
                     r"(?!.*(?:data-warehouse|network-trace|lesson-))[^/]+)\.md", "https://learn.microsoft.com/en-us/sql/{}")),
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
    DocSource("pandas", "BSD-3-Clause", "https://pandas.pydata.org/docs/pandas.zip",
              _pages(r"((?:user_guide/(?!cookbook|style).+|reference/api/pandas\.(?:[a-z]\w+|(?:DataFrame|Series)(?:\.(?!plot|sparse)\w+)?"
                     r"|api\.typing\.(?:DataFrame|Series)GroupBy\.(?!plot)\w+)))\.html", "https://pandas.pydata.org/docs/{}.html")),
    DocSource("numpy", "BSD-3-Clause", _github("numpy/numpy", "main"),
              _pages(r"doc/source/(user/(?:absolute_beginners|basics\.|how-to-(?!verify|how)|quickstart|whatisnumpy).*"
                     r"|reference/(?:arrays\.(?!interface|nditer\.)|ufuncs|random/(?!examples|c-api|index|legacy)|thread_safety).*)\.rst",
                     "https://numpy.org/doc/stable/{}.html")),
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
    DocSource("go", "BSD-3-Clause", _github("golang/go", "master"), _go_url),
    # The language specification has no open licence; the classes are documented in their source.
    DocSource("java", "GPL-2.0 with Classpath Exception", "https://codeload.github.com/openjdk/jdk/zip/refs/tags/jdk-25-ga",
              _pages(r"src/java\.base/share/classes/(java/(?:lang|io|time|math|nio/file|util(?:/(?:concurrent(?:/atomic|/locks)?|function|stream))?)"
                     r"/(?!package-info|module-info)\w+)\.java", "https://docs.oracle.com/en/java/javase/25/docs/api/java.base/{}.html")),
    DocSource("dotnet-csharp", "CC-BY-4.0", _github("dotnet/docs", "main"),
              _pages(r"docs/((?:csharp/(?:fundamentals|programming-guide|language-reference|asynchronous-programming|linq|advanced-topics)"
                     r"|standard/(?:garbage-collection|collections|threading|parallel-programming|asynchronous-programming-patterns|base-types"
                     r"|exceptions|generics|events|memory-and-spans|io|serialization)|core/extensions)(?:/(?!.*(?:compiler-messages|/includes/|/snippets/)).+?)??)"
                     r"(?:/index)?\.md", "https://learn.microsoft.com/en-us/dotnet/{}")),
    DocSource("aspnetcore", "CC-BY-4.0", _github("dotnet/AspNetCore.Docs", "main"),
              _pages(r"aspnetcore/((?:fundamentals|security|mvc|web-api|performance|data|signalr|host-and-deploy|blazor|test)(?:/(?!.*/(?:includes|samples)/).+?)??)(?:/index)?\.md",
                     "https://learn.microsoft.com/en-us/aspnet/core/{}")),
    DocSource("entity-framework", "CC-BY-4.0", _github("dotnet/EntityFramework.Docs", "main"),
              _pages(r"entity-framework/(core/(?:change-tracking|dbcontext-configuration|logging-events-diagnostics|managing-schemas|miscellaneous"
                     r"|modeling|performance|querying|saving|testing)(?:/.+?)??)(?:/index)?\.md", "https://learn.microsoft.com/en-us/ef/{}")),
    DocSource("typescript", "CC-BY-4.0", _github("microsoft/TypeScript-Website", "v2"), _typescript_url),
    DocSource("nodejs", "MIT", "https://nodejs.org/dist/v26.15.1/node-v26.15.1.tar.gz",
              _pages(r"doc/api/(?!index|documentation|deprecations|synopsis)(\w+)\.md", "https://nodejs.org/docs/latest-v26.x/api/{}.html")),
    DocSource("spring", "Apache-2.0", _github("spring-projects/spring-framework", "main"),
              _pages(r"framework-docs/modules/ROOT/pages/((?:core|data-access|web|integration|testing)/.+)\.adoc",
                     "https://docs.spring.io/spring-framework/reference/{}.html")),
    DocSource("django", "BSD-3-Clause", _github("django/django", "main"),
              _pages(r"docs/((?:topics|howto|faq|ref/(?!contrib/gis))/?.+?)\.txt", "https://docs.djangoproject.com/en/stable/{}/")),
    DocSource("sqlalchemy", "MIT", _github("sqlalchemy/sqlalchemy", "main"),
              _pages(r"doc/build/((?:orm|core|tutorial|faq)/(?!queryguide/_|.*(?:nav_include|/index)).+)\.rst", "https://docs.sqlalchemy.org/en/latest/{}.html")),
    DocSource("vue", "CC-BY-4.0", _github("vuejs/docs", "main"),
              _pages(r"src/((?:guide|api)/.+)\.md", "https://vuejs.org/{}.html")),
    DocSource("grpc", "CC-BY-4.0", _github("grpc/grpc.io", "main"),
              _pages(r"content/en/docs/((?:what-is-grpc|guides)/.+?)(?:/?_index)?\.md", "https://grpc.io/docs/{}/")),
    # Redis itself does not allow commercial use of its documentation; Valkey continues the open version of both.
    DocSource("valkey-redis", "CC-BY-SA-4.0", _github("valkey-io/valkey-doc", "main"),
              _pages(r"((?:topics|commands)/(?!index).+)\.md", "https://valkey.io/{}/")),
    DocSource("pgbouncer", "ISC", _github("pgbouncer/pgbouncer", "master"),
              _pages(r"doc/(config|usage)\.md", "https://www.pgbouncer.org/{}.html")),
    DocSource("kafka", "Apache-2.0", _github("apache/kafka", "4.3"),
              _pages(r"docs/((?:apis|configuration|design|getting-started|implementation|kafka-connect|operations|security|streams)/"
                     r"(?!.*(?:upgrade|_index)).+)\.md", "https://kafka.apache.org/43/{}/")),
    DocSource("rabbitmq", "Apache-2.0", _github("rabbitmq/rabbitmq-website", "main"),
              _pages(r"docs/(?!install|upgrade|.*(?:upgrade|download))([^/]+)\.md", "https://www.rabbitmq.com/docs/{}")),
    DocSource("airflow", "Apache-2.0", _github("apache/airflow", "v3-4-stable"),
              _pages(r"airflow-core/docs/((?:core-concepts|authoring-and-scheduling|administration-and-deployment|howto|tutorial|best-practices|faq)"
                     r"(?!.*(?:-ref|_ref)).*)\.rst", "https://airflow.apache.org/docs/apache-airflow/stable/{}.html")),
    # Elasticsearch does not allow others to reuse its documentation; OpenSearch continues its open version.
    DocSource("opensearch-elasticsearch", "Apache-2.0", _github("opensearch-project/documentation-website", "main"),
              _pages(r"_((?:query-dsl|mappings|analyzers|aggregations|getting-started|tuning-your-cluster|search-plugins|vector-search|im-plugin|api-reference)"
                     r"(?:/.+?)??)(?:/index)?\.md", "https://docs.opensearch.org/latest/{}/")),
    DocSource("spark", "Apache-2.0", _github("apache/spark", "master"),
              _pages(r"docs/((?!404|.*(?:migration|release)).+)\.md", "https://spark.apache.org/docs/latest/{}.html")),
    DocSource("kubernetes", "CC-BY-4.0", _github("kubernetes/website", "main"),
              _pages(r"content/en/docs/((?:concepts|tasks|tutorials)/.+?)(?:/?_?index)?\.md", "https://kubernetes.io/docs/{}/")),
    DocSource("opentofu-terraform", "MPL-2.0", _github("opentofu/opentofu", "main"),
              _pages(r"website/docs/((?:intro|language|cli)/.+?)(?:/?index)?\.mdx", "https://opentofu.org/docs/{}/")),
    DocSource("prometheus", "Apache-2.0", _github("prometheus/docs", "main"),
              _pages(r"docs/((?:introduction|concepts|practices|alerting|instrumenting|guides)/.+?)(?:/?index)?\.md",
                     "https://prometheus.io/docs/{}/")),
)}
