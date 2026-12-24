"""UC-11: interview-kb MCP server wiring with the grading council, token registry and admin API.

The protocol-level cases (scopes, schema, external clients, audit) live in evals/uc11/suite.py.
"""

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.uc06.cases import BEHAV, CRITIC, TECH, make_state
from evals.uc06.fakes import ScriptedGrader, ScriptedModerator
from interview_app.adapters.grading import GradingCouncil
from interview_app.adapters.grading.rubric import QuestionGuidance
from interview_app.features.interview_kb.admin_api import register_kb_admin_routes
from interview_app.features.interview_kb.catalog_search import CatalogKnowledgePort
from interview_app.features.interview_kb.scopes import (
    QUESTIONS_READ,
    RUBRIC_READ,
    TokenRegistry,
)
from interview_app.features.interview_kb.wiring import build_kb_runtime
from interview_app.features.knowledge.catalog import load_catalog
from interview_app.main import build_grader
from interview_core.contracts import CallContext, Principal
from interview_core.errors import CoreError
from interview_core.job_lines import job_line_id

FIXTURES = ROOT / "evals" / "uc11" / "fixtures"
QUESTIONS = [
    ("FX-BE-API-001", "be_junior_api", "What is the difference between PUT and PATCH in a REST API?"),
    ("FX-BE-SQL-002", "be_junior_sql", "Explain the N+1 query problem and two ways to avoid it."),
]
ANSWERS = {
    "FX-BE-API-001": "PUT replaces the whole resource and is idempotent, while PATCH only updates the given fields.",
    "FX-BE-SQL-002": "N+1 means one query for the list and one per row; use a join or batch loading instead.",
}


@pytest.fixture
def kb(tmp_path, monkeypatch):
    for env in ("INTERVIEW_KB_URL", "INTERVIEW_KB_INTERVIEWER_TOKEN", "INTERVIEW_KB_GRADER_TOKEN",
                "INTERVIEW_KB_EXTERNAL_TOKEN", "INTERVIEW_KB_CONTRIBUTOR_TOKEN", "INTERVIEW_KB_CLIENTS_FILE"):
        monkeypatch.delenv(env, raising=False)
    catalog = load_catalog(str(FIXTURES / "catalog"))
    engine = create_engine(f"sqlite:///{(tmp_path / 'kb.sqlite3').as_posix()}")
    return build_kb_runtime(knowledge=CatalogKnowledgePort(catalog), engine=engine, catalog=catalog,
                            guidance=QuestionGuidance.load(FIXTURES / "question_guidance.json"), url="")


def test_token_registry_scopes_and_validation(monkeypatch):
    registry = TokenRegistry()
    with pytest.raises(ValueError):
        registry.add("short", "x", [QUESTIONS_READ])
    with pytest.raises(ValueError):
        registry.add("a" * 20, "x", ["admin:all"])
    identity = registry.add("b" * 20, "grader", [QUESTIONS_READ, RUBRIC_READ])
    assert registry.resolve("b" * 20) == identity and registry.resolve("c" * 20) is None
    assert identity.missing((RUBRIC_READ,)) == []

    monkeypatch.delenv("INTERVIEW_KB_INTERVIEWER_TOKEN", raising=False)
    monkeypatch.delenv("INTERVIEW_KB_GRADER_TOKEN", raising=False)
    monkeypatch.delenv("INTERVIEW_KB_EXTERNAL_TOKEN", raising=False)
    monkeypatch.delenv("INTERVIEW_KB_CONTRIBUTOR_TOKEN", raising=False)
    built, tokens = TokenRegistry.from_env(ephemeral_builtins=True)
    # In-process mode: the two agents get random per-process tokens and nothing else exists.
    assert sorted(c.client_id for c in built.clients()) == ["grader-agent", "interviewer-agent"]
    assert built.resolve(tokens["INTERVIEW_KB_INTERVIEWER_TOKEN"]).scopes == {QUESTIONS_READ}


def test_remote_mode_needs_agent_tokens(tmp_path, monkeypatch):
    monkeypatch.delenv("INTERVIEW_KB_INTERVIEWER_TOKEN", raising=False)
    monkeypatch.delenv("INTERVIEW_KB_GRADER_TOKEN", raising=False)
    engine = create_engine(f"sqlite:///{(tmp_path / 'kb.sqlite3').as_posix()}")
    with pytest.raises(ValueError):
        build_kb_runtime(knowledge=None, engine=engine, url="http://interview-kb:8765/mcp")


def test_council_reads_reference_answers_through_mcp(kb):
    graders = {TECH: ScriptedGrader({"be_junior_api": 4, "be_junior_sql": 4}),
               BEHAV: ScriptedGrader({"be_junior_api": 4, "be_junior_sql": 4}),
               CRITIC: ScriptedGrader({"be_junior_api": 4, "be_junior_sql": 3})}
    state = make_state(ANSWERS, questions=QUESTIONS)
    council = GradingCouncil(ScriptedModerator(), SimpleNamespace(timeout=30), models=graders,
                             rubric_source=kb.rubric_source)

    async def go():
        from types import SimpleNamespace as NS

        from evals.uc06.cases import _NoopPrivacy
        from interview_core.assessment import AssessmentService
        from interview_core.llm import Budget

        deps = NS(grader=council, privacy=_NoopPrivacy())
        ctx = CallContext(owner_id=state.owner_id, session_id=state.session_id, run_id="run-uc11", operation_id="op")
        status = await AssessmentService(NS(), deps).finish(state, ctx, Budget(max_tools=4, timeout=60))
        return status, await kb.audit.recent(50)
    status, audit = asyncio.run(go())
    assert status == 200 and state.status == "COMPLETED"
    payload = graders[TECH].calls[0][1]
    by_id = {q["question_id"]: q for q in payload["question_answers"]}
    assert "PUT replaces the whole resource" in by_id["FX-BE-API-001"]["reference_answer"]
    assert "reference_answer" not in by_id["FX-BE-SQL-002"]  # no guidance for this question
    rubric_calls = [row for row in audit if row["target"] == "get_rubric"]
    assert {row["client_id"] for row in rubric_calls} == {"grader-agent"}
    assert all(row["session_id"] == state.session_id and row["run_id"] == "run-uc11" for row in rubric_calls)
    # The audit keeps counts only, never the expected signals.
    assert "PUT replaces" not in json.dumps(audit)


def test_council_grades_without_references_when_kb_fails():
    class Broken:
        async def reference_answers(self, ctx, ids, language="vi"):
            raise CoreError("QUESTION_BANK_UNAVAILABLE", status=503, retryable=True)

    graders = {TECH: ScriptedGrader({"be_junior_api": 4}), BEHAV: ScriptedGrader({"be_junior_api": 4}),
               CRITIC: ScriptedGrader({"be_junior_api": 4})}
    state = make_state({"FX-BE-API-001": ANSWERS["FX-BE-API-001"]}, questions=QUESTIONS[:1])
    council = GradingCouncil(ScriptedModerator(), SimpleNamespace(timeout=30), models=graders, rubric_source=Broken())

    async def go():
        from types import SimpleNamespace as NS

        from evals.uc06.cases import _NoopPrivacy
        from interview_core.assessment import AssessmentService
        from interview_core.llm import Budget

        ctx = CallContext(owner_id=state.owner_id, session_id=state.session_id, run_id="run", operation_id="op")
        return await AssessmentService(NS(), NS(grader=council, privacy=_NoopPrivacy())).finish(
            state, ctx, Budget(max_tools=4, timeout=60))
    assert asyncio.run(go()) == 200 and state.status == "COMPLETED"
    assert "reference_answer" not in json.dumps(graders[TECH].calls[0][1])


def test_a_line_of_the_job_description_has_no_rubric_to_look_up(kb):
    ctx = CallContext(owner_id="o", session_id="s", run_id="r", operation_id="op")

    async def go():
        return (await kb.rubric_source.competency_rubrics(ctx, [job_line_id("Run Kafka consumers"), ""]),
                await kb.audit.recent(5))
    assert asyncio.run(go()) == ({}, [])


def test_build_grader_prefers_rubric_source(kb):
    grader = build_grader(object(), SimpleNamespace(timeout=30), "council", rubric_source=kb.rubric_source)
    assert isinstance(grader, GradingCouncil) and grader.rubric_source is kb.rubric_source
    assert grader.reference_answers is None


def test_interviewer_port_cannot_read_rubric(kb):
    from interview_app.features.interview_kb.client import KbCallError

    with pytest.raises(KbCallError) as denied:
        asyncio.run(kb.interviewer.connection.call("get_rubric", {"question_id": "FX-BE-API-001"}))
    assert denied.value.code == "FORBIDDEN_SCOPE"


class _Identity:
    async def resolve(self, token):
        if token == "admin-token":
            return Principal(owner_id="admin-1", role="admin")
        if token == "member-token":
            return Principal(owner_id="member-1", role="member")
        raise CoreError("UNAUTHORIZED", status=401)


def test_admin_review_queue(kb):
    app = FastAPI()

    @app.exception_handler(CoreError)
    async def core_error(_request, exc):
        from fastapi.responses import JSONResponse
        return JSONResponse(exc.public(), status_code=exc.status)

    register_kb_admin_routes(app, kb=kb, identity=_Identity())
    contributor = kb.registry.add("contributor-token-0123456789", "question-contributor",
                                  ["questions:read", "questions:write"])
    receipt = asyncio.run(kb.service.submit_question(
        contributor, text="How do you paginate a large REST collection safely?", competency_id="be_junior_api",
        level="junior", language="en"))
    sid = receipt.submission_id
    client = TestClient(app)
    assert client.get("/api/v1/admin/kb/submissions").status_code == 401
    assert client.get("/api/v1/admin/kb/submissions",
                      headers={"Authorization": "Bearer member-token"}).status_code == 403
    admin = {"Authorization": "Bearer admin-token"}
    pending = client.get("/api/v1/admin/kb/submissions?status=pending_review", headers=admin).json()["submissions"]
    assert [row["submission_id"] for row in pending] == [sid]
    incomplete = client.post(f"/api/v1/admin/kb/submissions/{sid}/approve", json={"note": "ok"}, headers=admin)
    assert incomplete.status_code == 422 and incomplete.json()["code"] == "SUBMISSION_INCOMPLETE"
    approved = client.post(f"/api/v1/admin/kb/submissions/{sid}/approve", headers=admin, json={
        "note": "ok", "expected_signals": ["Cursor or offset pagination"], "follow_up_hints": ["Why not offsets?"]})
    assert approved.status_code == 200 and approved.json()["status"] == "active" and approved.json()["indexed"]
    assert client.post(f"/api/v1/admin/kb/submissions/{sid}/reject", headers=admin).status_code == 409
    published = client.get("/api/v1/admin/kb/questions?status=active", headers=admin).json()["questions"]
    assert [q["question_id"] for q in published] == [sid] and published[0]["follow_up_hints"] == ["Why not offsets?"]
    export = client.get("/api/v1/admin/kb/questions/export", headers=admin).json()
    assert export["questions"][0]["question_id"] == sid and sid in export["guidance"]
    assert client.post(f"/api/v1/admin/kb/questions/{sid}/retire", json={"reason": "x"},
                       headers=admin).json()["status"] == "retired"
    assert client.post(f"/api/v1/admin/kb/questions/{sid}/retire", headers=admin).status_code == 409
    assert client.get("/api/v1/admin/kb/questions/export", headers=admin).json()["questions"] == []
    clients = client.get("/api/v1/admin/kb/clients", headers=admin).json()
    assert clients["tool_scopes"]["get_rubric"] == ["rubric:read"]
    assert all("token" not in json.dumps(row) for row in clients["clients"])
    audit = client.get("/api/v1/admin/kb/audit", headers=admin).json()["entries"]
    actions = [row["target"] for row in audit if row["method"] == "admin" and row["client_id"] == "admin:admin-1"]
    assert {"approve_question", "retire_question", "export_approved"} <= set(actions)
    failed = [row for row in audit if row["target"] == "approve_question" and row["outcome"] != "ok"]
    assert failed and failed[0]["error_code"] == "SUBMISSION_INCOMPLETE"


def test_vector_port_indexes_and_retires_approved_questions():
    """Approved questions are embedded next to the catalog and removed from the index when retired."""
    from interview_app.adapters.rag.question_bank import VectorKnowledgePort
    from interview_app.features.knowledge.catalog import CatalogQuestion

    sys.path.insert(0, str(ROOT / "backend" / "tests"))
    from test_it_question_bank import MemoryVectorStore

    class Store(MemoryVectorStore):
        def delete(self, ids):
            for i in ids:
                self.docs.pop(i, None)

    store = Store()
    port = VectorKnowledgePort(store, load_catalog(str(FIXTURES / "catalog")))
    asyncio.run(port.ensure_index())
    extra = CatalogQuestion(question_id="kbsub-7", competency_id="be_junior_api", role="Backend Engineer",
                            level="junior", type="technical", language="en", difficulty="hard",
                            text="How would you version a public REST API?", bank_version="kb-approved-v1",
                            origin_id="kbsub-7")
    first = asyncio.run(port.apply_overlay([extra]))
    again = asyncio.run(port.apply_overlay([extra]))
    assert first["indexed"] == 1 and again["indexed"] == 0  # unchanged documents are not embedded twice
    found = asyncio.run(port.search_questions(None, ["be_junior_api"], "junior", "en", 10))
    assert "kbsub-7" in {q.question_id for q in found}
    assert asyncio.run(port.apply_overlay([]))["removed"] == 1
    assert not any(doc_id.endswith(":question:kbsub-7") for doc_id in store.docs)
    found = asyncio.run(port.search_questions(None, ["be_junior_api"], "junior", "en", 10))
    assert "kbsub-7" not in {q.question_id for q in found}


def test_search_survives_a_question_retired_by_another_process():
    """Backend retires an approved question; the interview-kb service has not synced yet."""
    from interview_app.adapters.rag.question_bank import VectorKnowledgePort
    from interview_app.features.knowledge.catalog import CatalogQuestion

    sys.path.insert(0, str(ROOT / "backend" / "tests"))
    from test_it_question_bank import MemoryVectorStore

    class Store(MemoryVectorStore):
        def delete(self, ids):
            for i in ids:
                self.docs.pop(i, None)

    store, catalog = Store(), load_catalog(str(FIXTURES / "catalog"))
    admin, service = VectorKnowledgePort(store, catalog), VectorKnowledgePort(store, catalog)
    extra = CatalogQuestion(question_id="kbsub-9", competency_id="be_junior_sql", role="Backend Engineer",
                            level="junior", type="technical", language="en", difficulty="easy",
                            text="When would you denormalize a table?", bank_version="kb-approved-v1",
                            origin_id="kbsub-9")
    for port in (admin, service):
        asyncio.run(port.ensure_index())
        asyncio.run(port.apply_overlay([extra]))
    asyncio.run(admin.apply_overlay([]))  # retired: its document is deleted from the shared store
    # limit 50 > eligible, so the stale process expects one more document than the store holds.
    found = asyncio.run(service.search_questions(None, ["be_junior_sql"], "junior", "en", 50))
    assert "kbsub-9" not in {q.question_id for q in found} and found
    # A gap that no approved question explains is still reported as a broken index.
    store.docs.pop(next(k for k in store.docs if k.endswith(":question:FX-BE-SQL-001")))
    with pytest.raises(CoreError):
        asyncio.run(service.search_questions(None, ["be_junior_sql"], "junior", "en", 50))
