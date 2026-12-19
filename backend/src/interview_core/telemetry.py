from __future__ import annotations

import asyncio
import json
import re
import time
from contextlib import asynccontextmanager, contextmanager, suppress
from contextvars import ContextVar, Token
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import Field

from .contracts import Contract
from .errors import CoreError


class TraceEvent(Contract):
    user_id: str | None = None
    session_id: str = "default"
    run_id: str = "default"
    node: str = ""
    name: str = ""
    kind: Literal["model_call", "tool_call", "skill", "step", "error"] = "step"
    status: Literal["ok", "error"] = "ok"
    duration_ms: float = Field(default=0.0, ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    details: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class MemoryTraceSink:
    def __init__(self) -> None:
        self.events: list[TraceEvent] = []

    async def emit(self, event: TraceEvent) -> None:
        self.events.append(event.model_copy(deep=True))

    async def get_user_usage(self, user_id: str) -> dict[str, int]:
        today = datetime.now(UTC).date().isoformat()
        user_events = [ev for ev in self.events if ev.user_id == user_id]
        today_events = [ev for ev in user_events if (ev.timestamp or "").startswith(today)]
        total_in = sum(ev.input_tokens for ev in user_events)
        total_out = sum(ev.output_tokens for ev in user_events)
        today_in = sum(ev.input_tokens for ev in today_events)
        today_out = sum(ev.output_tokens for ev in today_events)
        return {
            "today_input_tokens": today_in,
            "today_output_tokens": today_out,
            "today_total_tokens": today_in + today_out,
            "today_model_calls": sum(1 for ev in today_events if ev.kind == "model_call"),
            "total_input_tokens": total_in,
            "total_output_tokens": total_out,
            "total_tokens": total_in + total_out,
            "total_model_calls": sum(1 for ev in user_events if ev.kind == "model_call"),
        }

    async def delete_owner(self, user_id: str) -> int:
        before = len(self.events)
        self.events = [ev for ev in self.events if ev.user_id != user_id]
        return before - len(self.events)


class CompositeTraceSink:
    """Fan out trace events to multiple sinks and delegate usage/deletion queries."""

    def __init__(self, sinks: list[Any]) -> None:
        self.sinks = list(sinks)

    async def emit(self, event: TraceEvent) -> None:
        for sink in self.sinks:
            try:
                await sink.emit(event)
            except Exception:
                pass

    async def get_user_usage(self, user_id: str) -> dict[str, int] | None:
        for sink in self.sinks:
            getter = getattr(sink, "get_user_usage", None)
            if getter is not None:
                return await getter(user_id)
        return None

    async def delete_owner(self, user_id: str) -> int:
        deleted = 0
        for sink in self.sinks:
            deleter = getattr(sink, "delete_owner", None)
            if deleter is not None:
                deleted += int(await deleter(user_id))
        return deleted


class JsonlTraceSink:
    def __init__(self, log_path: Path | str = "logs/agent_traces.jsonl") -> None:
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    async def emit(self, event: TraceEvent) -> None:
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            payload = event.model_dump(mode="json")
            line = json.dumps(payload, ensure_ascii=False) + "\n"
            with open(self.log_path, "a", encoding="utf-8") as f:  # noqa: ASYNC230 - one short append per event
                f.write(line)
        except Exception:
            # Resilient to disk or permission errors
            pass


class DatabaseTraceSink:
    def __init__(self, db_pool: Any = None) -> None:
        self.db_pool = db_pool

    async def emit(self, event: TraceEvent) -> None:
        # Database persistence skeleton - safely handles null pool
        pass


_active_sink: Any | None = None
_session_collector: ContextVar[list[TraceEvent] | None] = ContextVar("_session_collector", default=None)
_trace_scope: ContextVar[dict[str, str] | None] = ContextVar("_trace_scope", default=None)


def start_trace_scope(
    *,
    user_id: str | None = None,
    session_id: str | None = None,
    run_id: str | None = None,
) -> Token:
    scope: dict[str, str] = {}
    if user_id:
        scope["user_id"] = user_id
    if session_id:
        scope["session_id"] = session_id
    if run_id:
        scope["run_id"] = run_id
    return _trace_scope.set(scope)


def stop_trace_scope(token: Token) -> None:
    _trace_scope.reset(token)


def start_event_collection() -> tuple[list[TraceEvent], Token]:
    buf: list[TraceEvent] = []
    token = _session_collector.set(buf)
    return buf, token


def stop_event_collection(token: Token) -> None:
    _session_collector.reset(token)


def current_event_collection() -> list[TraceEvent] | None:
    """The collector active in this context, if any (used to forward nested collections)."""
    return _session_collector.get()


def get_active_sink() -> Any | None:
    return _active_sink


def set_active_sink(sink: Any | None) -> None:
    global _active_sink
    _active_sink = sink


async def record_event(
    kind: Literal["model_call", "tool_call", "skill", "step", "error"] | str,
    name: str = "",
    *,
    user_id: str | None = None,
    node: str | None = None,
    session_id: str | None = None,
    run_id: str | None = None,
    duration_ms: float = 0.0,
    input_tokens: int = 0,
    output_tokens: int = 0,
    status: Literal["ok", "error"] = "ok",
    details: dict[str, Any] | None = None,
    error: str | None = None,
    sink: Any | None = None,
) -> TraceEvent:
    scope = _trace_scope.get() or {}
    resolved_user_id = user_id if user_id is not None else scope.get("user_id")
    resolved_session_id = scope.get("session_id", "default") if session_id in (None, "default") else session_id
    resolved_run_id = scope.get("run_id", "default") if run_id in (None, "default") else run_id
    event = TraceEvent(
        user_id=resolved_user_id,
        session_id=resolved_session_id,
        run_id=resolved_run_id,
        node=node if node is not None else name,
        name=name,
        kind=kind,  # type: ignore[arg-type]
        status=status,
        duration_ms=max(0.0, float(duration_ms)),
        input_tokens=max(0, int(input_tokens)),
        output_tokens=max(0, int(output_tokens)),
        details=details or {},
        error=error,
    )
    collector = _session_collector.get()
    if collector is not None:
        collector.append(event)
    target = sink if sink is not None else _active_sink
    if target is not None:
        try:
            await target.emit(event)
        except Exception:
            # Resilient: never crash the caller on telemetry failures
            pass
    return event


@asynccontextmanager
async def trace_tool(name: str, *, session_id: str, run_id: str, sink=None):
    # The turn trace shows the same tool call; ``sink`` stays the usage/observability channel.
    async with span('tool_call', name):
        started = time.monotonic()
        status: Literal['ok', 'error'] = 'ok'
        error = None
        try:
            yield
        except BaseException as exc:
            status = 'error'
            error = exc.code if isinstance(exc, CoreError) else 'TOOL_EXECUTION_FAILED'
            raise
        finally:
            await record_event(
                'tool_call', name, session_id=session_id, run_id=run_id, status=status,
                duration_ms=(time.monotonic() - started) * 1000, error=error, sink=sink,
            )


# --- Turn trace ---------------------------------------------------------------------------
#
# A second channel, separate from everything above. ``record_event`` feeds usage accounting,
# observability and the API logs with one event per operation. ``span`` feeds only the live
# per-turn view the candidate reads while a turn runs, with a start and an end event for each
# operation. Span events never reach the collector or the active sink, which would count every
# model call twice.

TraceKind = Literal["model_call", "tool_call", "skill", "step", "error"]
TraceStatus = Literal["running", "ok", "error", "timeout", "cancelled"]

# A sink that stalls must never stall the interview turn.
EMIT_TIMEOUT_SECONDS = 2.0
TIMEOUT_CODES = frozenset({"DEPENDENCY_TIMEOUT", "DEADLINE_EXCEEDED"})


class SpanEvent(TraceEvent):
    """One start (status="running") or end (terminal status) record of a traced operation.

    A start and its end share ``span_id``. ``operation_id`` identifies the store
    operation (one execution of a command) that produced the event, so retries of the
    same turn can be told apart. ``user_id`` is the session owner. Nothing here may carry
    prompts, answers, CV/JD text, raw tool output or raw provider errors: ``error`` holds
    a short error code only.
    """

    status: TraceStatus = "ok"
    operation_id: str = ""
    turn_id: str | None = None
    span_id: str = ""
    parent_id: str | None = None


_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,63}$")
_CODE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")


class TraceEventView(Contract):
    """The only shape that leaves the backend: display metadata, nothing else."""

    seq: int
    span_id: str
    parent_id: str | None = None
    operation_id: str
    name: str
    type: Literal["tool", "model", "workflow"]
    status: TraceStatus
    duration_ms: float = Field(ge=0)
    attempt: int | None = None
    error_code: str | None = None
    timestamp: str


class TraceView(Contract):
    events: list[TraceEventView]
    next_cursor: int = Field(ge=0)
    has_more: bool = False


def display_type(kind: str) -> Literal["tool", "model", "workflow"]:
    return "tool" if kind == "tool_call" else "model" if kind == "model_call" else "workflow"


def sanitize_event(event: SpanEvent) -> dict[str, Any]:
    """Whitelist the fields a persistent sink may keep. Everything else is dropped."""
    name = event.name or event.node
    attempt = event.details.get("attempt")
    error = event.error
    if error is not None and not _CODE.match(error):
        error = "UNKNOWN_ERROR"
    return {
        "session_id": event.session_id,
        "owner_id": event.user_id or "",
        "turn_id": event.turn_id,
        "operation_id": event.operation_id,
        "run_id": event.run_id,
        "span_id": event.span_id,
        "parent_id": event.parent_id,
        "name": name if _NAME.match(name) else "unknown",
        "type": display_type(event.kind),
        "status": event.status,
        "duration_ms": round(max(0.0, event.duration_ms), 1),
        "attempt": attempt if isinstance(attempt, int) and not isinstance(attempt, bool) and 0 < attempt <= 20 else None,
        "error_code": error,
        "timestamp": event.timestamp,
    }


@dataclass(frozen=True)
class TraceScope:
    sink: Any | None
    owner_id: str
    session_id: str
    run_id: str
    operation_id: str
    turn_id: str | None
    deadline: float | None = None  # event-loop time at which the command is cancelled


_scope: ContextVar[TraceScope | None] = ContextVar("trace_scope", default=None)
_parent: ContextVar[str | None] = ContextVar("trace_parent", default=None)


def current_scope() -> TraceScope | None:
    return _scope.get()


@contextmanager
def trace_scope(ctx: Any, sink: Any | None, *, deadline: float | None = None, reuse: bool = False):
    """Bind a CallContext to every span opened below it, including in awaited tasks.

    With ``reuse=True`` an enclosing scope wins, so a workflow called from the service
    keeps the service's sink and deadline.
    """
    if reuse and _scope.get() is not None:
        yield _scope.get()
        return
    scope = TraceScope(
        sink=sink, owner_id=ctx.owner_id, session_id=ctx.session_id, run_id=ctx.run_id,
        operation_id=ctx.operation_id, turn_id=getattr(ctx, "turn_id", None), deadline=deadline,
    )
    token = _scope.set(scope)
    try:
        yield scope
    finally:
        _scope.reset(token)


async def _emit(target: Any, event: SpanEvent) -> None:
    """Deliver a span event; sink failures and stalls are swallowed, cancellation is not."""
    with suppress(Exception):
        async with asyncio.timeout(EMIT_TIMEOUT_SECONDS):
            await target.emit(event)


def _clean_details(details: dict[str, Any] | None) -> dict[str, Any]:
    return {
        key: value for key, value in (details or {}).items()
        if isinstance(key, str) and isinstance(value, (bool, int, float))
    }


def _classify(exc: BaseException) -> tuple[TraceStatus, str]:
    if isinstance(exc, CoreError):
        timed_out = exc.code in TIMEOUT_CODES or isinstance(exc.__cause__, TimeoutError)
        return ("timeout" if timed_out else "error"), (exc.code if _CODE.match(exc.code) else "ERROR")
    if isinstance(exc, TimeoutError):
        return "timeout", "TIMEOUT"
    # Gemini errors carry the HTTP status in ``code`` rather than ``status_code``.
    status_code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if isinstance(status_code, int) and 100 <= status_code <= 599:
        return "error", f"HTTP_{status_code}"
    if isinstance(exc, ConnectionError):
        return "error", "CONNECTION_ERROR"
    return "error", "INTERNAL_ERROR"


class SpanHandle:
    """Lets the traced operation attach display metadata before the span ends."""

    def __init__(self, details: dict[str, Any]) -> None:
        self.details = details
        self.input_tokens = 0
        self.output_tokens = 0
        self.error: str | None = None

    def set(self, key: str, value: Any) -> None:
        self.details[key] = value

    def tokens(self, input_tokens: int = 0, output_tokens: int = 0) -> None:
        self.input_tokens, self.output_tokens = max(0, int(input_tokens)), max(0, int(output_tokens))

    def fail(self, code: str) -> None:
        """For an operation that reports its failure as a result instead of raising."""
        self.error = code if _CODE.match(code) else "ERROR"


@asynccontextmanager
async def span(kind: TraceKind, name: str, *, details: dict[str, Any] | None = None, sink: Any | None = None):
    """Trace one real operation: a "running" event now, a terminal event when it ends.

    The terminal status follows how the block exits: normal return is ok (unless the handle
    was marked failed), a deadline cancellation is timeout, any other cancellation is
    cancelled, CoreError and other exceptions are error (or timeout). Exceptions always
    propagate unchanged. Without a sink here or in the enclosing scope nothing is emitted.
    """
    scope = _scope.get()
    target = sink if sink is not None else (scope.sink if scope is not None else None)
    handle = SpanHandle(_clean_details(details))
    if target is None:
        yield handle
        return
    span_id, parent_id = uuid4().hex[:16], _parent.get()
    identity = {
        "session_id": scope.session_id if scope else "default", "run_id": scope.run_id if scope else "default",
        "user_id": scope.owner_id if scope else None, "operation_id": scope.operation_id if scope else "",
        "turn_id": scope.turn_id if scope else None, "span_id": span_id, "parent_id": parent_id,
        "node": name, "name": name, "kind": kind,
    }
    started = time.monotonic()
    await _emit(target, SpanEvent(**identity, status="running", details=handle.details.copy()))
    token = _parent.set(span_id)
    status: TraceStatus = "ok"
    error: str | None = None
    try:
        yield handle
    except asyncio.CancelledError:
        past_deadline = scope is not None and scope.deadline is not None \
            and asyncio.get_running_loop().time() >= scope.deadline - 0.05
        status = "timeout" if past_deadline else "cancelled"
        raise
    except BaseException as exc:
        status, error = _classify(exc)
        raise
    finally:
        _parent.reset(token)
        if status == "ok" and handle.error is not None:
            status, error = ("timeout" if handle.error in TIMEOUT_CODES else "error"), handle.error
        await _emit(target, SpanEvent(
            **identity, status=status, duration_ms=(time.monotonic() - started) * 1000,
            input_tokens=handle.input_tokens, output_tokens=handle.output_tokens,
            details=_clean_details(handle.details), error=error,
        ))
