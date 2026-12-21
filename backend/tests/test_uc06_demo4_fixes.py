"""Fixes found in the 2026-11-28 UC-06 demo run (Data Engineer, middle, 8 questions).

A. The interviewer model often answered ``next_section`` without question IDs; the contract
   rejected it and every such turn cost two failed model calls before a valid decision.
B. A CV-contradicted claim ("em là tech lead của team 6 người…") was checked but never asked
   about: the interviewer moved straight on.
C. A long, polite "I don't know" (with background and "có nghe qua X nhưng không rõ…") was
   graded 2/2/2 instead of 1/1/1, and a polite skip with a reason ("…để thời gian cho các câu
   sau") was graded 1/1/1 as an answer instead of being left ungraded.
D. The closing message "Phiên luyện đã kết thúc." showed the last question's CV/JD source.
E. A competency scored 2 had to have a strength, so the grader praised a misconception.
"""

import pytest
from test_uc06_followup_fixes import CV_REF, _answer, _Model, _state

from interview_app.adapters.grading.basic import (
    _dont_know_question_ids,
    _group_answers,
    _question_was_skipped,
)
from interview_core.answers import (
    answer_kind,
    feedback_coverage_ok,
    optional_strength_ids,
)
from interview_core.config import CoreSettings
from interview_core.contracts import (
    GradeQuestion,
    GradeRequest,
    SourceScope,
    Turn,
    TurnDecision,
)
from interview_core.interviewing import apply_decision
from interview_core.service import CoreService

DONT_KNOW_LONG = (
    "Dạ thật lòng thì phần streaming em chưa làm thực tế bao giờ ạ. Các project của em toàn chạy batch "
    "theo lịch trên Databricks, em chưa đụng tới Kafka hay Structured Streaming nên em không biết xử lý "
    "late data với thứ tự sự kiện cụ thể ra sao. Em có nghe qua chữ watermark nhưng không rõ nó hoạt động "
    "thế nào."
)
POLITE_SKIP = ("Dạ câu này em xin phép bỏ qua ạ, em muốn để thời gian cho các câu sau. "
               "Mình chuyển sang câu tiếp theo được không ạ?")
FABRICATED = (
    "Dạ ở công ty cũ em là tech lead của team 6 người, em trực tiếp dẫn dắt dự án migrate toàn bộ data "
    "lake khoảng 50TB từ Delta Lake sang Apache Iceberg trên production cho hệ thống ngân hàng. Iceberg "
    "có hidden partitioning và partition evolution."
)
CONCEPT = "Iceberg has hidden partitioning and partition evolution, so readers need not filter on partition columns."


def _decision(action, **extra):
    return TurnDecision(action=action, reason="x", utterance="Next?", **extra)


# -- A. routing decisions without question IDs ---------------------------------------------------

def test_routing_decision_without_question_ids_is_accepted():
    state = _answer(_Model(_decision("next_question")), CONCEPT)
    assert state.question_index == 1
    assert (state.last_decision.question_id, state.last_decision.utterance) == ("Q-02", "Question 2?")


def test_follow_up_with_wrong_ids_keeps_the_current_question():
    span = "hidden partitioning"
    decision = _decision("follow_up", referenced_answer_span=span, question_id="Q-09", competency_id="x")
    state = _answer(_Model(decision), CONCEPT)
    assert state.last_decision.action == "follow_up"
    assert (state.last_decision.question_id, state.last_decision.competency_id) == ("Q-01", "ops")


# -- B. contradicted claims are asked about ------------------------------------------------------

def test_contradicted_claim_gets_a_follow_up_even_when_the_model_moves_on():
    state = _answer(_Model(_decision("next_question")), FABRICATED, language="vi")
    assert [c.status for c in state.claim_checks] == ["contradicted"]
    assert state.last_decision.action == "follow_up"
    assert state.question_index == 0 and state.followup_count == 1
    span = state.last_decision.referenced_answer_span
    assert span in FABRICATED and "tech lead" in span
    assert "vai trò thực tế" in state.last_decision.utterance


def test_contradicted_claim_instruction_is_sent_to_the_model():
    model = _Model(_decision("next_question"))
    _answer(model, FABRICATED, language="vi")
    decide_prompt = " ".join(m.content for m in model.messages[model.schemas.index(TurnDecision)][-3:])
    assert "contradicted by their CV" in decide_prompt


def test_supported_claim_does_not_force_a_follow_up():
    state = _answer(_Model(_decision("next_question"), check_status="supported"), FABRICATED, language="vi")
    assert state.last_decision.action == "next_question"


def test_no_claim_follow_up_once_the_follow_up_budget_is_spent():
    state = _state(FABRICATED, language="vi")
    state.followup_count = 2
    import asyncio

    from test_uc06_followup_fixes import _Deps

    from interview_core.contracts import CallContext
    from interview_core.interviewing import InterviewWorkflow
    from interview_core.llm import Budget
    ctx = CallContext(owner_id="o", session_id="s", run_id="r", operation_id="op")
    asyncio.run(InterviewWorkflow(CoreSettings(), _Deps(_Model(_decision("next_question"))))
                .answer(state, FABRICATED, ctx, Budget(timeout=30)))
    assert state.last_decision.action == "next_question"


# -- C. don't-know and skip read by the interviewer model ----------------------------------------

@pytest.mark.parametrize("text, label, expected", [
    (DONT_KNOW_LONG, "dont_know", "dont_know"),
    (DONT_KNOW_LONG, "answer", "answer"),
    (POLITE_SKIP, "skip", "skip"),
    ("Dạ câu này em xin phép bỏ qua ạ.", "answer", "skip"),        # text detector alone
    ("Em không biết ạ.", "answer", "dont_know"),                     # text detector alone
    # The model's label needs an admission / skip phrase in the text itself.
    ("Watermark giới hạn độ trễ, Spark giữ state tới khi event time vượt ngưỡng.", "dont_know", "answer"),
    ("Watermark giới hạn độ trễ, Spark giữ state tới khi event time vượt ngưỡng.", "skip", "answer"),
    # A long message is an answer whatever the label says.
    ("Em không rõ lắm nhưng " + "watermark giữ state theo event time " * 20, "dont_know", "answer"),
])
def test_answer_kind(text, label, expected):
    assert answer_kind(text, label) == expected


def test_long_dont_know_is_marked_and_moves_on():
    decision = _decision("follow_up", referenced_answer_span="watermark", answer_kind="dont_know")
    state = _answer(_Model(decision), DONT_KNOW_LONG, language="vi")
    assert state.transcript[1].kind == "dont_know"
    assert state.last_decision.action == "next_question"


def test_polite_skip_with_a_reason_is_marked_skip():
    state = _answer(_Model(_decision("next_question", answer_kind="skip")), POLITE_SKIP, language="vi")
    assert state.transcript[1].kind == "skip"
    assert state.question_index == 1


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
    grouped = _group_answers(request)
    assert grouped["Q-02"] == [] and _question_was_skipped(request.transcript, "Q-02")
    assert _dont_know_question_ids(grouped) == {"Q-01"}


# -- D. the closing message has no question or source --------------------------------------------

def test_closing_message_has_no_question_or_citation():
    state = _state(CONCEPT, language="vi")
    state.source_scope = SourceScope(sources=[{"source_id": "cv", "kind": "cv", "version": "1"}])
    state.scenario.sections[0].questions[1].source_refs = [CV_REF]
    state.question_index = 1
    state.pending_question = "Question 2?"
    from test_uc06_followup_fixes import _Deps
    service = CoreService.__new__(CoreService)
    service.settings, service.d = CoreSettings(), _Deps(None)
    assert [c.kind for c in service.view(state).citations] == ["cv"]

    apply_decision(state, TurnDecision(action="end", reason="done", utterance="Phiên luyện đã kết thúc."), 1000.0)
    assert state.transcript[-1].question_id == ""
    assert service.view(state).citations == []


# -- E. no forced praise for weak competencies --------------------------------------------------

def test_strength_is_optional_for_competencies_scored_two_or_lower():
    ids = optional_strength_ids([("a", 1), ("b", 2), ("c", 3), ("d", None)])
    assert ids == {"a", "b"}
    assert feedback_coverage_ok([("b", "improvement")], {"b"}, optional_strength_ids=ids)
    assert not feedback_coverage_ok([("c", "improvement")], {"c"}, optional_strength_ids=ids)
