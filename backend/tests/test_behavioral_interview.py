"""A behavioural interview: its topics and questions, the follow-ups on a story's missing parts, a grade
of its own, and its lines on the readiness map next to the technical ones."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from council_fakes import NoopPrivacy, ScriptedModerator
from test_answer_again import graders
from test_readiness_map import merged

from interview_app.adapters.grading import council as council_module
from interview_app.adapters.grading.council import GradingCouncil
from interview_app.features.coach.service import CoachService
from interview_core.assessment import AssessmentService, grade_questions
from interview_core.config import CoreSettings
from interview_core.contracts import (
    CallContext,
    CoachPlan,
    EvidenceChunk,
    ImprovementPlan,
    JobRequirement,
    JobTarget,
    MemorySessionRecord,
    PracticeFeedback,
    QuestionFeedback,
    SessionConfig,
    SessionState,
    SourceBundle,
    SourceDocument,
    SourceRef,
    SourceVersion,
    StarSampleAnswer,
    Turn,
)
from interview_core.errors import CoreError
from interview_core.language import (
    has_vietnamese_diacritics,
    has_vietnamese_prose,
    too_long_to_hear,
)
from interview_core.llm import Budget
from interview_core.memory_guard import (
    build_progress_dashboard,
    merge_session_into_memory,
    sanitize_memory_text,
)
from interview_core.planning import PreparationWorkflow
from interview_core.sources import has_protected_attribute_question
from interview_core.stories import (
    _ASK,
    _StoryTurn,
    check_stories,
    own_story,
    story_coverage,
)
from interview_core.story_planning import story_questions
from interview_core.story_topics import STORY_TOPICS, TOPIC_BY_ID
from interview_core.turn_loop import TurnLoop

CV = "Dự án nhóm: hệ thống đặt lịch khám, 4 người, làm phần API. Tham gia CLB Lập trình, tổ chức cuộc thi nội bộ."
JD = "Thành thạo PostgreSQL và Docker. Kỹ năng làm việc nhóm tốt. Chủ động trong công việc. Tiếng Anh giao tiếp."
CTX = CallContext(owner_id="o", session_id="s", run_id="r", operation_id="op")


def document(kind, text):
    source = SourceVersion(source_id=f"{kind}-1", version="1", kind=kind)
    ref = SourceRef(source_id=source.source_id, version="1", chunk_id=f"{kind}-c", quote=text)
    return SourceDocument(source=source, chunks=[EvidenceChunk(ref=ref, text=text)], complete=True, redacted=True)


class Model:
    """Answers each schema with the next scripted reply; an exception is raised instead."""

    def __init__(self, **replies):
        self.replies = {name: list(items) for name, items in replies.items()}
        self.seen = []

    async def structured(self, messages, schema, budget):
        budget.model_request()
        self.seen.append((schema.__name__, messages))
        reply = self.replies[schema.__name__].pop(0)
        if isinstance(reply, Exception):
            raise reply
        return schema.model_validate(reply)

    async def count_tokens(self, messages):
        return 10


def config(**changes):
    return SessionConfig(**{"cv_id": "cv-1", "jd_id": "jd-1", "role": "Backend Developer", "level": "junior",
                            "language": "vi", "duration_min": 30, "consent_ref": "c", "kind": "behavioral", **changes})


def prepare(model, *, memory=None, jd=JD, session_id="s", **changes):
    async def load_sources(ctx, cv_id, jd_id):
        return SourceBundle(documents=[document("cv", CV), document("jd", jd)])

    async def memory_read(owner_id):
        return memory

    state = SessionState(session_id=session_id, owner_id="o", config=config(**changes))
    dependencies = SimpleNamespace(source=SimpleNamespace(load_sources=load_sources), knowledge=None, model=model,
                                   privacy=NoopPrivacy(), memory=SimpleNamespace(memory_read=memory_read),
                                   code=object())
    asyncio.run(PreparationWorkflow(CoreSettings(), dependencies).prepare(state, CTX, Budget()))
    assert state.status == "READY"
    return state


LINES = {"lines": [
    {"quote": "Thành thạo PostgreSQL và Docker", "topic_id": None},
    {"quote": "Kỹ năng làm việc nhóm tốt", "topic_id": "BHV-TEAMWORK"},
    {"quote": "Chủ động trong công việc", "topic_id": "BHV-OWNERSHIP"},
    {"quote": "Biết Kubernetes", "topic_id": None},  # Not in the job description.
    {"quote": "Tiếng Anh giao tiếp", "topic_id": "ENGLISH"},  # Not a topic.
]}


def cv_question(topic, question, quote="hệ thống đặt lịch khám"):
    return {"topic_id": topic, "cv_quote": quote, "question": question}


# -- the topics --------------------------------------------------------------------------------

def test_every_question_can_be_asked_aloud_in_its_language():
    for topic in STORY_TOPICS:
        assert len(topic.signals["vi"]) == len(topic.signals["en"]) == 4
        for language, wrong in (("vi", lambda t: not has_vietnamese_diacritics(t)), ("en", has_vietnamese_prose)):
            assert len(set(topic.questions[language])) == 4
            for text in (*topic.questions[language], *topic.signals[language], topic.titles[language]):
                assert not wrong(text) and not too_long_to_hear(text) and not has_protected_attribute_question(text)


# -- preparation -------------------------------------------------------------------------------

def test_the_job_descriptions_soft_skills_come_first_and_its_other_lines_stay_open():
    state = prepare(Model(RequirementLines=[LINES], _CvQuestions=[{"questions": [
        cv_question("BHV-OWNERSHIP", "Trong dự án đặt lịch khám, kể về một lần bạn làm việc không ai giao."),
        cv_question("BHV-CONFLICT", "Bạn xử lý xung đột ra sao?", quote="công ty ABC"),  # Not in the CV.
        cv_question("BHV-FAILURE", "Tell me about a mistake in that project."),  # Wrong language.
    ]}]))
    assert [r.competency_id for r in state.profile.required_competencies] == ["BHV-TEAMWORK", "BHV-OWNERSHIP"]
    assert [(r.quote, r.competency_id) for r in state.profile.other_requirements] == [
        ("Thành thạo PostgreSQL và Docker", None), ("Tiếng Anh giao tiếp", None)]
    questions = state.scenario.questions
    assert [q.competency_id for q in questions] == [
        "BHV-INTRO", "BHV-TEAMWORK", "BHV-OWNERSHIP", "BHV-CONFLICT", "BHV-FAILURE"]
    assert questions[2].text == "Trong dự án đặt lịch khám, kể về một lần bạn làm việc không ai giao."
    assert questions[2].source_refs[0].quote == "hệ thống đặt lịch khám"
    for q in (*questions[:2], *questions[3:]):  # What the model got wrong is replaced by our own question.
        assert q.text in TOPIC_BY_ID[q.competency_id].questions["vi"] and not q.source_refs
    assert [q.type for q in questions] == ["situational", *["behavioral"] * 4]
    assert all(q.bank_question_id is None for q in questions)
    assert grade_questions(state)[1].expected_signals == list(TOPIC_BY_ID["BHV-TEAMWORK"].signals["vi"])


def test_about_half_of_the_questions_come_from_the_cv_and_the_first_does_not():
    written = {"questions": [cv_question(topic.topic_id, f"Trong dự án đặt lịch khám, kể về lần thứ {n} bạn gặp khó.")
                             for n, topic in enumerate(STORY_TOPICS)]}
    state = prepare(Model(RequirementLines=[LINES], _CvQuestions=[written]), duration_min=45)
    assert [bool(q.source_refs) for q in state.scenario.questions] == [False, True, False, True, False, True, False]


def test_a_second_interview_asks_for_other_stories():
    own = TOPIC_BY_ID["BHV-TEAMWORK"].questions["vi"]
    assert [story_questions([TOPIC_BY_ID["BHV-TEAMWORK"]], {}, language="vi", seed=str(seed), earlier=own[:3])[0].text
            for seed in range(5)] == [own[3]] * 5
    assert story_questions([TOPIC_BY_ID["BHV-TEAMWORK"]], {}, language="vi", seed="s", earlier=own)[0].text in own


@pytest.mark.parametrize("minutes, level, count", [(5, "junior", 1), (30, "senior", 5), (60, "intern", 8), (60, "senior", 9)])
def test_a_job_without_soft_skills_or_a_model_that_fails_still_gives_an_interview(minutes, level, count):
    failed = CoreError("INVALID_MODEL_OUTPUT")
    state = prepare(Model(RequirementLines=[{"lines": []}], _CvQuestions=[failed]), duration_min=minutes, level=level,
                    language="en")
    assert len(state.scenario.questions) == count and state.profile.required_competencies == []
    assert all(q.text in TOPIC_BY_ID[q.competency_id].questions["en"] for q in state.scenario.questions)
    assert prepare(Model(RequirementLines=[failed], _CvQuestions=[failed])).warnings == ["JOB_REQUIREMENTS_UNREAD"]


def test_weak_topics_come_first_and_shown_ones_last():
    memory = merged(None, {"BHV-LEARNING": 2, "BHV-TEAMWORK": 5, "BHV-CONFLICT": 4})
    state = prepare(Model(RequirementLines=[LINES], _CvQuestions=[{"questions": []}]), memory=memory, duration_min=30)
    assert [q.competency_id for q in state.scenario.questions] == [
        "BHV-INTRO", "BHV-LEARNING", "BHV-OWNERSHIP", "BHV-FAILURE", "BHV-PROBLEM"]
    assert state.memory_weak_competencies == ["BHV-LEARNING"]


# -- the interview -----------------------------------------------------------------------------

def story(kind="story", say=None, asks_about=None, **parts):
    return {"kind": kind, "situation": None, "task": None, "action": None, "result": None,
            "lesson": None, "asks_about": asks_about, "say": say, **parts}


def started(index=1, **changes):
    """An interview at one of its questions: the first is the introduction, the others ask for stories."""
    state = prepare(Model(RequirementLines=[LINES], _CvQuestions=[{"questions": []}]), **changes)
    state.status, state.question_index, state.active_since = "ACTIVE", index, 0
    question = state.current_question
    state.transcript = [Turn(turn_id="a-0", role="assistant", question_id=question.question_id, text=question.text)]
    return state


def answer(state, text, *replies):
    model = Model(_StoryTurn=replies)
    turn = Turn(turn_id=f"u-{len(state.transcript)}", role="user", question_id=state.current_question.question_id, text=text)
    dependencies = SimpleNamespace(model=model, privacy=NoopPrivacy(), context=None, memory=None,
                                   knowledge=None, search=None, prompt_guard=None,
                                   clock=SimpleNamespace(now=lambda: 1.0))
    asyncio.run(TurnLoop(CoreSettings(), dependencies, state, text, CTX, Budget(), user_turn=turn).run())
    return state.last_decision, turn, model


def test_the_missing_parts_are_asked_for_own_action_first_and_each_once():
    state = started()
    decision, _, _ = answer(state, "Hồi làm đồ án, nhóm em trễ tiến độ nên cả nhóm họp lại.", story(
        situation="Hồi làm đồ án, nhóm em trễ tiến độ", asks_about="action", say="Lúc cả nhóm họp lại, chính bạn đã làm gì?"))
    assert decision.action == "follow_up" and decision.utterance == "Lúc cả nhóm họp lại, chính bạn đã làm gì?"
    # The model asks for the action again; the application asks for the result.
    decision, _, _ = answer(state, "Dạ tụi em chia lại việc với nhau.", story(
        situation="Hồi làm đồ án", asks_about="action", say="Vậy phần của bạn là gì?"))
    assert decision.action == "follow_up" and decision.utterance == _ASK["vi"]["result"]
    # Two follow-ups are enough, also when nothing was said about what they learned.
    decision, _, _ = answer(state, "Cuối cùng kịp nộp ạ.", story(situation="Hồi làm đồ án", result="kịp nộp"))
    assert decision.action == "next_section" and state.current_question.question_id == "STORY-3"
    assert state.asked_story_parts == [] and state.story_parts["STORY-2"].told == ["situation", "result"]


@pytest.mark.parametrize(("action", "own"), [
    ("Bọn em đã cùng nhau phân tích rủi ro", False), ("We analyzed the risks and built a plan", False),
    ("cả nhóm chia lại việc với nhau", False), ("our team migrated the database", False),
    ("em họp nhóm rồi chia lại việc", True), ("rồi gọi cho khách, xin lùi hạn", True),
    ("I asked the team what was wrong", True), ("When we were late, I rewrote the parser", True)])
def test_what_the_group_did_is_not_the_candidates_own_action(action, own):
    assert _StoryTurn.model_validate(story(action=action)).told([f"{action}."]) == (["action"] if own else [])


def test_somebody_who_speaks_in_general_is_asked_for_one_occasion_first():
    state = started()
    decision, _, _ = answer(state, "Em thường chia nhỏ việc rồi làm lần lượt ạ.", story(
        asks_about="action", say="Trong chuyện đó chính bạn đã làm gì?"))
    assert decision.utterance == _ASK["vi"]["occasion"]
    decision, _, _ = answer(state, "Đợt nộp đồ án em ở lại sửa lỗi đến khuya.", story(
        situation="Đợt nộp đồ án", action="sửa lỗi đến khuya", asks_about="result", say="Rồi đồ án của bạn ra sao?"))
    assert decision.utterance == "Rồi đồ án của bạn ra sao?"


def test_a_complete_story_moves_on_and_an_invented_quote_does_not_count():
    whole = "Khi làm API đặt lịch em thấy thiếu test nên tự viết thêm, sau đó lỗi giảm hẳn. Từ đó em viết test trước."
    parts = {"situation": "Khi làm API đặt lịch", "action": "tự viết thêm", "result": "lỗi giảm hẳn",
             "lesson": "Từ đó em viết test trước"}
    state = started()
    assert answer(state, whole, story(**parts))[0].action == "next_section"
    decision, _, _ = answer(state, whole, story(**{**parts, "result": "khách hàng khen"}))
    assert decision.utterance == _ASK["vi"]["result"]


def test_a_story_without_a_lesson_is_asked_for_it_once():
    state = started()
    told = {"situation": "Khi làm API", "action": "em viết thêm test", "result": "lỗi giảm hẳn"}
    text = "Khi làm API em viết thêm test, lỗi giảm hẳn."
    decision, _, _ = answer(state, text, story(**told, asks_about="lesson", say="Từ chuyện test đó bạn rút ra điều gì?"))
    assert decision.action == "follow_up" and decision.utterance == "Từ chuyện test đó bạn rút ra điều gì?"
    assert answer(state, "Dạ em cũng không biết nữa.", story(**told))[0].action == "next_section"
    # It is no part of STAR: a report never says a story lacks it.
    assert state.story_parts["STORY-2"].told == ["situation", "action", "result"]


def test_an_introduction_is_asked_once_for_the_reason_to_apply():
    state = started(0)
    decision, _, model = answer(state, "Em là sinh viên năm cuối, từng làm API đặt lịch khám cho phòng mạch.")
    assert decision.action == "follow_up" and not model.seen
    assert decision.utterance == "Vì sao bạn muốn làm công việc Backend Developer này?"
    decision, turn, _ = answer(state, "Vì em thích làm phần xử lý dữ liệu.")
    assert decision.action == "next_section" and turn.kind == "answer"
    # Who has said it is not asked again, and a question back is answered first.
    state = started(0)
    assert answer(state, "Ý bạn là giới thiệu thế nào ạ?")[0].action == "clarify"
    assert answer(state, "Em học CNTT, em ứng tuyển vị trí này vì muốn làm backend lâu dài.")[0].action == "next_section"
    # It opens the interview, unless there is room for a single question.
    assert [q.competency_id for q in started(0, duration_min=5).scenario.questions] == ["BHV-TEAMWORK"]


def test_a_story_that_could_not_be_read_again_says_nothing_about_its_parts():
    """The last answer told the result, and the report still asked for it: the model was away for that reading."""
    state = started()
    answer(state, "Hồi làm đồ án em chia lại việc.", story(situation="Hồi làm đồ án", action="em chia lại việc"))
    state.transcript.append(Turn(turn_id="u-9", role="user", question_id="STORY-2", text="Cuối cùng kịp nộp ạ."))
    away = Model(_StoryTurn=[CoreError("MODEL_UNAVAILABLE", status=503, retryable=True)])
    questions = [q for q in grade_questions(state) if q.question_id == "STORY-2"]
    assert asyncio.run(check_stories(state, questions, CoreSettings(), SimpleNamespace(model=away, privacy=NoopPrivacy()))) == []
    assert state.story_parts == {}


def test_the_introduction_has_its_own_scale_and_no_missing_story_parts():
    state = started(0)
    state.transcript.append(Turn(turn_id="u-1", role="user", question_id="STORY-1", text="Em là sinh viên năm cuối."))
    dependencies = SimpleNamespace(model=Model(), privacy=NoopPrivacy())
    assert asyncio.run(check_stories(state, grade_questions(state), CoreSettings(), dependencies)) == []
    run = council_module._CouncilRun(GradingCouncil(None))
    run._grade_stories(introduction=True)
    assert "BHV-INTRO" in run.rubric
    run._grade_stories()
    assert "BHV-INTRO" not in run.rubric


def test_nobody_has_to_have_a_story_ready():
    state = started()
    decision, turn, _ = answer(state, "Em chưa từng gặp chuyện đó ạ.", story("no_experience"))
    assert decision.action == "follow_up" and decision.utterance == _ASK["vi"]["other"]
    decision, turn, _ = answer(state, "Dạ em không nhớ ra ạ.", story("no_experience"))
    assert decision.action == "next_section" and turn.kind == "dont_know"
    # Skipping is still skipping, without any model call.
    decision, turn, model = answer(state, "Cho em bỏ qua câu này")
    assert decision.action == "next_section" and turn.kind == "skip" and not model.seen


def test_asking_back_in_a_story_is_not_asking_the_interviewer():
    state = started()
    told = "Khách báo lỗi, em hỏi lại khách rồi sửa ngay trong ngày."
    decision, turn, _ = answer(state, told, story(
        situation="Khách báo lỗi", action="em hỏi lại khách rồi sửa", result="ngay trong ngày", lesson="hỏi lại khách"))
    assert decision.action == "next_section" and turn.kind == "answer"
    decision, turn, _ = answer(state, "Ý bạn là chuyện ở công ty ạ?", story("question_back", say="Chuyện ở đâu cũng được, miễn bạn tự làm."))
    assert (decision.action, turn.kind) == ("clarify", "clarification_request")
    assert decision.utterance == "Chuyện ở đâu cũng được, miễn bạn tự làm."


@pytest.mark.parametrize("code", ["MODEL_UNAVAILABLE", "INVALID_MODEL_OUTPUT"])
def test_the_interview_moves_on_without_a_reading_of_the_answer(code):
    assert answer(started(), "Em kể ạ.", CoreError(code))[0].action == "next_section"


# -- grade, memory and map ---------------------------------------------------------------------

def test_a_story_without_a_result_cannot_be_complete():
    assert story_coverage("q", ["situation", "action"], "vi").unanswered == ["kết quả"]
    assert story_coverage("q", ["situation", "action", "result"], "en").unanswered == []  # No task: fine.


def test_the_sample_answer_never_makes_up_what_was_not_told():
    sample = StarSampleAnswer(situation="Nhóm đổi yêu cầu sát ngày nộp.", task="Kịp nộp.", action="Em sửa lỗi.",
                              result="[số lỗi còn lại?]")
    shown = own_story(sample, ["action"], "vi")
    assert shown.situation.startswith("[Thêm bối cảnh") and shown.action == "Em sửa lỗi." and shown.task == "Kịp nộp."
    assert shown.result == "[số lỗi còn lại?]"  # The model's own note fits the story better.
    assert all(text.startswith("[Add") for _, text in own_story(sample, [], "en"))


@pytest.mark.parametrize("text", [
    "I met with him to address the scaling issue.", "Check the IP address of the pod first.",
    "Em kiểm tra địa chỉ IP của máy chủ.", "Set Cache-Control: max-age 60 on it."])
def test_feedback_keeps_words_that_only_look_like_personal_details(text):
    assert sanitize_memory_text(text) == (text, [])


@pytest.mark.parametrize("text", ["Address: 12 Le Loi, District 1", "My address is 12 Le Loi", "Địa chỉ 12 Lê Lợi, Quận 1"])
def test_a_home_address_is_still_removed(text):
    assert sanitize_memory_text(text)[0] == "[REDACTED]"


def test_the_topic_of_a_story_scores_like_its_story():
    run = council_module._CouncilRun(GradingCouncil(None))
    run._questions_of = {"BHV-PRESSURE": {"STORY-3"}}
    draft = SimpleNamespace(questions=[SimpleNamespace(question_id="STORY-3", accuracy=3, completeness=3, explanation=4)])
    assert run._near_questions(4, draft, "BHV-PRESSURE") == 4  # A technical topic keeps the grader's own score.
    run._grade_stories()
    assert run._near_questions(4, draft, "BHV-PRESSURE") == 3


def test_the_session_is_graded_as_stories_and_kept_apart_in_memory():
    state = started()
    text = "Khi làm API đặt lịch em thấy thiếu test nên tự viết thêm."
    state.transcript.append(Turn(turn_id="u-1", role="user", question_id="STORY-2", text=text))
    state.status, state.grading_operation_id = "FINISHING", "g"
    saved = {}
    panel = graders()
    for grader in panel.values():
        grader.scores = {"BHV-TEAMWORK": 4}

    async def memory_read(owner_id):
        return None

    async def memory_write(owner_id, memory):
        saved["memory"] = memory

    async def generate_feedback(ctx, request):
        return PracticeFeedback(improvement_plan=ImprovementPlan(summary="Kể rõ kết quả."), question_feedbacks=[
            QuestionFeedback(question_id="STORY-2", competency_id="BHV-TEAMWORK", question_type="behavioral")])

    note = "Bạn đã tự viết thêm test cho API đặt lịch."
    model = Model(_StoryTurn=[story(situation="Khi làm API đặt lịch", action="tự viết thêm")],
                  _Notes=[{"notes": [{"quote": "tự viết thêm", "text": note}]}])
    dependencies = SimpleNamespace(
        grader=GradingCouncil(ScriptedModerator(), SimpleNamespace(timeout=30), models=panel), model=model,
        privacy=NoopPrivacy(), clock=SimpleNamespace(now=lambda: 1_800_000_000.0),
        feedback=SimpleNamespace(generate_feedback=generate_feedback),
        memory=SimpleNamespace(memory_read=memory_read, memory_write=memory_write))
    assert asyncio.run(AssessmentService(CoreSettings(), dependencies).finish(state, CTX, Budget())) == 200
    assert state.report.warnings == []
    assert state.report.practice_feedback.question_feedbacks[0].star_parts == ["situation", "action"]
    [scored] = [item for item in state.report.question_evaluations if item.status == "scored"]
    assert scored.completeness <= 3 and "kết quả" in scored.comment
    assert state.report.council.rubric_version == council_module.STORY_RUBRIC_VERSION
    assert [(told.competency_id, told.text) for told in saved["memory"].told] == [("BHV-TEAMWORK", note)]
    [record] = saved["memory"].sessions
    assert record.kind == "behavioral" and saved["memory"].improvement_plan == ""
    assert CoachService._unseen(CoachPlan(role=record.role, level=record.level), saved["memory"]) == []


def test_graders_of_stories_get_no_technical_rules():
    run = council_module._CouncilRun(GradingCouncil(None))
    technical = run._grader_messages(run.panel[0], {"question_answers": []})[0].content
    run._grade_stories()
    stories = run._grader_messages(run.panel[0], {"question_answers": []})[0].content
    for rule in ("claims, not demonstrated competence", "Fact-check before scoring", "Claim về bản thân"):
        assert rule in technical and rule not in stories
    assert "true story from the candidate's own past" in stories


def target(requirements, uncovered):
    return JobTarget(jd_id="jd-1", role="Backend Developer", last_practiced="2026-12-20T00:00:00Z", uncovered=uncovered,
                     requirements=[JobRequirement(competency_id=cid, weight=1, quote=quote) for cid, quote in requirements])


def after(memory, sid, kind, scores, average, job):
    session = MemorySessionRecord(session_id=sid, date=f"2026-12-2{sid}T00:00:00Z", role="Backend Developer",
                                  scores=scores, average_score=average, kind=kind, jd_id="jd-1")
    return merge_session_into_memory(memory, candidate_id="c", session=session, improvement_plan_text="Ôn index." if
                                     kind == "technical" else "", now_ts=1_800_000_000, job_target=job)


@pytest.mark.parametrize("order", [("technical", "behavioral"), ("behavioral", "technical"),
                                   ("technical", "behavioral", "technical")])
def test_both_kinds_share_the_map_of_a_job_and_each_line_is_on_it_once(order):
    jobs = {"technical": (target([("DATABASE", "Thành thạo PostgreSQL")], ["Kỹ năng làm việc nhóm tốt.", "Biết Kafka"]),
                          {"DATABASE": 2}, 2.0),
            "behavioral": (target([("BHV-TEAMWORK", "Kỹ năng làm việc nhóm")], ["Thành thạo PostgreSQL", "Biết Kafka"]),
                           {"BHV-TEAMWORK": 4}, 4.0)}
    memory = None
    for sid, kind in enumerate(order):
        job, scores, average = jobs[kind]
        memory = after(memory, str(sid), kind, scores, average, job)
    board = build_progress_dashboard(memory, "c")
    [job] = board.readiness
    assert [(item.competency_id, item.status) for item in job.items] == [
        ("DATABASE", "weak"), (None, "not_asked"), ("BHV-TEAMWORK", "proven")]
    assert job.items[1].quotes == ["Biết Kafka"] and job.kinds == ["technical", "behavioral"]
    assert memory.improvement_plan == "Ôn index."  # A behavioural interview leaves the plan alone.
    # Never compared across kinds.
    assert board.average_delta == (0.0 if len(order) == 3 else None)
    assert json.loads(memory.model_dump_json())["sessions"][0]["kind"] == order[0]
