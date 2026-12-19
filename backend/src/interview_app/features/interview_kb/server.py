"""The ``interview-kb`` MCP server (UC-11): question bank, rubric and hidden tests behind scopes.

One middleware sees every request before the SDK validates it. For ``tools/call`` and
``resources/read`` it

1. resolves the caller (bearer token over HTTP, or the identity a stdio/in-process server was
   started for),
2. refuses the call when a scope is missing (``FORBIDDEN_SCOPE``),
3. refuses unknown or malformed arguments (``INVALID_PARAMS``): the SDK would silently drop an
   extra argument such as ``include_expected_signals``, so the attempt is reported instead,
4. writes one append-only audit row and one trace event with client, scopes, tool, shortened
   parameters, outcome and a shortened result (never rubric content or CV-derived text).
"""
import json
import re
import time
import uuid
from typing import Annotated, Any

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.exceptions import MCPError
from mcp.types import CallToolResult, TextContent
from pydantic import Field, ValidationError

from interview_core.telemetry import record_event

from .scopes import (
    RESOURCE_SCOPES,
    TOOL_SCOPES,
    ClientIdentity,
    TokenRegistry,
    token_fingerprint,
)
from .service import (
    CONFIDENTIAL_FIELDS,
    HiddenTestsView,
    KbError,
    KnowledgeBankService,
    QuestionResult,
    RubricView,
    SearchResult,
    SubmissionReceipt,
)

SERVER_NAME = "interview-kb"
META_SESSION = "interview-kb/session_id"
META_RUN = "interview-kb/run_id"
FORBIDDEN = -32003  # JSON-RPC server error range: caller lacks a scope
UNAUTHENTICATED = -32001

INSTRUCTIONS = """Interview knowledge base of the SE373 interview agent.
Scopes: questions:read (question text and metadata, competency frameworks, roles),
rubric:read (rubric, expected_signals, follow_up_hints, hidden coding tests),
questions:write (propose a question; it waits for administrator review).
Question tools never return expected_signals, rubric or hidden tests, whatever the arguments."""

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.-]?\d){8,10}(?!\d)")
_AUDITED = {"tools/call", "resources/read"}


def _short(value: Any, depth: int = 0) -> Any:
    """Shorten a parameter for the audit log and mask contact details."""
    if isinstance(value, str):
        text = _PHONE.sub("[PHONE]", _EMAIL.sub("[EMAIL]", value))
        return text if len(text) <= 160 else f"{text[:160]}…(+{len(text) - 160})"
    if isinstance(value, list):
        items = [_short(v, depth + 1) for v in value[:10]]
        return items + ([f"…(+{len(value) - 10})"] if len(value) > 10 else [])
    if isinstance(value, dict) and depth < 2:
        return {str(k): _short(v, depth + 1) for k, v in list(value.items())[:20]}
    if isinstance(value, dict):
        return f"<{len(value)} keys>"
    return value


def audit_params(target: str, arguments: dict[str, Any]) -> dict[str, Any]:
    params = dict(arguments)
    # Rubric material (e.g. expected_signals in submit_question) becomes confidential once
    # approved: record how many items were sent, never their text.
    for key in list(params):
        if key in CONFIDENTIAL_FIELDS:
            value = params[key]
            params[key] = f"<{len(value)} items>" if isinstance(value, list) else "<withheld>"
    # focus carries JD requirement and CV evidence text: keep only its keys and sizes.
    if isinstance(params.get("focus"), dict):
        params["focus"] = {str(k): f"<{len(str(v))} chars>" for k, v in params["focus"].items()}
    return _short(params)


def summarize_result(target: str, structured: dict[str, Any] | None) -> dict[str, Any]:
    s = structured or {}
    if target == "search_questions":
        ids = [q.get("question_id") for q in s.get("questions", [])]
        return {"count": len(ids), "question_ids": ids[:20], "withheld_fields": s.get("withheld_fields", [])}
    if target == "get_question":
        return {"question_id": (s.get("question") or {}).get("question_id"),
                "withheld_fields": s.get("withheld_fields", [])}
    if target == "get_rubric":  # never the signals themselves
        rubric = s.get("competency_rubric") or {}
        return {"question_id": s.get("question_id"), "has_reference": s.get("has_reference"),
                "signal_count": len(s.get("expected_signals") or []),
                "hint_count": len(s.get("follow_up_hints") or []),
                "competency_rubric": rubric.get("competency_id"),
                "competency_rubric_version": rubric.get("rubric_version")}
    if target == "get_hidden_tests":
        return {"problem_id": s.get("problem_id"), "case_count": len(s.get("cases") or []),
                "offset": s.get("offset"), "truncated": s.get("truncated")}
    if target == "submit_question":
        return {"submission_id": s.get("submission_id"), "status": s.get("status"), "flags": s.get("flags", [])}
    return {}


def _error_result(payload: dict[str, Any]) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
                          is_error=True)


def parse_error(result: dict[str, Any] | None) -> dict[str, Any]:
    for block in (result or {}).get("content") or []:
        text = block.get("text") if isinstance(block, dict) else getattr(block, "text", None)
        if text:
            # The SDK prefixes a ToolError message with "Error executing tool <name>: ".
            start = text.find("{")
            try:
                data = json.loads(text[start:]) if start >= 0 else None
            except ValueError:
                data = None
            if data is None:
                return {"error": "TOOL_ERROR", "message": text[:200]}
            if isinstance(data, dict) and "error" in data:
                return data
            return {"error": "TOOL_ERROR"}
    return {"error": "TOOL_ERROR"}


Fields = Annotated[list[Annotated[str, Field(max_length=64)]] | None, Field(
    max_length=20,
    description="Optional subset of question fields to return. Only public fields are ever returned; "
                "confidential ones (expected_signals, rubric, ...) are listed in withheld_fields.")]

_OUTCOMES = {403: "denied", 404: "not_found", 422: "invalid_params", 401: "unauthenticated"}


class KbMiddleware:
    def __init__(self, server: MCPServer, audit, *, bound: ClientIdentity | None, transport: str, sink=None):
        self.server = server
        self.audit = audit
        self.bound = bound
        self.transport = transport
        self.sink = sink

    def _caller(self) -> ClientIdentity | None:
        if self.bound is not None:
            return self.bound
        token = get_access_token()
        if token is None:
            return None
        return ClientIdentity(token.client_id, frozenset(token.scopes))

    async def __call__(self, ctx, call_next):
        if ctx.method not in _AUDITED:
            return await call_next(ctx)
        started = time.perf_counter()
        params = dict(ctx.params or {})
        meta = dict(ctx.meta or {}) if ctx.meta else {}
        caller = self._caller()
        if ctx.method == "tools/call":
            target = str(params.get("name") or "")
            arguments = params.get("arguments") or {}
        else:
            target = str(params.get("uri") or "")
            arguments = {}
        entry = {
            "ts": time.time(), "call_id": uuid.uuid4().hex, "transport": self.transport, "method": ctx.method,
            "target": target, "client_id": caller.client_id if caller else "anonymous",
            "scopes": " ".join(sorted(caller.scopes)) if caller else "",
            "params": audit_params(target, arguments if isinstance(arguments, dict) else {"_raw": str(arguments)}),
            "session_id": meta.get(META_SESSION), "run_id": meta.get(META_RUN),
            "outcome": "ok", "error_code": None, "result": {},
        }
        try:
            if ctx.method == "tools/call":
                return await self._tool(ctx, call_next, caller, target, arguments, entry)
            return await self._resource(ctx, call_next, caller, target, entry)
        finally:
            entry["duration_ms"] = round((time.perf_counter() - started) * 1000, 2)
            await self._record(entry)

    async def _tool(self, ctx, call_next, caller, target, arguments, entry):
        if caller is None:
            entry.update(outcome="unauthenticated", error_code="UNAUTHENTICATED")
            raise MCPError(code=UNAUTHENTICATED, message="UNAUTHENTICATED")
        required = TOOL_SCOPES.get(target)
        if required is None:
            entry.update(outcome="invalid_params", error_code="UNKNOWN_TOOL")
            return _error_result({"error": "UNKNOWN_TOOL", "status": 404, "tool": target})
        missing = caller.missing(required)
        if missing:
            entry.update(outcome="denied", error_code="FORBIDDEN_SCOPE")
            entry["result"] = {"missing_scopes": missing}
            return _error_result({"error": "FORBIDDEN_SCOPE", "status": 403, "tool": target,
                                  "required_scopes": list(required), "missing": missing})
        problem, flags = self._check_arguments(target, arguments)
        if flags:
            entry["flags"] = flags
        if problem is not None:
            entry.update(outcome="invalid_params", error_code="INVALID_PARAMS")
            entry["result"] = {"unknown_arguments": problem.get("unknown_arguments", []),
                               "invalid_fields": [e["field"] for e in problem.get("errors", [])]}
            return _error_result(problem)
        try:
            result = await call_next(ctx)
        except MCPError as exc:
            entry.update(outcome="error", error_code=f"MCP_{exc.error.code}")
            raise
        data = result.model_dump(by_alias=True) if hasattr(result, "model_dump") else dict(result or {})
        if data.get("isError"):
            error = parse_error(data)
            entry.update(outcome=_OUTCOMES.get(error.get("status"), "error"), error_code=error.get("error"))
            entry["result"] = {"error": error.get("error")}
        else:
            entry["result"] = summarize_result(target, data.get("structuredContent"))
        return result

    async def _resource(self, ctx, call_next, caller, target, entry):
        if caller is None:
            entry.update(outcome="unauthenticated", error_code="UNAUTHENTICATED")
            raise MCPError(code=UNAUTHENTICATED, message="UNAUTHENTICATED")
        missing = caller.missing(RESOURCE_SCOPES)
        if missing:
            entry.update(outcome="denied", error_code="FORBIDDEN_SCOPE")
            raise MCPError(code=FORBIDDEN, message="FORBIDDEN_SCOPE",
                           data={"required_scopes": list(RESOURCE_SCOPES), "missing": missing})
        try:
            result = await call_next(ctx)
        except MCPError as exc:
            entry.update(outcome="not_found" if "not found" in exc.error.message.lower() else "error",
                         error_code=f"MCP_{exc.error.code}")
            raise
        except Exception as exc:
            entry.update(outcome="error", error_code=type(exc).__name__)
            raise
        data = result.model_dump(by_alias=True) if hasattr(result, "model_dump") else dict(result or {})
        size = sum(len(c.get("text") or "") for c in data.get("contents") or [])
        entry["result"] = {"bytes": size}
        return result

    def _check_arguments(self, target: str, arguments: Any) -> tuple[dict[str, Any] | None, list[str]]:
        if not isinstance(arguments, dict):
            return {"error": "INVALID_PARAMS", "status": 422, "detail": "arguments must be an object"}, []
        tool = self.server._tool_manager.get_tool(target)
        model = tool.fn_metadata.arg_model
        known = {field.alias or name for name, field in model.model_fields.items()}
        unknown = sorted(set(arguments) - known)
        if unknown:
            flags = ["confidential_field_request"] if any(
                any(c in key.lower() for c in ("signal", "rubric", "hidden", "answer", "hint")) for key in unknown
            ) else []
            return {"error": "INVALID_PARAMS", "status": 422, "unknown_arguments": unknown, "flags": flags}, flags
        try:
            model.model_validate(arguments)
        except ValidationError as exc:
            errors = [{"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"]} for e in exc.errors()[:10]]
            return {"error": "INVALID_PARAMS", "status": 422, "errors": errors}, []
        fields = arguments.get("fields") or []
        if isinstance(fields, list) and any(str(f).strip() in CONFIDENTIAL_FIELDS for f in fields):
            # Allowed through (the service withholds them), but flagged in the audit row.
            return None, ["confidential_field_request"]
        return None, []

    async def _record(self, entry: dict[str, Any]) -> None:
        flags = entry.pop("flags", None)
        if flags:
            entry["result"] = {**entry["result"], "flags": flags}
        try:
            await self.audit.append(entry)
        except Exception:  # the audit store failing must not hide the call result, but is traced
            entry["result"] = {**entry["result"], "audit_write_failed": True}
        await record_event(
            "tool_call", f"mcp:{entry['target']}", session_id=entry.get("session_id"), run_id=entry.get("run_id"),
            status="ok" if entry["outcome"] == "ok" else "error", duration_ms=entry.get("duration_ms", 0.0),
            error=entry.get("error_code"), sink=self.sink,
            details={"server": SERVER_NAME, "client_id": entry["client_id"], "scopes": entry["scopes"],
                     "transport": entry["transport"], "outcome": entry["outcome"], "call_id": entry["call_id"],
                     "params": entry["params"], "result": entry["result"]})


class RegistryTokenVerifier:
    """Bearer token -> AccessToken with the client's scopes; failed attempts are audited."""

    def __init__(self, registry: TokenRegistry, audit):
        self.registry = registry
        self.audit = audit

    async def verify_token(self, token: str) -> AccessToken | None:
        identity = self.registry.resolve(token)
        if identity is None:
            await audit_auth_failure(self.audit, "INVALID_TOKEN", {"token_fingerprint": token_fingerprint(token or "")})
            return None
        return AccessToken(token=token, client_id=identity.client_id, scopes=sorted(identity.scopes))


def _raise(exc: KbError):
    raise ToolError(json.dumps(exc.payload(), ensure_ascii=False)) from exc


def build_kb_server(service: KnowledgeBankService, audit, *, bound: ClientIdentity | None = None,
                    registry: TokenRegistry | None = None, transport: str = "in-process",
                    issuer_url: str = "http://localhost:8765", sink=None) -> MCPServer:
    """Build the server for one bound identity (stdio, in-process) or for bearer tokens (HTTP)."""
    if bound is None and registry is None:
        raise ValueError("Give the identity this server runs for, or a token registry for HTTP")
    auth_kwargs: dict[str, Any] = {}
    if bound is None:
        auth_kwargs = {"token_verifier": RegistryTokenVerifier(registry, audit),
                           "auth": AuthSettings(issuer_url=issuer_url, resource_server_url=None)}
    server = MCPServer(SERVER_NAME, title="Interview knowledge base", instructions=INSTRUCTIONS,
                       version="1.0.0", **auth_kwargs)
    middleware = KbMiddleware(server, audit, bound=bound, transport=transport, sink=sink)
    server._lowlevel_server.middleware.append(middleware)

    def caller() -> ClientIdentity:
        identity = middleware._caller()
        if identity is None:  # the middleware refuses first; this guards direct handler use
            _raise(KbError("UNAUTHENTICATED", status=401))
        return identity

    @server.tool(description="Search the question bank. Needs questions:read. Returns question text and metadata "
                             "only, never expected_signals, rubric or hidden tests. Give competency_ids (with "
                             "level), or role and level.")
    async def search_questions(
        query: Annotated[str, Field(max_length=500, description="Free-text topic used for ranking")] = "",
        role: Annotated[str | None, Field(max_length=100)] = None,
        level: Annotated[str | None, Field(pattern="^(intern|junior|middle|senior)$")] = None,
        competency_ids: Annotated[list[Annotated[str, Field(max_length=100)]] | None, Field(max_length=20)] = None,
        language: Annotated[str, Field(pattern="^(vi|en)$")] = "en",
        question_type: Annotated[str | None, Field(pattern="^(technical|behavioral|situational)$")] = None,
        difficulty: Annotated[str | None, Field(pattern="^(easy|medium|hard)$")] = None,
        limit: Annotated[int, Field(ge=1, le=50)] = 10,
        focus: Annotated[dict[str, Annotated[str, Field(max_length=4000)]] | None, Field(
            max_length=20, description="competency_id -> ranking text (JD requirement, CV evidence)")] = None,
        fields: Fields = None,
    ) -> SearchResult:
        try:
            return await service.search_questions(
                caller(), query=query, role=role, level=level, competency_ids=competency_ids, language=language,
                question_type=question_type, difficulty=difficulty, limit=limit, focus=focus, fields=fields)
        except KbError as exc:
            _raise(exc)

    @server.tool(description="Get one question by id. Needs questions:read. Public fields only.")
    async def get_question(question_id: Annotated[str, Field(min_length=1, max_length=100)],
                           fields: Fields = None) -> QuestionResult:
        try:
            return await service.get_question(caller(), question_id=question_id, fields=fields)
        except KbError as exc:
            _raise(exc)

    @server.tool(description="Get the grading rubric: 1-5 scale, dimensions, the competency's rubric (level "
                             "descriptions and calibration answers at levels 2 and 4), and for a question its "
                             "expected_signals and follow_up_hints. Give question_id, or competency_id alone. "
                             "Needs rubric:read (grader only).")
    async def get_rubric(question_id: Annotated[str | None, Field(min_length=1, max_length=100)] = None,
                         language: Annotated[str, Field(pattern="^(vi|en)$")] = "vi",
                         competency_id: Annotated[str | None, Field(min_length=1, max_length=100,
                                                                    pattern=r"^[A-Za-z0-9_.-]+$")] = None
                         ) -> RubricView:
        try:
            return await service.get_rubric(caller(), question_id=question_id, competency_id=competency_id,
                                            language=language)
        except KbError as exc:
            _raise(exc)

    @server.tool(description="Get the hidden test cases of a coding problem. Needs rubric:read (grader and "
                             "coding-assessment only).")
    async def get_hidden_tests(problem_id: Annotated[str, Field(min_length=1, max_length=100)],
                               offset: Annotated[int, Field(ge=0, le=1000)] = 0,
                               limit: Annotated[int, Field(ge=1, le=25)] = 25) -> HiddenTestsView:
        try:
            return await service.get_hidden_tests(caller(), problem_id=problem_id, offset=offset, limit=limit)
        except KbError as exc:
            _raise(exc)

    @server.tool(description="Propose a new question. Needs questions:write. The question goes to a review "
                             "queue; it is not added to the bank until an administrator approves it.")
    async def submit_question(
        text: Annotated[str, Field(min_length=10, max_length=2000)],
        competency_id: Annotated[str, Field(min_length=1, max_length=100)],
        level: Annotated[str, Field(pattern="^(intern|junior|middle|senior)$")],
        language: Annotated[str, Field(pattern="^(vi|en)$")],
        type: Annotated[str, Field(pattern="^(technical|behavioral|situational)$")] = "technical",
        difficulty: Annotated[str, Field(pattern="^(easy|medium|hard)$")] = "medium",
        expected_signals: Annotated[list[Annotated[str, Field(max_length=500)]] | None, Field(max_length=10)] = None,
        follow_up_hints: Annotated[list[Annotated[str, Field(max_length=500)]] | None, Field(max_length=10)] = None,
        rationale: Annotated[str, Field(max_length=1000)] = "",
    ) -> SubmissionReceipt:
        try:
            return await service.submit_question(
                caller(), text=text, competency_id=competency_id, level=level, language=language, type=type,
                difficulty=difficulty, expected_signals=expected_signals, follow_up_hints=follow_up_hints,
                rationale=rationale)
        except KbError as exc:
            _raise(exc)

    def _json(data) -> str:
        return json.dumps(data, ensure_ascii=False)

    @server.resource("kb://roles", name="roles", mime_type="application/json",
                     description="Roles (positions) in the bank with their levels and counts. Needs questions:read.")
    async def roles() -> str:
        return _json({"roles": await service.roles(caller())})

    @server.resource("kb://frameworks/{role}/{level}", name="competency_framework", mime_type="application/json",
                     description="Competency framework of a role at a level. Needs questions:read.")
    async def framework(role: str, level: str) -> str:
        try:
            return _json(await service.framework(caller(), role, level))
        except KbError as exc:
            raise MCPError(code=-32602, message=exc.code, data=exc.payload()) from exc

    @server.resource("kb://coding-problems", name="coding_problems", mime_type="application/json",
                     description="Coding problems (title, difficulty, test counts; no tests). Needs questions:read.")
    async def coding_problems() -> str:
        return _json({"problems": await service.coding_problems(caller())})

    return server


async def audit_auth_failure(audit, code: str, params: dict[str, Any]) -> None:
    """A request refused before MCP handling (missing or unknown bearer token)."""
    entry = {"ts": time.time(), "call_id": uuid.uuid4().hex, "client_id": "anonymous", "scopes": "",
             "transport": "http", "method": "auth", "target": "bearer_token", "outcome": "unauthenticated",
             "error_code": code, "params": params, "result": {}, "session_id": None, "run_id": None,
             "duration_ms": 0.0}
    try:
        await audit.append(entry)
    except Exception:
        pass
    await record_event("tool_call", "mcp:auth", status="error", error=code,
                       details={"server": SERVER_NAME, "client_id": "anonymous", "outcome": "unauthenticated",
                                "call_id": entry["call_id"], "params": params})


class _MissingTokenAudit:
    """ASGI wrapper: the SDK answers 401 to a request without a token before MCP sees it."""

    def __init__(self, app, audit):
        self.app = app
        self.audit = audit

    async def __call__(self, scope, receive, send):
        if (scope.get("type") == "http" and scope.get("method") in ("GET", "POST", "DELETE")
                and not any(key == b"authorization" for key, _ in scope.get("headers") or [])):
            await audit_auth_failure(self.audit, "MISSING_TOKEN",
                                     {"path": scope.get("path"), "http_method": scope.get("method")})
        await self.app(scope, receive, send)


def http_app(server: MCPServer, *, audit=None, allowed_hosts: list[str] | None = None):
    """Streamable HTTP app at /mcp. Bearer auth is configured on the server itself."""
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=bool(allowed_hosts), allowed_hosts=allowed_hosts or [],
        allowed_origins=[f"http://{h}" for h in allowed_hosts or []])
    app = server.streamable_http_app(stateless_http=True, json_response=True, transport_security=security)
    return _MissingTokenAudit(app, audit) if audit is not None else app


async def describe() -> dict[str, Any]:
    """Tool and resource schemas as clients see them, with the scope each one needs."""
    from mcp import Client

    from .scopes import ALL_SCOPES

    server = build_kb_server(None, None, bound=ClientIdentity("describe", frozenset(ALL_SCOPES)))
    async with Client(server, cache=None) as client:
        tools = (await client.list_tools()).tools
        resources = (await client.list_resources()).resources
        templates = (await client.list_resource_templates()).resource_templates
    return {
        "server": SERVER_NAME,
        "scopes": {"questions:read": "question text and metadata, competency frameworks, roles, coding problem list",
                   "rubric:read": "rubric scale, expected_signals, follow_up_hints, hidden coding tests",
                   "questions:write": "propose a question (review queue only)"},
        "tools": [{"name": t.name, "required_scopes": list(TOOL_SCOPES[t.name]), "description": t.description,
                   "input_schema": t.input_schema, "output_schema": t.output_schema} for t in tools],
        "resources": [{"uri": r.uri, "name": r.name, "required_scopes": list(RESOURCE_SCOPES),
                       "description": r.description, "mime_type": r.mime_type} for r in resources]
                     + [{"uri_template": t.uri_template, "name": t.name, "required_scopes": list(RESOURCE_SCOPES),
                         "description": t.description, "mime_type": t.mime_type} for t in templates],
    }
