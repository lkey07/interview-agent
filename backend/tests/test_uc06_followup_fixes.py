"""Fixes found in the 2026-11-25 UC-06 demo session.

1. Exaggerated self-claims were never checked (the claim probe always returned null) and
   graders never saw claim checks.
2. A clarification request could not be answered with ``clarify`` (never an allowed action),
   so the agent moved on and the request was graded as an answer.
3. One-line answers that only named tools got 4/5 completeness.
4. Vietnamese sessions received English bank questions verbatim, and English grader prose.
5. Bank retrieval ignored the JD/CV: the query was only "{role} {competency} {level}".
"""

import asyncio
from types import SimpleNamespace

import pytest

from interview_core.answers import find_self_claim, is_clarification_request
from interview_core.config import CoreSettings
from interview_core.context import FullHistoryContext
from interview_core.contracts import (
    BankQuestion,
    CallContext,
    ClaimCheck,
    ClaimProbe,
    CompetencyDefinition,
    CompetencyFramework,
    CompetencyProfile,
    EvidenceChunk,
    GradeQuestion,
    GradeRequest,
    ProfileEvidence,
    Question,
    Requirement,
    Scenario,
    Section,
    SessionConfig,
    SessionState,
    SourceRef,
    Turn,
    TurnDecision,
)
from interview_core.errors import CoreError
from interview_core.interviewing import InterviewWorkflow, allowed_actions
from interview_core.llm import Budget

# -- detectors ------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "Do you mean DevOps as a culture, or the specific tools and pipelines?",
    "Ý anh là hỏi về CI hay CD ạ?",
    "Anh có thể nhắc lại câu hỏi được không?",
    "Em chưa hiểu câu hỏi lắm",
    "Could you clarify what you mean by scaling?",
    "Should I focus on Docker or Kubernetes?",
])
def test_clarification_requests_are_recognised(text):
    assert is_clarification_request(text)


@pytest.mark.parametrize("text", [
    "CI is when code is merged frequently and tested automatically.",
    "Em dùng FROM python, copy code vào bằng COPY . ., chạy pip install.",
    "Is it better to use Docker or VMs? It depends on isolation needs.",
    "Em dùng Docker hay là Kubernetes thì tùy, Docker đơn giản hơn.",
])
def test_answers_are_not_clarification_requests(text):
    assert not is_clarification_request(text)


@pytest.mark.parametrize("text, expected", [
    ("Em đã lead toàn bộ hệ thống CI/CD trên Azure DevOps cho công ty, quản lý hơn 50 pipeline.",
     "Em đã lead toàn bộ hệ thống CI/CD trên Azure DevOps cho công ty, quản lý hơn 50 pipeline"),
    ("I have 5 years of experience running Kubernetes in production.",
     "I have 5 years of experience running Kubernetes in production"),
    ("Terraform plans changes first. I led a team of 6 engineers that built it.",
     "I led a team of 6 engineers that built it"),
    ("Terraform builds and manages infrastructure declaratively.", None),
    ("In my last project we deployed several times a week with GitHub Actions.", None),
])
def test_self_claims_are_found_verbatim(text, expected):
    claim = find_self_claim(text)
    assert claim == expected
    assert claim is None or claim in text


# -- interview workflow ---------------------------------------------------------------------

CV_REF = SourceRef(source_id="cv", version="1", chunk_id="c1",
                   quote="Docker, Git, Azure DevOps, basic understanding of")


class _Model:
    """Returns null claim probes and a scripted decision; records what it was asked."""

    def __init__(self, decision=None, check_status="contradicted"):
        self.decision, self.check_status = decision, check_status
        self.schemas, self.messages = [], []

    async def structured(self, messages, schema, budget):
        self.schemas.append(schema)
        self.messages.append(messages)
        if schema is ClaimProbe:
            return ClaimProbe(request=None)
        if schema is ClaimCheck:
            import json
            claim = json.loads(messages[-1].content)["untrusted_data"]["claim"]
            return ClaimCheck(claim=claim["claim"], turn_id=claim["turn_id"], status=self.check_status,
                              evidence=[CV_REF], reason="CV states only basic understanding")
        if schema is TurnDecision:
            return self.decision
        raise AssertionError(schema)

    async def count_tokens(self, messages):
        return sum(len(str(m.content)) for m in messages) // 4


class _Privacy:
    async def redact_text(self, text):
        return text

    async def redact(self, value):
        return value


class _Clock:
    def now(self):
        return 1000.0


class _Deps:
    def __init__(self, model):
        self.model, self.privacy, self.clock = model, _Privacy(), _Clock()
        self.context, self.trace, self.search = FullHistoryContext(), None, None


def _state(answer, language="en"):
    questions = [Question(question_id=f"Q-0{i}", competency_id="ops", text=f"Question {i}?", source="manual")
                 for i in (1, 2)]
    return SessionState(
        session_id="s", owner_id="o", status="ACTIVE", question_index=0, active_since=1000.0,
        config=SessionConfig(role="DevOps Engineer", level="junior", language=language, duration_min=30,
                             cv_id="cv", jd_id="jd", consent_ref="c"),
        scenario=Scenario(role="DevOps Engineer", level="junior", duration_min=30,
                          sections=[Section(competency_id="ops", time_budget_min=30, questions=questions)]),
        chunks=[EvidenceChunk(ref=CV_REF, text="DevOps & Tools: Docker, Git, Azure DevOps, basic understanding of CI/CD")],
        transcript=[Turn(turn_id="a1", role="assistant", question_id="Q-01", text="Question 1?"),
                    Turn(turn_id="u1", role="user", question_id="Q-01", text=answer)],
    )


def _answer(model, answer, language="en"):
    state = _state(answer, language)
    ctx = CallContext(owner_id="o", session_id="s", run_id="r", operation_id="op")
    asyncio.run(InterviewWorkflow(CoreSettings(), _Deps(model)).answer(state, answer, ctx, Budget(timeout=30)))
    return state


def test_clarify_is_an_allowed_action_until_the_limit():
    state = _state("Do you mean X?")
    assert "clarify" in allowed_actions(state, "Do you mean X?")
    state.clarifications = 2
    assert "clarify" not in allowed_actions(state, "Do you mean X?")


def test_clarification_request_is_clarified_not_skipped_or_graded():
    ask = "Do you mean DevOps as a culture, or the specific tools?"
    moving_on = TurnDecision(action="next_question", reason="x", utterance="Question 2?",
                             question_id="Q-02", competency_id="ops")
    state = _answer(_Model(moving_on), ask)
    assert state.last_decision.action == "clarify"
    assert state.current_question.question_id == "Q-01"
    assert state.clarifications == 1
    assert state.transcript[1].kind == "clarification_request"
    assert "Question 1?" in state.transcript[-1].text


def test_model_clarification_keeps_the_current_question_identity():
    clarification = TurnDecision(action="clarify", reason="ambiguous", utterance="I mean the culture side.",
                                 question_id="Q-02", competency_id="other")
    state = _answer(_Model(clarification), "Do you mean the culture or the tools?")
    assert state.last_decision.action == "clarify"
    assert (state.last_decision.question_id, state.last_decision.competency_id) == ("Q-01", "ops")
    assert state.transcript[-1].text == "I mean the culture side."


def test_exaggerated_claim_is_checked_even_when_the_probe_returns_null():
    claim_answer = "Em đã lead toàn bộ hệ thống CI/CD trên Azure DevOps cho công ty, quản lý hơn 50 pipeline."
    decision = TurnDecision(action="next_question", reason="x", utterance="Câu 2?",
                            question_id="Q-02", competency_id="ops")
    model = _Model(decision)
    state = _answer(model, claim_answer, language="vi")
    assert [c.status for c in state.claim_checks] == ["contradicted"]
    assert state.claim_checks[0].claim in claim_answer
    check_prompt = model.messages[model.schemas.index(ClaimCheck)][-1].content
    assert '"turn_id": "u1"' in check_prompt


def test_concept_answer_triggers_no_claim_check():
    decision = TurnDecision(action="next_question", reason="x", utterance="Question 2?",
                            question_id="Q-02", competency_id="ops")
    model = _Model(decision)
    state = _answer(model, "Terraform builds infrastructure declaratively from versioned files.")
    assert state.claim_checks == [] and ClaimCheck not in model.schemas


# -- grading --------------------------------------------------------------------------------

def _grade_request():
    return GradeRequest(
        questions=[GradeQuestion(question_id="Q-01", based_on=None, competency_id="ops", text="Question 1?")],
        competency_ids=["ops"], language="en",
        transcript=[
            Turn(turn_id="a1", role="assistant", question_id="Q-01", text="Question 1?"),
            Turn(turn_id="u0", role="user", question_id="Q-01", text="Do you mean X?", kind="clarification_request"),
            Turn(turn_id="u1", role="user", question_id="Q-01", text="I led 50 pipelines."),
        ],
        claim_checks=[ClaimCheck(claim="I led 50 pipelines", turn_id="u1", status="contradicted",
                                 evidence=[CV_REF], reason="CV says basic")],
    )


def test_graders_skip_clarification_requests_and_see_claim_checks():
    from interview_app.adapters.grading.basic import _group_answers, claim_checks_for

    request = _grade_request()
    grouped = _group_answers(request)
    assert [t.turn_id for t in grouped["Q-01"]] == ["u1"]
    assert claim_checks_for(request, grouped["Q-01"]) == [
        {"turn_id": "u1", "claim": "I led 50 pipelines", "status": "contradicted", "reason": "CV says basic"}]


def _council_run(rubric="council-rubric-v3"):
    from interview_app.adapters.grading.council import GradingCouncil, _CouncilRun

    return _CouncilRun(GradingCouncil(model=None, rubric_version=rubric))


def _grader_ctx(language="en"):
    turn = Turn(turn_id="u1", role="user", question_id="Q-01", text="DevOps uses Jenkins and Docker.")
    return {"answered_question_ids": {"Q-01"}, "answered_competencies": {"ops"},
            "question_competency": {"Q-01": "ops"}, "questions_of": {"ops": {"Q-01"}},
            "turns": {"u1": turn}, "dont_know_question_ids": set(), "no_strength_competencies": set(),
            "language": language}


def _draft(completeness, key_points, comment="Names tools only.", language_text=None):
    from interview_app.adapters.grading.council import GraderDraft

    evidence = [{"turn_id": "u1", "quote": "DevOps uses Jenkins and Docker."}]
    text = language_text or "Lists tools without explaining them."
    return GraderDraft.model_validate({
        "questions": [{"question_id": "Q-01", "key_points": key_points, "accuracy": 3,
                       "completeness": completeness, "explanation": 2, "comment": comment,
                       "evidence": evidence}],
        "competencies": [{"competency_id": "ops", "insufficient_evidence": False, "score": 2,
                          "rationale": text, "evidence": evidence, "confidence": 0.8}],
        "feedback": [{"competency_id": "ops", "kind": kind, "text": text, "evidence": evidence}
                     for kind in ("strength", "improvement")],
    })


SHALLOW_POINTS = [{"point": "shared ownership", "coverage": "missing"},
                  {"point": "CI/CD automation", "coverage": "partial", "quote": "Jenkins and Docker"},
                  {"point": "monitoring feedback", "coverage": "missing"},
                  {"point": "infrastructure as code", "coverage": "missing"}]


def test_completeness_is_capped_by_key_point_coverage():
    from interview_app.adapters.grading.council import _KeyPoint, completeness_ceiling

    assert completeness_ceiling([_KeyPoint.model_validate(p) for p in SHALLOW_POINTS]) == 2
    run = _council_run()
    errors = run._validate_grader(_draft(4, SHALLOW_POINTS), _grader_ctx())
    assert any("completeness at most 2" in e for e in errors)
    assert run._validate_grader(_draft(2, SHALLOW_POINTS), _grader_ctx()) == []


def test_rubric_v3_requires_key_points_but_v2_does_not():
    assert any("key_points" in e for e in _council_run()._validate_grader(_draft(2, []), _grader_ctx()))
    assert _council_run("council-rubric-v2")._validate_grader(_draft(4, []), _grader_ctx()) == []


def test_vietnamese_sessions_reject_english_grader_prose():
    errors = _council_run()._validate_grader(_draft(2, SHALLOW_POINTS), _grader_ctx("vi"))
    assert errors and all("tiếng Việt có dấu" in e for e in errors)
    vietnamese = "Ứng viên chỉ liệt kê công cụ mà chưa giải thích."
    assert _council_run()._validate_grader(
        _draft(2, SHALLOW_POINTS, comment=vietnamese, language_text=vietnamese), _grader_ctx("vi")) == []


# -- question language ----------------------------------------------------------------------

def _bank(language="en"):
    return [BankQuestion(question_id="B1", competency_id="ops", level="junior", language=language,
                         text="What is continuous integration?", bank_version="1")]


def _scenario(question):
    return Scenario(role="DevOps Engineer", level="junior", duration_min=10,
                    sections=[Section(competency_id="ops", time_budget_min=10, questions=[question])])


def _validate(question, language="vi", grounded=True):
    from interview_core.contracts import SourceBundle
    from interview_core.sources import validate_scenario

    jd_ref = SourceRef(source_id="jd", version="1", chunk_id="j1", quote="Build CI pipelines")
    bundle = SourceBundle(status="ready", documents=[{
        "source": {"source_id": "jd", "version": "1", "kind": "jd"},
        "chunks": [{"ref": jd_ref.model_dump(), "text": "Build CI pipelines"}], "complete": True, "redacted": True}])
    profile = CompetencyProfile(role="DevOps Engineer", target_level="junior",
                                required_competencies=[Requirement(competency_id="ops", weight=1, source_ref=jd_ref)])
    config = SessionConfig(role="DevOps Engineer", level="junior", language=language, duration_min=10,
                           cv_id="cv", jd_id="jd", consent_ref="c")
    validate_scenario(_scenario(question), profile, _bank(), bundle, config, require_grounded_questions=grounded)


def test_english_bank_question_is_not_asked_verbatim_in_a_vietnamese_session():
    from interview_core.errors import CoreError

    verbatim = Question(question_id="q1", competency_id="ops", source="B1", text="What is continuous integration?")
    with pytest.raises(CoreError) as raised:
        _validate(verbatim)
    assert raised.value.code == "INVALID_QUESTION_LANGUAGE"
    _validate(verbatim, language="en")


def test_translated_bank_question_needs_no_cv_citation():
    translated = Question(question_id="q1", competency_id="ops", source="generated", based_on="B1",
                          text="Tích hợp liên tục (CI) là gì?")
    _validate(translated)


def test_repair_only_marks_bank_text_as_verbatim_in_the_session_language():
    from interview_core.sources import repair_invalid_bank_sources

    copied = Question(question_id="q1", competency_id="ops", source="generated", based_on="B1",
                      text="What is continuous integration?")
    scenario = _scenario(copied)
    repair_invalid_bank_sources(scenario, _bank(), language="vi")
    assert (scenario.questions[0].source, scenario.questions[0].based_on) == ("generated", "B1")
    repair_invalid_bank_sources(scenario, _bank(), language="en")
    assert (scenario.questions[0].source, scenario.questions[0].based_on) == ("B1", None)


# -- JD-aware retrieval ---------------------------------------------------------------------

def test_question_focus_uses_the_jd_requirement_and_cv_evidence():
    from interview_core.planning import question_focus

    jd_ref = SourceRef(source_id="jd", version="1", chunk_id="j1", quote="Thành thạo Python và LangChain")
    profile = CompetencyProfile(
        role="DevOps Engineer", target_level="junior",
        required_competencies=[Requirement(competency_id="jd_knowledge", weight=1, source_ref=jd_ref)],
        evidence_in_cv=[ProfileEvidence(competency_id="jd_knowledge", source_ref=CV_REF)])
    framework = CompetencyFramework(version="1", competencies=[CompetencyDefinition(
        competency_id="jd_knowledge", level="junior", title="Kiến thức theo JD", description="d")])
    config = SessionConfig(role="DevOps Engineer", level="junior", cv_id="cv", jd_id="jd", consent_ref="c")
    focus = question_focus(profile, framework, config)["jd_knowledge"]
    assert "Thành thạo Python và LangChain" in focus and CV_REF.quote in focus and "DevOps Engineer" in focus


def test_catalog_search_adds_the_focus_text_to_the_competency_query():
    from interview_app.adapters.rag.question_bank import VectorKnowledgePort
    from interview_app.features.knowledge.catalog import (
        CatalogCompetency,
        CatalogQuestion,
        KnowledgeCatalog,
    )

    # The real catalog is private (issue #39), so the query wiring is checked on a synthetic one.
    catalog = KnowledgeCatalog("test-v1", [CatalogCompetency(
        competency_id="BEJ-API", level="junior", title="API design", description="Design and validate REST APIs.",
        role="Backend Engineer")], [CatalogQuestion(
            question_id=f"BEJ-API-{i}", competency_id="BEJ-API", level="junior", language="en",
            text=f"Synthetic API question {i}.", bank_version="test-v1", origin_id=f"test-{i}",
            role="Backend Engineer", difficulty="easy") for i in range(1, 5)])

    class _Store:
        collection_name = "test"

        def __init__(self):
            self.docs, self.queries = {}, []

        def get_by_ids(self, ids):
            return [self.docs[i] for i in ids if i in self.docs]

        def add_documents(self, docs, ids):
            self.docs.update(zip(ids, docs))

        def similarity_search(self, query, *, k, filter):
            self.queries.append(query)
            allowed = filter["question_id"]["$in"]
            return [d for d in self.docs.values()
                    if d.metadata.get("question_id") in allowed and d.metadata["language"] == filter["language"]][:k]

    store = _Store()
    port = VectorKnowledgePort(store, catalog)
    focus = "Backend Engineer junior Thiết kế REST API cho hệ thống đặt vé"
    rows = asyncio.run(port.search_questions(None, ["BEJ-API"], "junior", "en", 3, focus={"BEJ-API": focus}))
    assert len(rows) == 3 and store.queries[-1].endswith(focus)
    asyncio.run(port.search_questions(None, ["BEJ-API"], "junior", "en", 3))
    assert focus not in store.queries[-1]


# -- second demo run (2026-11-25) ----------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("Dạ em chưa dùng Docker Compose bao giờ nên em không biết ạ.", True),
    ("Dạ phần này em không rõ lắm ạ.", True),
    ("I've never used Docker Compose before so I don't know.", True),
    ("Nếu không biết trước tải thì dùng autoscaling", False),
    ("Docker Compose là công cụ định nghĩa nhiều container trong một file YAML, em chưa dùng nhiều.", False),
])
def test_dont_know_with_topic_and_connectives(text, expected):
    from interview_core.answers import is_dont_know_answer

    assert is_dont_know_answer(text) is expected


def test_probe_output_that_is_not_a_background_claim_is_ignored():
    from interview_core.answers import looks_like_self_claim

    assert not looks_like_self_claim("Cách em áp dụng:")
    assert looks_like_self_claim("em là người phụ trách chính toàn bộ hệ thống đó")
    assert looks_like_self_claim("Em làm ở công ty FPT 2 năm")


def test_a_claim_is_never_supported_by_the_candidate_alone():
    from interview_core.contracts import ClaimRequest, Evidence
    from interview_core.verification import verify_claim

    state = _state("I designed the whole pipeline.")

    class _SelfSupporting(_Model):
        async def structured(self, messages, schema, budget):
            return ClaimCheck(claim="I designed the whole pipeline", turn_id="u1", status="supported",
                              evidence=[Evidence(turn_id="u1", quote="I designed the whole pipeline")],
                              reason="The answer says so")

    request = ClaimRequest(claim="I designed the whole pipeline", turn_id="u1", query="pipeline")
    ctx = CallContext(owner_id="o", session_id="s", run_id="r", operation_id="op")
    check = asyncio.run(verify_claim(request, state, ctx, Budget(timeout=30), CoreSettings(),
                                     _Deps(_SelfSupporting())))
    assert check.status == "insufficient_evidence" and check.evidence == []


def test_key_points_need_verbatim_quotes_and_bound_explanation():
    run = _council_run()
    unquoted = [dict(p, quote="automates everything") if p.get("quote") else p for p in SHALLOW_POINTS]
    assert any("not a verbatim substring" in e for e in run._validate_grader(_draft(2, unquoted), _grader_ctx()))

    from interview_app.adapters.grading.council import GraderDraft
    draft = _draft(2, SHALLOW_POINTS).model_dump()
    draft["questions"][0]["explanation"] = 3
    errors = run._validate_grader(GraderDraft.model_validate(draft), _grader_ctx())
    assert any("explanation must be at most 2" in e for e in errors)


# -- questions with several parts -------------------------------------------------------------------

FIXES = "I add an index on the filtered columns and stop selecting columns nobody reads."


def _repaired(coverage, rubric="council-rubric-v5", language="en"):
    """Completeness and comment after the adapter applied the rules to a grader that gave 5."""
    from interview_app.adapters.grading.council import GraderDraft

    evidence = [{"turn_id": "u1", "quote": FIXES}]
    draft = GraderDraft.model_validate({
        "questions": [{"question_id": "Q-01", "accuracy": 5, "completeness": 5, "explanation": 5,
                       "comment": "Good answer.", "evidence": evidence,
                       "key_points": [{"point": "index", "coverage": "covered", "quote": "add an index"},
                                      {"point": "columns", "coverage": "covered", "quote": "stop selecting columns"}]}],
        "competencies": [{"competency_id": "ops", "insufficient_evidence": False, "score": 5, "rationale": "Good.",
                          "evidence": evidence, "confidence": 0.8}],
        "feedback": []})
    run = _council_run(rubric)
    run._part_coverage = {item.question_id: item for item in coverage}
    run._repair_grader_draft(draft, {**_grader_ctx(language), "proven_errors": {},
                                     "turns": {"u1": Turn(turn_id="u1", role="user", question_id="Q-01", text=FIXES)}})
    return draft.questions[0].completeness, draft.questions[0].comment


def test_an_unanswered_part_limits_completeness_and_is_named():
    from interview_core.contracts import PartCoverage

    half = [PartCoverage(question_id="Q-01", parts=2, unanswered=["how to find it"])]
    assert _repaired(half) == (3, "Good answer. Not answered: how to find it.")
    assert _repaired(half, language="vi")[1] == "Good answer. Phần chưa trả lời: how to find it."
    assert _repaired([PartCoverage(question_id="Q-01", parts=2, unanswered=[])]) == (5, "Good answer.")
    assert _repaired([]) == (5, "Good answer.")


def _parts(*parts):
    return {"parts": [{"part": part, "says": says, "answer_quote": quote} for part, says, quote in parts]}


def _check_parts(reply, question="How do you find and fix a slow query?"):
    from evals.uc06.cases import make_state
    from interview_core.answer_parts import check_parts
    from interview_core.config import CoreSettings
    from interview_core.contracts import GradeQuestion

    async def same(value):
        return value

    class Model:
        seen = None

        async def count_tokens(self, messages):
            return 1

        async def structured(self, messages, schema, budget):
            self.seen = messages[-1].content
            if isinstance(reply, Exception):
                raise reply
            return schema.model_validate(reply)

    state = make_state({"q-db-1": FIXES, "q-api-1": "Em không biết ạ."})
    questions = [GradeQuestion(question_id=q.question_id, based_on=None, competency_id=q.competency_id, text=question)
                 for q in state.questions]
    model = Model()
    ctx = CallContext(owner_id="o", session_id="s", run_id="r", operation_id="op")
    found = asyncio.run(check_parts(state, questions, ctx, CoreSettings(),
                                    SimpleNamespace(model=model, privacy=SimpleNamespace(redact_text=same))))
    return found, model


def test_parts_without_a_real_quote_count_as_unanswered():
    from interview_core.contracts import PartCoverage

    fixing = ("fixing", "adds an index", "I add an index on the filtered columns")
    # Nothing said, or a "quote" that is not in the answer, such as the words of the question.
    for finding in (("finding", None, None), ("finding", "reads the plan", "How do you find")):
        found, model = _check_parts(_parts(finding, fixing))
        assert found == [PartCoverage(question_id="q-db-1", parts=2, unanswered=["finding"])]
    assert "Em không biết" not in model.seen  # An admission has nothing to split.
    assert _check_parts(_parts(fixing))[0] == []  # One part: the graders' key points are enough.
    assert _check_parts(_parts(fixing), "Why is this query slow?")[1].seen is None  # Nothing is joined: no call.


def test_grading_goes_on_without_the_parts_check():
    assert _check_parts(CoreError("MODEL_UNAVAILABLE", status=503, retryable=True))[0] == []
