"""Rules the application applies to what a grader wrote, whatever the grader thinks of them."""

import asyncio
from types import SimpleNamespace

import pytest
from council_fakes import make_state
from test_answer_kinds import DONT_KNOW_LONG, POLITE_SKIP
from test_interviewer_decisions import CONCEPT

from interview_app.adapters.grading.council import (
    GraderDraft,
    GradingCouncil,
    _CouncilRun,
    _KeyPoint,
    _merge_evidence,
    completeness_ceiling,
    near_question_average,
)
from interview_app.adapters.grading.rules import (
    dont_know_question_ids,
    group_answers,
    question_was_skipped,
)
from interview_core.answer_parts import check_parts
from interview_core.answers import feedback_coverage_ok, optional_strength_ids
from interview_core.config import CoreSettings
from interview_core.contracts import (
    Evidence,
    GradeQuestion,
    GradeRequest,
    PartCoverage,
    Turn,
)
from interview_core.errors import CoreError
from interview_core.quotes import locate_in_any, locate_quote

# -- which answers are graded ------------------------------------------------------------------------


def _grade_request():
    return GradeRequest(
        questions=[GradeQuestion(question_id="Q-01", based_on=None, competency_id="ops", text="Question 1?")],
        competency_ids=["ops"], language="en",
        transcript=[
            Turn(turn_id="a1", role="assistant", question_id="Q-01", text="Question 1?"),
            Turn(turn_id="u0", role="user", question_id="Q-01", text="Do you mean X?", kind="clarification_request"),
            Turn(turn_id="u1", role="user", question_id="Q-01", text="I led 50 pipelines."),
        ],
    )


def test_graders_skip_clarification_requests():
    assert [t.turn_id for t in group_answers(_grade_request())["Q-01"]] == ["u1"]


def test_grading_uses_the_stored_turn_kind():
    request = GradeRequest(
        questions=[GradeQuestion(question_id=q, based_on=None, competency_id="ops", text=f"{q}?")
                   for q in ("Q-01", "Q-02", "Q-03")],
        competency_ids=["ops"], language="vi",
        transcript=[
            Turn(turn_id="u1", role="user", question_id="Q-01", text=DONT_KNOW_LONG, kind="dont_know"),
            Turn(turn_id="u2", role="user", question_id="Q-02", text=POLITE_SKIP, kind="skip"),
            Turn(turn_id="u3", role="user", question_id="Q-03", text=CONCEPT),
        ],
    )
    grouped = group_answers(request)
    assert grouped["Q-02"] == [] and question_was_skipped(request.transcript, "Q-02")
    assert dont_know_question_ids(grouped) == {"Q-01"}


def test_a_fragment_does_not_hide_an_admission():
    def turns(*texts):
        return [Turn(turn_id=f"u{i}", role="user", question_id="q", text=text) for i, text in enumerate(texts)]

    assert dont_know_question_ids({"q": turns("Ô là", "Tôi chưa nghĩ ra.")}) == {"q"}
    assert dont_know_question_ids({"q": turns("Index giúp tìm nhanh.", "Tôi chưa nghĩ ra.")}) == set()
    assert dont_know_question_ids({"q": turns("Ô là")}) == set()


# -- quotes ------------------------------------------------------------------------------------------

CODE = ('lora_config = LoraConfig(\n    r=16,\n    lora_alpha=32,\n    lora_dropout=0.05,\n'
        '    target_modules=["q_proj", "v_proj"],\n    bias="none",\n)')
LIST = ('Dựa trên điểm đó, nó chia ra ba trường hợp:\n\n- **Correct:** tài liệu tốt thì tinh lọc lại.\n'
        '- **Incorrect:** tài liệu đều kém thì bỏ đi.')


@pytest.mark.parametrize("text, quote", [
    (CODE, 'lora_dropout=0.05, target_modules=["q_proj", "v_proj"], bias="none"'),
    (CODE, 'lora_dropout=0.05, ... bias="none"'),
    (CODE, 'lora_dropout=0.05 … bias=“none”'),
    (LIST, 'nó chia ra ba trường hợp: Correct: tài liệu tốt thì tinh lọc lại'),
    (LIST, 'tinh lọc lại. Incorrect: tài liệu đều kém'),
    (LIST, 'CORRECT: TÀI LIỆU TỐT'),
])
def test_loose_quotes_map_back_to_the_exact_answer_text(text, quote):
    exact = locate_quote(quote, text)
    assert exact is not None and exact in text


@pytest.mark.parametrize("quote", ["không có trong câu trả lời", "Dựa ... kém", ""])
def test_absent_or_ambiguous_quotes_are_rejected(quote):
    assert locate_quote(quote, LIST) is None


def test_a_quote_may_join_the_answers_to_a_question_and_its_follow_up():
    answers = ["Em sẽ thêm `role` với `tabIndex` vào thẻ div ạ.", "Em bắt thêm sự kiện `keydown` để nhận phím Enter."]
    assert locate_in_any("thêm role với tabIndex", answers) == "thêm `role` với `tabIndex"
    joined = locate_in_any("thêm role với tabIndex... bắt thêm sự kiện keydown để nhận phím Enter", answers)
    assert joined == "bắt thêm sự kiện `keydown` để nhận phím Enter"
    for made_up in ("thêm role với tabIndex... thêm aria-label", "bắt thêm sự kiện keydown... thêm role", "", None):
        assert locate_in_any(made_up, answers) is None


def test_merge_evidence_keeps_longest_overlapping_quote():
    items = [Evidence(turn_id="t1", quote="tăng số epoch"),
             Evidence(turn_id="t1", quote="Em sẽ tăng số epoch lên"),
             Evidence(turn_id="t2", quote="tăng số epoch"),
             Evidence(turn_id="t1", quote="tăng số epoch"),
             Evidence(turn_id="t1", quote="Dataset")]
    merged = _merge_evidence(items)
    assert [(e.turn_id, e.quote) for e in merged] == [
        ("t1", "Em sẽ tăng số epoch lên"), ("t2", "tăng số epoch"), ("t1", "Dataset")]
    assert len(_merge_evidence(items, limit=2)) == 2


# -- scores ------------------------------------------------------------------------------------------


def test_a_competency_scores_around_the_average_of_its_questions():
    def question(*dims):
        return SimpleNamespace(**dict(zip(("accuracy", "completeness", "explanation"), dims)))

    strong, unknown = question(5, 5, 5), question(1, 1, 1)
    assert near_question_average(2, [strong, unknown]) == 3
    assert near_question_average(5, [strong, unknown]) == 3
    good = question(5, 4, 4)
    assert [near_question_average(score, [good, unknown]) for score in (1, 2, 3, 4)] == [2, 2, 3, 3]
    # Insufficient evidence stays; one question keeps the grader's overall judgement.
    assert near_question_average(0, [strong, unknown]) == 0
    assert near_question_average(2, [strong]) == 2


def _ctx():
    turns = {
        "t1": Turn(turn_id="t1", role="user", question_id="Q1", text=CODE),
        "t2": Turn(turn_id="t2", role="user", question_id="Q2",
                   text="Dạ em chưa dùng FlashAttention bao giờ nên em không biết ạ."),
    }
    return {
        "turns": turns,
        "answered_question_ids": {"Q1", "Q2"},
        "answered_competencies": {"know"},
        "question_competency": {"Q1": "know", "Q2": "know"},
        "questions_of": {"know": {"Q1", "Q2"}},
        "dont_know_question_ids": {"Q2"},
        "no_strength_competencies": set(),
        "language": "vi",
    }


def _draft():
    return GraderDraft.model_validate({
        "questions": [
            {"question_id": "Q1", "accuracy": 5, "completeness": 5, "explanation": 5,
             "comment": "Cấu hình đúng nhưng có một lỗi nhỏ.",
             "evidence": [{"turn_id": "t1", "quote": "lora_dropout=0.05, target_modules"}],
             "errors_found": ["Một lỗi nhỏ về tham số."],
             "key_points": [
                 {"point": "Đặt rank", "coverage": "covered", "quote": "r=16, lora_alpha=32"},
                 {"point": "Dropout", "coverage": "covered", "quote": "dropout không có trong bài"},
                 {"point": "Target modules", "coverage": "missing", "quote": None},
             ]},
            {"question_id": "Q2", "accuracy": 2, "completeness": 1, "explanation": 1,
             "comment": "Ứng viên nói không biết.", "evidence": [{"turn_id": "t2", "quote": "không biết"}]},
        ],
        "competencies": [{"competency_id": "know", "insufficient_evidence": False, "score": 5,
                          "rationale": "Hiểu LoRA khá tốt.", "evidence": [], "confidence": 0.8}],
        "feedback": [
            {"competency_id": "know", "kind": "improvement", "text": "Cần tìm hiểu FlashAttention.",
             "evidence": [{"turn_id": "t2", "quote": "không biết"}]},
            {"competency_id": "know", "kind": "improvement", "text": "Bản trùng lặp.",
             "evidence": [{"turn_id": "t2", "quote": "không biết"}]},
        ],
    })


def test_rubric_rules_are_applied_instead_of_sent_back():
    run = _council_run()
    draft, ctx = _draft(), _ctx()
    run._repair_grader_draft(draft, ctx)
    q1, q2 = draft.questions
    assert q1.accuracy == 3                                   # errors listed -> cap
    assert q1.key_points[0].quote in CODE                     # loose quote mapped to the answer
    assert q1.key_points[1].coverage == "missing"             # unshowable coverage does not count
    assert q1.completeness <= 3 and q1.evidence[0].quote in CODE
    assert (q2.accuracy, q2.completeness, q2.explanation) == (1, 1, 1)
    competency = draft.competencies[0]
    assert competency.score == 3 and competency.evidence      # don't-know cap, evidence borrowed
    assert len(draft.feedback) == 1                           # duplicate dropped
    assert run._validate_grader(draft, ctx) == []


def _council_run():
    return _CouncilRun(GradingCouncil(model=None))


def _grader_ctx(language="en"):
    turn = Turn(turn_id="u1", role="user", question_id="Q-01", text="DevOps uses Jenkins and Docker.")
    return {"answered_question_ids": {"Q-01"}, "answered_competencies": {"ops"},
            "question_competency": {"Q-01": "ops"}, "questions_of": {"ops": {"Q-01"}},
            "turns": {"u1": turn}, "dont_know_question_ids": set(), "no_strength_competencies": set(),
            "language": language}


def _ops_draft(completeness, key_points, comment="Names tools only.", language_text=None):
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


def _applied(draft):
    """The question of a draft after the rules, and nothing left to send back."""
    run, ctx = _council_run(), {**_grader_ctx(), "proven_errors": {}}
    run._repair_grader_draft(draft, ctx)
    assert run._validate_grader(draft, ctx) == []
    return draft.questions[0]


SHALLOW_POINTS = [{"point": "shared ownership", "coverage": "missing"},
                  {"point": "CI/CD automation", "coverage": "partial", "quote": "Jenkins and Docker"},
                  {"point": "monitoring feedback", "coverage": "missing"},
                  {"point": "infrastructure as code", "coverage": "missing"}]


def test_completeness_is_capped_by_key_point_coverage():
    assert completeness_ceiling([_KeyPoint.model_validate(p) for p in SHALLOW_POINTS]) == 2
    assert _applied(_ops_draft(4, SHALLOW_POINTS)).completeness == 2
    assert _applied(_ops_draft(1, SHALLOW_POINTS)).completeness == 1


def test_a_grader_must_say_which_points_it_looked_for():
    assert any("key_points" in e for e in _council_run()._validate_grader(_ops_draft(2, []), _grader_ctx()))


def test_key_points_need_words_of_the_answer_and_limit_the_explanation():
    unquoted = [dict(p, quote="automates everything") if p.get("quote") else p for p in SHALLOW_POINTS]
    assert {p.coverage for p in _applied(_ops_draft(2, unquoted)).key_points} == {"missing"}

    draft = _ops_draft(2, SHALLOW_POINTS)
    draft.questions[0].explanation = 4  # Nothing is fully covered, so there is little to explain well.
    assert _applied(draft).explanation == 2


# -- questions with several parts --------------------------------------------------------------------


FIXES = "I add an index on the filtered columns and stop selecting columns nobody reads."


def _repaired(coverage, language="en"):
    """Completeness and comment after the adapter applied the rules to a grader that gave 5."""
    evidence = [{"turn_id": "u1", "quote": FIXES}]
    draft = GraderDraft.model_validate({
        "questions": [{"question_id": "Q-01", "accuracy": 5, "completeness": 5, "explanation": 5,
                       "comment": "Good answer.", "evidence": evidence,
                       "key_points": [{"point": "index", "coverage": "covered", "quote": "add an index"},
                                      {"point": "columns", "coverage": "covered", "quote": "stop selecting columns"}]}],
        "competencies": [{"competency_id": "ops", "insufficient_evidence": False, "score": 5, "rationale": "Good.",
                          "evidence": evidence, "confidence": 0.8}],
        "feedback": []})
    run = _council_run()
    run._part_coverage = {item.question_id: item for item in coverage}
    run._repair_grader_draft(draft, {**_grader_ctx(language), "proven_errors": {},
                                     "turns": {"u1": Turn(turn_id="u1", role="user", question_id="Q-01", text=FIXES)}})
    return draft.questions[0].completeness, draft.questions[0].comment


def test_an_unanswered_part_limits_completeness_and_is_named():
    half = [PartCoverage(question_id="Q-01", parts=2, unanswered=["how to find it?"])]
    assert _repaired(half) == (3, "Good answer. Not answered: how to find it.")
    assert _repaired(half, language="vi")[1] == "Good answer. Phần chưa trả lời: how to find it."
    assert _repaired([PartCoverage(question_id="Q-01", parts=2, unanswered=[])]) == (5, "Good answer.")
    assert _repaired([]) == (5, "Good answer.")


def _parts(*parts):
    return {"parts": [{"part": part, "says": says, "answer_quote": quote} for part, says, quote in parts]}


def _check_parts(reply, question="How do you find and fix a slow query?", then=None):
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
    if then:
        state.transcript.append(Turn(turn_id="u9", role="user", question_id="q-db-1", text=then))
    questions = [GradeQuestion(question_id=q.question_id, based_on=None, competency_id=q.competency_id, text=question)
                 for q in state.questions]
    model = Model()
    found = asyncio.run(check_parts(state, questions, CoreSettings(),
                                    SimpleNamespace(model=model, privacy=SimpleNamespace(redact_text=same))))
    return found, model


def test_parts_without_a_real_quote_count_as_unanswered():
    fixing = ("fixing", "adds an index", "I add an index on the filtered columns")
    # Nothing said, or a "quote" that is not in the answer, such as the words of the question.
    for finding in (("finding", None, None), ("finding", "reads the plan", "How do you find")):
        found, model = _check_parts(_parts(finding, fixing))
        assert found == [PartCoverage(question_id="q-db-1", parts=2, unanswered=["finding"])]
    assert "Em không biết" not in model.seen  # An admission has nothing to split.
    assert _check_parts(_parts(fixing))[0] == []  # One part: the graders' key points are enough.
    assert _check_parts(_parts(fixing), "Why is this query slow?")[1].seen is None  # Nothing is joined: no call.


def test_a_part_may_be_answered_in_the_first_answer_and_the_follow_up_together():
    fixing = ("fixing", "adds an index and checks it", "I add an index on the filtered columns... compare the plan again")
    found, _ = _check_parts(_parts(("finding", None, None), fixing), then="Then I compare the plan again.")
    assert found == [PartCoverage(question_id="q-db-1", parts=2, unanswered=["finding"])]


def test_grading_goes_on_without_the_parts_check():
    assert _check_parts(CoreError("MODEL_UNAVAILABLE", status=503, retryable=True))[0] == []


# -- the words of the report -------------------------------------------------------------------------


def test_graders_write_in_the_language_of_the_interview():
    errors = _council_run()._validate_grader(_ops_draft(2, SHALLOW_POINTS), _grader_ctx("vi"))
    assert errors and all("tiếng Việt có dấu" in e for e in errors)
    vietnamese = "Ứng viên chỉ liệt kê công cụ mà chưa giải thích."
    assert _council_run()._validate_grader(
        _ops_draft(2, SHALLOW_POINTS, comment=vietnamese, language_text=vietnamese), _grader_ctx("vi")) == []


def test_feedback_coverage_rules():
    ok = feedback_coverage_ok
    both = [("A", "strength"), ("A", "improvement")]
    assert ok(both, {"A"})
    assert not ok([("A", "improvement")], {"A"})                               # strength required
    assert ok([("A", "improvement")], {"A"}, optional_strength_ids={"A"})       # scored 1: optional
    assert ok(both, {"A"}, optional_strength_ids={"A"})
    assert ok([("A", "improvement")], {"A"}, no_strength_ids={"A"})             # only "I don't know"
    assert not ok(both, {"A"}, no_strength_ids={"A"})                           # no invented praise
    assert not ok([("A", "strength")], {"A"}, optional_strength_ids={"A"})      # improvement required
    assert ok([("A", "strength")], {"A"}, optional_improvement_ids={"A"})       # scored 5: optional
    assert not ok(both + [("A", "strength")], {"A"})                            # duplicates
    assert not ok(both + [("B", "improvement")], {"A"})                         # unknown competency


def test_strength_is_optional_for_competencies_scored_two_or_lower():
    ids = optional_strength_ids([("a", 1), ("b", 2), ("c", 3), ("d", None)])
    assert ids == {"a", "b"}
    assert feedback_coverage_ok([("b", "improvement")], {"b"}, optional_strength_ids=ids)
    assert not feedback_coverage_ok([("c", "improvement")], {"c"}, optional_strength_ids=ids)
