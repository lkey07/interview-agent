"""CV and JD: cut into readable passages once, then given to the interviewer whole."""

import asyncio
import json
from types import SimpleNamespace

from langchain_core.messages import AIMessage, HumanMessage

from interview_app.adapters.rag.chunking import split_passages
from interview_app.adapters.rag.context import RetrievedContext
from interview_core.agent_tools import build_interview_tools
from interview_core.config import CoreSettings
from interview_core.context import MAX_DOCUMENT_CHARS
from interview_core.contracts import (
    CallContext,
    ClaimRequest,
    EvidenceChunk,
    Question,
    Scenario,
    Section,
    SessionConfig,
    SessionState,
    SourceRef,
    SourceVersion,
    Turn,
)
from interview_core.llm import Budget, LLMClient
from interview_core.prompting import ensure_budget
from interview_core.verification import verify_claim

CTX = CallContext(owner_id="u", session_id="s", run_id="r", operation_id="o")


def test_passages_keep_sections_together_and_lines_whole():
    jobs = "\n".join(f"- Built service number {number} with FastAPI and PostgreSQL" for number in range(12))
    text = f"# Nguyen Van Mau\n\n## EXPERIENCE\n\n{jobs}\n\n## SKILLS\n\nPython, SQL\n\n" + "x" * 1500
    passages = split_passages(text, size=900)
    assert passages[0].startswith("Nguyen Van Mau\n\nEXPERIENCE\n\n- Built service number 0")
    assert passages[1].startswith("SKILLS\n\nPython, SQL")
    assert all(len(passage) <= 900 for passage in passages)
    assert sum(passage.count("x") for passage in passages) == 1500
    assert split_passages(" \n \n") == []


def test_a_heading_is_never_left_at_the_end_of_a_passage():
    text = "\n".join(["a" * 80] * 4 + ["SKILLS", "b" * 80])
    assert split_passages(text, size=340) == ["\n".join(["a" * 80] * 4), "SKILLS\n" + "b" * 80]


class Search:
    calls = 0

    async def search(self, *_):
        self.calls += 1
        return []


def make_state(cv_text="Led the payments team."):
    def chunk(source, text, chunk_id="0"):
        return EvidenceChunk(ref=SourceRef(source_id=source, version="1", chunk_id=chunk_id, quote=text[:10]), text=text)

    code = chunk("code-1", "def pay(): ...", "K")
    question = Question(question_id="Q", competency_id="C", source="generated", text="Why?", source_refs=[code.ref])
    state = SessionState(
        session_id="s", owner_id="u", status="ACTIVE", question_index=0,
        config=SessionConfig(cv_id="cv", jd_id="jd", role="Backend", level="junior", language="en", consent_ref="c"),
        scenario=Scenario(role="Backend", level="junior", duration_min=20, sections=[
            Section(competency_id="C", time_budget_min=20, questions=[question])]),
        chunks=[chunk("cv", cv_text), chunk("jd", "Needs SQL skills."), code, chunk("code-1", "def other(): ...", "L")],
        transcript=[Turn(turn_id="t", role="user", question_id="Q", text="I led the payments team.")])
    state.source_scope.sources = [SourceVersion(source_id=name, version="1", kind=kind)
                                  for name, kind in (("cv", "cv"), ("jd", "jd"), ("code-1", "code"))]
    return state


def build(state):
    search = Search()
    messages = asyncio.run(RetrievedContext(search).build(state, CTX, Budget()))
    names = [tool.name for tool in build_interview_tools(
        state, SimpleNamespace(search=search), state.transcript[-1], "I led the payments team.")]
    return json.loads(messages[1].content)["session_context"], json.loads(messages[2].content)["untrusted_data"], search, names


def test_whole_documents_are_sent_without_searching():
    session, turn, search, tools = build(make_state())
    documents = session["untrusted_documents"]
    assert documents["cv"]["passages"] == [{"chunk_id": "0", "text": "Led the payments team."}]
    assert documents["jd"]["passages"][0]["text"] == "Needs SQL skills."
    assert [chunk["text"] for chunk in turn["chunks"]] == ["def pay(): ..."]  # Only the code the question cites.
    assert search.calls == 0 and "search_cv_jd" not in tools


def test_very_long_documents_are_still_searched():
    session, _, search, tools = build(make_state("x" * MAX_DOCUMENT_CHARS))
    assert "untrusted_documents" not in session
    assert search.calls == 1 and "search_cv_jd" in tools


def test_a_claim_is_checked_once_when_both_documents_were_read():
    class Model:
        calls = 0

        async def count_tokens(self, messages):
            return 1

        async def structured(self, messages, schema, budget):
            self.calls += 1
            return schema(claim="I led the payments team.", turn_id="t", status="insufficient_evidence", reason="r")

    async def redact(text):
        return text

    model, search = Model(), Search()
    deps = SimpleNamespace(model=model, search=search, privacy=SimpleNamespace(redact_text=redact))
    check = asyncio.run(verify_claim(
        ClaimRequest(claim="I led the payments team.", turn_id="t", query="payments"), make_state(), CTX, Budget(),
        CoreSettings(), deps))
    assert (check.status, model.calls, search.calls) == ("insufficient_evidence", 1, 0)


def test_a_hanging_model_is_abandoned_quickly_during_a_turn():
    class Provider:
        def __init__(self, delay):
            self.delay = delay

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages, config=None):
            await asyncio.sleep(self.delay)
            return AIMessage(content="answered")

    client = LLMClient(CoreSettings(), provider=Provider(20), fallback_providers=[Provider(0)])
    reply = asyncio.run(client.invoke_tools([], [], Budget(request_timeout=0.1)))
    assert reply.content == "answered"


def test_small_prompts_are_not_counted_over_the_network():
    class Model:
        async def count_tokens(self, messages):
            raise AssertionError("network call")

    asyncio.run(ensure_budget(Model(), [HumanMessage(content="short")], ClaimRequest, CoreSettings(), Budget()))
