"""CV and JD: stored as readable passages once, then given to the interviewer whole."""

import asyncio
import io
import json
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_postgres import PGVector
from sqlalchemy import text
from starlette.datastructures import UploadFile

from interview_app.adapters.rag.chunking import split_passages
from interview_app.adapters.rag.context import RetrievedContext
from interview_app.adapters.rag.ingesting import DocumentIntake
from interview_app.adapters.rag.local_test_embeddings import LocalTestEmbeddings
from interview_app.adapters.rag.sources import IngestedSourcePort
from interview_core.config import CoreSettings
from interview_core.context import MAX_DOCUMENT_CHARS, FullHistoryContext
from interview_core.contracts import (
    CallContext,
    EvidenceChunk,
    Question,
    Scenario,
    Section,
    SessionConfig,
    SessionState,
    SourceRef,
    SourceVersion,
    Turn,
    TurnDecision,
)
from interview_core.errors import CoreError
from interview_core.llm import Budget, LLMClient
from interview_core.prompting import ensure_budget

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


class Index:
    calls = 0

    def similarity_search(self, query, k, filter):
        self.calls += 1
        raise ConnectionError("rate limited")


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


def build(state, index):
    messages = asyncio.run(RetrievedContext(index).build(state, CTX, Budget()))
    return json.loads(messages[1].content)["session_context"], json.loads(messages[2].content)["untrusted_data"]


def test_whole_documents_are_sent_without_searching():
    index = Index()
    session, turn = build(make_state(), index)
    documents = session["untrusted_documents"]
    assert documents["cv"]["passages"] == [{"chunk_id": "0", "text": "Led the payments team."}]
    assert documents["jd"]["passages"][0]["text"] == "Needs SQL skills."
    assert [chunk["text"] for chunk in turn["chunks"]] == ["def pay(): ..."]  # Only the code the question cites.
    assert index.calls == 0


def test_when_the_search_fails_the_passages_of_the_preparation_serve():
    index = Index()
    session, turn = build(make_state("x" * MAX_DOCUMENT_CHARS), index)
    assert "untrusted_documents" not in session and index.calls == 1
    assert [chunk["ref"]["source_id"] for chunk in turn["chunks"]] == ["code-1", "cv", "jd", "code-1"]


@pytest.fixture
def documents(memory_store):
    """What the app wires together to take, keep and find documents, with embeddings that need no network."""
    vectors = PGVector(embeddings=LocalTestEmbeddings(), collection_name="documents", connection=memory_store.engine,
                       use_jsonb=True)
    links = []
    intake = DocumentIntake(vectors, SimpleNamespace(ingest_cv=lambda *args: links.append(args)))

    def upload(owner_id, cv, jd):
        def file(content):
            return UploadFile(io.BytesIO(content.encode()), filename="document.txt")

        async def form():
            return {"cv": file(cv), "jd": file(jd)}
        return asyncio.run(intake.ingest(SimpleNamespace(owner_id=owner_id), SimpleNamespace(form=form)))

    def stored():
        with memory_store.engine.connect() as db:
            return db.execute(text("SELECT count(*) FROM langchain_pg_embedding")).scalar()
    return SimpleNamespace(upload=upload, stored=stored, links=links, vectors=vectors,
                           source=IngestedSourcePort(memory_store.engine))


def test_an_upload_is_read_back_and_found_by_its_owner_only(documents):
    jobs = "\n".join(f"PROJECT {number}\nShop number {number} sells {'books ' * 170}" for number in range(24))
    ids = documents.upload("u", f"Nguyen Van An\nEmail: an@example.com\ngithub.com/an/shop\n{jobs}\nKAFKA\nTuned Kafka consumers.",
                           "Needs Kafka consumers.")
    assert documents.links == [("u", ids["cv_id"], "https://github.com/an/shop")]
    documents.upload("somebody else", "Tuned Kafka consumers.", "Kafka consumers")

    bundle = asyncio.run(documents.source.load_sources(CTX, ids["cv_id"], ids["jd_id"]))
    cv, jd = bundle.documents
    assert [chunk.text for chunk in jd.chunks] == ["Needs Kafka consumers."]
    assert cv.redacted_fields == ["email", "name"] and cv.chunks[0].text.startswith("[NAME]\nEmail: [EMAIL]")
    assert [f"PROJECT {number}\n" in cv.chunks[number].text for number in range(24)] == [True] * 24

    state = make_state()
    state.config = state.config.model_copy(update=ids)
    state.chunks = [chunk for document in bundle.documents for chunk in document.chunks]
    state.source_scope.sources = [document.source for document in bundle.documents]
    state.transcript[-1].text = "Kafka consumers"
    session, turn = build(state, documents.vectors)
    assert "untrusted_documents" not in session  # That would tell the interviewer that this is the whole CV.
    assert [chunk["text"] for chunk in turn["chunks"]][:2] == ["KAFKA\nTuned Kafka consumers.", "Needs Kafka consumers."]
    assert {chunk["ref"]["source_id"] for chunk in turn["chunks"]} == set(ids.values()) and len(turn["chunks"]) == 5

    with pytest.raises(CoreError, match="SOURCE_UNAVAILABLE"):
        asyncio.run(documents.source.load_sources(CTX.model_copy(update={"owner_id": "somebody else"}), *ids.values()))


def test_nothing_is_kept_of_an_upload_that_cannot_be_read(documents):
    with pytest.raises(CoreError, match="DOCUMENT_TEXT_UNAVAILABLE"):
        documents.upload("u", "Built APIs.", " \n ")
    assert documents.stored() == 0


def test_only_the_last_message_changes_from_turn_to_turn():
    """Providers cache a prompt by its start, so what stays the same has to come first."""
    state = make_state()
    first = asyncio.run(FullHistoryContext().build(state, CTX, Budget()))
    state.transcript.append(Turn(turn_id="t2", role="user", question_id="Q", text="It handled refunds too."))
    second = asyncio.run(FullHistoryContext().build(state, CTX, Budget()))
    assert [m.content for m in first[:-1]] == [m.content for m in second[:-1]]
    assert first[-1].content != second[-1].content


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

    asyncio.run(ensure_budget(Model(), [HumanMessage(content="short")], TurnDecision, CoreSettings(), Budget()))
