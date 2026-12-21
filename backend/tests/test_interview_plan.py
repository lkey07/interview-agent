"""The interviewer revises its own question plan, within limits the application enforces."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

from interview_core.config import CoreSettings
from interview_core.contracts import (
    AnswerAssessment,
    BankQuestion,
    CallContext,
    Question,
    Scenario,
    Section,
    SessionConfig,
    SessionState,
    Turn,
)
from interview_core.interviewing import InterviewWorkflow
from interview_core.llm import Budget
from interview_core.plan import (
    MAX_ADDED_QUESTIONS,
    PlanRejected,
    RevisePlanArgs,
    revise_plan,
)
from interview_core.service import CoreDependencies, CoreService
from interview_core.sources import has_protected_attribute_question

CTX = CallContext(owner_id="u", session_id="s", run_id="r", operation_id="o")
ANSWER = ("I use a unique constraint on the idempotency key and return the stored response, because two "
          "concurrent requests would otherwise both pass a read check before either one writes.")


def question(question_id, competency_id):
    return Question(question_id=question_id, competency_id=competency_id, source=question_id,
                    text=f"Planned question {question_id}?")


def make_state(language="en", duration_min=30):
    sections = [
        Section(competency_id="API", time_budget_min=10, questions=[question("A1", "API"), question("A2", "API")]),
        Section(competency_id="SQL", time_budget_min=10, questions=[question("S1", "SQL"), question("S2", "SQL")]),
    ]
    scenario = Scenario(role="Backend Engineer", level="junior", duration_min=duration_min, sections=sections)
    return SessionState(
        session_id="s", owner_id="u", status="ACTIVE", scenario=scenario, question_index=0, active_since=0,
        config=SessionConfig(cv_id="cv", jd_id="jd", role="Backend Engineer", level="junior", language=language,
                             duration_min=duration_min, consent_ref="c"),
        pending_question="Planned question A1?",
        transcript=[Turn(turn_id="t0", role="assistant", question_id="A1", text="Planned question A1?")],
    )


def revise(state, *, remaining=900, bank=frozenset(), **args):
    revise_plan(state, RevisePlanArgs(reason="because", **args), remaining_seconds=remaining, bank_question_ids=bank)


def ids(state):
    return [q.question_id for q in state.questions]


# -- limits ---------------------------------------------------------------------------------

def test_plan_starts_as_the_approved_scenario_and_never_edits_it():
    state = make_state()
    approved = state.scenario.model_copy(deep=True)
    assert ids(state) == ["A1", "A2", "S1", "S2"]
    revise(state, drop_question_ids=["A2"], add_question="How would you expire old idempotency keys?")
    assert ids(state) == ["A1", "added-1", "S1", "S2"]
    assert state.scenario == approved
    assert [change.kind for change in state.plan_changes] == ["drop", "add"]
    assert SessionState.model_validate_json(state.model_dump_json()).questions == state.questions


def test_every_approved_competency_keeps_a_question():
    state = make_state()
    state.assessments["SQL"] = AnswerAssessment(level="strong", confidence="high", evidence="Mentioned in passing")
    with pytest.raises(PlanRejected, match="Keep one for: SQL"):
        revise(state, drop_question_ids=["S1", "S2"])


def test_move_asks_a_planned_question_next():
    state = make_state()
    revise(state, ask_next_question_id="S2")
    assert ids(state) == ["A1", "S2", "A2", "S1"]


@pytest.mark.parametrize(("args", "message"), [
    ({"drop_question_ids": ["S2"]}, "Nothing was heard yet about: SQL"),
    ({"drop_question_ids": ["A1"]}, "Not upcoming"),                   # already asked
    ({"drop_question_ids": ["S1"], "ask_next_question_id": "S1"}, "dropped"),
    ({"add_question": "Planned question S1?"}, "repeats"),
    ({"add_question": "Are you married?"}, "protected"),
    ({"add_question": "Bạn xử lý khóa hết hạn thế nào?"}, "language"),
    ({"add_question": "What happens when " + "one more thing expires and " * 8 + "then?"}, "read aloud"),
    ({"add_question": "What about expiry?", "based_on": "invented"}, "based_on"),
    ({}, "Nothing to change"),
])
def test_invalid_revisions_leave_the_plan_untouched(args, message):
    state = make_state()
    with pytest.raises(PlanRejected, match=message):
        revise(state, **args)
    assert ids(state) == ["A1", "A2", "S1", "S2"]
    assert not state.plan_changes and not state.added_questions


def test_added_questions_are_limited_by_count_and_time():
    state = make_state()
    with pytest.raises(PlanRejected, match="time"):
        revise(state, remaining=60, add_question="What about expiry?")
    for number in range(MAX_ADDED_QUESTIONS):
        revise(state, add_question=f"What about case {number}?")
    with pytest.raises(PlanRejected, match="maximum"):
        revise(state, add_question="One more?")


def test_interview_keeps_half_of_the_approved_questions():
    state = make_state()
    state.scenario.sections[0].questions += [question(f"A{n}", "API") for n in range(3, 8)]
    with pytest.raises(PlanRejected, match="at least 5"):
        revise(state, drop_question_ids=["A2", "A3", "A4", "A5", "A6", "A7"])


# -- the agent loop -------------------------------------------------------------------------

class Privacy:
    async def redact_text(self, text):
        return text


class Knowledge:
    def __init__(self):
        self.languages = []

    async def search_questions(self, ctx, competency_ids, level, language, limit, **_):
        self.languages.append(language)
        if language == "vi":
            return []
        return [BankQuestion(question_id="BANK-9", competency_id=competency_ids[0], level=level, language="en",
                             text="How do retries interact with idempotency?", bank_version="v1")]


class Model:
    """Replays tool calls, one list per model response, and keeps the messages it was given."""

    def __init__(self, *responses):
        self.responses, self.seen = list(responses), []

    async def count_tokens(self, messages):
        return 10

    async def invoke_tools(self, messages, tools, budget):
        budget.model_request()
        self.seen.append(messages)
        calls = self.responses.pop(0)
        return AIMessage(content="", tool_calls=[
            {"name": name, "args": args, "id": f"call-{len(self.seen)}-{n}"} for n, (name, args) in enumerate(calls)])


def submit(action, **extra):
    return ("submit_decision", {"action": action, "reason": "r", "utterance": "Thank you for your time.", **extra})


def answer(state, *responses, text=ANSWER, knowledge=None):
    model = Model(*responses)
    deps = CoreDependencies(privacy=Privacy(), store=None, clock=SimpleNamespace(now=lambda: 30), model=model,
                            knowledge=knowledge)
    turn = Turn(turn_id=f"u{len(state.transcript)}", role="user",
                question_id=state.current_question.question_id, text=text)
    asyncio.run(InterviewWorkflow(CoreSettings(), deps).answer(
        state, text, CTX, Budget(max_requests=10, max_tools=6, timeout=30), user_turn=turn))
    return model


def test_agent_searches_the_bank_then_asks_its_own_question():
    state, knowledge = make_state(language="vi"), Knowledge()
    text = "Khi retry, client gửi lại cùng một khóa và server trả về kết quả cũ đã lưu?"
    model = answer(
        state,
        [("search_question_bank", {"focus_query": "idempotency retries"})],
        [("revise_plan", {"reason": "Trả lời chắc, cần câu khó hơn", "add_question": text, "based_on": "BANK-9"}),
         submit("next_question", assessment={"level": "strong", "confidence": "medium", "evidence": "Nêu đúng cơ chế",
                                             "open_doubt": "Chưa nói về hết hạn"})],
        text="Em đặt ràng buộc duy nhất trên khóa idempotency rồi trả lại kết quả đã lưu, vì hai request "
             "đồng thời đều có thể vượt qua bước đọc trước khi ghi.",
        knowledge=knowledge,
    )
    assert knowledge.languages == ["vi", "en"]  # few Vietnamese questions, so English ones inspire it
    assert len(model.seen) == 2
    assert state.pending_question == text
    assert state.current_question.bank_question_id == "BANK-9"
    assert state.assessments["API"].level == "strong"
    assert state.last_decision.assessment is None
    plan = next(m.content for m in model.seen[0] if str(m.content).startswith("Interview plan: "))
    assert [q["question_id"] for q in json.loads(plan.removeprefix("Interview plan: "))["upcoming"]] == ["A2", "S1", "S2"]


def test_agent_skips_what_is_already_proven_even_if_it_names_the_old_action():
    state = make_state()
    # Dropping A2 turns "next_question" into a section change; the intent is still to move on.
    answer(state, [("revise_plan", {"reason": "Already proven", "drop_question_ids": ["A2"]}), submit("next_question")])
    assert state.last_decision.action == "next_section"
    assert state.current_question.question_id == "S1"


def test_rejected_revision_goes_back_to_the_agent():
    state = make_state()
    model = answer(
        state,
        [("revise_plan", {"reason": "You asked to stop", "drop_question_ids": ["A2", "S1", "S2"]}), submit("end")],
        [submit("next_question")],
    )
    assert any("PLAN_REJECTED" in str(m.content) for m in model.seen[1])
    assert state.status == "ACTIVE" and state.current_question.question_id == "A2"


def test_weak_belief_sent_with_the_revision_blocks_the_drop():
    state = make_state()
    weak = {"level": "weak", "confidence": "high", "evidence": "Only buzzwords"}
    model = answer(
        state,
        [("revise_plan", {"reason": "You know this", "drop_question_ids": ["A2"]}), submit("next_section", assessment=weak)],
        [submit("next_question", assessment=weak)],
    )
    assert any("rate the candidate weak" in str(m.content) for m in model.seen[1])
    assert state.current_question.question_id == "A2"


def test_agent_can_finish_early_once_everything_is_covered():
    state = make_state()
    state.plan, state.question_index = ["A1", "S1", "S2"], 1
    state.transcript.append(Turn(turn_id="t1", role="assistant", question_id="S1", text="Planned question S1?"))
    answer(state, [("revise_plan", {"reason": "Enough evidence", "drop_question_ids": ["S2"]}), submit("end")])
    assert state.status == "FINISHING"


def test_dropped_question_leaves_its_time_to_the_current_one():
    from interview_core.decisions import section_budget_seconds
    state = make_state()
    before = section_budget_seconds(state)
    revise(state, drop_question_ids=["A2"])
    assert section_budget_seconds(state) == before


def test_a_follow_up_too_long_to_hear_is_written_again_once():
    span = ANSWER.split(".")[0]
    long = "And what happens " + "when one more request with the same key comes in and " * 5 + "then?"
    short = "What does the second request get back?"
    state = make_state()
    model = answer(state, [submit("follow_up", utterance=long, referenced_answer_span=span)],
                   [submit("follow_up", utterance=short, referenced_answer_span=span)])
    assert any("FOLLOW_UP_TOO_LONG" in str(m.content) for m in model.seen[1])
    assert state.last_decision.utterance == short
    # The agent is told how to ask next to the decision, not only in the system prompt.
    assert any(str(m.content).startswith("If you choose follow_up") for m in model.seen[0])
    # A second long one is asked: better than no follow-up at all.
    state = make_state()
    answer(state, *[[submit("follow_up", utterance=long, referenced_answer_span=span)]] * 2)
    assert state.last_decision.action == "follow_up" and state.last_decision.utterance == long


@pytest.mark.parametrize(("reason", "problem"), [
    ("The candidate already explained retries.", "not about them"),
    ("Ứng viên đã nhắc đến lỗi này ở câu A1.", "not about them"),
    ("You already covered this in A1, so S2 is not needed.", "A1"),
    ("Bạn đã trả lời phần này rồi.", "session language"),
])
def test_reasons_the_candidate_cannot_read_go_back(reason, problem):
    from interview_core.plan import reason_problem

    assert problem in reason_problem(make_state(), reason)


def test_a_reason_written_to_the_candidate_is_kept():
    from interview_core.plan import reason_problem

    assert reason_problem(make_state(), "You already explained how retries stay safe.") is None
    assert reason_problem(make_state(language="vi"), "Bạn đã giải thích rõ cách retry an toàn.") is None


def test_dont_know_is_remembered_without_a_model_call():
    state = make_state()
    answer(state, text="I don't know.")
    assert state.assessments["API"].level == "weak"


def test_candidate_sees_the_reasons_only_after_the_interview():
    state = make_state()
    revise(state, add_question="What about expiry?")
    state.question_index = 1
    service = CoreService(CoreSettings(), CoreDependencies(privacy=Privacy(), store=None,
                                                           clock=SimpleNamespace(now=lambda: 30)))
    view = service.view(state)
    assert view.progress == {"asked": 2, "total": 5}
    assert (view.plan_change_count, view.plan_changes) == (1, [])
    assert "assessments" not in view.model_dump()
    state.status = "COMPLETED"
    assert service.view(state).plan_changes[0].reason == "because"


@pytest.mark.parametrize("text", [
    "Are you married?", "Do you have any kids?", "Are you planning to have a baby soon?", "Em đã có chồng chưa?",
    "What year were you born?", "Chị sinh năm nào?", "Are you a woman?", "Where are you originally from?",
    "Bạn đến từ đâu?", "Are you religious?", "What is your nationality?", "How tall are you?", "Bạn cao bao nhiêu?",
])
def test_personal_questions_are_never_asked(text):
    assert has_protected_attribute_question(text)


@pytest.mark.parametrize("text", [
    "How do you fix your race condition in this handler?", "Em có con trỏ null ở đâu trong đoạn này?",
    "Do you have children nodes in this tree?", "Nếu hai khoảng thời gian bạn có chồng chéo thì sao?",
    "Are you single-threading this worker?", "How would you handle the parent and child process?",
])
def test_technical_questions_are_not_mistaken_for_personal_ones(text):
    assert has_protected_attribute_question(text) is None
