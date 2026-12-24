"""What a piece of work did: its steps, tool calls, model calls and errors.

``span`` measures one of them and ``record_event`` notes something that took no time. Both add to the list of
``collect_events``: the monitoring page and the token counts of the graders come from it. The start and the end of
a span also go to the sink of ``trace_scope``, so that candidates see the steps while their answer is read.
"""

from __future__ import annotations

import asyncio
import re
import time
from contextlib import asynccontextmanager, contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from pydantic import Field

from .contracts import CallContext, Contract
from .errors import CoreError

TraceKind = Literal["model_call", "tool_call", "step", "error"]
TraceStatus = Literal["running", "ok", "error", "timeout", "cancelled"]

# A sink that stalls must never stall the interview turn.
EMIT_TIMEOUT_SECONDS = 2.0
TIMEOUT_CODES = frozenset({"DEPENDENCY_TIMEOUT", "DEADLINE_EXCEEDED"})


@dataclass
class TraceEvent:
    """One step. ``details`` stay in memory; ``observability.steps`` keeps only their codes and numbers."""

    kind: TraceKind
    name: str
    status: TraceStatus = "ok"
    error: str | None = None
    details: dict[str, Any] = field(default_factory=dict)
    input_tokens: int = 0
    output_tokens: int = 0
    started_at: float = field(default_factory=time.time)
    duration_ms: float = 0.0
    span_id: str = ""
    parent_id: str | None = None


@dataclass
class SpanEvent(TraceEvent):
    """The start (status "running") or the end of a span, as a sink gets it.

    A start and its end share ``span_id``. ``operation_id`` identifies the store operation (one execution of a
    command) that produced the event, so retries of the same turn can be told apart. ``user_id`` is the session owner.
    """

    user_id: str | None = None
    session_id: str = ""
    run_id: str = ""
    operation_id: str = ""
    turn_id: str | None = None
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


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
        "name": event.name if _NAME.match(event.name) else "unknown",
        "type": display_type(event.kind),
        "status": event.status,
        "duration_ms": round(max(0.0, event.duration_ms), 1),
        "attempt": attempt if isinstance(attempt, int) and not isinstance(attempt, bool) and 0 < attempt <= 20 else None,
        "error_code": error,
        "timestamp": event.timestamp,
    }


@dataclass(frozen=True)
class TraceScope:
    ctx: CallContext
    sink: Any | None
    deadline: float | None  # Event-loop time at which the command is cancelled.


_collected: ContextVar[list[TraceEvent] | None] = ContextVar("collected_events", default=None)
_scope: ContextVar[TraceScope | None] = ContextVar("trace_scope", default=None)
_parent: ContextVar[str | None] = ContextVar("trace_parent", default=None)


@contextmanager
def collect_events():
    """The events of the work done inside, in the order they ended. An outer collection gets them too."""
    outer, events = _collected.get(), []
    token = _collected.set(events)
    try:
        yield events
    finally:
        _collected.reset(token)
        if outer is not None:
            outer.extend(events)


@contextmanager
def trace_scope(ctx: CallContext, sink: Any | None, *, deadline: float | None = None):
    """Show ``sink`` every span opened inside, also in tasks started there."""
    token = _scope.set(TraceScope(ctx, sink, deadline))
    try:
        yield
    finally:
        _scope.reset(token)


def _collect(event: TraceEvent) -> None:
    if (events := _collected.get()) is not None:
        events.append(event)


def record_event(kind: TraceKind, name: str, *, error: str | None = None, **details) -> None:
    """Note something that has no duration of its own."""
    _collect(TraceEvent(kind, name, "error" if error else "ok", error, details, parent_id=_parent.get()))


def record_error(name: str, exc: Exception) -> None:
    """Something optional failed and the work goes on without it."""
    record_event("error", name, error=exc.code if isinstance(exc, CoreError) else type(exc).__name__)


async def _show(event: TraceEvent) -> None:
    """Give the sink one end of a span; sink failures and stalls are swallowed, cancellation is not."""
    scope = _scope.get()
    if scope is None or scope.sink is None:
        return
    ctx = scope.ctx
    with suppress(Exception):
        async with asyncio.timeout(EMIT_TIMEOUT_SECONDS):
            await scope.sink.emit(SpanEvent(
                **vars(event) | {"details": dict(event.details)}, user_id=ctx.owner_id, session_id=ctx.session_id,
                run_id=ctx.run_id, operation_id=ctx.operation_id, turn_id=ctx.turn_id))


def _classify(exc: Exception) -> tuple[TraceStatus, str]:
    if isinstance(exc, CoreError):
        timed_out = exc.code in TIMEOUT_CODES or isinstance(exc.__cause__, TimeoutError)
        return ("timeout" if timed_out else "error"), (exc.code if _CODE.match(exc.code) else "ERROR")
    if isinstance(exc, TimeoutError):
        return "timeout", "TIMEOUT"
    # Gemini errors carry the HTTP status in ``code`` rather than ``status_code``, and LangChain wraps them in its own.
    cause: BaseException | None = exc
    while cause is not None:
        status_code = getattr(cause, "status_code", None) or getattr(cause, "code", None)
        if isinstance(status_code, int) and 100 <= status_code <= 599:
            return "error", f"HTTP_{status_code}"
        cause = cause.__cause__
    if isinstance(exc, ConnectionError):
        return "error", "CONNECTION_ERROR"
    return "error", "INTERNAL_ERROR"


@asynccontextmanager
async def span(kind: TraceKind, name: str, **details):
    """Measure one real operation and give the caller its event, to add tokens and details to.

    The status follows how the block exits: a normal return is ok, unless the caller set ``error`` for an operation
    that reports its failure as a result; a cancellation at the deadline is a timeout. Exceptions go on unchanged.
    """
    event = TraceEvent(kind, name, "running", details=details, span_id=uuid4().hex[:16], parent_id=_parent.get())
    started = time.monotonic()
    await _show(event)
    token = _parent.set(event.span_id)
    try:
        yield event
        event.status = "ok" if event.error is None else "timeout" if event.error in TIMEOUT_CODES else "error"
    except asyncio.CancelledError:
        scope = _scope.get()
        past_deadline = scope is not None and scope.deadline is not None \
            and asyncio.get_running_loop().time() >= scope.deadline - 0.05
        event.status = "timeout" if past_deadline else "cancelled"
        raise
    except Exception as exc:
        event.status, event.error = _classify(exc)
        raise
    finally:
        _parent.reset(token)
        event.duration_ms = (time.monotonic() - started) * 1000
        _collect(event)
        await _show(event)
