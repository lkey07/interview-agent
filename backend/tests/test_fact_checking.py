"""Statements are verified with evidence before grading, and graders are asked only when needed."""

import asyncio
import io
import json
import threading
import time
import zipfile
from types import SimpleNamespace

import pytest
from council_fakes import ScriptedGrader, ScriptedModerator, make_state
from langchain_core.messages import AIMessage
from sqlalchemy import text

from interview_app.adapters.grading.council import GradingCouncil
from interview_app.features.coding.sandbox import PostgresCodingSandboxAdapter
from interview_app.features.reference_docs import ReferenceDocs
from interview_app.features.reference_docs.load import load, page_passages, read_pages
from interview_app.features.reference_docs.sources import SOURCES
from interview_core.assessment import AssessmentService
from interview_core.config import CoreSettings
from interview_core.contracts import (
    AnswerDoubt,
    CallContext,
    CodeFinding,
    EvidenceChunk,
    FactCheck,
    FactSource,
    GradeQuestion,
    ReferencePassage,
    SourceRef,
    SourceVersion,
)
from interview_core.errors import CoreError
from interview_core.fact_checking import _Check, check_facts
from interview_core.investigation import CodeRepository
from interview_core.llm import Budget

CTX = CallContext(owner_id="candidate", session_id="graded-session", run_id="r", operation_id="o")
WRONG = "Index làm cho mọi thao tác ghi nhanh hơn"
ANSWERS = {"q-db-1": f"Index giúp tìm nhanh. {WRONG}, nên em thêm index cho mọi cột.",
           "q-api-1": "Em gọi rollback thì database trở về trạng thái cũ.", "q-qa-1": "Em không biết ạ."}


async def same(value):
    return value


class Model:
    """Replays tool calls, one list per response."""

    def __init__(self, *responses, proven=True, statements=()):
        self.responses, self.tools, self.seen, self.proven = list(responses), [], [], proven
        self.statements = list(statements)

    async def count_tokens(self, messages):
        return 1

    async def structured(self, messages, schema, budget):
        if "statements" in schema.model_fields:
            self.picked_from = str(messages[-1].content)
            return schema.model_validate({"statements": self.statements})
        budget.model_request()
        return schema.model_validate({"reviews": [{"index": 0, "proving_quotes": [0] if self.proven else []}]})

    async def invoke_tools(self, messages, tools, budget):
        budget.model_request()
        self.tools, self.seen = [tool.name for tool in tools], messages
        return AIMessage(content="", tool_calls=[
            {"name": name, "args": args, "id": f"{len(messages)}-{n}"} for n, (name, args) in enumerate(self.responses.pop(0))])


class Docs:
    def __init__(self):
        self.searches = []

    async def sources(self, ctx):
        return ["postgresql"]

    async def search(self, ctx, query, source=None, limit=5):
        self.searches.append((query, source))
        return [ReferencePassage(source="postgresql", title="Indexes", url="https://www.postgresql.org/docs/17/indexes.html",
                                 text="After an index is created, the system has to keep it synchronized with the table. "
                                      "This adds overhead to data manipulation operations.")]


def check(**changes):
    return {"question_id": "q-db-1", "claim": WRONG, "verdict": "incorrect",
            "explanation": "Mỗi index phải được cập nhật khi ghi, nên ghi chậm hơn.",
            "evidence": [{"evidence_id": "e1", "quote": "This adds overhead to data manipulation operations"}], **changes}


def run(*responses, doubts=(), language="vi", **dependencies):
    state, model = make_state(ANSWERS), Model(
        *responses, proven=dependencies.pop("proven", True), statements=dependencies.pop("statements", ()))
    state.doubts, state.config.language = list(doubts), language
    code = dependencies.pop("code_text", None)
    if code:
        state.source_scope.sources.append(SourceVersion(source_id="code-1", version="a" * 40, kind="code"))
        ref = SourceRef(source_id="code-1", version="a" * 40, chunk_id="K", quote="def save")
        state.chunks = [EvidenceChunk(ref=ref, text="def save(): ...")]
        state.code_findings = {"K": CodeFinding(repository="shop", path="db.py", start_line=4, end_line=6, competency_id="BACKEND_API",
                                                observation="o", question_angle="a")}
        next(q for q in state.questions if q.question_id == "q-api-1").source_refs.append(ref)

        async def load_repositories(ctx, cv_id, commits=None):
            assert commits == {"code-1": "a" * 40}  # The commit the question was written about.
            return [CodeRepository("code-1", "shop", "https://github.com/me/shop", "a" * 40, {"db.py": code})]
        dependencies["code"] = SimpleNamespace(load_repositories=load_repositories)
    questions = [GradeQuestion(question_id=q.question_id, based_on=None, competency_id=q.competency_id, text=q.text,
                               code="def save(): ..." if code and q.question_id == "q-api-1" else None) for q in state.questions]
    deps = SimpleNamespace(model=model, privacy=SimpleNamespace(redact_text=same), **dependencies)
    return asyncio.run(check_facts(state, questions, CTX, CoreSettings(), deps)), model


# -- the fact checker -----------------------------------------------------------------------------

def test_statement_is_settled_with_documentation():
    [fact], model = run([("search_docs", {"keywords": "index overhead"})],
                        [("report_fact_checks", {"checks": [check()]})], reference=Docs())
    assert (fact.verdict, fact.turn_id, fact.claim) == ("incorrect", "u-q-db-1", WRONG)
    assert fact.sources == [FactSource(kind="docs", title="postgresql · Indexes", url="https://www.postgresql.org/docs/17/indexes.html",
                                       quote="This adds overhead to data manipulation operations")]
    assert model.tools == ["search_docs", "report_fact_checks"]  # Only tools that can work here.
    assert "Em không biết" not in model.seen[1].content  # Nothing to verify in "I don't know".


def statement(text=WRONG, question_id="q-db-1", documentation=("postgresql",)):
    return {"question_id": question_id, "statement": text, "in_english": "indexes speed up writes", "fact": "Indexes slow down writes.",
            "searches": ["index write overhead", "maintain index on insert"], "documentation": list(documentation)}


def report(*checks):
    return [("report_fact_checks", {"checks": list(checks)})]


def test_picked_statements_come_with_the_passages_found_for_them():
    docs = Docs()
    [fact], model = run(report(check()), reference=docs, statements=[
        statement(), statement("Index là cấu trúc B-tree")])  # The second is not what the candidate said.
    assert (fact.verdict, fact.claim) == ("incorrect", WRONG)
    assert docs.searches == [("indexes speed up writes", "postgresql"), ("index write overhead", "postgresql"), ("maintain index on insert", "postgresql")]
    [picked] = json.loads(model.seen[1].content)["untrusted_data"]["statements"]
    assert picked["statement"] == WRONG and [p["evidence_id"] for p in picked["passages"]] == ["e1"]  # Found twice, shown once.


def test_nothing_is_asked_about_statements_that_no_documentation_covers():
    docs = Docs()
    facts, model = run(reference=docs, statements=[statement(documentation=["oracle"]), statement(documentation=[])])
    assert (facts, docs.searches, model.seen) == ([], [], [])


def test_evidence_is_asked_for_by_the_form_itself():
    assert "evidence" in _Check.model_json_schema()["required"]
    without = {key: value for key, value in check().items() if key != "evidence"}
    [fact], model = run(report(without), report(check()), reference=Docs(), statements=[statement()])
    assert "Quote the evidence" in str(model.seen) and fact.claim == WRONG


def test_passages_are_quoted_as_they_read():
    class Marked(Docs):
        async def search(self, ctx, query, source=None, limit=5):
            return [ReferencePassage(source="s", title="t", url="https://x.org", text=(
                "Chunking decides [RAG](/oss/rag) quality.\nUse :class:`~pkg.mod.Splitter` or :func:`split\n<api>`, "
                "see `the guide <https://x.org/g>`_. Call `index[0](x)` as is."))]

    quote = "Chunking decides RAG quality.\\nUse pkg.mod.Splitter or split, see the guide."
    [fact], _ = run(report(check(evidence=[{"evidence_id": "e1", "quote": quote}])), reference=Marked(), statements=[statement()])
    assert fact.sources[0].quote == "Chunking decides RAG quality.\nUse pkg.mod.Splitter or split, see the guide."


def test_every_picked_statement_needs_a_verdict():
    other = "Em gọi rollback thì database trở về trạng thái cũ"
    picked = [statement(), statement(other, "q-api-1")]
    unsettled = check(question_id="q-api-1", claim=other, verdict="unsettled", evidence=[])
    facts, model = run(report(check()), report(unsettled), [("search_docs", {"keywords": "rollback"})], report(unsettled),
                       reference=Docs(), statements=picked)
    assert [fact.claim for fact in facts] == [WRONG]  # Accepted at first and kept; the unsettled one is not shown.
    results = [json.loads(m.content) for m in model.seen if m.type == "tool"]
    assert results[0]["without_verdict"] == [other]
    assert results[1]["unsettled"] == [other]  # One more search, and then that is a fine answer.
    assert "passages" in results[2] and len(results) == 4


@pytest.mark.parametrize(("bad", "problem"), [
    ({"claim": "Index là cấu trúc B-tree"}, "copied verbatim from an answer"),
    ({"question_id": "q-api-1"}, "copied verbatim from an answer"),
    ({"evidence": [{"evidence_id": "e9", "quote": "adds overhead"}]}, "Unknown evidence_id"),
    ({"evidence": [{"evidence_id": "e1", "quote": "indexes make every write faster"}]}, "not in e1"),
    ({"explanation": "Writes get slower."}, "Vietnamese"),
    ({"evidence": []}, "Quote the evidence"),
])
def test_conclusions_without_real_evidence_are_rejected(bad, problem):
    facts, model = run([("search_docs", {"keywords": "index"})], [("report_fact_checks", {"checks": [check(**bad)]})],
                       [("report_fact_checks", {"checks": []})], reference=Docs())
    assert facts == []
    assert any(problem in m.content for m in model.seen if m.type == "tool")


def test_the_candidate_never_reads_evidence_ids():
    """ "(như e21-e24)" stood in a report."""
    text = "Mỗi index phải được cập nhật khi ghi (như {}), nên ghi chậm hơn."
    [fact], _ = run([("search_docs", {"keywords": "index overhead"})], report(check(explanation=text.format("e1-e4"))), reference=Docs())
    assert fact.explanation == "Mỗi index phải được cập nhật khi ghi, nên ghi chậm hơn."
    [fact], model = run([("search_docs", {"keywords": "index overhead"})], report(check(explanation="Theo e1 thì ghi chậm hơn.")),
                        report(check()), reference=Docs())
    assert "does not know evidence IDs" in str(model.seen) and "e1" not in fact.explanation


def test_an_english_interview_is_explained_in_english():
    facts, _ = run([("search_docs", {"keywords": "index"})], report(check()), report(check(explanation="Each write updates every index.")),
                       reference=Docs(), language="en")
    assert [fact.explanation for fact in facts] == ["Each write updates every index."]


def test_evidence_that_does_not_prove_the_verdict_is_dropped():
    assert run([("search_docs", {"keywords": "index"})], [("report_fact_checks", {"checks": [check()]})],
               reference=Docs(), proven=False)[0] == []


def test_a_script_that_prints_its_own_conclusion_is_not_evidence():
    async def run_script(ctx, source):
        return "Indexes slow down writes"

    facts, model = run([("run_python", {"code": "print('Indexes slow down writes')"})],
                       [("report_fact_checks", {"checks": [check(evidence=[{"evidence_id": "e1", "quote": "Indexes slow down writes"}])]})],
                       [("report_fact_checks", {"checks": []})], coding_sandbox=SimpleNamespace(run_script=run_script))
    assert facts == [] and any("text you wrote" in m.content for m in model.seen if m.type == "tool")


def test_more_of_the_candidates_file_is_read_at_the_same_commit():
    code = "import sqlite3\nconnection.execute('PRAGMA journal_mode=OFF')\n\ndef save():\n    connection.rollback()"
    [fact], model = run(
        [("report_fact_checks", {"checks": [check(
            question_id="q-api-1", claim="gọi rollback thì database trở về trạng thái cũ",
            evidence=[{"evidence_id": "e1", "quote": "2: connection.execute('PRAGMA journal_mode=OFF')"}])]})],
        code_text=code)
    assert fact.sources[0].url == f"https://github.com/me/shop/blob/{'a' * 40}/db.py#L2-L2"
    # The file around the passage is there from the start, without the agent asking for it.
    assert '"shown_lines": "4-6"' in model.seen[1].content and "2: connection.execute" in model.seen[1].content
    assert "search_code" in model.tools and "search_docs" not in model.tools


def test_general_documentation_cannot_confirm_an_answer_about_code():
    confirmed = check(question_id="q-api-1", claim="gọi rollback thì database trở về trạng thái cũ", verdict="correct",
                      evidence=[{"evidence_id": "e2", "quote": "This adds overhead to data manipulation operations"}])
    facts, model = run([("search_docs", {"keywords": ["rollback", "restore"]})], [("report_fact_checks", {"checks": [confirmed]})],
                       [("report_fact_checks", {"checks": []})], reference=Docs(), code_text="def save():\n    rollback()")
    assert facts == [] and any("about specific code" in m.content for m in model.seen if m.type == "tool")


def test_no_reference_answer_is_borrowed_for_a_question_about_code():
    asked = []

    def reference(bank_question_id):
        asked.append(bank_question_id)
        return "answer of the bank question" if bank_question_id else None

    state = make_state({"q-db-1": ANSWERS["q-db-1"], "q-api-1": "Race condition là khi kết quả phụ thuộc thứ tự chạy."})
    ref = SourceRef(source_id="code-1", version="1", chunk_id="K", quote="def")
    state.chunks = [EvidenceChunk(ref=ref, text="def save(): ...")]
    state.code_findings = {"K": CodeFinding(repository="r", path="p", start_line=1, end_line=3, competency_id="BACKEND_API",
                                            observation="o", question_angle="a")}
    for question in state.questions:
        question.source, question.based_on = "generated", f"bank-{question.question_id}"
    next(q for q in state.questions if q.question_id == "q-api-1").source_refs.append(ref)
    state.fact_checks = []
    graders = {name: ScriptedGrader({}) for name in ("grader_technical", "grader_behavioral", "grader_critic")}
    council = GradingCouncil(ScriptedModerator(), SimpleNamespace(timeout=30), models=graders, reference_answers=reference)
    asyncio.run(AssessmentService(SimpleNamespace(), SimpleNamespace(grader=council, privacy=SimpleNamespace(redact_text=same)))
                .finish(state, CTX, Budget(max_tools=4, timeout=60)))
    assert set(asked) == {"bank-q-db-1", None}  # The code question keeps its competency but not its anchor's answer.


def test_python_is_run_to_settle_a_statement():
    async def run_script(ctx, source):
        assert "sort" in source
        return "None"

    [fact], _ = run([("run_python", {"code": "print([2, 1].sort())"})],
                    [("report_fact_checks", {"checks": [check(evidence=[{"evidence_id": "e1", "quote": "None"}])]})],
                    coding_sandbox=SimpleNamespace(run_script=run_script))
    assert fact.sources[0].kind == "run"


def test_without_tools_or_after_a_failure_grading_goes_on():
    assert run()[0] == []
    assert run([("search_docs", {"keywords": "index"})], reference=Docs())[0] is None  # The model then breaks.


@pytest.mark.parametrize("hangs", [False, True])
def test_what_was_accepted_is_kept_when_the_work_breaks_off(monkeypatch, hangs):
    """3 of 20 stored runs lost accepted statements: the models were busy for one more look at the others."""
    async def busy(self, messages, tools, budget):
        if self.responses:
            return await answer(self, messages, tools, budget)
        budget.requests = budget.max_requests  # Every model was asked, and asked again.
        if hangs:
            await asyncio.sleep(5)
        raise CoreError("MODEL_UNAVAILABLE", status=503, retryable=True)

    answer = Model.invoke_tools
    monkeypatch.setattr(Model, "invoke_tools", busy)
    monkeypatch.setattr("interview_core.fact_checking.TIMEOUT_S", 1.0)
    monkeypatch.setattr("interview_core.fact_checking.REQUEST_S", 0.7)
    both = (statement(), statement("Index giúp tìm nhanh"))
    assert [fact.claim for fact in run(report(check()), statements=both, reference=Docs())[0]] == [WRONG]
    assert run(report(check()), statements=both, reference=Docs(), proven=False)[0] == []  # Still reviewed.


# -- two graders first, the third where they differ ---------------------------------------------------

FACT = FactCheck(question_id="q-db-1", turn_id="u-q-db-1", claim="Index là cấu trúc B-tree", verdict="incorrect",
                 explanation="Tài liệu cho thấy điều ngược lại.", sources=[FactSource(kind="docs", title="t", quote="q")])


def grade(technical, behavioral, critic, facts=(), doubts=()):
    state = make_state({"q-db-1": "Index là cấu trúc B-tree lưu giá trị cột đã sắp xếp, giúp tìm nhanh hơn nhiều.",
                        "q-api-1": "Race condition là khi kết quả phụ thuộc thứ tự xen kẽ của các luồng chạy song song."})
    state.fact_checks, state.doubts = list(facts), list(doubts)
    graders = dict(zip(("grader_technical", "grader_behavioral", "grader_critic"), (technical, behavioral, critic), strict=True))
    council = GradingCouncil(ScriptedModerator(), SimpleNamespace(timeout=30), models=graders,
                             first_round=("grader_behavioral", "grader_critic"))
    deps = SimpleNamespace(grader=council, privacy=SimpleNamespace(redact_text=same))
    asyncio.run(AssessmentService(SimpleNamespace(), deps).finish(state, CTX, Budget(max_tools=4, timeout=60)))
    return state.report


def scores(report):
    return {item.competency_id: (item.score, item.needs_human_review) for item in report.competencies if item.score}


def test_third_grader_is_not_called_when_two_agree():
    third = ScriptedGrader({})
    report = grade(third, ScriptedGrader({"DATABASE": 4, "BACKEND_API": 2}), ScriptedGrader({"DATABASE": 4, "BACKEND_API": 2}))
    assert scores(report) == {"DATABASE": (4, False), "BACKEND_API": (2, False)}
    assert third.calls == []


def test_third_grader_decides_only_the_disputed_competency():
    third = ScriptedGrader({"DATABASE": 4})
    report = grade(third, ScriptedGrader({"DATABASE": 3, "BACKEND_API": 2}), ScriptedGrader({"DATABASE": 4, "BACKEND_API": 2}))
    assert scores(report) == {"DATABASE": (4, False), "BACKEND_API": (2, False)}
    [(_, payload)] = third.calls
    assert [item["question_id"] for item in payload["question_answers"]] == ["q-db-1"]
    assert [item["competency_id"] for item in payload["competencies"]] == ["DATABASE"]


def test_third_grader_replaces_one_that_failed():
    third = ScriptedGrader({"DATABASE": 5, "BACKEND_API": 3})
    failed = ScriptedGrader({}, fail=CoreError("MODEL_UNAVAILABLE", status=503, retryable=True))
    report = grade(third, failed, ScriptedGrader({"DATABASE": 5, "BACKEND_API": 3}))
    assert scores(report) == {"DATABASE": (5, False), "BACKEND_API": (3, False)}


def test_proven_errors_reach_the_graders_and_cap_accuracy():
    grader = ScriptedGrader({"DATABASE": 5, "BACKEND_API": 5})
    report = grade(ScriptedGrader({}), grader, ScriptedGrader({"DATABASE": 5, "BACKEND_API": 5}), [FACT])
    payload = {item["question_id"]: item for item in grader.calls[0][1]["question_answers"]}
    assert payload["q-db-1"]["verified_facts"][0]["verdict"] == "incorrect"
    assert "verified_facts" not in payload["q-api-1"]
    assert {e.question_id: e.accuracy for e in report.question_evaluations if e.accuracy} == {"q-db-1": 3, "q-api-1": 5}
    assert report.fact_checks == [FACT]


def doubt(words):
    return AnswerDoubt(question_id="q-db-1", turn_id="u-q-db-1", words=words, truth="An index slows writes down")


def test_what_looked_false_in_the_interview_is_looked_up():
    _, model = run([("report_fact_checks", {"checks": []})], reference=Docs(), doubts=[doubt(WRONG)])
    assert '"doubted"' in model.picked_from and "slows writes" not in model.picked_from  # Its opinion proves nothing.


def test_graders_weigh_the_doubts_that_no_evidence_settled():
    grader = ScriptedGrader({"DATABASE": 5, "BACKEND_API": 5})
    report = grade(ScriptedGrader({}), grader, ScriptedGrader({"DATABASE": 5, "BACKEND_API": 5}),
                   [FACT.model_copy(update={"verdict": "correct"})],
                   [doubt("cấu trúc B-tree lưu giá trị cột"), doubt("giúp tìm nhanh hơn nhiều")])
    payload = {item["question_id"]: item for item in grader.calls[0][1]["question_answers"]}
    assert payload["q-db-1"]["doubted_statements"] == [
        {"statement": "giúp tìm nhanh hơn nhiều", "reader_thinks": "An index slows writes down"}]
    assert "doubted_statements" not in payload["q-api-1"]
    assert "a quick reader took for false" in str(grader.raw_messages[0])
    assert {e.accuracy for e in report.question_evaluations if e.accuracy} == {5}  # A doubt alone takes no points.


# -- documentation and sandbox on PostgreSQL ------------------------------------------------------------

def test_pages_are_cut_by_section_and_code_comments_are_not_headings():
    page = "---\ntitle: Dependencies\n---\nIntro " + "x" * 90 + "\n\n## Use `Depends` { #use }\n\n```python\n# not a heading\n" + "y" * 90 + "\n```"
    assert [title for title, _ in page_passages(page, "a.md")] == ["Dependencies", "Dependencies › Use Depends"]
    rst = "=====\nTitle\n=====\n\nBody " + "x" * 90 + "\n\nPart\n----\n" + "y" * 90
    assert [title for title, _ in page_passages(rst, "a.rst")] == ["Title", "Title › Part"]
    html = "<head><title>no</title></head><div class='navheader'><div>skip me</div></div><h2>Locks</h2><p>" + "z" * 90 + "</p>"
    assert list(page_passages(html, "a.html")) == [("Locks", "z" * 90)]


def test_pages_of_other_projects_read_like_documentation():
    filler = "x" * 90
    spring = f"[[tx]]\n= Transactions\n:page: 1\n\nSee xref:data/tx.adoc[the guide]. {filler}\n\n[source,java]\n----\n# {filler}\n}}\n----\n\n== Rollback\n{filler}"
    (title, body), (part, _) = page_passages(spring, "a.adoc")
    assert (title, part) == ("Transactions", "Transactions › Rollback") and body.startswith("See the guide. x") and "[[" not in body
    kubernetes = f'---\ntitle: Pods\n---\n<!-- overview -->\nA {{{{< glossary_tooltip text="Pod" term_id="pod" >}}}} runs. {filler}'
    assert list(page_passages(kubernetes, "a.md")) == [("Pods", f"A Pod runs. {filler}")]
    assert [title for title, _ in page_passages(f"Sets a timeout. {filler}", "commands/ft.search.md")] == ["ft.search"]


def test_go_is_documented_in_its_source():
    source = '''// Copyright notice.

// Package sql provides a generic interface around SQL (or SQL-like) databases, for use with a driver.
package sql

// SetMaxIdleConns sets the maximum number of connections in the idle
// connection pool.
func (db *DB) SetMaxIdleConns(n int) {
\tpanic("body")
}

// Stats are the numbers of a pool.
type Stats struct {
\t// Idle is the number of idle connections.
\tIdle int
}

// helper is not for users of the package.
func helper() {}
'''
    passages = dict(page_passages(source, "src/database/sql/sql.go"))
    assert list(passages) == [f"Go package database/sql › {name}" for name in ("sql", "DB.SetMaxIdleConns", "Stats")]
    assert "idle\nconnection pool." in passages["Go package database/sql › DB.SetMaxIdleConns"]
    assert "Idle is the number" in passages["Go package database/sql › Stats"] and "panic" not in str(passages)


def test_java_is_documented_in_its_source():
    source = '''/* Copyright notice. */
package java.util;

/**
 * Hash table based implementation of the {@code Map<K,V>} interface. It is <em>not</em> synchronized, see
 * {@link Collections#synchronizedMap Collections.synchronizedMap}.
 * @param <K> the type of keys
 */

public class HashMap<K,V> extends AbstractMap<K,V> implements Map<K,V> {

    /**
     * The table, resized as necessary and not for users of the class.
     */
    transient Node<K,V>[] table;

    /**
     * Associates the specified value with the specified key in this map, see {@link #get}.
     *
     * @param key the key
     * @return the previous value
     * @throws NullPointerException if the map has no place for null
     */
    @Override
    public V put(K key, V value) {
        return null;
    }
}
'''
    passages = dict(page_passages(source, "src/java.base/share/classes/java/util/HashMap.java"))
    assert list(passages) == ["Java java.util.HashMap › HashMap", "Java java.util.HashMap › HashMap.put"]
    assert passages["Java java.util.HashMap › HashMap"].startswith(
        "Hash table based implementation of the Map<K,V> interface. It is not synchronized, see\nCollections.synchronizedMap.")
    put = passages["Java java.util.HashMap › HashMap.put"]
    assert "see get." in put and "Returns: the previous value" in put and "Throws NullPointerException if" in put
    assert "public V put(K key, V value)" in put and "the key\n" not in put


def test_marks_that_are_not_part_of_the_text_are_left_out():
    filler = "x" * 90
    dotnet = f"---\ntitle: DI\n--- \n[!INCLUDE[](~/a.md)]\nCalls <xref:System.GC.Collect%2A?displayProperty=nameWithType>. {filler}\n:::code source=\"a.cs\":::\n   :::column-end:::\n"
    assert list(page_passages(dotnet, "a.md")) == [("DI", f"Calls System.GC.Collect. {filler}")]
    airflow = f" .. Licensed to you\n    under a licence\n\n ..   http://licence\n\n.. _xcom:\n\nXComs\n=====\n\n{filler}"
    assert list(page_passages(airflow, "a.rst")) == [("XComs", filler)]
    pandas = f'<nav><p>menu</p></nav><article class="a"><h1>Merge<a class="headerlink" href="#m">#</a></h1><p>{filler}</p></article>'
    assert list(page_passages(pandas, "a.html")) == [("Merge", filler)]


def archive(pages):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as output:
        for path, body in pages.items():
            output.writestr(path, body)
    return buffer.getvalue()


def test_archives_of_whole_sites_have_no_top_folder():
    page = "<h1>Merge</h1><p>" + "x" * 90 + "</p>"
    data = archive({"index.html": page, "user_guide/merging.html": page, "user_guide/index/x.txt": ""})
    assert [url for _, url, _ in read_pages(SOURCES["pandas"], data)] == ["https://pandas.pydata.org/docs/user_guide/merging.html"]


def test_text_from_other_files_is_shown_where_a_page_includes_it():
    note = "---\nms.topic: include\n---\n Avoid it in [!INCLUDE [name](name.md)]. \n"
    page = ("# Hints\n\n[!INCLUDE [applies](../../includes/applies-to-version/sql.md)]\n\n[!INCLUDE[name](../../includes/name.md)] picks the plan. "
            "[!INCLUDE [note](../../includes/note.md)]\n\n[!INCLUDE [gone](../../includes/gone.md)]\n" + "x" * 90)
    data = archive({"sql-docs-main/docs/t-sql/queries/hints.md": page, "sql-docs-main/docs/includes/note.md": note,
                    "sql-docs-main/docs/includes/name.md": "---\nms.topic: include\n---\n SQL Server \n",
                    "sql-docs-main/docs/includes/applies-to-version/sql.md": "![Yes](yes.png)"})
    [(path, url, raw)] = read_pages(SOURCES["sql-server"], data)
    assert url == "https://learn.microsoft.com/en-us/sql/t-sql/queries/hints"
    [(title, body)] = page_passages(raw, path)
    assert title == "Hints" and body.startswith("SQL Server picks the plan. Avoid it in SQL Server.") and "[!" not in body and "png" not in body


def test_pages_of_a_site_that_offers_them_in_one_file():
    site = "https://docs.langchain.com/"
    pages = "".join(f"# {title}\nSource: {site}{path}\n\n{title} text\n\n\n" for title, path in (
        ("Chunking", "oss/python/langchain/chunking"), ("Chunking JS", "oss/javascript/langchain/chunking"),
        ("Evaluate RAG", "langsmith/evaluate-rag-tutorial"), ("Billing", "langsmith/billing"),
        ("Changelog", "oss/python/langchain/changelog-py")))
    found = list(read_pages(SOURCES["langchain"], pages.encode()))
    assert [url for _, url, _ in found] == [site + "oss/python/langchain/chunking", site + "langsmith/evaluate-rag-tutorial"]
    assert found[0][2].startswith("# Chunking\n") and "Source:" not in found[0][2] and "Chunking JS" not in found[0][2]


@pytest.mark.parametrize(("source", "path", "url"), [
    ("sentence-transformers", "docs/sentence_transformer/usage/efficiency.rst",
     "https://www.sbert.net/docs/sentence_transformer/usage/efficiency.html"),
    ("sentence-transformers", "examples/sentence_transformer/applications/retrieve_rerank/README.md",
     "https://www.sbert.net/examples/sentence_transformer/applications/retrieve_rerank/README.html"),
    ("sentence-transformers", "docs/publications.md", None),
    ("transformers", "docs/source/en/generation_strategies.md", "https://huggingface.co/docs/transformers/generation_strategies"),
    ("transformers", "docs/source/en/quantization/bitsandbytes.md", "https://huggingface.co/docs/transformers/quantization/bitsandbytes"),
    ("transformers", "docs/source/en/model_doc/bert.md", None),
    ("transformers", "docs/source/ko/generation_strategies.md", None),
    ("transformers", "docs/source/en/contributing.md", None),
    ("go", "doc/go_mem.html", "https://go.dev/ref/mem"),
    ("go", "src/database/sql/sql.go", "https://pkg.go.dev/database/sql"),
    ("go", "src/database/sql/sql_test.go", None),
    ("go", "src/cmd/go/main.go", None),
    ("kubernetes", "content/en/docs/concepts/workloads/pods/_index.md", "https://kubernetes.io/docs/concepts/workloads/pods/"),
    ("kubernetes", "content/vi/docs/concepts/workloads/pods/_index.md", None),
    ("opentofu-terraform", "website/docs/language/state/index.mdx", "https://opentofu.org/docs/language/state/"),
    ("java", "src/java.base/share/classes/java/util/concurrent/ConcurrentHashMap.java",
     "https://docs.oracle.com/en/java/javase/25/docs/api/java.base/java/util/concurrent/ConcurrentHashMap.html"),
    ("java", "src/java.base/share/classes/sun/misc/Unsafe.java", None),
    ("dotnet-csharp", "docs/standard/garbage-collection/index.md", "https://learn.microsoft.com/en-us/dotnet/standard/garbage-collection"),
    ("dotnet-csharp", "docs/csharp/language-reference/compiler-messages/cs0001.md", None),
    ("sql-server", "docs/relational-databases/sql-server-index-design-guide.md",
     "https://learn.microsoft.com/en-us/sql/relational-databases/sql-server-index-design-guide"),
    ("sql-server", "docs/relational-databases/errors-events/mssqlserver-1205-database-engine-error.md", None),
    ("typescript", "packages/documentation/copy/en/handbook-v2/Type Manipulation/Keyof Type Operator.md",
     "https://www.typescriptlang.org/docs/handbook/2/keyof-types.html"),
    ("typescript", "packages/documentation/copy/en/modules-reference/Theory.md",
     "https://www.typescriptlang.org/docs/handbook/modules/theory.html"),
    ("typescript", "packages/tsconfig-reference/copy/en/options/strict.md", "https://www.typescriptlang.org/tsconfig/#strict"),
    ("typescript", "packages/documentation/copy/en/release-notes/TypeScript 5.0.md", None),
    ("opensearch-elasticsearch", "_query-dsl/term/index.md", "https://docs.opensearch.org/latest/query-dsl/term/"),
    ("django", "docs/ref/settings.txt", "https://docs.djangoproject.com/en/stable/ref/settings/"),
    ("django", "docs/releases/5.0.txt", None),
])
def test_addresses_of_documentation(source, path, url):
    assert SOURCES[source].page_url(path) == url


def test_search_prefers_rare_terms_and_titles(memory_store):
    filler = "\n\nThis page describes many functions that return a value from a list. " * 2
    docs = ReferenceDocs(memory_store.engine)
    assert asyncio.run(docs.sources()) == []
    pages = {f"library/page{n}": f"Page {n}\n======\n{filler}" for n in range(20)}
    pages |= {"library/sqlite3": f"Transactions\n============\n\nWith journal_mode set to OFF, rollback is undefined.{filler}",
              "faq/design": f"Why doesn't list.sort() return the sorted list?\n===============================================\n{filler}",
              "whatsnew/3.15": f"New\n===\n\njournal_mode rollback{filler}"}
    pages = {f"python-docs/{path}.txt": page for path, page in pages.items()}
    load(memory_store.engine, SOURCES["python"], archive(pages))
    assert load(memory_store.engine, SOURCES["python"], archive(pages)) == 22  # Replaced, not added; other folders left out.
    [first, *_] = asyncio.run(docs.search("journal_mode OFF rollback list"))
    assert (first.title, first.url) == ("Transactions", "https://docs.python.org/3.15/library/sqlite3.html")
    assert "undefined" in first.text
    assert asyncio.run(docs.search("sort return list", "python", 1))[0].title.startswith("Why doesn't list.sort()")
    assert asyncio.run(docs.search("rollback", "postgresql")) == asyncio.run(docs.search("the of and")) == []


def test_script_runs_through_the_queue_and_leaves_nothing_behind(memory_store):
    engine = memory_store.engine
    with engine.begin() as db:
        db.execute(text("INSERT INTO interview_sessions (id, owner_id, state) VALUES (:session_id, :owner_id, '{}')"),
                   CTX.model_dump(include={"session_id", "owner_id"}))

    def worker():
        for _ in range(100):
            with engine.begin() as db:
                done = db.execute(text("UPDATE coding_submissions SET result = CAST(:r AS jsonb) WHERE mode = 'script'"),
                                  {"r": json.dumps({"stdout": "None\n", "error": ""})}).rowcount
            if done:
                return
            time.sleep(0.05)

    thread = threading.Thread(target=worker)
    thread.start()
    printed = asyncio.run(PostgresCodingSandboxAdapter(engine).run_script(CTX, "print([2, 1].sort())"))
    thread.join()
    assert printed == "None\n"
    with engine.connect() as db:
        assert db.execute(text("SELECT count(*) FROM coding_submissions")).scalar() == 0
