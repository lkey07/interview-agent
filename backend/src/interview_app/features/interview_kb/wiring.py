"""Assemble the ``interview-kb`` server and the agent-side MCP clients.

``INTERVIEW_KB_URL`` empty (default): the backend hosts the server in-process. The interviewer,
the grader and the agents that read documentation still connect through an MCP client, each to a
server bound to its own token's identity, so they get exactly that token's scopes.

``INTERVIEW_KB_URL`` set (e.g. ``http://interview-kb:8765/mcp``): the agents connect over
Streamable HTTP to the separate ``interview-kb`` service with the tokens of ``AGENT_TOKENS``.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from .client import KbConnection, McpKnowledgePort, McpReferencePort, McpRubricSource
from .scopes import AGENT_TOKENS, TokenRegistry
from .server import build_kb_server
from .service import KnowledgeBankService
from .storage import ApprovedQuestions, AuditLog, SubmissionQueue, ensure_schema

URL_ENV = "INTERVIEW_KB_URL"
INTERVIEWER, GRADER, DOCS = AGENT_TOKENS


@dataclass
class KbRuntime:
    # Always present: in HTTP mode the agents use the remote server, but administrator actions
    # (approve, retire, export) run here and index into the shared pgvector collection.
    service: KnowledgeBankService
    audit: AuditLog
    submissions: SubmissionQueue
    registry: TokenRegistry
    interviewer: McpKnowledgePort
    rubric_source: McpRubricSource
    reference: McpReferencePort
    transport: str


def default_engine() -> Engine:
    url = os.getenv("INTERVIEW_KB_DATABASE_URL", "").strip() or os.getenv("DATABASE_URL", "").strip()
    if not url:
        # Not relative: desktop MCP clients start the server in a folder of their own.
        url = f"sqlite:///{(Path(__file__).resolve().parents[5] / 'data' / 'interview_kb.sqlite3').as_posix()}"
    return create_engine(url, pool_pre_ping=True)


def build_service(*, catalog, knowledge, engine: Engine, guidance=None, rubrics=None
                  ) -> tuple[KnowledgeBankService, AuditLog, SubmissionQueue]:
    from interview_app.adapters.grading.competency_rubrics import CompetencyRubrics
    from interview_app.adapters.grading.rubric import QuestionGuidance
    from interview_app.features.reference_docs import ReferenceDocs

    ensure_schema(engine)
    audit = AuditLog(engine)
    submissions = SubmissionQueue(engine)
    service = KnowledgeBankService(catalog, knowledge, guidance if guidance is not None else QuestionGuidance.from_env(),
                                   submissions, ApprovedQuestions(engine),
                                   rubrics if rubrics is not None else CompetencyRubrics.from_env(),
                                   ReferenceDocs(engine) if engine.dialect.name == "postgresql" else None)
    return service, audit, submissions


def build_kb_runtime(*, knowledge, engine: Engine, catalog=None, guidance=None, rubrics=None,
                     url: str | None = None) -> KbRuntime:
    """Agent-side wiring. ``knowledge`` is the backing KnowledgePort (pgvector in Docker)."""
    url = (url if url is not None else os.getenv(URL_ENV, "")).strip()
    registry, tokens = TokenRegistry.from_env(ephemeral_builtins=not url)
    if url:
        missing = [env for env in AGENT_TOKENS if env not in tokens]
        if missing:
            raise ValueError(f"{URL_ENV} is set but {missing} are not; the agents need their own tokens")
    service, audit, submissions = build_service(catalog=catalog or knowledge.catalog, knowledge=knowledge,
                                                engine=engine, guidance=guidance, rubrics=rubrics)
    if url:
        return KbRuntime(
            service=service, audit=audit, submissions=submissions, registry=registry,
            interviewer=McpKnowledgePort(KbConnection(url=url, token=tokens[INTERVIEWER],
                                                      client_name="interviewer-agent")),
            rubric_source=McpRubricSource(KbConnection(url=url, token=tokens[GRADER], client_name="grader-agent")),
            reference=McpReferencePort(KbConnection(url=url, token=tokens[DOCS], client_name="docs-agent")),
            transport="http")

    def bound_server(env: str):
        identity = registry.resolve(tokens[env])
        return build_kb_server(service, audit, bound=identity, transport="in-process")

    return KbRuntime(
        service=service, audit=audit, submissions=submissions, registry=registry,
        interviewer=McpKnowledgePort(KbConnection(server=bound_server(INTERVIEWER), client_name="interviewer-agent")),
        rubric_source=McpRubricSource(KbConnection(server=bound_server(GRADER), client_name="grader-agent")),
        reference=McpReferencePort(KbConnection(server=bound_server(DOCS), client_name="docs-agent")),
        transport="in-process")
