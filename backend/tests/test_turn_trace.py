"""Turn trace: events are emitted per real operation, readable by cursor while the turn
runs, scoped to one turn/session/owner, and never carry prompts, answers or raw errors."""

import asyncio
import json
import sys
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
from langchain_core.messages import AIMessage
from sqlalchemy import create_engine, text

BACKEND_SRC = Path(__file__).resolve().parent.parent / "src"
if str(BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(BACKEND_SRC))

from interview_app.adapters.identity.local import LocalClock, LocalIdentity
from interview_app.adapters.storage.trace import SqlTraceStore
from interview_app.features.auth.service import (
    AuthService,
    InMemoryAuthStore,
    hash_password,
)
from interview_app.main import create_application
from interview_app.utils.trace_log import LoggingTraceSink
from interview_core import telemetry
from interview_core.answer_check import AnswerCheck
from interview_core.config import CoreSettings
from interview_core.context import FullHistoryContext
from interview_core.contracts import (
    CallContext,
    ClaimProbe,
    CommandResult,
    Question,
    Scenario,
    Section,
    SessionConfig,
    SessionState,
    Turn,
    TurnDecision,
)
from interview_core.errors import CoreError
from interview_core.llm import Budget, LLMClient, external
from interview_core.telemetry import (
    MemoryTraceSink,
    SpanEvent,
    sanitize_event,
    set_active_sink,
    span,
    start_event_collection,
    stop_event_collection,
    trace_scope,
    trace_tool,
)

ANSWER = "SECRET-ANSWER-12345 em dùng PostgreSQL"
QUESTIONS = ("Q-01", "Q-02", "Q-03", "Q-04")


class FakeModel:
    async def structured(self, messages, schema, budget):
        if schema is ClaimProbe:
            return ClaimProbe(request=None)
        return TurnDecision(action="next_question", reason="Continue", utterance="Câu tiếp?",
                            question_id="Q-02", competency_id="backend")

    async def count_tokens(self, messages):
        return 10


class GateContext:
    """A dependency whose speed the test controls."""

    def __init__(self, behaviour="gate"):
        self.behaviour = behaviour
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.calls = 0

    async def build(self, state, ctx, budget, *, include_chunks=True):
        self.calls += 1
        self.entered.set()
        if self.behaviour == "gate":
            await self.release.wait()
        elif self.behaviour == "hang":
            await asyncio.sleep(30)
        elif self.behaviour == "fail_once" and self.calls == 1:
            raise CoreError("DEPENDENCY_UNAVAILABLE", status=503, retryable=True)
        elif self.behaviour == "leak":
            raise RuntimeError("SECRET-PROVIDER-ERROR api_key=sk-123")
        return await FullHistoryContext().build(state, ctx, budget, include_chunks=include_chunks)


@dataclass
class MemoryOperation:
    state: SessionState | None
    base_revision: int
    operation_id: str
    cached_result: CommandResult | None = None
    pending: tuple | None = None

    async def commit(self, state, result):
        self.pending = (state.model_copy(deep=True), result)


class MemorySessionStore:
    def __init__(self):
        self.sessions, self.receipts = {}, {}
        self.lock = asyncio.Lock()

    async def get_owned(self, session_id, owner_id):
        state = self.sessions.get(session_id)
        if state is None or state.owner_id != owner_id:
            raise CoreError("SESSION_NOT_FOUND", status=404)
        return state.model_copy(deep=True)

    @asynccontextmanager
    async def operation(self, owner_id, session_id, action, key, fingerprint, expected_revision):
        async with self.lock:
            receipt_key = (owner_id, session_id or "", action, key)
            receipt = self.receipts.get(receipt_key)
            if receipt is not None:
                if receipt[0] != fingerprint:
                    raise CoreError("IDEMPOTENCY_CONFLICT", status=409)
                yield MemoryOperation(None, 0, str(uuid4()), cached_result=receipt[1])
                return
            state = await self.get_owned(session_id, owner_id) if session_id else None
            revision = state.revision if state else 0
            if expected_revision is not None and revision != expected_revision:
                raise CoreError("REVISION_CONFLICT", status=409)
            op = MemoryOperation(state, revision, str(uuid4()))
            yield op
            # Like the real store, nothing is kept when the block raises.
            if op.pending:
                saved, result = op.pending
                self.sessions[saved.session_id] = saved
                self.receipts[receipt_key] = (fingerprint, result)

    def delete_owner(self, owner_id):
        self.sessions = {k: v for k, v in self.sessions.items() if v.owner_id != owner_id}


class Harness:
    def __init__(self, tmp_path, *, context=None, trace="sql", settings=None, raise_app_exceptions=True,
                 model=None, store=None, **app_options):
        set_active_sink(None)
        self.identity = LocalIdentity()
        self.store = store or MemorySessionStore()
        self.engine = create_engine(f"sqlite:///{tmp_path / 'trace.sqlite3'}")
        self.trace = SqlTraceStore(self.engine) if trace == "sql" else trace
        self.usage = MemoryTraceSink()  # dev's usage/observability channel
        self.app = create_application(
            store=self.store, identity=self.identity, model=model or FakeModel(), context=context,
            trace=self.usage, turn_trace=self.trace,
            settings=settings or CoreSettings(mode="demo", timeout=20), **app_options,
        )
        self.transport = httpx.ASGITransport(app=self.app, raise_app_exceptions=raise_app_exceptions)

    def client(self):
        return httpx.AsyncClient(transport=self.transport, base_url="http://test")

    async def new_owner(self, client):
        issued = (await client.post("/api/v1/consent", json={"accepted": True})).json()
        principal = await self.identity.resolve(issued["token"])
        return {"Authorization": f"Bearer {issued['token']}"}, principal.owner_id, issued["consent_ref"]

    async def seed(self, owner_id, consent_ref, sid):
        questions = [Question(question_id=q, competency_id="backend", text=f"Câu {q}?", source="manual")
                     for q in QUESTIONS]
        state = SessionState(
            session_id=sid, owner_id=owner_id, status="ACTIVE", question_index=0,
            config=SessionConfig(role="Backend Engineer", level="junior", language="vi", duration_min=30,
                                 question_count=4, cv_id="cv-1", jd_id="jd-1", consent_ref=consent_ref),
            scenario=Scenario(role="Backend Engineer", level="junior", duration_min=30,
                              sections=[Section(competency_id="backend", time_budget_min=30, questions=questions)]),
            transcript=[Turn(turn_id="t-0", role="assistant", question_id="Q-01", text="Câu Q-01?")],
        )
        async with self.store.operation(owner_id, None, "seed", f"seed-{sid}", "fp", None) as op:
            await op.commit(state, CommandResult(body={}))

    @staticmethod
    def post_turn(client, auth, sid, turn_id, *, key=None, question="Q-01", revision=0, answer=ANSWER):
        return client.post(
            f"/core/v1/sessions/{sid}/turns",
            headers={**auth, "Idempotency-Key": key or f"key-{turn_id}"},
            json={"answer": answer, "client_turn_id": turn_id, "answer_to_question_id": question,
                  "expected_revision": revision},
        )

    @staticmethod
    async def read(client, auth, sid, turn_id, **params):
        response = await client.get(f"/core/v1/sessions/{sid}/traces", headers=auth,
                                    params={"turn_id": turn_id, **params})
        return response


def run(coro):
    return asyncio.run(coro)


def folded(events):
    """Latest event per span: what the UI shows."""
    spans = {}
    for event in events:
        spans[event["span_id"]] = event
    return list(spans.values())


def test_step_name_is_readable_before_post_returns_and_trace_reopens_after(tmp_path):
    gate = GateContext("gate")
    h = Harness(tmp_path, context=gate)

    async def scenario():
        async with h.client() as client:
            auth, owner, consent = await h.new_owner(client)
            await h.seed(owner, consent, "s-1")
            post = asyncio.create_task(h.post_turn(client, auth, "s-1", "turn-1"))
            await asyncio.wait_for(gate.entered.wait(), 5)

            mid = (await h.read(client, auth, "s-1", "turn-1")).json()
            assert not post.done(), "POST must still be waiting on the slow dependency"
            running = {e["name"] for e in folded(mid["events"]) if e["status"] == "running"}
            assert "retrieve_context" in running
            retrieve = next(e for e in mid["events"] if e["name"] == "retrieve_context")
            assert retrieve["type"] == "tool"
            assert next(e for e in mid["events"] if e["name"] == "guard" and e["status"] == "ok")

            gate.release.set()
            response = await post
            assert response.status_code == 200
            assert response.json()["revision"] == 1 and response.json()["utterance"]  # POST contract unchanged

            rest = (await h.read(client, auth, "s-1", "turn-1", after=mid["next_cursor"])).json()
            assert rest["events"], "events after the cursor are returned"
            assert all(e["seq"] > mid["next_cursor"] for e in rest["events"])
            full = folded((await h.read(client, auth, "s-1", "turn-1")).json()["events"])
            assert {e["status"] for e in full} == {"ok"}, "every span ended"
            names = [e["name"] for e in full]
            assert names[0] == "answer"
            for step in ("guard", "compact_context", "retrieve_context", "agent_reason", "fallback_decide", "finalize"):
                assert step in names
            assert {e["type"] for e in full} <= {"tool", "model", "workflow"}
            assert all(e["duration_ms"] >= 0 for e in full)
            tail = (await h.read(client, auth, "s-1", "turn-1", after=rest["next_cursor"])).json()
            assert tail["events"] == [] and tail["next_cursor"] == rest["next_cursor"]
    run(scenario())


def test_events_carry_only_whitelisted_metadata(tmp_path):
    gate = GateContext("leak")
    h = Harness(tmp_path, context=gate, raise_app_exceptions=False)

    async def scenario():
        async with h.client() as client:
            auth, owner, consent = await h.new_owner(client)
            await h.seed(owner, consent, "s-1")
            failed = await h.post_turn(client, auth, "s-1", "turn-1")
            assert failed.status_code == 500
            body = (await h.read(client, auth, "s-1", "turn-1")).text
            events = json.loads(body)["events"]
            by_name = {e["name"]: e for e in folded(events)}
            assert by_name["retrieve_context"]["status"] == "error"
            assert by_name["retrieve_context"]["error_code"] == "INTERNAL_ERROR"
            assert by_name["answer"]["status"] == "error"
            with h.engine.connect() as db:
                dump = json.dumps([list(row) for row in db.execute(text("SELECT * FROM interview_trace_events"))])
            for leaked in ("SECRET-PROVIDER-ERROR", "sk-123", "SECRET-ANSWER", "PostgreSQL"):
                assert leaked not in body and leaked not in dump
            columns = {row[1] for row in h.engine.connect().execute(text("PRAGMA table_info(interview_trace_events)"))}
            assert not columns & {"prompt", "answer", "details", "error", "input", "output"}
    run(scenario())


def test_sanitize_drops_free_text_and_unknown_fields():
    event = SpanEvent(
        session_id="s", user_id="o", turn_id="t", operation_id="op", span_id="x", kind="model_call",
        name="CV: Nguyễn Văn A, SECRET prompt", status="error", duration_ms=12.34,
        details={"attempt": 2, "prompt": "SECRET", "answer": "SECRET"}, error="boom: api_key=sk-1",
    )
    row = sanitize_event(event)
    assert row["name"] == "unknown" and row["error_code"] == "UNKNOWN_ERROR" and row["attempt"] == 2
    assert row["type"] == "model" and "SECRET" not in json.dumps(row)
    assert set(row) == {"session_id", "owner_id", "turn_id", "operation_id", "run_id", "span_id", "parent_id",
                        "name", "type", "status", "duration_ms", "attempt", "error_code", "timestamp"}


def test_timeout_marks_open_steps_as_timeout(tmp_path):
    gate = GateContext("hang")
    h = Harness(tmp_path, context=gate, settings=CoreSettings(mode="demo", timeout=1))

    async def scenario():
        async with h.client() as client:
            auth, owner, consent = await h.new_owner(client)
            await h.seed(owner, consent, "s-1")
            response = await h.post_turn(client, auth, "s-1", "turn-1")
            assert response.status_code == 503 and response.json()["code"] == "DEPENDENCY_TIMEOUT"
            steps = {e["name"]: e for e in folded((await h.read(client, auth, "s-1", "turn-1")).json()["events"])}
            assert steps["retrieve_context"]["status"] == "timeout"
            assert steps["compact_context"]["status"] == "timeout"
            assert steps["answer"]["status"] == "timeout"
            assert steps["answer"]["error_code"] == "DEPENDENCY_TIMEOUT"
            assert steps["guard"]["status"] == "ok"
            assert "running" not in {e["status"] for e in steps.values()}
    run(scenario())


def test_idempotent_replay_adds_no_events_and_retry_after_failure_is_a_new_attempt(tmp_path):
    gate = GateContext("fail_once")
    h = Harness(tmp_path, context=gate)

    async def scenario():
        async with h.client() as client:
            auth, owner, consent = await h.new_owner(client)
            await h.seed(owner, consent, "s-1")

            first = await h.post_turn(client, auth, "s-1", "turn-1", key="same-key")
            assert first.status_code == 503
            retry = await h.post_turn(client, auth, "s-1", "turn-1", key="same-key")
            assert retry.status_code == 200
            events = (await h.read(client, auth, "s-1", "turn-1")).json()["events"]
            operations = list(dict.fromkeys(e["operation_id"] for e in events))
            assert len(operations) == 2, "a re-executed turn is a separate attempt"
            first_try = {e["name"]: e for e in folded([e for e in events if e["operation_id"] == operations[0]])}
            second_try = {e["name"]: e for e in folded([e for e in events if e["operation_id"] == operations[1]])}
            assert first_try["retrieve_context"]["status"] == "error"
            assert first_try["retrieve_context"]["error_code"] == "DEPENDENCY_UNAVAILABLE"
            assert first_try["answer"]["status"] == "error"
            assert second_try["answer"]["status"] == "ok" and second_try["retrieve_context"]["status"] == "ok"

            replay = await h.post_turn(client, auth, "s-1", "turn-1", key="same-key")
            assert replay.status_code == 200 and replay.json() == retry.json()
            after = (await h.read(client, auth, "s-1", "turn-1")).json()["events"]
            assert after == events, "a replayed receipt runs no work and emits nothing"
            assert gate.calls == 2
    run(scenario())


def test_trace_is_scoped_to_turn_session_and_owner(tmp_path):
    h = Harness(tmp_path, context=FullHistoryContext())

    async def scenario():
        async with h.client() as client:
            auth, owner, consent = await h.new_owner(client)
            other_auth, _, _ = await h.new_owner(client)
            await h.seed(owner, consent, "s-1")
            await h.seed(owner, consent, "s-2")
            assert (await h.post_turn(client, auth, "s-1", "turn-a")).status_code == 200
            # Same session, second tab: a different turn with its own id.
            assert (await h.post_turn(client, auth, "s-1", "turn-b", question="Q-02", revision=1)).status_code == 200
            # A different session may reuse a client turn id.
            assert (await h.post_turn(client, auth, "s-2", "turn-a")).status_code == 200

            owned = await h.read(client, auth, "s-1", "turn-a")
            assert owned.headers["cache-control"] == "private, no-store"
            a = owned.json()["events"]
            b = (await h.read(client, auth, "s-1", "turn-b")).json()["events"]
            other_session = (await h.read(client, auth, "s-2", "turn-a")).json()["events"]
            assert a and b and other_session
            assert {e["operation_id"] for e in a}.isdisjoint({e["operation_id"] for e in b})
            assert {e["operation_id"] for e in a}.isdisjoint({e["operation_id"] for e in other_session})
            assert (await h.read(client, auth, "s-2", "turn-b")).json()["events"] == []
            assert (await h.read(client, auth, "s-1", "no-such-turn")).json()["events"] == []

            denied = await h.read(client, other_auth, "s-1", "turn-a")
            assert denied.status_code == 404 and denied.json()["code"] == "SESSION_NOT_FOUND"
            assert (await h.read(client, auth, "missing", "turn-a")).status_code == 404
            assert (await client.get("/core/v1/sessions/s-1/traces", params={"turn_id": "turn-a"})).status_code == 401
            assert (await h.read(client, auth, "s-1", "turn-a", after=-1)).status_code == 422
            assert (await h.read(client, auth, "s-1", "turn-a", limit=0)).status_code == 422
            # Even a direct store read cannot cross owners.
            assert await h.trace.read("someone-else", "s-1", "turn-a", 0, 50) == []
    run(scenario())


def test_cursor_pages_with_limit(tmp_path):
    h = Harness(tmp_path, context=FullHistoryContext())

    async def scenario():
        async with h.client() as client:
            auth, owner, consent = await h.new_owner(client)
            await h.seed(owner, consent, "s-1")
            await h.post_turn(client, auth, "s-1", "turn-1")
            seen, cursor = [], 0
            while True:
                page = (await h.read(client, auth, "s-1", "turn-1", after=cursor, limit=3)).json()
                seen += page["events"]
                cursor = page["next_cursor"]
                if not page["has_more"]:
                    break
            everything = (await h.read(client, auth, "s-1", "turn-1")).json()["events"]
            assert [e["seq"] for e in seen] == [e["seq"] for e in everything]
            assert len(seen) > 3
    run(scenario())


def test_telemetry_failures_never_break_the_turn(tmp_path, monkeypatch):
    class Broken:
        async def emit(self, event):
            raise OSError("disk full")

    class Hanging:
        async def emit(self, event):
            await asyncio.sleep(30)

    monkeypatch.setattr(telemetry, "EMIT_TIMEOUT_SECONDS", 0.05)

    async def scenario():
        for sink in (Broken(), Hanging()):
            h = Harness(tmp_path, context=FullHistoryContext(), trace=sink)
            async with h.client() as client:
                auth, owner, consent = await h.new_owner(client)
                sid = f"s-{type(sink).__name__}"
                await h.seed(owner, consent, sid)
                response = await h.post_turn(client, auth, sid, "turn-1")
                assert response.status_code == 200
                # No reader on this sink: an empty trace, not an error.
                read = await h.read(client, auth, sid, "turn-1")
                assert read.status_code == 200 and read.json()["events"] == []
    run(scenario())


def test_unreadable_trace_store_is_an_empty_trace(tmp_path):
    class Unreadable:
        async def emit(self, event):
            pass

        async def read(self, *args):
            raise OSError("db down")

    h = Harness(tmp_path, context=FullHistoryContext(), trace=Unreadable())

    async def scenario():
        async with h.client() as client:
            auth, owner, consent = await h.new_owner(client)
            await h.seed(owner, consent, "s-1")
            read = await h.read(client, auth, "s-1", "turn-1")
            assert read.status_code == 200 and read.json() == {"events": [], "next_cursor": 0, "has_more": False}
    run(scenario())


def test_cancellation_is_recorded_and_propagates():
    sink = MemoryTraceSink()

    async def scenario():
        async def work():
            async with span("tool_call", "search_profile", sink=sink):
                await asyncio.sleep(10)

        task = asyncio.create_task(work())
        await asyncio.sleep(0.05)
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        assert task.cancelled()
    run(scenario())
    assert [e.status for e in sink.events] == ["running", "cancelled"]
    assert sink.events[0].span_id == sink.events[1].span_id


def test_dependency_timeout_via_budget_is_a_timeout():
    sink = MemoryTraceSink()

    async def scenario():
        with suppress(CoreError):
            async with span("tool_call", "search_profile", sink=sink):
                await external(asyncio.sleep(5), Budget(timeout=0.05))
    run(scenario())
    assert [e.status for e in sink.events] == ["running", "timeout"]
    assert sink.events[1].error == "DEPENDENCY_UNAVAILABLE"


def test_model_retries_are_separate_attempts_of_the_same_operation():
    class Runnable:
        def __init__(self):
            self.outcomes = [TimeoutError(), {
                "raw": SimpleNamespace(usage_metadata={"input_tokens": 3, "output_tokens": 2}),
                "parsed": ClaimProbe(request=None), "parsing_error": None,
            }]

        async def ainvoke(self, messages, config=None):
            outcome = self.outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

    class Provider:
        def with_structured_output(self, **kwargs):
            return Runnable()

    sink = MemoryTraceSink()
    ctx = CallContext(owner_id="o", session_id="s", run_id="r", operation_id="op-1", turn_id="t-1")

    async def scenario():
        client = LLMClient(provider=Provider(), retry_delay=0)
        with trace_scope(ctx, sink):
            async with span("step", "decide"):
                return await client.structured([], ClaimProbe, Budget())
    assert run(scenario()).request is None

    models = [e for e in sink.events if e.kind == "model_call"]
    assert [(e.status, e.details["attempt"]) for e in models] == [
        ("running", 1), ("timeout", 1), ("running", 2), ("ok", 2)]
    assert models[0].span_id == models[1].span_id != models[2].span_id == models[3].span_id
    assert {e.operation_id for e in sink.events} == {"op-1"} and {e.turn_id for e in sink.events} == {"t-1"}
    assert {e.name for e in models} == {"ClaimProbe"}
    assert models[3].input_tokens == 3 and models[0].parent_id == sink.events[0].span_id


# --- On top of latest dev: agent loop, two channels, signed-in users, account deletion -----

DECISION = {"action": "next_question", "reason": "Continue", "utterance": "Câu tiếp?",
            "question_id": "Q-02", "competency_id": "backend"}


class AgentProvider:
    """Provider behind the real LLMClient: one round of tools, then the decision."""

    def __init__(self):
        self.rounds = [
            [("read_candidate_memory", {}), ("SECRET-TOOL-name", {}), ("search_cv_jd", {})],
            [("submit_decision", DECISION)],
        ]

    def bind_tools(self, tools):
        provider = self

        class Runnable:
            async def ainvoke(self, messages, config=None):
                calls = provider.rounds.pop(0)
                return AIMessage(
                    content="",
                    tool_calls=[{"name": name, "args": args, "id": f"call-{i}"}
                                for i, (name, args) in enumerate(calls)],
                    usage_metadata={"input_tokens": 7, "output_tokens": 3, "total_tokens": 10},
                )

        return Runnable()

    def with_structured_output(self, *, schema, **kwargs):
        assert schema is AnswerCheck, "the agent loop must not need the structured fallback here"

        class Runnable:
            async def ainvoke(self, messages, config=None):
                usage = {"input_tokens": 7, "output_tokens": 3, "total_tokens": 10}
                return {"raw": SimpleNamespace(usage_metadata=usage), "parsed": AnswerCheck(claims=[]),
                        "parsing_error": None}

        return Runnable()


def agent_turn(tmp_path, **options):
    h = Harness(tmp_path, context=FullHistoryContext(), model=LLMClient(provider=AgentProvider()), **options)
    # As in runtime.py, the usage channel is also the process-wide active sink.
    set_active_sink(h.usage)

    async def scenario():
        async with h.client() as client:
            auth, owner, consent = await h.new_owner(client)
            await h.seed(owner, consent, "s-1")
            response = await h.post_turn(client, auth, "s-1", "turn-1")
            assert response.status_code == 200, response.text
            read = await h.read(client, auth, "s-1", "turn-1")
            return read.text, await h.store.get_owned("s-1", owner)

    try:
        body, state = run(scenario())
    finally:
        set_active_sink(None)
    return h, json.loads(body)["events"], body, state


def test_agent_loop_steps_tools_and_model_calls_are_traced(tmp_path):
    _h, events, body, _ = agent_turn(tmp_path)
    spans = folded(events)
    by_name = {e["name"]: e for e in spans}
    for step in ("answer", "guard", "compact_context", "retrieve_context", "agent_reason",
                 "agent_tools", "finalize"):
        assert by_name[step]["status"] == "ok", step
    models = [e for e in spans if e["type"] == "model"]
    assert sorted((e["name"], e["status"]) for e in models) == [("AnswerCheck", "ok"), *[("agent_model", "ok")] * 2]
    assert by_name["read_candidate_memory"]["status"] == "ok"
    # A name invented by the model is never shown, and a tool that reports its failure as a
    # result (without raising) is still a failed step.
    assert (by_name["unknown_tool"]["status"], by_name["unknown_tool"]["error_code"]) == ("error", "UNKNOWN_TOOL")
    assert (by_name["search_cv_jd"]["status"], by_name["search_cv_jd"]["error_code"]) == ("error", "INVALID_TOOL_ARGS")
    for name in ("read_candidate_memory", "unknown_tool", "search_cv_jd"):
        assert by_name[name]["type"] == "tool" and by_name[name]["parent_id"] == by_name["agent_tools"]["span_id"]
    assert "SECRET" not in body
    assert "running" not in {e["status"] for e in spans}


def test_span_events_stay_out_of_usage_accounting(tmp_path):
    (tmp_path / "with").mkdir()
    (tmp_path / "without").mkdir()
    h, events, _, state = agent_turn(tmp_path / "with")
    plain, _, _, untraced = agent_turn(tmp_path / "without", trace=None)

    assert events and not any(isinstance(e, SpanEvent) for e in h.usage.events)
    assert {e.status for e in h.usage.events} <= {"ok", "error"}
    assert sum(e.kind == "model_call" for e in h.usage.events) == 3
    assert (state.api_call_count, state.total_input_tokens, state.total_output_tokens) == (3, 21, 9)
    assert (untraced.api_call_count, untraced.total_input_tokens, untraced.total_output_tokens) == (3, 21, 9)
    # Sorted: the answer check runs next to the agent, so either may be logged first.
    logged = lambda s: sorted((log.kind, log.name, log.status) for log in s.api_logs)
    assert logged(state) == logged(untraced)
    assert sorted((e.kind, e.name) for e in h.usage.events) == sorted((e.kind, e.name) for e in plain.usage.events)


def test_trace_tool_reports_once_on_each_channel_and_span_ignores_the_active_sink():
    turn, usage, active = MemoryTraceSink(), MemoryTraceSink(), MemoryTraceSink()
    ctx = CallContext(owner_id="o", session_id="s", run_id="r", operation_id="op", turn_id="t")

    async def scenario():
        collected, token = start_event_collection()
        try:
            with trace_scope(ctx, turn):
                async with trace_tool("search_profile_evidence", session_id="s", run_id="r", sink=usage):
                    pass
        finally:
            stop_event_collection(token)
        set_active_sink(active)
        try:
            async with span("step", "outside_any_scope"):
                pass
        finally:
            set_active_sink(None)
        return collected

    collected = run(scenario())
    assert [(e.name, e.status, e.user_id) for e in turn.events] == [
        ("search_profile_evidence", "running", "o"), ("search_profile_evidence", "ok", "o")]
    for channel in (collected, usage.events):
        assert [(e.name, e.status) for e in channel] == [("search_profile_evidence", "ok")]
    assert active.events == []


def test_claim_check_retrieval_is_traced_on_the_fallback_path(tmp_path):
    class NoHits:
        async def search(self, ctx, scope, query, limit):
            return []

    h = Harness(tmp_path, context=FullHistoryContext(), search=NoHits())

    async def scenario():
        async with h.client() as client:
            auth, owner, consent = await h.new_owner(client)
            await h.seed(owner, consent, "s-1")
            response = await h.post_turn(client, auth, "s-1", "turn-1",
                                         answer="Em đã thiết kế và vận hành hệ thống PostgreSQL cho nhóm 5 người.")
            assert response.status_code == 200
            return folded((await h.read(client, auth, "s-1", "turn-1")).json()["events"])

    spans = {e["name"]: e for e in run(scenario())}
    assert spans["search_profile_evidence"]["type"] == "tool"
    assert spans["search_profile_evidence"]["parent_id"] == spans["fallback_decide"]["span_id"]


class NoMail:
    async def send_otp_email(self, *args, **kwargs):
        pass


def build_signed_in(tmp_path, monkeypatch, *, trace="sql"):
    monkeypatch.setenv("LOCAL_TOKEN_SECRET", "turn-trace-test-secret-0123456789")
    accounts, identity = InMemoryAuthStore(), LocalIdentity()
    auth = AuthService(accounts, identity, NoMail(), LocalClock())
    # require_auth makes create_application check every token against the account.
    h = Harness(tmp_path, context=FullHistoryContext(), trace=trace, require_auth=True, auth=auth)
    return h, accounts, identity


async def new_account(accounts, identity, email, *, verified=True, role="member"):
    user = await accounts.upsert_unverified_user(email, hash_password("password-123"), 1.0)
    user.role = role
    if verified:
        await accounts.mark_user_verified(user.id, 1.0)
        await accounts.record_consent(user.id, False, 1.0)
    token = identity.issue_for(user.id, token_version=user.token_version)
    return {"Authorization": f"Bearer {token['token']}"}, user.id, token["consent_ref"]


def test_signed_in_users_read_only_their_own_trace(tmp_path, monkeypatch):
    h, accounts, identity = build_signed_in(tmp_path, monkeypatch)

    async def scenario():
        async with h.client() as client:
            owner, owner_id, consent = await new_account(accounts, identity, "owner@example.test")
            other, _, _ = await new_account(accounts, identity, "other@example.test")
            admin, _, _ = await new_account(accounts, identity, "admin@example.test", role="admin")
            unverified, _, _ = await new_account(accounts, identity, "new@example.test", verified=False)
            await h.seed(owner_id, consent, "s-1")
            assert (await h.post_turn(client, owner, "s-1", "turn-1")).status_code == 200

            assert (await h.read(client, owner, "s-1", "turn-1")).json()["events"]
            for stranger in (other, admin):
                denied = await h.read(client, stranger, "s-1", "turn-1")
                assert denied.status_code == 404 and denied.json()["code"] == "SESSION_NOT_FOUND"
            forged = {"Authorization": owner["Authorization"] + "0"}
            for headers in ({}, forged, unverified):
                assert (await h.read(client, headers, "s-1", "turn-1")).status_code == 401
            # A password change bumps token_version: the old token must stop working.
            await accounts.update_password(owner_id, hash_password("password-456"), 2.0)
            assert (await h.read(client, owner, "s-1", "turn-1")).status_code == 401

    run(scenario())


def test_account_deletion_removes_that_owners_trace_rows(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'logged.sqlite3'}")
    sink = LoggingTraceSink(SqlTraceStore(engine))
    h, accounts, identity = build_signed_in(tmp_path, monkeypatch, trace=sink)

    def owners():
        with engine.connect() as db:
            return {row[0] for row in db.execute(text("SELECT owner_id FROM interview_trace_events"))}

    async def scenario():
        async with h.client() as client:
            first, first_id, first_consent = await new_account(accounts, identity, "first@example.test")
            second, second_id, second_consent = await new_account(accounts, identity, "second@example.test")
            await h.seed(first_id, first_consent, "s-1")
            await h.seed(second_id, second_consent, "s-2")
            assert (await h.post_turn(client, first, "s-1", "turn-1")).status_code == 200
            assert (await h.post_turn(client, second, "s-2", "turn-1")).status_code == 200
            assert owners() == {first_id, second_id}
            deleted = await client.request("DELETE", "/api/v1/auth/me", headers=first,
                                           json={"password": "password-123"})
            assert deleted.status_code == 200, deleted.text
            assert owners() == {second_id}
            assert any(e.user_id == second_id for e in h.usage.events)
            assert not any(e.user_id == first_id for e in h.usage.events)

    run(scenario())


def test_logging_sink_forwards_optional_capabilities_and_cleans_ids(tmp_path):
    from interview_app.utils import trace_log

    bare = LoggingTraceSink(None)
    assert not hasattr(bare, "read") and not hasattr(bare, "delete_owner")
    store = SqlTraceStore(create_engine(f"sqlite:///{tmp_path / 't.sqlite3'}"))
    wrapped = LoggingTraceSink(store)
    assert wrapped.read == store.read and wrapped.delete_owner == store.delete_owner
    assert not hasattr(wrapped, "engine")
    lines = []
    original = trace_log.logger.info
    trace_log.logger.info = lambda message, *args: lines.append(message % args)
    try:
        run(bare.emit(SpanEvent(session_id="s", turn_id="a\nFAKE", name="guard", status="running")))
    finally:
        trace_log.logger.info = original
    assert len(lines) == 1 and "\n" not in lines[0]


# --- PostgreSQL (skipped without TEST_DATABASE_URL) ----------------------------------------


def test_assert_owned_on_postgres(memory_store):
    config = SessionConfig(role="Backend Engineer", level="junior", cv_id="cv", jd_id="jd", consent_ref="c")
    state = SessionState(session_id="s-pg", owner_id="owner", config=config)

    async def scenario():
        async with memory_store.operation("owner", None, "seed", "k", "fp", None) as op:
            await op.commit(state, CommandResult(body={}))
        await memory_store.assert_owned("s-pg", "owner")
        for sid, who in (("s-pg", "someone-else"), ("missing", "owner")):
            try:
                await memory_store.assert_owned(sid, who)
            except CoreError as exc:
                assert (exc.code, exc.status) == ("SESSION_NOT_FOUND", 404)
            else:
                raise AssertionError("ownership was not enforced")

    run(scenario())


def test_trace_is_readable_mid_turn_with_postgres_storage(memory_store, tmp_path):
    gate = GateContext("gate")
    store = SqlTraceStore(memory_store.engine)
    h = Harness(tmp_path, context=gate, trace=store, store=memory_store)

    async def scenario():
        async with h.client() as client:
            auth, owner, consent = await h.new_owner(client)
            other, _, _ = await h.new_owner(client)
            await h.seed(owner, consent, "s-1")
            post = asyncio.create_task(h.post_turn(client, auth, "s-1", "turn-1"))
            await asyncio.wait_for(gate.entered.wait(), 10)
            # The session transaction is still open; the trace rows are already committed.
            mid = (await h.read(client, auth, "s-1", "turn-1")).json()
            assert not post.done()
            assert "retrieve_context" in {e["name"] for e in folded(mid["events"]) if e["status"] == "running"}
            assert (await h.read(client, other, "s-1", "turn-1")).status_code == 404
            gate.release.set()
            assert (await post).status_code == 200
            page = (await h.read(client, auth, "s-1", "turn-1", after=mid["next_cursor"], limit=2)).json()
            assert len(page["events"]) == 2 and page["has_more"]
            await store.delete_owner(owner)
            assert (await h.read(client, auth, "s-1", "turn-1")).json()["events"] == []

    run(scenario())
