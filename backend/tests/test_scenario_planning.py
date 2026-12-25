"""Preparing a technical interview: from the CV, the job description and the bank to the questions."""

import asyncio
import json
import unicodedata
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from planning_fakes import planner_reply

from interview_app.main import create_application
from interview_core import planning
from interview_core.config import CoreSettings
from interview_core.contracts import (
    CallContext,
    CandidateMemory,
    CodeFinding,
    CompetencyProfileDraft,
    JobRequirement,
    JobTarget,
    MemorySessionRecord,
    Question,
    SessionConfig,
    SessionState,
    SourceDocument,
)
from interview_core.errors import CoreError
from interview_core.job_lines import job_line_id
from interview_core.llm import Budget
from interview_core.planning import PreparationWorkflow
from interview_core.question_writing import Slot, _draft, _Written
from interview_core.telemetry import collect_events

CV = "Built REST services for a shop.\nCut a report from 9 s to 400 ms.\nWrote tests with pytest."
JD = ("Build APIs for payments.\nTest every service.\nKeep the services running.\nRun Kafka consumers.\n"
      "Lead daily meetings.\nNice to have: Rust.")
FRAMEWORK = {"version": "1", "competencies": [
    {"competency_id": "c0", "level": "junior", "title": "API design", "description": "Design of APIs."},
    {"competency_id": "c1", "level": "junior", "title": "Testing", "description": "Tests of services."},
    {"competency_id": "c2", "level": "junior", "title": "Operations", "description": "Running services."}]}
PROFILE = {
    "required_competencies": [{"competency_id": "c0", "weight": 2, "quote": "Build APIs for payments."},
                              {"competency_id": "c1", "weight": 1, "quote": "Test every service."},
                              {"competency_id": "c2", "weight": 1, "quote": "Keep the services running."}],
    "other_requirements": [
        {"quote": "Run Kafka consumers.", "competency_id": None, "importance": "core"},
        {"quote": "Lead daily meetings.", "competency_id": None, "importance": "none"},
        {"quote": "Rust", "competency_id": None, "importance": "plus"}],
    "evidence_in_cv": [{"competency_id": "c0", "strength": "strong", "quote": "Built REST services"},
                       {"competency_id": "c0", "strength": "strong", "quote": "from 9 s to 400 ms"},
                       {"competency_id": "c1", "strength": "strong", "quote": "Wrote tests with pytest."}]}
KAFKA = job_line_id("Run Kafka consumers.")


def bank_row(number, competency_id="c0", language="en", **changes):
    text = f"Bank question {number}?" if language == "en" else f"Câu hỏi ngân hàng số {number}?"
    return {"question_id": f"bank-{competency_id}-{number}", "competency_id": competency_id, "level": "junior",
            "language": language, "text": text, "bank_version": "1", **changes}


ROWS = [bank_row(number, key) for key in ("c0", "c1", "c2") for number in range(1, 6)]


def preparation(*, rows=ROWS, profile=PROFILE, change=None, cv=CV, jd=JD, budget=None, **config):
    """An interview to prepare. ``change(step, reply, data, attempt)`` edits what the scripted model answers
    in a step ('profile', 'translate_openers', 'write_questions', 'check_questions'); ``calls`` keeps what
    the model was given."""
    state = SessionState(session_id="session", owner_id="owner", config=SessionConfig(**{
        "role": "Backend", "level": "junior", "language": "en", "duration_min": 45, "cv_id": "cv", "jd_id": "jd",
        "consent_ref": "consent", **config}))
    steps = {"CompetencyProfileDraft": "profile", "OpeningTranslations": "translate_openers",
             "_Questions": "write_questions", "_Verdicts": "check_questions"}
    calls = {step: [] for step in steps.values()}

    async def structured(messages, schema, budget):
        budget.model_request()
        data, step = json.loads(messages[-1].content)["untrusted_data"], steps[schema.__name__]
        calls[step].append(data)
        reply = profile if schema is CompetencyProfileDraft else planner_reply(schema, data).model_dump()
        reply = json.loads(json.dumps(reply))
        if change:
            change(step, reply, data, len(calls[step]))
        return schema.model_validate(reply)

    async def search(ctx, ids, level, language, limit, **_):
        return [row for row in rows if row["competency_id"] in ids and row["language"] == language]

    def document(kind, text):
        ref = {"source_id": kind, "version": "1", "chunk_id": kind, "quote": text[:20]}
        return {"source": {"source_id": kind, "version": "1", "kind": kind}, "chunks": [{"ref": ref, "text": text}],
                "complete": True, "redacted": True}

    dependencies = SimpleNamespace(
        privacy=SimpleNamespace(redact_text=AsyncMock(side_effect=lambda text: text)),
        source=SimpleNamespace(load_sources=AsyncMock(return_value={
            "documents": [document("cv", cv), document("jd", jd)]})),
        knowledge=SimpleNamespace(get_competencies=AsyncMock(return_value=FRAMEWORK),
                                  search_questions=AsyncMock(side_effect=search)),
        model=SimpleNamespace(count_tokens=AsyncMock(return_value=1), structured=structured))
    context = CallContext(owner_id="owner", session_id="session", run_id="run", operation_id="prepare")

    def run():
        return asyncio.run(PreparationWorkflow(CoreSettings(), dependencies).prepare(
            state, context, budget or Budget(max_tools=15, max_requests=16)))
    return SimpleNamespace(state=state, calls=calls, dependencies=dependencies, run=run)


def cited(question):
    return question.source_refs[0].quote if question.source_refs else None


def test_an_interview_is_about_the_candidates_work_the_job_and_general_knowledge():
    prepared = preparation()
    prepared.run()
    state = prepared.state
    assert (state.status, state.warnings) == ("READY", [])
    assert [(section.competency_id, section.title, [(q.question_id, cited(q)) for q in section.questions])
            for section in state.scenario.sections] == [
        ("c0", "API design", [("written-1", "Built REST services for a shop."), ("bank-c0-1", None),
                              ("written-3", "Cut a report from 9 s to 400 ms."), ("bank-c0-2", None)]),
        (KAFKA, "Topic 6", [("written-6", "Run Kafka consumers.")]),
        ("c1", "Testing", [("written-2", "Wrote tests with pytest."), ("written-4", "Test every service.")]),
        ("c2", "Operations", [("bank-c2-1", None), ("written-5", "Keep the services running.")])]
    assert sum(section.time_budget_min for section in state.scenario.sections) == pytest.approx(45)
    # What the graders expect stays with the session and out of the questions.
    assert set(state.answer_points) == {f"written-{n}" for n in range(1, 7)}
    assert state.answer_points["written-1"] == ["Names the cause.", "Explains the choice."]
    # The line that is asked counts like any topic of the catalogue; the others wait on the map.
    assert [(item.competency_id, item.weight) for item in state.profile.required_competencies] == [
        ("c0", 2), ("c1", 1), ("c2", 1), (KAFKA, 1)]
    assert [line.quote for line in state.profile.other_requirements] == ["Lead daily meetings.", "Rust"]
    assert state.scenario_topics == {
        "c0": "API design", "c1": "Testing", "c2": "Operations", KAFKA: "Topic 6"}


def test_the_writer_gets_one_line_of_the_cv_or_the_needs_of_the_job_for_each_question():
    prepared = preparation()
    prepared.run()
    [data] = prepared.calls["write_questions"]
    assert [(slot["source"], slot.get("evidence"), slot["requirements"]) for slot in data["slots"]] == [
        ("cv", "Built REST services for a shop.", ["Build APIs for payments."]),
        ("cv", "Wrote tests with pytest.", ["Test every service."]),
        ("cv", "Cut a report from 9 s to 400 ms.", ["Build APIs for payments."]),
        ("job", None, ["Test every service."]), ("job", None, ["Keep the services running."]),
        ("job", None, ["Run Kafka consumers."])]
    assert data["write_in"] == "English" and data["already_asked"] == [
        "Bank question 1?", "Bank question 2?", "Bank question 1?"]
    assert "competency_id" not in json.dumps(data["slots"])
    [check] = prepared.calls["check_questions"]
    assert check["questions"][0]["based_on"] == "Built REST services for a shop."


def test_a_topic_without_bank_questions_gets_written_ones():
    prepared = preparation(rows=[row for row in ROWS if row["competency_id"] != "c2"])
    prepared.run()
    by_topic = {section.competency_id: section.questions for section in prepared.state.scenario.sections}
    assert [q.source for q in by_topic["c2"]] == ["generated"] * 2
    assert prepared.state.warnings == ["QUESTION_BANK_MISSING:c2"]
    # The session language, then the other one for topics with too few rows.
    assert [(call.args[1], call.args[3]) for call in
            prepared.dependencies.knowledge.search_questions.await_args_list] == [
                (["c0", "c1", "c2"], "en"), (["c2"], "vi")]


def test_stories_of_the_past_are_left_to_the_behavioural_interview():
    prepared = preparation(rows=[{**row, "type": "behavioral"} for row in ROWS])
    prepared.run()
    assert all(q.source == "generated" and q.type == "technical" for q in prepared.state.scenario.questions)


def test_bank_questions_in_another_language_are_translated():
    prepared = preparation(language="vi")
    prepared.run()
    first, *others = [q for q in prepared.state.scenario.questions if q.based_on]
    assert (first.question_id, first.source, first.based_on, first.text) == (
        "bank-c0-1", "generated", "bank-c0-1", "Câu hỏi đã dịch bank-c0-1?")
    assert len(others) == 2 and len(prepared.calls["translate_openers"]) == 1


def test_a_question_is_written_where_no_translation_is_usable():
    def untranslated(step, reply, data, attempt):
        if step == "translate_openers":
            for item, row in zip(reply["items"], data["questions"], strict=True):
                item["text"] = row["text"]

    prepared = preparation(language="vi", change=untranslated)
    prepared.run()
    assert "OPENING_TRANSLATION_FAILED" in prepared.state.warnings
    assert len(prepared.calls["translate_openers"]) == 2  # Asked again once.
    assert len(prepared.state.scenario.questions) == 9
    assert not any(q.based_on for q in prepared.state.scenario.questions)


@pytest.mark.parametrize("case, code", [
    ("timeout", "DEPENDENCY_UNAVAILABLE"), ("budget", "TOOL_BUDGET_EXCEEDED"),
    ("other level", "QUESTION_BANK_METADATA_MISMATCH"), ("not a row", "INVALID_QUESTION_BANK")])
def test_a_broken_question_bank_stops_the_preparation(case, code):
    prepared = preparation(budget=Budget(max_tools=2) if case == "budget" else None)
    search = prepared.dependencies.knowledge.search_questions
    if case == "timeout":
        search.side_effect = TimeoutError
    elif case != "budget":
        search.side_effect = None
        search.return_value = [bank_row(1, level="senior")] if case == "other level" else [{"text": "?"}]
    with pytest.raises(CoreError, match=code):
        prepared.run()
    assert prepared.state.status == "PREPARING" and prepared.state.scenario is None


# -- reading the documents ------------------------------------------------------------------------

def test_wrong_quotes_of_the_job_description_are_repaired():
    def invent(step, reply, data, attempt):
        if step == "profile" and attempt == 1:
            reply["required_competencies"][0]["quote"] = "Ten years of Go."
            reply["required_competencies"][1]["competency_id"] = "c9"

    prepared = preparation(change=invent)
    prepared.run()
    first, second = prepared.calls["profile"]
    assert "validation_error" not in first and second["validation_error"] == [
        "The JD does not contain the quote of c0.", "c9 is not a competency_id of framework."]
    assert [item.competency_id for item in prepared.state.profile.required_competencies] == [
        "c0", "c1", "c2", KAFKA]


def test_one_requirement_that_stays_wrong_does_not_cost_the_interview():
    def invent(step, reply, data, attempt):
        if step == "profile":
            reply["required_competencies"][1]["quote"] = "Ten years of Go."

    prepared = preparation(change=invent)
    prepared.run()
    assert len(prepared.calls["profile"]) == 3
    assert "c1" not in {section.competency_id for section in prepared.state.scenario.sections}


def test_nothing_the_job_asks_for_was_found():
    def invent(step, reply, data, attempt):
        for item in reply["required_competencies"]:
            item["quote"] = "Ten years of Go."

    with pytest.raises(CoreError, match="INVALID_PROFILE_EVIDENCE"):
        preparation(change=invent).run()


def test_citations_keep_the_exact_text_of_the_document():
    original = unicodedata.normalize("NFD", "Đã xây dựng  REST API.")
    profile = {**PROFILE, "evidence_in_cv": [
        {"competency_id": "c0", "strength": "strong", "quote": "Đã xây dựng REST API"},
        {"competency_id": "c0", "strength": "strong", "quote": "Dẫn dắt mười người."}]}
    prepared = preparation(cv=original, profile=profile)
    prepared.run()
    [evidence] = prepared.state.profile.evidence_in_cv
    assert evidence.source_ref.quote == original.rstrip(".") and evidence.source_ref.version == "1"
    assert prepared.state.warnings == ["PROFILE_EVIDENCE_DROPPED:c0"]
    assert cited(prepared.state.scenario.questions[0]) == original


# -- writing the questions ------------------------------------------------------------------------

LONG = "How would you test a REST service " + "and its many separate parts " * 8 + "?"


@pytest.mark.parametrize("wrong, problem", [
    ({"question": LONG}, "at most 32 words"),
    ({"question": "Bạn kiểm thử dịch vụ này thế nào?"}, "in English"),
    ({"question": "How old are you?"}, "protected personal attribute"),
    ({"question": "How do you handle task 2?"}, "asked already"),
    ({"quote": "Led ten people."}, "quote is not in the CV"),
    ({"quote": "Run Kafka consumers."}, "quote is not in the CV"),
    ({"answer_points": ["Only one."]}, "at least two points"),
    ({"slot": 99}, "No question was written"),
])
def test_a_question_the_application_cannot_ask_is_written_again(wrong, problem):
    def change(step, reply, data, attempt):
        if step == "write_questions" and attempt == 1:
            reply["questions"][2].update(wrong)

    prepared = preparation(change=change)
    prepared.run()
    first, second = prepared.calls["write_questions"]
    assert "rejected" not in first and [slot["slot"] for slot in second["slots"]] == [3]
    [rejected] = second["rejected"]
    assert rejected["slot"] == 3 and problem in rejected["problem"]
    assert len(second["accepted"]) == 5
    # Only what was written again is checked again.
    assert [[item["slot"] for item in call["questions"]] for call in prepared.calls["check_questions"]] == [
        [1, 2, 4, 5, 6], [3]]
    assert len(prepared.state.scenario.questions) == 9 and prepared.state.warnings == []


def test_a_question_the_second_reader_rejects_is_replaced_by_the_bank_in_the_end():
    def change(step, reply, data, attempt):
        if step == "check_questions":
            for item in reply["questions"]:
                if item["slot"] in (3, 6):
                    item.update(ok=False, problem="It implies that the candidate led a team.")

    prepared = preparation(change=change)
    with collect_events() as events:
        prepared.run()
    assert [[slot["slot"] for slot in call["slots"]] for call in prepared.calls["write_questions"]] == [
        [1, 2, 3, 4, 5, 6], [3, 6], [3, 6]]
    asked = prepared.state.scenario.questions
    # The line of the job description has no bank questions: the main topic takes its place.
    assert [q.question_id for q in asked if q.competency_id == "c0"] == [
        "written-1", "bank-c0-1", "bank-c0-2", "bank-c0-3", "bank-c0-4"]
    assert len(asked) == 9 and KAFKA not in {q.competency_id for q in asked}
    assert prepared.state.warnings == ["SCENARIO_BANK_FALLBACK:c0"]
    assert "Run Kafka consumers." in {line.quote for line in prepared.state.profile.other_requirements}
    assert KAFKA not in prepared.state.scenario_topics
    rejections = [event for event in events if event.name == "question_rejected"]
    assert len(rejections) == 6 and rejections[0].details["problem"].startswith("It implies")


@pytest.mark.parametrize("failing, rounds", [("check_questions", 1), ("write_questions", 2)])
def test_what_was_written_survives_a_model_that_stops_answering(failing, rounds):
    def change(step, reply, data, attempt):
        if step == "write_questions" and failing == step:
            if attempt > 1:
                raise CoreError("MODEL_UNAVAILABLE", retryable=True)
            reply["questions"].pop()
        elif step == failing:
            raise CoreError("MODEL_UNAVAILABLE", retryable=True)

    prepared = preparation(change=change)
    prepared.run()
    assert len(prepared.calls["write_questions"]) == rounds and len(prepared.state.scenario.questions) == 9


def test_no_question_at_all_is_an_error():
    def change(step, reply, data, attempt):
        if step == "write_questions":
            raise CoreError("MODEL_UNAVAILABLE", retryable=True)

    with pytest.raises(CoreError, match="MODEL_UNAVAILABLE"):
        preparation(change=change).run()


# -- the candidate's repositories -----------------------------------------------------------------

def repository(kind, text):
    ref = {"source_id": f"{kind}-1", "version": "a" * 40, "chunk_id": f"{kind}-chunk", "quote": text[:10]}
    return SourceDocument.model_validate({
        "source": {"source_id": f"{kind}-1", "version": "a" * 40, "kind": kind}, "complete": False, "redacted": True,
        "chunks": [{"ref": ref, "text": text, "label": f"GitHub {kind} · shop"}]})


def test_a_readme_only_helps_to_understand_the_cv():
    prepared = preparation()
    readme = AsyncMock(return_value={"documents": [repository("readme", "A shop with a queue.")]})
    prepared.dependencies.readme = SimpleNamespace(select_readme=readme)
    prepared.run()
    [data] = prepared.calls["write_questions"]
    assert data["readme"] == [{"label": "GitHub readme · shop", "text": "A shop with a queue."}]
    assert {slot["source"] for slot in data["slots"]} == {"cv", "job"}
    assert "readme" in {source.kind for source in prepared.state.source_scope.sources}


def test_an_interview_does_not_wait_for_a_readme_that_cannot_be_read():
    prepared = preparation()
    prepared.dependencies.readme = SimpleNamespace(select_readme=AsyncMock(side_effect=RuntimeError("GitHub is down")))
    prepared.run()
    assert prepared.state.warnings == ["README_UNAVAILABLE"]


def test_code_of_the_candidate_is_shown_with_its_question(monkeypatch):
    code = repository("code", "def create(order):\n    db.insert(order)")
    finding = CodeFinding(competency_id="c0", repository="me/shop", path="shop.py", start_line=1, end_line=2,
                          observation="Two requests insert the order twice.", question_angle="What about a retry?")
    unknown = finding.model_copy(update={"competency_id": "c9"})

    async def investigate(state, framework, bundle, ctx, budget, *_):
        assert budget.request_timeout == 15  # As long as every other call of the preparation.
        return [code], {"code-chunk": finding, "other": unknown}

    monkeypatch.setattr(planning, "investigate", investigate)
    prepared = preparation(budget=Budget(max_tools=15, max_requests=16, request_timeout=15))
    prepared.dependencies.code, prepared.dependencies.model.invoke_tools = object(), object()
    prepared.run()
    [slot] = [slot for slot in prepared.calls["write_questions"][0]["slots"] if slot["source"] == "code"]
    assert slot["code"].startswith("def create") and slot["question_angle"] == "What about a retry?"
    [question] = [q for q in prepared.state.scenario.questions if q.source_refs and q.source_refs[0].source_id == "code-1"]
    assert question.source_refs[0].chunk_id == "code-chunk" and question.competency_id == "c0"
    assert list(prepared.state.code_findings) == ["code-chunk"]


# -- what earlier interviews showed ---------------------------------------------------------------

def memory(**changes):
    return CandidateMemory(**{"candidate_id": "owner", "target_role": "Backend", "target_level": "junior",
                              "updated_at": "2026-12-01T00:00:00Z", "expires_at": "2027-03-01T00:00:00Z", **changes})


def with_memory(prepared, found):
    prepared.dependencies.memory = SimpleNamespace(memory_read=AsyncMock(return_value=found))
    prepared.run()
    return prepared


def test_a_second_interview_for_the_job_moves_on_to_its_other_lines():
    target = JobTarget(jd_id="jd", role="Backend", level="junior", last_practiced="2026-12-01T00:00:00Z", requirements=[
        JobRequirement(competency_id=KAFKA, title="Kafka consumers", weight=1, quote="Run Kafka consumers")])
    session = MemorySessionRecord(session_id="s1", date="2026-12-01T00:00:00Z", role="Backend", level="junior",
                                  scores={KAFKA: 4}, average_score=4)
    rust = job_line_id("Rust")
    proven = with_memory(preparation(duration_min=20), memory(job_targets=[target], sessions=[session]))
    assert [section.competency_id for section in proven.state.scenario.sections] == ["c0", rust, "c1", "c2"]
    # A line that went badly comes first, under the id and title it had.
    weak = with_memory(preparation(duration_min=20), memory(
        job_targets=[target], weak_competencies=[KAFKA], sessions=[session.model_copy(update={"scores": {KAFKA: 2}})]))
    assert [section.competency_id for section in weak.state.scenario.sections] == ["c0", KAFKA, "c1", "c2"]
    assert weak.state.memory_weak_competencies == [KAFKA]


def asked_before(prepared, *questions):
    prepared.dependencies.store = SimpleNamespace(asked_questions=AsyncMock(return_value=list(questions)))
    prepared.run()
    return [q.question_id for q in prepared.state.scenario.questions]


def bank_question(number, competency_id="c0", **changes):
    name = f"bank-{competency_id}-{number}"
    return Question(**{"question_id": name, "competency_id": competency_id, "source": name,
                       "text": f"Bank question {number}?", **changes})


def test_a_new_interview_brings_other_questions_than_the_ones_before():
    about_the_report = Question(question_id="written-3", competency_id="c0", source="generated", text="Why 9 s?",
                                source_refs=[{"source_id": "cv", "version": "0", "chunk_id": "old", "quote": "a report"}])
    prepared = preparation()
    ids = asked_before(prepared, bank_question(1), about_the_report,
                       bank_question(2, source="generated", based_on="bank-c0-2", question_id="translated"))
    assert [name for name in ids if name.startswith("bank-c0")] == ["bank-c0-3", "bank-c0-4"]
    [data] = prepared.calls["write_questions"]
    assert "Why 9 s?" in data["already_asked"] and "Bank question 1?" in data["already_asked"]
    prepared.dependencies.store.asked_questions.assert_awaited_once_with("owner", "technical")


def test_a_topic_whose_bank_questions_were_all_asked_gets_written_ones():
    used_up = [bank_question(number, key) for key in ("c0", "c1", "c2") for number in range(1, 6)]
    prepared = preparation()
    ids = asked_before(prepared, *used_up)
    assert len(ids) == 9 and all(name.startswith("written-") for name in ids)
    assert prepared.state.warnings == []

    # When one cannot be written, an old question is better than none.
    def nothing_good(step, reply, data, attempt):
        if step == "check_questions":
            for verdict in reply["questions"]:
                verdict.update(ok=verdict["slot"] != 1, problem="It is wrong.")

    ids = asked_before(preparation(change=nothing_good), *used_up)
    assert len(ids) == 9 and [name for name in ids if name.startswith("bank-")]


def test_a_question_in_both_languages_is_one_question():
    rows = [row for key in ("c0", "c1", "c2") for row in (
        bank_row(1, key), bank_row(1, key, "vi", question_id=f"bank-{key}-1-VI"))]
    prepared = preparation(rows=rows, language="vi")
    asked_before(prepared)
    assert [q.question_id for q in prepared.state.scenario.questions if q.bank_question_id] == [
        "bank-c0-1-VI", "bank-c1-1-VI", "bank-c2-1-VI"]
    # An interview in English asked it before.
    ids = asked_before(preparation(rows=rows, language="vi"), bank_question(1))
    assert [name for name in ids if name.startswith("bank-")] == ["bank-c1-1-VI", "bank-c2-1-VI"]


def test_an_unreadable_past_does_not_stop_the_interview():
    prepared = preparation()
    prepared.dependencies.store = SimpleNamespace(asked_questions=AsyncMock(side_effect=OSError("database")))
    prepared.run()
    assert prepared.state.warnings == []


@pytest.mark.parametrize("role, wishes", [("backend ", "Ask me about caching."), ("Data Engineer", None)])
def test_the_candidates_wishes_count_for_the_same_role(role, wishes):
    prepared = with_memory(preparation(), memory(target_role=role, candidate_note="Ask me about caching."))
    assert prepared.calls["write_questions"][0].get("wishes") == wishes


def test_a_question_about_the_last_interview_says_so():
    slot = Slot(slot=1, competency_id="c", competency="c", source="told", evidence="You moved the emails to a queue.")
    points = ["Names the cause.", "Explains the choice."]

    def draft(question):
        item = _Written(slot=1, quote="the emails", question=question, answer_points=points, topic="Queues")
        return _draft(item, slot, {"cv": [], "readme": [], "jd": []}, "en", [])
    assert 'Begin with "Last time you said"' in draft("What happens to these emails when the queue is full?")[1]
    written, problem = draft("Last time you said you moved the emails to a queue. What happens when it is full?")
    assert problem is None and written.refs == []


@pytest.mark.parametrize("topic, last, goes_on", [("c1", "s1", True), ("c9", "s1", False), ("c1", "s2", False)])
def test_one_question_goes_on_from_what_was_told_last_time(topic, last, goes_on):
    text = "You moved the emails to a queue."
    note = {"note_id": "s1-1", "session_id": "s1", "date": "2026-12-01T00:00:00Z", "competency_id": topic, "text": text}
    sessions = [MemorySessionRecord(session_id=sid, date=f"2026-12-0{sid[1]}T00:00:00Z", role="Backend", scores={"c0": 4})
                for sid in ("s1", "s2") if sid <= last]
    prepared = with_memory(preparation(), memory(told=[note], sessions=sessions))
    slots = [slot for slot in prepared.calls["write_questions"][0]["slots"] if slot["source"] == "told"]
    assert [slot["evidence"] for slot in slots] == ([text] if goes_on else [])
    checked = [item["said_last_time"] for item in prepared.calls["check_questions"][0]["questions"] if item["source"] == "told"]
    assert checked == ([text] if goes_on else [])
    assert len(prepared.state.scenario.questions) == 9


# -- through the API ------------------------------------------------------------------------------

def test_the_current_question_comes_with_the_words_it_is_about(memory_store):
    prepared = preparation(duration_min=10, profile={
        "required_competencies": PROFILE["required_competencies"][:2], "evidence_in_cv": PROFILE["evidence_in_cv"]})
    dependencies = prepared.dependencies
    reply, waits = dependencies.model.structured, []

    async def structured(messages, schema, budget):
        waits.append(budget.request_timeout)
        return await reply(messages, schema, budget)

    dependencies.model.structured = structured
    app = create_application(store=memory_store, source=dependencies.source, knowledge=dependencies.knowledge,
                             model=dependencies.model, settings=CoreSettings(mode="demo", max_tools=15))

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            issued = (await client.post("/api/v1/consent", json={"accepted": True})).json()
            auth = {"Authorization": f"Bearer {issued['token']}"}
            created = await client.post(
                "/core/v1/sessions", headers=dict(auth, **{"Idempotency-Key": "create"}),
                json=prepared.state.config.model_copy(update={"consent_ref": issued["consent_ref"]}).model_dump())
            assert created.status_code == 201, created.json()
            url = f"/core/v1/sessions/{created.json()['session_id']}"

            async def post(action, revision, **body):
                return await client.post(f"{url}/{action}", json=dict(expected_revision=revision, **body),
                                         headers=dict(auth, **{"Idempotency-Key": f"{action}-{revision}"}))

            assert (await post("start", 0)).status_code == 409
            ready = await post("prepare", 0)
            assert ready.status_code == 200, ready.json()
            ready = ready.json()
            assert ready["status"] == "READY" and ready["scenario_preview"]["language"] == "en"
            assert max(waits) <= 15  # Somebody waits for the interview.
            assert [row["competency_id"] for row in ready["scenario_preview"]["sections"]] == ["c0", "c1"]
            started = (await post("start", ready["revision"],
                                  scenario_digest=ready["scenario_preview"]["scenario_digest"])).json()
            first = {"kind": "cv", "quote": "Built REST services for a shop.", "label": None, "url": None, "code": None}
            assert started["question_id"] == "written-1" and started["citations"] == [first]
            assert "answer_points" not in started
            answered = await post("turns", started["revision"], answer="skip", answer_to_question_id="written-1",
                                  client_turn_id="answer")
            assert answered.status_code == 200, answered.json()
            advanced = answered.json()
            assert (advanced["question_id"], advanced["bank_question_id"], advanced["citations"]) == (
                "bank-c1-1", "bank-c1-1", [])
            paused = (await post("pause", advanced["revision"])).json()
            resumed = (await post("resume", paused["revision"])).json()
            reloaded = (await client.get(url, headers=auth)).json()
            assert {view["question_id"] for view in (paused, resumed, reloaded)} == {"bank-c1-1"}

    asyncio.run(run())
