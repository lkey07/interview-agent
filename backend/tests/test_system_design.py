"""A system design interview: its problems, the steps the application leads through, the sketch drawn from the
candidate's words, and a grade with limits that the application sets."""

import asyncio
from types import SimpleNamespace

import pytest
from council_fakes import NoopPrivacy
from test_behavioral_interview import CTX, Model, prepare

from interview_core.assessment import AssessmentService
from interview_core.config import CoreSettings
from interview_core.contracts import (
    DesignLink,
    DesignPart,
    DesignState,
    Hint,
    Turn,
)
from interview_core.design import (
    _SAY,
    DesignReading,
    design_view,
    only_the_question,
    redraw,
    step_seconds,
)
from interview_core.design_grading import limits
from interview_core.design_planning import choose_problem, role_group
from interview_core.design_problems import (
    ARCHITECTURE,
    DESIGN_PROBLEMS,
    DESIGN_SIDES,
    PROBLEM_BY_ID,
)
from interview_core.errors import CoreError
from interview_core.interviewing import InterviewWorkflow
from interview_core.language import (
    has_vietnamese_diacritics,
    has_vietnamese_prose,
    too_long_to_hear,
)
from interview_core.live_problems import DIFFICULTIES
from interview_core.llm import Budget
from interview_core.memory_guard import topic_kind, weak_for_any_role

READING = {"intent": "answer", "facts_asked": [], "parts_added": [], "parts_removed": [], "links_added": [],
           "settled": [], "say": None}
VI = _SAY["vi"]
ROOM = {"kind": "system_design", "duration_min": 45}
LINKS = PROBLEM_BY_ID["short-links"]


def test_every_role_and_level_has_problems_to_choose_from():
    roles = ["AI Engineer", "Software Engineer", "Backend Engineer", "Frontend Engineer", "Fullstack Engineer",
             "DevOps Engineer", "Data Engineer", "Data Science", "QA Engineer", "Kỹ sư nhúng"]
    for role in roles:
        for level, difficulties in DIFFICULTIES.items():
            names = [p.problem_id for p in DESIGN_PROBLEMS if p.difficulty in difficulties
                     and (not p.groups or role_group(role) in p.groups)]
            assert len(names) >= 2, (role, level)
            seen: list[str] = []
            for _ in names:
                seen.append(choose_problem(role, level, done=seen, seed="s").problem_id)
            assert sorted(seen) == sorted(names)  # New ones first,
            assert choose_problem(role, level, done=seen, seed="s").problem_id == seen[0]  # then the oldest.


def test_the_problems_can_be_spoken_and_their_ids_are_unique():
    for problem in DESIGN_PROBLEMS:
        ids = [*(f.fact_id for f in problem.facts)]
        settled = [*(n.need_id for n in problem.needs), *(i for d in problem.deeps for i in d.point_ids())]
        assert len(set(ids)) == len(ids) and len(set(settled)) == len(settled)
        assert 2 <= sum(f.needed for f in problem.facts) <= 4
        assert len(problem.needs) == 4 and len(problem.deeps) == 3 and len(problem.changes) == 2
        asked = [*(n.ask for n in problem.needs), *(d.ask for d in problem.deeps), *problem.changes]
        for text in [*asked, *(f.answer for f in problem.facts), problem.spoken, problem.statement, problem.good]:
            assert has_vietnamese_diacritics(text["vi"]), text
            assert not has_vietnamese_prose(text["en"]), text
        for text in asked:
            assert not too_long_to_hear(text["vi"]) and not too_long_to_hear(text["en"]), text


def test_an_interview_is_one_problem_that_stays_a_surprise():
    jd = "Thiết kế hệ thống chịu tải cao. Thành thạo Docker."
    lines = [{"quote": "Thiết kế hệ thống chịu tải cao", "topic_id": ARCHITECTURE}, {"quote": "Thành thạo Docker", "topic_id": None}]
    state = prepare(Model(RequirementLines=[{"lines": lines}]), jd=jd, **ROOM)
    assert not state.warnings
    problem = PROBLEM_BY_ID[state.design.problem_id]
    section, = state.scenario.sections
    assert section.competency_id == ARCHITECTURE and problem.title["vi"] not in section.title
    assert section.questions[0].text == f"{problem.spoken['vi']} {VI['open']}"
    assert [item.competency_id for item in state.profile.required_competencies] == [ARCHITECTURE]
    assert set(state.scenario_topics) == {side.side_id for side in DESIGN_SIDES}


def test_an_unread_job_description_does_not_stop_the_interview():
    state = prepare(Model(RequirementLines=[CoreError("MODEL_UNAVAILABLE", status=503, retryable=True)]), **ROOM)
    assert state.warnings == ["JOB_REQUIREMENTS_UNREAD"]


class Interview:
    """An interview about short links whose readings are written in the test."""

    def __init__(self, *, grade=None, **changes):
        self.model = Model(RequirementLines=[{"lines": []}], DesignReading=[], _DesignGrade=[grade] if grade else [])
        self.state = prepare(self.model, **ROOM, **changes)
        self.state.design = DesignState(problem_id="short-links")
        self.state.scenario.sections[0].questions[0].question_id = "short-links"
        self.now = 1000.0
        self.deps = SimpleNamespace(model=self.model, privacy=NoopPrivacy(), clock=SimpleNamespace(now=lambda: self.now),
                                    context=None, prompt_guard=None, memory=None, grader=None)
        InterviewWorkflow(CoreSettings(), self.deps).start(self.state, None)

    def say(self, text="Em nghĩ là như vậy.", after=20, reading=None, **changes):
        self.now += after
        changes["settled"] = [{"id": item, "words": text} for item in changes.get("settled", [])]
        self.model.replies["DesignReading"] = [reading or {**READING, **changes}]
        turn = Turn(turn_id=f"u{len(self.state.transcript)}", role="user", question_id="short-links", text=text)
        refused = asyncio.run(InterviewWorkflow(CoreSettings(), self.deps).answer(
            self.state, text, CTX, Budget(max_requests=6, max_tools=2, timeout=20), user_turn=turn))
        assert refused is None
        return self.state.transcript[-1].text


def test_the_interviewer_answers_what_is_asked_and_tells_the_rest_before_the_design():
    room = Interview()
    assert room.say("Có bao nhiêu lượt mở ạ?", intent="question", facts_asked=["traffic"]) == LINKS.facts[0].answer["vi"]
    assert room.say("Dạ em hiểu rồi.") == VI["more"]
    reply = room.say("Em bắt đầu nhé.", intent="ready")
    assert room.state.design.step == "design" and room.state.design.facts_asked == ["traffic"]
    assert LINKS.facts[3].answer["vi"] in reply and LINKS.facts[0].answer["vi"] not in reply
    assert reply.endswith(VI["sketch"])
    view = design_view(room.state)
    assert len(view.facts) == 2 and view.title == LINKS.title["vi"]


def test_a_design_is_drawn_and_its_gaps_are_asked_for_before_going_deeper():
    room = Interview()
    reply = room.say("Em có web server ghi vào database.", intent="design", settled=["store"],
                     parts_added=[{"name": "Web server", "kind": "service"}, {"name": "Database", "kind": "database"}],
                     links_added=[{"source": "web server", "target": "Database", "label": "lưu liên kết"}])
    # After the facts nobody asked for, they may go on by themselves; then the first open question follows.
    assert reply.endswith(VI["anything_else"]) and VI["note"] in reply
    assert room.say("Dạ không ạ.") == LINKS.needs[0].ask["vi"]
    assert room.state.design.links == [DesignLink(source="Web server", target="Database", label="lưu liên kết")]
    assert room.say(intent="stuck") == VI["start_small"]
    assert room.say(intent="design", settled=["create", "open"]) == LINKS.needs[3].ask["vi"]
    reply = room.say(intent="design", settled=["count"])
    assert room.state.design.step == "deep" and reply == f"{VI['deep']} {LINKS.deeps[0].ask['vi']}"
    assert room.state.design.needs_asked == ["create", "count"]


def deep_room(**changes):
    room = Interview(**changes)
    room.say(intent="design", settled=["create", "store", "open", "count", "reads-1"])
    assert room.state.design.step == "deep"
    return room


def test_an_open_point_is_probed_once_and_then_the_next_part_follows():
    room = deep_room()
    assert room.say(settled=["codes-1"], say="Hai yêu cầu đến cùng một lúc thì sao?") == "Hai yêu cầu đến cùng một lúc thì sao?"
    # The part they already said something about comes last.
    assert room.say(say="Còn gì nữa không bạn?") == LINKS.deeps[2].ask["vi"]
    assert room.say("Em không biết.", intent="stuck") == f"{VI['never_mind']} {LINKS.deeps[1].ask['vi']}"
    reply = room.say(settled=["reads-2", "reads-3"])
    assert reply == f"{VI['change']} {LINKS.changes[0]['vi']}"
    assert room.say() == LINKS.changes[1]["vi"]
    assert room.say() == VI["weakest"]
    assert room.say() == VI["bye"]
    assert room.state.status == "FINISHING"


@pytest.mark.parametrize(("said", "asked"), [
    ("Rất tốt, cách đó xử lý triệt để. Thế nếu máy chủ tắt thì sao?", "Thế nếu máy chủ tắt thì sao?"),
    ("Exactly, that is the right approach. How do you check it?", "How do you check it?"),
    ("Chính xác, vậy tin đang gửi thì ở đâu?", "Vậy tin đang gửi thì ở đâu?"),
    ("Hai yêu cầu đến cùng lúc thì sao?", "Hai yêu cầu đến cùng lúc thì sao?"),
    ("Hay là bạn thử nghĩ khi mạng chậm thì sao?", "Hay là bạn thử nghĩ khi mạng chậm thì sao?"),
    ("Đúng lúc đó, tin đang gửi thì ở đâu?", "Đúng lúc đó, tin đang gửi thì ở đâu?"),
    ("Cách đó rất hợp lý.", ""), (None, "")])
def test_a_probe_does_not_tell_whether_the_answer_was_right(said, asked):
    assert only_the_question(said) == asked


def test_a_point_is_settled_only_by_words_that_were_said():
    room = deep_room()
    room.say("Em sinh mã từ số tăng dần.", reading={**READING, "settled": [
        {"id": "codes-1", "words": "sinh mã từ số tăng dần"}, {"id": "codes-2", "words": "ràng buộc duy nhất"}]})
    assert "codes-1" in room.state.design.settled and "codes-2" not in room.state.design.settled


def test_time_moves_the_interview_on():
    room = deep_room()
    late = step_seconds(room.state, "deep") + 1
    assert room.say(after=late, settled=["codes-1"]).startswith(VI["change"])
    assert room.say(after=step_seconds(room.state, "change") + 1) == VI["bye"]


def test_skipping_passes_over_one_part_and_needs_no_model():
    room = deep_room()
    reply = room.say("bỏ qua câu này")
    assert len(room.model.replies["DesignReading"]) == 1  # Not read.
    assert reply == f"{VI['never_mind']} {LINKS.deeps[2].ask['vi']}" and room.state.status == "ACTIVE"


def test_the_interview_goes_on_without_the_model_once_the_design_started():
    room = deep_room()
    broken = CoreError("MODEL_UNAVAILABLE", status=503, retryable=True)
    assert room.say(reading=broken) == VI["why"]
    # A question about the requirements would stay unanswered, so the candidate sends it again.
    with pytest.raises(CoreError):
        Interview().say("Có bao nhiêu người dùng?", reading=broken)


def test_the_sketch_follows_corrections_and_ignores_what_does_not_fit():
    design = DesignState(problem_id="short-links", parts=[DesignPart(name="API", kind="service"),
                                                          DesignPart(name="MySQL", kind="database")],
                         links=[DesignLink(source="API", target="MySQL")])
    redraw(design, DesignReading(**{**READING, "parts_removed": ["mysql"],
                                    "parts_added": [{"name": "  Redis ", "kind": "cache"}, {"name": "api", "kind": "service"},
                                                    {"name": "x" * 60, "kind": "other"}],
                                    "links_added": [{"source": "API", "target": "redis", "label": ""},
                                                    {"source": "API", "target": "Kafka", "label": ""},
                                                    {"source": "API", "target": "API", "label": ""}]}))
    assert [part.name for part in design.parts] == ["API", "Redis"]
    assert [(link.source, link.target) for link in design.links] == [("API", "Redis")]


SIDE = {"score": 5, "quotes": ["dùng Redis"], "comment": "Bạn giải thích rõ ràng."}
GRADE = {"mistakes": [], "covered": [{"id": "create", "words": "Em dùng Redis"}, {"id": "codes-2", "words": "dùng Redis"},
                                     {"id": "codes-1", "words": None}, {"id": "store", "words": "em lưu vào MySQL"}], "requirements": SIDE, "architecture": SIDE, "depth": SIDE,
         "communication": SIDE, "strength_side": "depth", "strength": "Bạn đi sâu vào bộ nhớ đệm.",
         "improvement_side": "requirements", "improvement": "Bạn nên hỏi về số lượt mở trước.",
         "practise": "Mỗi ngày chọn một ứng dụng và viết năm câu hỏi về yêu cầu."}


def graded(grade=None, *, mode="exam", **design):
    room = Interview(mode=mode, grade={**GRADE, **(grade or {})})
    room.say("Em dùng Redis để giữ dữ liệu mãi mãi vì nó không bao giờ mất.")
    for name, value in design.items():
        setattr(room.state.design, name, value)
    if mode == "practice":
        room.state.hints = [Hint(question_id="short-links", text="Gợi ý.", created_at=0)]
    room.state.status = "FINISHING"
    status = asyncio.run(AssessmentService(CoreSettings(), room.deps).finish(
        room.state, CTX, Budget(max_requests=6, max_tools=6, timeout=30)))
    return status, room.state


def scores(state):
    return {item.competency_id: item.score for item in state.report.competencies}


def test_a_report_shows_what_was_said_what_is_missing_and_the_sketch():
    asked = {"facts_asked": ["traffic"], "deeps_asked": ["codes"]}
    status, state = graded(**asked, parts=[DesignPart(name="Redis", kind="cache")])
    report = state.report.design
    assert status == 200 and state.status == "COMPLETED"
    assert set(scores(state).values()) == {5} and all(side.limit is None for side in report.sides)
    assert state.report.competencies[0].evidence[0].quote == "dùng Redis"
    topic, = report.topics
    assert topic.said == [LINKS.deeps[0].points[1]["vi"]] and len(topic.missing) == 2
    assert report.facts_missed == [LINKS.facts[3].answer["vi"]] and len(report.open_needs) == 3
    assert state.report.spoken_turn_ids == []  # It was typed.
    assert report.parts[0].name == "Redis" and report.practise and state.report.live_code is None
    conclusion = state.report.conclusion
    assert conclusion.strength.competency_id == "DSN-DEPTH"
    assert conclusion.improvement.competency_id == "DSN-REQUIREMENTS"


def test_the_application_limits_the_scores():
    wrong = {"quote": "nó không bao giờ mất", "correction": "Redis giữ dữ liệu trong bộ nhớ và có thể mất."}
    invented = {"quote": "em dùng MongoDB cho nhanh", "correction": "Không ai nói câu này."}
    _, state = graded({"mistakes": [wrong, invented]}, deeps_asked=["codes"], needs_asked=["create", "store", "open"])
    assert scores(state) == {"DSN-REQUIREMENTS": 3, "DSN-ARCHITECTURE": 3, "DSN-DEPTH": 4, "DSN-COMMUNICATION": 5}
    assert [side.limit for side in state.report.design.sides] == ["no_questions", "prompted", "mistakes", None]
    assert [item.quote for item in state.report.design.mistakes] == ["nó không bao giờ mất"]
    # What was said wrongly is not among what was said.
    covered = [{"id": "codes-1", "words": "vì nó không bao giờ mất"}, {"id": "codes-2", "words": "dùng Redis"}]
    _, state = graded({"mistakes": [wrong], "covered": covered}, deeps_asked=["codes"])
    assert state.report.design.topics[0].said == [LINKS.deeps[0].points[1]["vi"]]
    design = DesignState(problem_id="short-links", facts_asked=["traffic"])
    assert limits(design, 0) == {"depth": (2, "not_reached")}


def test_hints_lower_the_average_of_the_interview():
    asked = {"facts_asked": ["traffic"], "deeps_asked": ["codes"]}
    _, state = graded(mode="practice", **asked)
    assert state.report.conclusion.average_score == 4.5


def test_its_sides_belong_to_this_kind_of_interview_for_every_role():
    ids = [side.side_id for side in DESIGN_SIDES]
    assert {topic_kind(item) for item in ids} == {"system_design"}
    assert weak_for_any_role([*ids, "QA-JUN-01"]) == ids
