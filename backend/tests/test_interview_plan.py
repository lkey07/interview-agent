"""The interviewer revises its own question plan, within limits the application enforces."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import ValidationError

from interview_core import answer_check, turn_loop
from interview_core.agent_tools import build_interview_tools
from interview_core.answer_check import AnswerCheck, Claim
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
    TurnDecision,
)
from interview_core.decisions import words_meant
from interview_core.errors import CoreError
from interview_core.interviewing import InterviewWorkflow
from interview_core.job_lines import job_line_id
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
    ({"add_question": "Bạn xử lý khóa hết hạn thế nào?"}, "in English"),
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


@pytest.mark.parametrize(("belief", "remaining", "allowed"), [
    ({"level": "strong"}, 900, True),
    ({"level": "partial"}, 900, False),
    ({"level": "partial"}, 300, True),  # no time for all of them anyway
    ({"level": "weak"}, 300, False),
])
def test_a_question_is_dropped_only_when_its_answer_is_known(belief, remaining, allowed):
    state = make_state()
    state.assessments["API"] = AnswerAssessment(confidence="high", evidence="e", **belief)
    if allowed:
        revise(state, remaining=remaining, drop_question_ids=["A2"])
    else:
        with pytest.raises(PlanRejected, match="do not rate"):
            revise(state, remaining=remaining, drop_question_ids=["A2"])
    assert ("A2" in ids(state)) is not allowed


def test_few_questions_are_dropped_while_there_is_time_for_all():
    state = make_state(duration_min=60)
    state.scenario.sections[0].questions += [question(f"A{n}", "API") for n in range(3, 8)]
    revise(state, remaining=3000, drop_question_ids=["A2", "A3"])
    with pytest.raises(PlanRejected, match="at most 2"):
        revise(state, remaining=3000, drop_question_ids=["A4"])
    revise(state, remaining=600, drop_question_ids=["A4"])


def test_vietnamese_reason_about_the_candidate_is_turned_to_them():
    state = make_state(language="vi")
    revise_plan(state, RevisePlanArgs(reason="Ứng viên đã giải thích rõ, ứng viên nắm chắc phần này.",
                                      drop_question_ids=["A2"]), remaining_seconds=900)
    assert state.plan_changes[0].reason == "Bạn đã giải thích rõ, bạn nắm chắc phần này."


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
    """Replays tool calls, one list (or an error) per model response, and keeps the messages it was given.
    ``check`` is what the separate reading of the answer finds."""

    def __init__(self, *responses, check=None):
        self.responses, self.seen = list(responses), []
        self.check, self.checked = check or AnswerCheck(claims=[]), []

    async def count_tokens(self, messages):
        return 10

    async def structured(self, messages, schema, budget):
        assert schema is AnswerCheck
        self.checked.append(messages)
        if isinstance(self.check, Exception):
            raise self.check
        return self.check

    async def invoke_tools(self, messages, tools, budget):
        budget.model_request()
        self.seen.append(messages)
        calls = self.responses.pop(0)
        if calls == "hangs":
            await asyncio.sleep(5)
        if isinstance(calls, Exception):
            raise calls
        return AIMessage(content="", tool_calls=[
            {"name": name, "args": args, "id": f"call-{len(self.seen)}-{n}"} for n, (name, args) in enumerate(calls)])


def submit(action, **extra):
    return ("submit_decision", {"action": action, "reason": "r", "utterance": "Thank you for your time.", **extra})


def answer(state, *responses, text=ANSWER, knowledge=None, check=None, takes=0, guard=None):
    """One turn; ``takes``: seconds that pass while the model thinks."""
    model = Model(*responses, check=check)
    clock = SimpleNamespace(now=lambda: 30 + takes * len(model.seen))
    deps = CoreDependencies(privacy=Privacy(), store=None, clock=clock, model=model, knowledge=knowledge,
                            prompt_guard=guard and SimpleNamespace(check=lambda text: guard(model)))
    turn = Turn(turn_id=f"u{len(state.transcript)}", role="user",
                question_id=state.current_question.question_id, text=text)
    model.refused = asyncio.run(InterviewWorkflow(CoreSettings(), deps).answer(
        state, text, CTX, Budget(max_requests=10, max_tools=6, timeout=30), user_turn=turn))
    return model


@pytest.mark.parametrize("code", ["MODEL_UNAVAILABLE", "DEADLINE_EXCEEDED"])
@pytest.mark.parametrize("before", [[], [[("search_question_bank", {"focus_query": "idempotency"})]]])
def test_the_interview_goes_on_as_planned_when_no_model_answers(before, code):
    state = make_state()
    answer(state, *before, CoreError(code, status=503, retryable=True), knowledge=Knowledge())
    assert [t.text for t in state.transcript[1:]] == [ANSWER, "Planned question A2?"]
    assert state.last_decision.action == "next_question" and state.current_question.question_id == "A2"


def test_a_question_back_does_not_end_the_question_when_no_model_answers():
    state = make_state()
    answer(state, CoreError("MODEL_UNAVAILABLE"), text="Do you want me to write the code or just explain?")
    assert state.last_decision.action == "clarify" and state.current_question.question_id == "A1"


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


def test_the_bank_has_nothing_about_a_line_of_the_job_description():
    state, knowledge = make_state(), Knowledge()
    section = state.scenario.sections[0]
    for item in (section, *section.questions):
        item.competency_id = job_line_id("Run Kafka consumers")
    model = answer(state, [("search_question_bank", {"focus_query": "consumer lag"})], [submit("next_question")],
                   knowledge=knowledge)
    assert knowledge.languages == [] and '{"questions": []}' in str(model.seen[1][-1].content)


def test_agent_skips_what_is_already_proven_even_if_it_names_the_old_action():
    state = make_state()
    # Dropping A2 turns "next_question" into a section change; the intent is still to move on.
    answer(state, [("revise_plan", {"reason": "Already proven", "drop_question_ids": ["A2"]}), submit("next_question")])
    assert state.last_decision.action == "next_section"
    assert state.current_question.question_id == "S1"


def test_agent_cannot_end_early_by_dropping_everything():
    state = make_state()
    model = answer(state, [("revise_plan", {"reason": "You asked to stop", "drop_question_ids": ["A2", "S1", "S2"]}),
                           submit("end")])
    assert len(model.seen) == 1
    assert state.status == "ACTIVE" and state.current_question.question_id == "A2"


def test_weak_belief_sent_with_the_revision_blocks_the_drop_without_another_model_call():
    state = make_state()
    weak = {"level": "weak", "confidence": "high", "evidence": "Only buzzwords"}
    model = answer(state, [("revise_plan", {"reason": "You know this", "drop_question_ids": ["A2"]}),
                           submit("next_question", assessment=weak)])
    assert len(model.seen) == 1
    assert state.current_question.question_id == "A2" and not state.plan_changes


def test_a_refused_new_question_goes_back_to_the_agent():
    state = make_state()
    model = answer(state, [("revise_plan", {"reason": "One more", "add_question": "Are you married?"}),
                           submit("next_question")], [submit("next_question")])
    assert any("PLAN_REJECTED" in str(m.content) for m in model.seen[1])


# -- the guard reads the answer at the same time ------------------------------------------------

def verdict(blocked):
    return SimpleNamespace(blocked=blocked, reason="prompt_injection" if blocked else None, malicious_score=0.9, threshold=0.8)


async def until(done):
    async with asyncio.timeout(5):
        while not done():
            await asyncio.sleep(0)


def test_the_interviewer_reads_the_answer_without_waiting_for_the_guard():
    async def slow_guard(model):
        await until(lambda: model.seen)
        return verdict(False)

    state = make_state()
    assert answer(state, [submit("next_question")], guard=slow_guard).refused is None
    assert state.current_question.question_id == "A2"


def test_a_refused_answer_leaves_the_interview_as_it_was():
    state = make_state()
    before = state.model_copy(deep=True)

    async def guard(model):
        await until(lambda: state.plan_changes)  # The interviewer already did what the answer talked it into.
        return verdict(True)

    model = answer(state, [("revise_plan", {"reason": "They asked for it", "drop_question_ids": ["A2"]}),
                           submit("next_question", assessment={"level": "strong", "confidence": "high", "evidence": "All"})],
                   guard=guard)
    assert (model.refused.reason, model.refused.text) == ("prompt_injection", ANSWER)
    assert state == before


def test_a_refusal_does_not_wait_for_the_interviewer(monkeypatch):
    stopped = []

    async def hangs(self, messages, tools, budget):
        self.seen.append(messages)
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            stopped.append(True)
            raise

    async def guard(model):
        await until(lambda: model.seen)
        return verdict(True)

    monkeypatch.setattr(Model, "invoke_tools", hangs)
    assert answer(make_state(), guard=guard).refused and stopped


def test_an_answer_nobody_could_check_is_not_accepted():
    async def broken(model):
        await until(lambda: model.seen)
        raise CoreError("GUARD_UNAVAILABLE", status=503, retryable=True)

    with pytest.raises(CoreError, match="GUARD_UNAVAILABLE"):
        answer(make_state(), [submit("next_question")], guard=broken)


# -- wrong and unproven statements ----------------------------------------------------------

WRONG = "two concurrent requests would otherwise both pass a read check"


def false_claim(words=WRONG, false=True):
    return AnswerCheck(claims=[Claim(words="I use a unique constraint", truth="Yes", false=False),
                               Claim(words=words, truth="Something else", false=false)])


@pytest.mark.parametrize("check", [false_claim(), AnswerCheck(claims=[], unproven_result=WRONG)])
def test_agent_cannot_leave_wrong_or_unproven_words_unasked(check):
    state = make_state()
    model = answer(state, [submit("next_question")],
                   [submit("follow_up", utterance="What would the second request see?", referenced_answer_span=WRONG)],
                   check=check)
    sent_back = next(str(m.content) for m in model.seen[1] if "ANSWER_NOT_SETTLED" in str(m.content))
    assert WRONG in sent_back and "Something else" not in sent_back  # the truth could slip into the question
    assert state.last_decision.action == "follow_up" and state.current_question.question_id == "A1"


def test_agent_asks_about_the_false_words_instead_of_something_else():
    state = make_state()
    elsewhere = submit("follow_up", utterance="Why a unique constraint?", referenced_answer_span="a unique constraint")
    about_it = submit("follow_up", utterance="What would the second request see?", referenced_answer_span=WRONG[:40])
    model = answer(state, [elsewhere], [about_it], check=false_claim())
    assert "ANSWER_NOT_SETTLED" in str(model.seen[1][-1].content)
    assert state.last_decision.utterance == "What would the second request see?"


@pytest.mark.parametrize(("span", "check"), [
    (WRONG[:40], false_claim()),  # Part of the false words is enough.
    ("a unique constraint", AnswerCheck(claims=[], unproven_result=WRONG)),
])
def test_agent_keeps_its_own_follow_up_when_nothing_false_is_left(span, check):
    state = make_state()
    model = answer(state, [submit("follow_up", utterance="How exactly?", referenced_answer_span=span)], check=check)
    assert len(model.seen) == 1 and state.last_decision.utterance == "How exactly?"


@pytest.mark.parametrize("decision", [
    submit("next_question"), submit("follow_up", utterance="How exactly?", referenced_answer_span=WRONG[:40])])
def test_what_looked_false_is_kept_for_the_graders(decision):
    state = make_state()
    answer(state, [decision], [decision], check=false_claim())
    [doubt] = state.doubts
    assert (doubt.question_id, doubt.turn_id, doubt.words, doubt.truth) == ("A1", "u1", WRONG, "Something else")
    assert SessionState.model_validate_json(state.model_dump_json()).doubts == [doubt]


@pytest.mark.parametrize("check", [false_claim(false=False), AnswerCheck(claims=[], unproven_result=WRONG)])
def test_only_false_words_are_kept_for_the_graders(check):
    state = make_state()
    answer(state, *[[submit("next_question")]] * 2, check=check)
    assert state.doubts == []


@pytest.mark.parametrize("second", [CoreError("MODEL_UNAVAILABLE", status=503, retryable=True), "hangs", []])
def test_the_first_decision_stands_when_the_second_look_fails(second, monkeypatch):
    monkeypatch.setattr(turn_loop, "SECOND_LOOK_S", 0.05)
    state, belief = make_state(), {"level": "partial", "confidence": "low", "evidence": "Knows the constraint"}
    first = submit("follow_up", utterance="Why a unique constraint?", referenced_answer_span="a unique constraint", assessment=belief)
    model = answer(state, [first], second, check=false_claim())
    assert len(model.seen) == 2 and state.last_decision.utterance == "Why a unique constraint?"
    assert state.assessments["API"].evidence == "Knows the constraint" and [doubt.words for doubt in state.doubts] == [WRONG]


def test_agent_is_held_back_only_once():
    state = make_state()
    model = answer(state, *[[submit("next_question")]] * 2, check=false_claim())
    assert len(model.seen) == 2 and state.current_question.question_id == "A2"


@pytest.mark.parametrize("check", [
    false_claim(false=False),
    false_claim(words="words the candidate never said about caching"),
    CoreError("MODEL_UNAVAILABLE", status=503, retryable=True),
])
def test_agent_moves_on_at_once_when_nothing_said_is_in_doubt(check):
    state = make_state()
    model = answer(state, [submit("next_question")], check=check)
    assert len(model.seen) == 1 and state.current_question.question_id == "A2"


def test_the_answer_is_checked_without_what_was_said_before():
    state = make_state()
    state.transcript.insert(0, Turn(turn_id="old", role="user", question_id="A0", text="Something said earlier"))
    model = answer(state, [submit("next_question")])
    seen = " ".join(str(m.content) for m in model.checked[0])
    assert "Planned question A1?" in seen and ANSWER in seen and "Something said earlier" not in seen


@pytest.mark.parametrize("followups", [1, 2])  # After the second one no other follow-up is allowed.
def test_what_is_false_in_the_answer_to_a_follow_up_is_kept_but_not_asked_about(followups):
    state = make_state()
    state.followup_count, state.pending_question = followups, "What would the second request see?"
    model = answer(state, [submit("next_question")], check=false_claim())
    assert len(model.seen) == 1 and state.current_question.question_id == "A2"
    assert [(doubt.question_id, doubt.words) for doubt in state.doubts] == [("A1", WRONG)]
    seen = " ".join(str(m.content) for m in model.checked[0])
    assert "What would the second request see?" in seen and "Planned question A1?" in seen


@pytest.mark.parametrize("followups", [0, 1])
@pytest.mark.parametrize("action", [
    submit("next_question"),
    submit("follow_up", utterance="What would the second request see?", referenced_answer_span=WRONG),
])
def test_the_candidate_does_not_wait_for_a_slow_check(monkeypatch, action, followups):
    stopped = []

    async def slow(self, messages, schema, budget):
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            stopped.append(True)
            raise

    monkeypatch.setattr(Model, "structured", slow)
    monkeypatch.setattr(answer_check, "GRACE_S", 0.01)
    monkeypatch.setattr(answer_check, "FOLLOW_UP_GRACE_S", 0.01)
    state = make_state()
    state.followup_count = followups
    model = answer(state, [action])
    assert len(model.seen) == 1 and stopped and state.last_decision.action == action[1]["action"]


def test_moving_on_under_the_wrong_name_costs_no_model_call():
    state = make_state()
    model = answer(state, [submit("next_section")])
    assert len(model.seen) == 1 and state.last_decision.action == "next_question"
    assert state.current_question.question_id == "A2"


def test_the_answer_is_judged_before_the_action_is_chosen():
    assert next(iter(TurnDecision.model_fields)) == "assessment"


# -- decisions a small model writes slightly wrong --------------------------------------------

def test_a_loosely_copied_phrase_does_not_cost_the_question():
    state = make_state()
    copied = "You use a unique constraint on the idempotency key and return the stored response"
    model = answer(state, [submit("follow_up", utterance="What does the second request see?",
                                  referenced_answer_span=copied)])
    assert len(model.seen) == 1 and state.last_decision.action == "follow_up"
    assert state.last_decision.referenced_answer_span == ANSWER


@pytest.mark.parametrize(("copied", "found"), [
    ("tôi sẽ ưu tiên đọc giá từ Redis thay vì database", "Em sẽ ưu tiên đọc giá từ Redis thay vì database."),
    ("đọc giá TỪ  Redis", "đọc giá từ Redis"),
    ("tôi sẽ khóa bản ghi trong database bằng transaction", None),
    ("", None),
    (None, None),
])
def test_words_meant_are_always_words_of_the_answer(copied, found):
    said = "Đầu tiên em đo thời gian từng API. Em sẽ ưu tiên đọc giá từ Redis thay vì database. Sau đó em thử tải lại."
    assert words_meant(copied, said) == found


def test_a_field_written_into_the_assessment_is_still_read():
    decision = TurnDecision.model_validate({
        "action": "follow_up", "reason": "r", "assessment": {
            "level": "weak", "confidence": "low", "evidence": "e", "referenced_answer_span": "a key", "utterance": "How?"}})
    assert (decision.referenced_answer_span, decision.utterance) == ("a key", "How?")
    assert decision.assessment.level == "weak"


def test_a_decision_is_asked_only_for_what_is_used():
    asked = convert_to_openai_tool(build_interview_tools(make_state(), SimpleNamespace(), None, "")[-1])["function"]
    assert set(asked["parameters"]["properties"]) == {
        "assessment", "action", "reason", "utterance", "referenced_answer_span", "answer_kind"}
    extra = TurnDecision.model_validate({  # As older sessions hold it, or as a small model writes it.
        "action": "next_question", "reason": "r", "question_id": "A2", "source_refs": [{"chunk_id": "1"}], "mood": "good",
        "assessment": {"level": "weak", "confidence": "low", "evidence": "e", "score": 3}})
    assert extra.question_id == "A2" and extra.assessment.evidence == "e"


def test_only_what_the_candidate_hears_from_the_model_needs_words():
    state = make_state()
    answer(state, [("submit_decision", {"action": "next_question", "reason": "r"})])
    assert state.last_decision.utterance == "Planned question A2?"
    for action in ("follow_up", "clarify", "end"):
        with pytest.raises(ValidationError, match="utterance is required"):
            TurnDecision(action=action, reason="r")
    # Still asked for: without it the model starts to leave out other fields as well.
    assert "utterance" in TurnDecision.model_json_schema()["required"]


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
