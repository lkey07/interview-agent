"""MCP clients the interview agent uses instead of calling the question bank directly.

* ``McpKnowledgePort``: the core's ``KnowledgePort`` (planner and interviewer). It connects with
  the interviewer token, so it holds ``questions:read`` only.
* ``McpRubricSource``: reference answers for the grading council, read with ``get_rubric``
  through the grader token (``questions:read`` + ``rubric:read``).
* ``McpReferencePort``: official documentation for the fact checker and the coach (``docs:read`` only).

A connection is either in-process (an ``interview-kb`` server object built for one identity)
or Streamable HTTP to a separate ``interview-kb`` service with a bearer token.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import quote

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import Implementation

from interview_core.contracts import BankQuestion, CompetencyFramework, ReferencePassage
from interview_core.errors import CoreError
from interview_core.job_lines import is_job_line

from .server import META_RUN, META_SESSION, parse_error


class KbCallError(Exception):
    def __init__(self, payload: dict[str, Any]):
        super().__init__(payload.get("error", "TOOL_ERROR"))
        self.code = str(payload.get("error") or "TOOL_ERROR")
        self.status = int(payload.get("status") or 502)
        self.retryable = bool(payload.get("retryable"))
        self.payload = payload


class KbConnection:
    def __init__(self, *, server=None, url: str | None = None, token: str | None = None,
                 client_name: str = "interview-agent", timeout: float = 30.0):
        if (server is None) == (url is None):
            raise ValueError("Give an in-process server or a URL")
        if url is not None and not token:
            raise ValueError("A remote interview-kb connection needs a bearer token")
        self.server = server
        self.url = url
        self.token = token
        self.client_name = client_name
        self.timeout = timeout

    @property
    def transport(self) -> str:
        return "in-process" if self.server is not None else "http"

    @asynccontextmanager
    async def open(self):
        info = Implementation(name=self.client_name, version="1.0.0")
        # cache=None: every call must reach the server so that it is checked and audited.
        if self.server is not None:
            async with Client(self.server, client_info=info, cache=None,
                              read_timeout_seconds=self.timeout) as client:
                yield client
            return
        headers = {"Authorization": f"Bearer {self.token}"}
        async with (httpx2.AsyncClient(headers=headers, timeout=self.timeout) as http,
                    Client(streamable_http_client(self.url, http_client=http), client_info=info, cache=None,
                           read_timeout_seconds=self.timeout) as client):
            yield client

    @staticmethod
    def meta(ctx) -> dict[str, Any]:
        if ctx is None:
            return {}
        return {META_SESSION: getattr(ctx, "session_id", None), META_RUN: getattr(ctx, "run_id", None)}

    @staticmethod
    async def call_with(client, tool: str, arguments: dict[str, Any], ctx=None) -> dict[str, Any] | KbCallError:
        """Return the structured result, or the tool error as a value.

        Errors are returned, not raised, inside the client's context: anyio would wrap an
        exception raised there in an ExceptionGroup.
        """
        result = await client.call_tool(tool, arguments, meta=KbConnection.meta(ctx))
        if result.is_error:
            return KbCallError(parse_error(result.model_dump(by_alias=True)))
        return result.structured_content or {}

    async def call(self, tool: str, arguments: dict[str, Any], ctx=None) -> dict[str, Any]:
        async with self.open() as client:
            outcome = await self.call_with(client, tool, arguments, ctx)
        if isinstance(outcome, KbCallError):
            raise outcome
        return outcome

    async def read(self, uri: str, ctx=None) -> Any:
        import json
        async with self.open() as client:
            result = await client.read_resource(uri, meta=self.meta(ctx))
        texts = [c.text for c in result.contents if getattr(c, "text", None) is not None]
        return json.loads(texts[0]) if texts else None


def _core_error(exc: Exception) -> CoreError:
    if isinstance(exc, KbCallError):
        return CoreError(exc.code, status=exc.status, retryable=exc.retryable)
    return CoreError("QUESTION_BANK_UNAVAILABLE", status=503, retryable=True)


class McpKnowledgePort:
    """KnowledgePort backed by the interview-kb MCP server (interviewer identity)."""

    def __init__(self, connection: KbConnection):
        self.connection = connection

    async def get_competencies(self, ctx, role, level) -> CompetencyFramework:
        try:
            data = await self.connection.read(f"kb://frameworks/{quote(role, safe='')}/{quote(level, safe='')}", ctx)
        except CoreError:
            raise
        except Exception as exc:
            raise _core_error(exc) from exc
        return CompetencyFramework.model_validate({"version": data["version"], "competencies": data["competencies"]})

    async def search_questions(self, ctx, competency_ids, level, language, limit, *, difficulty=None,
                               question_type=None, focus=None) -> list[BankQuestion]:
        arguments: dict[str, Any] = {"competency_ids": list(competency_ids), "level": level, "language": language,
                                     "limit": int(limit)}
        if difficulty is not None:
            arguments["difficulty"] = difficulty
        if question_type is not None:
            arguments["question_type"] = question_type
        if focus:
            arguments["focus"] = {key: str(value)[:4000] for key, value in list(focus.items())[:20]}
        try:
            data = await self.connection.call("search_questions", arguments, ctx)
        except Exception as exc:
            raise _core_error(exc) from exc
        return [BankQuestion.model_validate({key: row[key] for key in BankQuestion.model_fields if key in row})
                for row in data.get("questions", [])]


class McpReferencePort:
    """ReferencePort backed by the interview-kb MCP server (documentation only)."""

    def __init__(self, connection: KbConnection):
        self.connection = connection

    async def sources(self, ctx) -> list[str]:
        return (await self.connection.call("list_docs", {}, ctx))["sources"]

    async def search(self, ctx, query: str, source: str | None = None, limit: int = 5) -> list[ReferencePassage]:
        data = await self.connection.call("search_docs", {"query": query, "source": source, "limit": limit}, ctx)
        return [ReferencePassage.model_validate(row) for row in data["passages"]]


class McpRubricSource:
    """Reference answers and competency rubrics for grader agents, read through ``get_rubric``
    (grader identity)."""

    def __init__(self, connection: KbConnection, *, concurrency: int = 8):
        self.connection = connection
        self.concurrency = concurrency

    async def reference_answers(self, ctx, question_ids, language: str = "vi") -> dict[str, str]:
        ids = [qid for qid in dict.fromkeys(question_ids) if qid]
        if not ids:
            return {}
        limit = asyncio.Semaphore(self.concurrency)
        found: dict[str, str] = {}
        failures: list[KbCallError] = []
        async with self.connection.open() as client:
            async def one(qid: str):
                async with limit:
                    data = await KbConnection.call_with(client, "get_rubric",
                                                        {"question_id": qid, "language": language}, ctx)
                if isinstance(data, KbCallError):
                    # A generated or unknown id simply has no reference answer.
                    if data.code != "QUESTION_NOT_FOUND":
                        failures.append(data)
                    return
                signals = data.get("expected_signals") or []
                if signals:
                    found[qid] = "\n".join(f"- {item}" for item in signals)
            await asyncio.gather(*(one(qid) for qid in ids))
        if failures and not found:
            raise failures[0]
        return found

    async def competency_rubrics(self, ctx, competency_ids, language: str = "vi") -> dict[str, dict]:
        """Rubric of each competency (levels and calibration answers), read with get_rubric."""
        # A line of the job description has no rubric of its own.
        ids = [cid for cid in dict.fromkeys(competency_ids) if cid and not is_job_line(cid)]
        if not ids:
            return {}
        limit = asyncio.Semaphore(self.concurrency)
        found: dict[str, dict] = {}
        failures: list[KbCallError] = []
        async with self.connection.open() as client:
            async def one(cid: str):
                async with limit:
                    data = await KbConnection.call_with(client, "get_rubric",
                                                        {"competency_id": cid, "language": language}, ctx)
                if isinstance(data, KbCallError):
                    # A competency without rubric is graded on the generic scale.
                    if data.code != "UNKNOWN_COMPETENCY":
                        failures.append(data)
                    return
                rubric = data.get("competency_rubric")
                if rubric and rubric.get("levels"):
                    found[cid] = {"rubric_competency_id": rubric.get("competency_id"),
                                  "rubric_version": rubric.get("rubric_version"),
                                  "levels": rubric["levels"],
                                  "calibration_examples": rubric.get("calibration_examples") or {}}
            await asyncio.gather(*(one(cid) for cid in ids))
        if failures and not found:
            raise failures[0]
        return found
