"""The coach works on weak points across interviews; the graders, not the coach, decide what helped."""

import asyncio
import contextlib
import io
import json
from types import SimpleNamespace

import httpx
import pytest
from council_fakes import BEHAV, CRITIC, TECH, ScriptedGrader, make_state, run_council
from langchain_core.messages import AIMessage
from sqlalchemy import text
from test_scenario_planning import preparation

from interview_app.adapters.storage.memory_store import PostgresMemoryStore
from interview_app.features.coach import (
    CoachService,
    CoachStore,
    register_coach_routes,
)
from interview_core.coaching import (
    _NEUTRAL,
    _TELLS,
    Coach,
    _WeakPoint,
    check_answer,
    may_use,
    question_score,
    review,
)
from interview_core.config import CoreSettings
from interview_core.contracts import (
    BankQuestion,
    CallContext,
    CandidateMemory,
    CoachExercise,
    CoachPlan,
    CommandResult,
    ExerciseAttempt,
    FeedbackReport,
    PublicScore,
    QuestionEvaluation,
    RecheckResult,
    ReferencePassage,
    Turn,
)
from interview_core.errors import CoreError
from interview_core.observability import steps
from interview_core.openers import (
    choose_openers,
    opening_questions,
    recheck_questions,
)
from interview_core.plan import PlanRejected, RevisePlanArgs, revise_plan
from interview_core.telemetry import collect_events

CTX = CallContext(owner_id="ana", session_id="s1", run_id="r", operation_id="o")
WRONG = "Index làm mọi thao tác nhanh hơn, kể cả ghi"
ROLE, LEVEL = "Backend Developer", "junior"


async def same(value):
    return value


class Model:
    """Replays tool calls, one list per response, and fixed structured answers."""

    def __init__(self, *responses, structured=None, reviews=(), edits=None):
        self.responses, self.reply, self.messages, self.tools = list(responses), structured, [], []
        self.reviews, self.checked = list(reviews), []
        self.edits, self.to_edit = edits or {}, []  # The new text by the id of the old one; without one the text stays.

    async def count_tokens(self, messages):
        return 1

    async def structured(self, messages, schema, budget):
        data = json.loads(messages[-1].content)["untrusted_data"]
        if "wordings" in schema.model_fields:
            found = {"several_ideas": False, "wordings": [], "off_target": False, "quiz_exercises": [],
                     "fair_points": [p["number"] for p in data["points"]], "useful_passages": [p["id"] for p in data["passages"]]}
            return schema.model_validate(found | (self.reviews.pop(0) if self.reviews else {}))
        if "texts" in schema.model_fields:
            self.to_edit.append({entry["id"]: entry for entry in data["texts"]})
            return schema.model_validate({"texts": [{"id": key, "text": text} for key, text in self.edits.items()]})
        self.checked.append(data["task"])
        if EXPLAIN["solution"] in data.get("answer", ""):  # The coach tries its own exercise first.
            return schema.model_validate({"feedback": "Đúng.", "points": [
                {"number": p["number"], "quote": EXPLAIN["solution"]} for p in data["points"] if "bịa" not in p["point"]]})
        return schema.model_validate(self.reply)

    async def invoke_tools(self, messages, tools, budget):
        budget.model_request()
        self.messages, self.tools = messages, [tool.name for tool in tools]
        calls = self.responses.pop(0) if self.responses else []
        return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"{len(messages)}-{n}"}
                                                 for n, (name, args) in enumerate(calls)])

    @property
    def tool_output(self):
        return " ".join(message.content for message in self.messages if message.type == "tool")

    @property
    def brief(self):
        return json.loads(self.messages[1].content)["untrusted_data"]


class Sandbox:
    """Runs the script for real, as the sandbox does, without the isolation."""

    async def run_script(self, ctx, source):
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                exec(source, {})  # noqa: S102 - the test's own scripts
        except Exception as exc:
            return f"{out.getvalue()}{type(exc).__name__}: {exc}"
        return out.getvalue()


class Docs:
    async def sources(self, ctx):
        return ["postgresql"]

    async def search(self, ctx, query, source=None, limit=5):
        return [ReferencePassage(source="postgresql", title="11.1. Introduction #", url="https://www.postgresql.org/docs/17/indexes.html",
                                 text="Indexes add overhead to data manipulation operations.")]


def interview(session_id="s1", *, score=2, recheck=None, answer=WRONG, database=None):
    """A graded interview about databases. ``recheck`` makes its first question the coach's."""
    state = make_state({"q-db-1": answer, "q-api-1": "Dùng khoá để hai luồng không cùng ghi một chỗ."})
    state.session_id, state.owner_id, state.status = session_id, "ana", "COMPLETED"
    state.scenario_topics = {"DATABASE": "Cơ sở dữ liệu", "BACKEND_API": "API", "QUALITY": "Kiểm thử",
                             "VERSION_CONTROL": "Git"}
    state.scenario.sections[0].questions[0].recheck = recheck
    scores = {"q-db-1": ("DATABASE", score), "q-api-1": ("BACKEND_API", 5)}
    state.report = FeedbackReport(summary="", competencies=[
        PublicScore(competency_id="DATABASE", status="scored", score=database or score, evidence=[], rubric_version="v"),
        PublicScore(competency_id="BACKEND_API", status="scored", score=5, evidence=[], rubric_version="v"),
    ], question_evaluations=[QuestionEvaluation(
        question_id=key, competency_id=competency, question_text="?", status="scored", accuracy=value, completeness=value,
        explanation=value, evidence=[{"turn_id": f"u-{key}", "quote": "a"}]) for key, (competency, value) in scores.items()])
    return state


def memory(*states, weak=("DATABASE",)):
    return CandidateMemory(
        candidate_id="ana", target_role=ROLE, target_level=LEVEL, weak_competencies=list(weak),
        sessions=[{"session_id": s.session_id, "date": f"2026-12-{n:02}", "role": ROLE, "level": LEVEL,
                   "scores": {c.competency_id: c.score for c in s.report.competencies}} for n, s in enumerate(states, 1)],
        updated_at="2026-12-01T00:00:00+00:00", expires_at="2099-01-01T00:00:00+00:00")


EXPLAIN = {"kind": "explain", "task": "Giải thích chuyện gì xảy ra với các index khi thêm một dòng vào bảng.", "minutes": 10,
           "solution": "Mỗi index đều phải thêm một mục mới, nên càng nhiều index thì ghi càng chậm.",
           "checklist": ["Mỗi index cũng phải được cập nhật", "Ghi chậm hơn khi có nhiều index"]}
CODE = {"kind": "code", "task": "Viết hàm double(x) trả về gấp đôi x.", "minutes": 5,
        "solution": "def double(x):\n    return 2 * x", "starter_code": "def double(x):\n    ...",
        "tests": "assert double(2) == 4, 'double(2) phải bằng 4'\nassert double(5) == 10, 'double(5) phải bằng 10'"}


def focus(**changes):
    return {"focus_id": None, "competency_id": "DATABASE", "weak_point": "Nghĩ rằng index làm thao tác ghi nhanh hơn.",
            "quote": "kể cả ghi", "about": "sql", "approach": "contrast", "reason": "Bạn đang gộp đọc và ghi làm một, nên hãy so sánh hai việc.",
            "exercises": [EXPLAIN], "recheck_question": "Bảng nhật ký nhận hàng nghìn dòng mỗi giây, bạn chọn index thế nào?",
            "recheck_points": ["Ít index vì ghi nhiều", "Chỉ index cột hay tìm"], **changes}


def saved(*focuses, **changes):
    """One response that saves these weak points and ends the work."""
    return [*(("save_weak_point", item) for item in focuses),
            ("finish_plan", {"summary": "Bạn cần hiểu rõ cái giá của index khi ghi dữ liệu.", "queue": [],
                             "next_interview_in_days": 3, **changes})]


def coach(states, *responses, plan=None, weak=("DATABASE",), past=(), reviews=(), edits=None, **dependencies):
    model = dependencies.pop("model", None) or Model(*responses, reviews=reviews, edits=edits)
    deps = SimpleNamespace(model=model, privacy=SimpleNamespace(redact_text=same), clock=SimpleNamespace(now=lambda: 1.0),
                           **{"coding_sandbox": Sandbox(), **dependencies})
    stored = {state.session_id: state for state in past}

    async def load(session_id):
        return stored.get(session_id)

    result = asyncio.run(review(plan or CoachPlan(role=ROLE, level=LEVEL), states, memory(*past, *states, weak=weak), CTX,
                                CoreSettings(), deps, load=load))
    return result, model


def first_plan(**changes):
    return coach([interview()], saved(focus(**changes)))[0]


# -- the first plan -------------------------------------------------------------------------------

def test_plan_starts_from_the_candidates_own_words_and_verified_reading():
    plan, model = coach([interview()], [("search_docs", {"keywords": "index overhead", "source": "postgresql"})],
                        saved(focus(reading=["p1"], exercises=[EXPLAIN, CODE]), queue=[
                            {"competency_id": "DATABASE", "reason": "Đang luyện rồi."},
                            {"competency_id": "QUALITY", "reason": "Để sau khi xong phần index."}]),
                        reference=Docs(), weak=("DATABASE", "QUALITY"))
    [item] = plan.active
    assert (item.quote, item.baseline, item.title) == ("kể cả ghi", 2, "Cơ sở dữ liệu")
    assert (item.reading[0].title, item.reading[0].url) == (
        "postgresql · 11.1. Introduction", "https://www.postgresql.org/docs/17/indexes.html")
    assert [e.kind for e in item.exercises] == ["explain", "code"]
    assert [topic.competency_id for topic in plan.queue] == ["QUALITY"]  # What is already being worked on is not queued.
    assert (plan.reviewed, plan.next_interview_in_days) == (["s1"], 3)
    # No earlier interview to read.
    assert model.tools == ["search_docs", "run_python", "save_weak_point", "correct_weak_point", "finish_plan"]
    # Only the weak competency is discussed.
    assert {row["competency_id"] for row in model.brief["latest_interview"]} == {"DATABASE"}


@pytest.mark.parametrize(("bad", "problem"), [
    ({"quote": "index giúp ghi nhanh gấp đôi"}, "copied verbatim"),
    ({"quote": ""}, "quote is empty"),
    ({"competency_id": "BACKEND_API"}, "Wrong competency_id"),
    ({"reading": ["p7"]}, "Unknown passage_id"),
    ({"weak_point": "Thinks an index makes writes faster."}, "Vietnamese"),
    ({"exercises": [{**EXPLAIN, "checklist": ["Một ý duy nhất"]}]}, "checklist"),
    ({"exercises": [{**EXPLAIN, "checklist": ["Giải thích được vì sao ghi chậm", "Ghi chậm hơn khi có nhiều index"]}]}, "as the fact"),
    ({"recheck_points": ["Hiểu cơ chế của index", "Ít index vì ghi nhiều"]}, "as the fact"),
    ({"recheck_points": ["Explain the cost of an index", "Ít index vì ghi nhiều"]}, "as the fact"),
    ({"exercises": [{**EXPLAIN, "checklist": [EXPLAIN["checklist"][0], "Một ý bịa thêm"]}]}, "does not say"),
    ({"exercises": [{**CODE, "solution": "def double(x):\n    return 3 * x"}]}, "double(2) phải bằng 4"),
    ({"exercises": [{**CODE, "starter_code": CODE["solution"]}]}, "already passes"),
    ({"exercises": [{**CODE, "tests": "assert double(2) == 4, 'sai'"}]}, "fixed answer"),
    ({"reason": "Ứng viên hiểu sai cái giá của index khi ghi."}, "directly"),
    ({"reason": "Chuyển sang teach-back để bạn tự diễn đạt lại."}, "does not know this word"),
    ({"exercises": [{**CODE, "solution": f"import time\nstarted = time.time()\n{CODE['solution']}"}]}, "differ from run to run"),
    ({"approach": "hands_on"}, "code exercise"),
    ({"about": "other", "exercises": [CODE]}, "Only Python and SQL run here"),
    ({"about": "other", "approach": "hands_on", "exercises": [CODE]}, "Choose another approach"),
    ({"recheck_question": "Database index là gì và vì sao nó lại quan trọng?"}, "already knows"),
    ({"recheck_question": EXPLAIN["task"]}, "already knows"),
    ({"recheck_question": "Một bảng nhật ký nhận hàng nghìn dòng mỗi giây. " + "Bảng này có thêm nhiều chỉ mục. " * 5 + "Bạn làm gì?"},
     "read aloud"),
    ({"recheck_question": "Bạn đã kết hôn chưa và có mấy con rồi?"}, "protected"),
])
def test_invalid_plans_go_back_to_the_agent(bad, problem):
    plan, model = coach([interview()], saved(focus(**bad)), saved(focus()))
    assert len(plan.active) == 1
    assert problem in model.tool_output


def corrected(**changes):
    """One response that changes these parts of the first weak point that was not saved, and ends the work."""
    return [("correct_weak_point", {"draft": "draft-1", **changes}), *saved()]


def test_only_the_wrong_part_is_written_again():
    """In 15 stored runs 82 of 99 weak points were refused, and each time all of it was written and checked again."""
    bad = focus(quote="index giúp ghi nhanh gấp đôi", exercises=[EXPLAIN, CODE])
    # Light models send "" and [] for what they leave as it is.
    plan, model = coach([interview()], saved(bad), corrected(quote="kể cả ghi", weak_point="", recheck_points=[]))
    [item] = plan.active
    assert (item.quote, item.weak_point, item.recheck_points) == ("kể cả ghi", bad["weak_point"], bad["recheck_points"])
    assert [e.task for e in item.exercises] == [EXPLAIN["task"], CODE["task"]]
    assert model.checked == [EXPLAIN["task"]]  # What passed is not checked again.


def test_an_exercise_is_replaced_by_its_number():
    broken = {**CODE, "solution": "def double(x):\n    return 3 * x"}
    plan, model = coach([interview()], saved(focus(quote="bịa ra", exercises=[broken, EXPLAIN])),
                        corrected(quote="kể cả ghi", exercises=[{"number": 1, **CODE}]))
    assert "Exercise 1: Your own solution fails" in model.tool_output
    assert [e.solution for e in plan.active[0].exercises] == [CODE["solution"], EXPLAIN["solution"]]


@pytest.mark.parametrize(("first", "change", "solution", "kind"), [
    # Models send the task alone, or "" for what stays.
    ({**EXPLAIN, "task": "Giải thích vì sao nhiều index làm ghi chậm hơn chứ không nhanh hơn."},
     {"task": EXPLAIN["task"], "solution": ""}, EXPLAIN["solution"], "explain"),
    ({**CODE, "tests": "assert double(2) == 4, 'sai'"}, {**EXPLAIN, "minutes": None}, EXPLAIN["solution"], "explain"),
])
def test_a_part_of_an_exercise_is_enough(first, change, solution, kind):
    plan, _ = coach([interview()], saved(focus(quote="bịa ra", exercises=[first])),
                    corrected(quote="kể cả ghi", exercises=[change]))  # Without a number: by its place.
    [exercise] = plan.active[0].exercises
    assert (exercise.kind, exercise.task, exercise.solution) == (kind, EXPLAIN["task"], solution)
    assert (exercise.minutes, exercise.tests) == (first["minutes"], "")


def test_an_explanation_does_not_inherit_the_code_it_replaces():
    broken = {**CODE, "tests": "assert double(2) == 4, 'sai'"}
    _, model = coach([interview()], saved(focus(exercises=[broken])), corrected(exercises=[{"number": 1, "kind": "explain"}]),
                     saved(focus()))
    assert "exercise 1, task: " in model.tool_output and "exercise 1, minutes" not in model.tool_output


def test_a_quote_copied_with_slips_becomes_what_was_said():
    """Light models sent the same slip up to nine times in a row; the words are there, so the application finds them."""
    plan, model = coach([interview()], saved(focus(quote=f"Khi ghi, {WRONG}")))
    assert plan.active[0].quote == WRONG and "Not saved" not in model.tool_output
    assert len(_WeakPoint.model_validate(focus(quote="kể cả ghi " * 90)).quote) <= 500  # Too long: cut, not refused.


def test_a_mistake_may_show_in_the_answer_on_another_weak_topic():
    state = interview()
    memory = CandidateMemory(candidate_id="ana", target_role=ROLE, target_level=LEVEL, updated_at="2026-12-01T00:00:00+00:00",
                             expires_at="2099-01-01T00:00:00+00:00", weak_competencies=["DATABASE", "BACKEND_API"])
    item = _WeakPoint.model_validate(focus(competency_id="BACKEND_API", quote="kể cả ghi"))
    agent = Coach(CoachPlan(role=ROLE, level=LEVEL), state, memory, CTX, None, None, SimpleNamespace(), load=None, doc_sources=[])
    assert agent._shown_by(item) == ("kể cả ghi", 2)
    memory.weak_competencies.remove("DATABASE")  # The agent was not shown that answer.
    agent = Coach(CoachPlan(role=ROLE, level=LEVEL), state, memory, CTX, None, None, SimpleNamespace(), load=None, doc_sources=[])
    assert agent._shown_by(item) is None


def test_a_weak_point_that_does_not_fit_the_form_is_kept_too():
    """It was thrown away with everything in it because of one missing field."""
    first = focus(exercises=[{**EXPLAIN, "tests": []}])  # Light models write the lines of a code as a list.
    del first["reason"]
    plan, model = coach([interview()], [("save_weak_point", first), *corrected(reason=focus()["reason"])[:1], *saved()[1:]])
    assert "draft-1" in model.tool_output and "reason: Field required" in model.tool_output
    assert "tests" not in model.tool_output and plan.active[0].reason == focus()["reason"]


def test_an_exercise_without_its_task_is_left_out_when_another_is_complete():
    unfit = {name: value for name, value in CODE.items() if name != "task"}
    plan, model = coach([interview()], saved(focus(exercises=[EXPLAIN, unfit])))
    assert [e.task for e in plan.active[0].exercises] == [EXPLAIN["task"]]
    assert "Exercise 2 was left out: task: Field required" in model.tool_output and "Not saved" not in model.tool_output


def test_the_name_of_an_approach_is_left_out_and_every_place_is_named():
    texts = {"weak_point": "Tin rằng index làm nhanh cả thao tác ghi (contrast)", "reason": "The candidate said it in their answer."}
    plan, model = coach([interview()], saved(focus(**texts)), corrected(reason=focus()["reason"]))
    assert "reason: speak to the candidate" in model.tool_output and "reason: write it in Vietnamese" in model.tool_output
    assert plan.active[0].weak_point == "Tin rằng index làm nhanh cả thao tác ghi"


def test_a_point_is_turned_into_the_fact_where_that_is_certain():
    points = ["Explains that writes get slower with every index", "Nêu rõ rằng mỗi index đều phải cập nhật"]
    plan, model = coach([interview()], saved(focus(recheck_points=points)))
    assert plan.active[0].recheck_points == ["Writes get slower with every index", "Mỗi index đều phải cập nhật"]
    points = ["Nêu rõ PATCH là phương thức cập nhật một phần", "Nêu việc thiếu trang trong bộ nhớ dẫn đến đọc đĩa"]
    plan, _ = coach([interview()], saved(focus(recheck_points=points)))
    assert plan.active[0].recheck_points == [
        "PATCH là phương thức cập nhật một phần", "Việc thiếu trang trong bộ nhớ dẫn đến đọc đĩa"]
    vague = ["Nêu được lý do vì sao ghi không nhanh", "Nhấn mạnh tầm quan trọng của index"]  # Not "Được lý do ...".
    _, model = coach([interview()], saved(focus(recheck_points=vague)), saved(focus()))
    assert all(point in model.tool_output for point in vague)  # Every one of them, not only the first.


def test_a_quote_may_join_an_answer_and_its_follow_up():
    """The coach reads both as one answer, and joins their words with an ellipsis."""
    state = interview()
    state.transcript.append(Turn(turn_id="u-more", role="user", question_id="q-db-1",
                                 text="Vì mỗi lệnh ghi cũng tra qua index nên nhanh hơn."))
    plan, model = coach([state], saved(focus(quote="kể cả ghi ... mỗi lệnh ghi cũng tra qua index")))
    assert plan.active[0].quote == "mỗi lệnh ghi cũng tra qua index" and "verbatim" not in model.tool_output


def test_a_correction_needs_a_weak_point_to_correct():
    _, model = coach([interview()], [("correct_weak_point", {"draft": "draft-7", "quote": "kể cả ghi"})], saved(focus()))
    assert "There is no draft-7" in model.tool_output


def test_everything_a_rule_can_see_is_said_at_once():
    leading = [{**EXPLAIN, "task": "Giải thích vì sao nhiều index làm ghi chậm hơn chứ không nhanh hơn."}]
    _, model = coach([interview()], saved(focus(quote="bịa ra", exercises=leading, recheck_points=["Hiểu index", "Ít index"])),
                     saved(focus()))
    first = next(message.content for message in model.messages if message.type == "tool")
    assert "copied verbatim" in first and "already tells the answer" in first and "as the fact" in first


def test_the_reviewer_cannot_refuse_later_what_it_accepted():
    told = {"id": "question", "wrong_answer": "Ghi nhanh hơn.", "told": "nhận hàng nghìn dòng"}
    second = {"id": "exercise 1", "wrong_answer": "Không có gì.", "told": "khi thêm một dòng"}
    other = "Trang tìm kiếm có thêm ba bộ lọc mới, bạn làm gì với bảng?"
    plan, model = coach([interview()], saved(focus()), corrected(recheck_question=other),
                        reviews=[{"wordings": [told]}, {"wordings": [second], "several_ideas": True}])
    assert plan.active[0].recheck_question == other
    assert "exercise 1 already tells" not in model.tool_output and "several ideas" not in model.tool_output


def test_the_trace_says_which_rules_refused_a_weak_point():
    with collect_events() as events:
        coach([interview()], [("save_weak_point", {"competency_id": "DATABASE"})],
              saved(focus(quote="bịa ra", reason="Ứng viên hiểu sai cái giá của index khi ghi.")), saved(focus()))
    found = [step.get("problem") for step in steps(events, 0) if step["name"] == "save_weak_point"]
    assert found[0][0] == "weak_point:missing" and found[1:] == [["third_person", "quote"], None]


def test_recheck_that_gives_the_answer_away_is_rewritten():
    leading = focus(recheck_question="Sau khi thêm mười index, bảng nhật ký ghi chậm hẳn. Điều gì đã xảy ra?")
    told = {"id": "question", "wrong_answer": "Ghi nhanh hơn.", "told": "ghi chậm hẳn"}
    plan, model = coach([interview()], saved(leading), saved(focus()), reviews=[{"wordings": [told]}])
    assert "already tells the answer" in model.tool_output and told["told"] in model.tool_output
    assert plan.active[0].recheck_question == focus()["recheck_question"]


def test_exercise_that_states_its_answer_is_rewritten_unless_it_is_a_worked_example():
    leading = [{**EXPLAIN, "task": "Giải thích vì sao nhiều index làm ghi chậm hơn chứ không nhanh hơn."}]
    plan, model = coach([interview()], saved(focus(exercises=leading)), saved(focus()))
    assert "exercise 1 already tells the answer" in model.tool_output
    assert plan.active[0].exercises[0].task == EXPLAIN["task"]
    plan, _ = coach([interview()], saved(focus(exercises=leading, approach="worked_example")))
    assert plan.active[0].exercises[0].task == leading[0]["task"]


@pytest.mark.parametrize(("text", "leads"), [
    ("Giải thích tại sao đánh index cho tất cả các cột lại làm cho các thao tác ghi chậm hơn.", True),
    ("Tại sao ID giúp React nhận diện phần tử qua các lần render tốt hơn?", True),
    ("Bạn giải thích với đồng nghiệp thế nào về rủi ro tiềm ẩn khi dùng index làm key?", True),
    ("Vì sao kiểm tra bằng SELECT rồi mới UPDATE là không an toàn?", True),
    ("Why is it a bad idea to index every column?", True),
    ("Explain why rebasing a shared branch is dangerous.", True),
    ("Why is relying on a hardcoded index hint problematic as data grows?", True),
    ("Why does a thread wait before the critical section, and for how long?", False),
    ("Bảng có 6 index. Mô tả hệ quản trị làm gì khi chạy một câu INSERT, và so sánh với khi không có index.", False),
    ("Bạn lưu log với lượng ghi rất lớn, mỗi ngày tra cứu một lần. Bạn chọn index thế nào và tại sao?", False),
    ("Bạn chạy lại đúng lệnh docker run đó. Truy vấn bảng thì thấy gì, vì sao?", False),
    ("Kho còn 1 sản phẩm. Hai request cùng chạy SELECT rồi UPDATE. Tồn kho sau cùng là bao nhiêu?", False),
    ("You store thousands of log rows per second and search them once a day. Which indexes do you create, and why?", False),
])
def test_common_leading_wordings_are_caught_without_a_model(text, leads):
    assert bool(_TELLS.search(text)) == leads


def test_points_the_model_answer_does_not_give_are_dropped():
    plan, model = coach([interview()], saved(focus(exercises=[{**EXPLAIN, "checklist": [*EXPLAIN["checklist"], "Một ý bịa thêm"]}])))
    assert plan.active[0].exercises[0].checklist == EXPLAIN["checklist"]
    assert "Not saved" not in model.tool_output


def test_a_weak_point_on_a_topic_the_interview_did_not_have_waits():
    """It had to be saved again and could not be: its competency was refused 17 times in one run."""
    waiting, other = first_plan(), interview("s2")
    waiting.focuses[0].competency_id = "SECURITY"
    plan, model = coach([other], saved(focus()), plan=waiting, weak=("DATABASE", "SECURITY"))
    assert "error" not in model.tool_output and model.brief["open_weak_points"] == []
    assert [item.competency_id for item in plan.active] == ["SECURITY", "DATABASE"]
    assert plan.active[0] == waiting.focuses[0]
    # Two of them must not keep the coach from learning: topics of another job description may never come back.
    waiting.focuses.append(waiting.focuses[0].model_copy(update={"focus_id": "focus-2"}))
    plan, model = coach([other], saved(focus()), plan=waiting, weak=("DATABASE", "SECURITY"))
    assert model.brief["new_weak_points_you_can_add"] == 1
    assert [item.competency_id for item in plan.active] == ["SECURITY", "SECURITY", "DATABASE"]
    # The next interview asks about the new one again, so nothing is added until it is solved.
    _, model = coach([interview("s3")], saved(focus(
        focus_id=plan.active[-1].focus_id, exercises=[CODE], recheck_question="Khi nào bạn quyết định xoá bớt một index?")),
        plan=plan, weak=("DATABASE", "SECURITY"))
    assert model.brief["new_weak_points_you_can_add"] == 0


LEADING = {**EXPLAIN, "task": "Giải thích vì sao nhiều index làm ghi chậm hơn chứ không nhanh hơn."}


def test_a_sentence_that_needs_other_words_does_not_go_back_to_the_agent():
    """In ten measured interviews all first versions came back, most of them three times, for the sake of one sentence."""
    long = "Một bảng nhật ký nhận hàng nghìn dòng mỗi giây. " + "Bảng này có thêm nhiều chỉ mục. " * 5 + "Bạn làm gì?"
    point = "Giải thích cơ chế ghi của index"
    edits = {"exercise 1": EXPLAIN["task"], "exercise 1, point 1": "Mỗi index phải thêm một mục mới",
             "question": focus()["recheck_question"], "question, point 1": "Ghi nhiều thì nên có ít index", "exercise 7": "Không có"}
    plan, model = coach([interview()], saved(focus(
        exercises=[{**LEADING, "checklist": [point, EXPLAIN["checklist"][1]]}], recheck_question=long,
        recheck_points=["Hiểu cơ chế của index", "Chỉ index cột hay tìm"])), edits=edits)
    [item] = plan.active
    assert "Not saved" not in model.tool_output and list(model.to_edit[0]) == [
        "question", "exercise 1", "question, point 1", "exercise 1, point 1"]
    assert model.to_edit[0]["exercise 1, point 1"]["good_answer"] == EXPLAIN["solution"]  # That is where the fact stands.
    assert (item.exercises[0].task, item.recheck_question) == (edits["exercise 1"], edits["question"])
    assert item.exercises[0].checklist == [edits["exercise 1, point 1"], EXPLAIN["checklist"][1]]
    assert item.recheck_points == [edits["question, point 1"], "Chỉ index cột hay tìm"]


def test_what_the_reviewer_finds_is_put_into_other_words_too():
    told = {"id": "question", "wrong_answer": "Ghi nhanh hơn.", "told": "ghi chậm hẳn"}
    plan, model = coach([interview()], saved(focus(
        recheck_question="Sau khi thêm mười index, bảng nhật ký ghi chậm hẳn. Điều gì đã xảy ra?")),
        reviews=[{"wordings": [told]}], edits={"question": focus()["recheck_question"]})
    assert plan.active[0].recheck_question == focus()["recheck_question"] and "Not saved" not in model.tool_output


@pytest.mark.parametrize("edit", [
    "Giải thích lý do vì sao nhiều index lại chậm.",  # It still tells the answer.
    "Describe what the database does for one INSERT.",  # Another language.
    "Mô tả hệ quản trị làm gì khi thêm một dòng vào bảng.",  # The code is gone.
])
def test_an_edit_that_is_not_better_is_left_to_the_agent(edit):
    task = "Cho `INSERT INTO logs`. Giải thích vì sao nhiều index làm lệnh này chậm hơn."
    plan, model = coach([interview()], saved(focus(exercises=[{**EXPLAIN, "task": task}])), saved(focus()), edits={"exercise 1": edit})
    assert "exercise 1 already tells the answer" in model.tool_output
    assert plan.active[0].exercises[0].task == EXPLAIN["task"]


def test_two_facts_are_enough():
    points = ["Nêu rõ vai trò của index", *focus()["recheck_points"]]
    plan, model = coach([interview()], saved(focus(recheck_points=points)))
    assert plan.active[0].recheck_points == points[1:] and "Not saved" not in model.tool_output


def test_a_draft_with_imperfect_wording_is_better_than_no_plan():
    leading = focus(exercises=[{**EXPLAIN, "task": "Giải thích vì sao nhiều index làm ghi chậm hơn chứ không nhanh hơn."}])
    plan, model = coach([interview()], saved(leading))  # The model never manages to correct it.
    assert "already tells the answer" in model.tool_output
    assert [item.weak_point for item in plan.active] == [leading["weak_point"]]
    # A weak point that is still open gets its new draft too, next to what was saved.
    again = {**leading, "focus_id": plan.active[0].focus_id, "recheck_question": "Khi nào bạn quyết định xoá bớt một index?",
             "exercises": [{**EXPLAIN, "task": "Giải thích vì sao thêm index thứ bảy vào bảng log lại nguy hiểm."}]}
    after, _ = coach([interview("s2")], saved(again), plan=plan, past=[interview()])
    assert after.active[0].exercises[0].task == again["exercises"][0]["task"]


def test_a_reviewer_that_cannot_quote_the_text_is_not_believed():
    invented = {"id": "question", "wrong_answer": "Ghi nhanh hơn.", "told": "index rất có hại"}
    neutral = {**invented, "id": "exercise 1", "told": "chuyện gì xảy ra với các index"}
    plan, model = coach([interview()], saved(focus()), reviews=[{"wordings": [invented, {**invented, "id": "other"}, neutral]}])
    assert len(plan.active) == 1 and "Not saved" not in model.tool_output


@pytest.mark.parametrize(("told", "neutral"), [
    ("Are they immediately flushed to disk", True), ("clarify whether the pool ends the process", True),
    ("Dữ liệu cũ có bị xóa không?", True), ("Nhận định này đúng hay sai?", True),
    ("is not affected by the rollback", False), ("vì sao index làm ghi chậm", False), ("có thêm index thì ghi không nhanh", False)])
def test_asking_whether_something_is_so_does_not_tell_it(told, neutral):
    """On 25/12 the reviewer blamed 28 of 39 texts that told nothing, most of them for such questions."""
    assert bool(_NEUTRAL.search(told)) == neutral


@pytest.mark.parametrize(("review", "problem"), [
    ({"several_ideas": True}, "joins several ideas"), ({"off_target": True}, "do not show"), ({"fair_points": []}, "do not show"),
    ({"quiz_exercises": [1]}, "memorised answer")])
def test_reviewer_sends_weak_work_back(review, problem):
    plan, model = coach([interview()], saved(focus(exercises=[EXPLAIN, CODE])), saved(focus()), reviews=[review])
    assert problem in model.tool_output
    assert len(plan.active[0].exercises) == 1


def test_reviewer_drops_useless_reading_and_points_nobody_asked_for():
    plan, _ = coach([interview()], [("search_docs", {"keywords": "index overhead"})], saved(focus(reading=["p1"])),
                    reference=Docs(), reviews=[{"useful_passages": [], "fair_points": [0]}])
    assert (plan.active[0].reading, plan.active[0].recheck_points) == ([], ["Ít index vì ghi nhiều"])


def test_code_that_was_escaped_twice_is_repaired():
    escaped = {key: value.replace("\n", "\\n") if key in ("solution", "starter_code", "tests") else value
               for key, value in CODE.items()}
    plan, _ = coach([interview()], saved(focus(exercises=[escaped])))
    assert plan.active[0].exercises[0].solution == CODE["solution"]
    task = EXPLAIN["task"] + "\n\nBảng có 6 index."
    plan, _ = coach([interview()], saved(focus(exercises=[{**EXPLAIN, "task": task.replace("\n", "\\n")}])))
    assert plan.active[0].exercises[0].task == task


def test_a_question_two_words_too_long_is_kept_and_a_missing_quote_is_named():
    question = "Một bảng nhật ký nhận hàng nghìn dòng mỗi giây " + "và có thêm nhiều chỉ mục " * 5 + "thì bạn làm gì?"
    assert 40 < len(question.split()) <= 44
    assert first_plan(recheck_question=question).active[0].recheck_question == question
    without = {key: value for key, value in focus().items() if key != "quote"}
    _, model = coach([interview()], saved(without), saved(focus()))
    assert "quote is empty" in model.tool_output


def test_an_invalid_plan_is_never_saved():
    with pytest.raises(CoreError, match="COACH_PLAN_INVALID"):
        coach([interview()], saved(focus(quote="bịa ra")))


def test_a_plan_written_as_text_is_asked_for_again():
    plan, model = coach([interview()], [], saved(focus(focus_id="my-own-name")))
    assert plan.active[0].focus_id.startswith("focus-")
    assert any("call finish_plan" in str(message.content) for message in model.messages)


def test_valid_part_is_kept_when_the_rest_is_never_corrected():
    second = focus(weak_point="Không biết kiểm tra truy vấn có dùng index hay không.", quote="bịa ra")
    plan, _ = coach([interview()], saved(focus(), second))
    assert [item.weak_point for item in plan.active] == [focus()["weak_point"]]


def test_an_exercise_that_fails_does_not_cost_the_others():
    broken = {**CODE, "solution": "def double(x):\n    return 3 * x"}
    plan, model = coach([interview()], saved(focus(exercises=[EXPLAIN, broken])))
    assert [item.kind for item in plan.active[0].exercises] == ["explain"]
    assert "exercises_left_out" in model.tool_output


def test_broken_code_is_explained_when_the_way_needs_code():
    broken = {**CODE, "solution": "def double(x):\n    return 3 * x"}
    _, model = coach([interview()], saved(focus(approach="hands_on", exercises=[EXPLAIN, broken])), saved(focus()))
    assert "phải bằng 4" in model.tool_output
    assert "hands_on needs" in model.tool_output


def test_agent_is_reminded_of_a_weak_point_it_did_not_get_saved():
    second = focus(weak_point="Không biết đọc kế hoạch truy vấn.", quote="bịa ra",
                   recheck_question="Trang tìm kiếm chậm hẳn khi có nhiều đơn, bạn xem gì trước tiên?")
    plan, model = coach([interview()], saved(focus(), second), saved({**second, "quote": "Index"}))
    assert "is not saved" in model.tool_output
    assert len(plan.active) == 2


def test_only_two_weak_points_are_open_and_saving_again_corrects_one():
    def about(text, **changes):
        return focus(weak_point=text, recheck_question=f"Tình huống: {text} Bạn xử lý thế nào?", **changes)
    first, second, third = "Nghĩ index không tốn gì cả.", "Không biết đọc kế hoạch truy vấn.", "Lẫn WHERE với HAVING khi lọc."
    plan, model = coach([interview()], saved(about(first), about(second), about(third), about(first, approach="scenario")))
    assert "At most 2 weak points" in model.tool_output
    assert [(item.weak_point, item.approach) for item in plan.active] == [(first, "scenario"), (second, "contrast")]


def test_what_was_saved_survives_a_failing_model():
    class Failing(Model):
        async def invoke_tools(self, messages, tools, budget):
            if not self.responses:
                raise CoreError("MODEL_UNAVAILABLE", status=503, retryable=True)
            return await super().invoke_tools(messages, tools, budget)

    plan, _ = coach([interview()], model=Failing([("save_weak_point", focus())]))
    assert (len(plan.active), plan.summary, plan.next_interview_in_days) == (1, "", 3)


def test_code_exercises_need_a_sandbox():
    _, model = coach([interview()], saved(focus(exercises=[CODE])), saved(focus()), coding_sandbox=None)
    assert "cannot be run" in model.tool_output
    assert model.tools == ["save_weak_point", "correct_weak_point", "finish_plan"]


def test_nothing_weak_needs_no_plan_and_no_model_call():
    plan, model = coach([interview(score=5)], weak=())
    assert (plan.active, plan.reviewed, model.messages) == ([], ["s1"], [])


def test_weakness_named_by_the_candidate_needs_no_quote():
    plan, _ = coach([interview()], saved(focus(competency_id="QUALITY", quote="")), weak=("QUALITY",))
    assert plan.active[0].quote == ""


def test_mistake_from_an_earlier_interview_can_be_quoted_after_reading_it():
    earlier = interview("s0", answer="Em đánh index cho mọi cột trong bảng cho chắc.")
    draft = saved(focus(quote="index cho mọi cột"))
    plan, model = coach([interview()], draft, [("read_history", {"competency_id": "DATABASE"})], draft, past=[earlier])
    assert "copied verbatim" in model.tool_output
    assert plan.active[0].quote == "index cho mọi cột"


# -- what the next interview says -----------------------------------------------------------------

def again(plan, score, *responses, practised=True, approach="foundations", weak=("DATABASE",), **state):
    """The next interview asks about the weak point again and the coach reacts."""
    plan = plan.model_copy(deep=True)
    [item] = plan.active
    if practised:
        item.exercises[0].attempts.append(ExerciseAttempt(at="", answer="a", passed=False, missing=["Còn index thì sao?"]))
    follow_up = focus(focus_id=item.focus_id, approach=approach, exercises=[{
        **EXPLAIN, "task": "Bảng có năm index, một lệnh INSERT phải ghi vào những đâu? Kể từng nơi."}],
        recheck_question="Nhập một triệu dòng vào bảng đang có nhiều index, bạn làm thế nào cho nhanh?")
    responses = responses or (saved(follow_up),)
    return coach([interview("s2", score=score, recheck=item.focus_id, **state)], *responses, plan=plan, past=[interview()], weak=weak)


@pytest.mark.parametrize(("score", "outcome"), [(2, "stuck"), (3, "improved"), (4, "solved")])
def test_graders_decide_whether_the_weak_point_is_gone(score, outcome):
    plan = first_plan()
    if outcome == "solved":
        # The competency is still weak, so the coach goes on with another weak point.
        new = focus(weak_point="Không biết kiểm tra truy vấn có dùng index hay không.", approach="hands_on", exercises=[CODE])
        after, _ = again(plan, score, saved(new), database=3)
    else:
        after, _ = again(plan, score)
    result = after.focuses[0].rechecks[0]
    assert (result.outcome, result.score, result.approach) == (outcome, score, "contrast")
    assert after.focuses[0].status == ("solved" if outcome == "solved" else "active")
    assert len(after.active) == 1


def test_a_way_that_was_practised_and_did_not_help_is_not_repeated():
    follow_up = focus(focus_id="placeholder", approach="contrast")
    plan = first_plan()
    follow_up["focus_id"] = plan.active[0].focus_id
    better = {**follow_up, "approach": "hands_on", "exercises": [CODE],
              "recheck_question": "Nhập một triệu dòng vào bảng đang có nhiều index, bạn làm thế nào cho nhanh?"}
    after, model = again(plan, 2, saved(follow_up), saved(better))
    assert '"contrast" was practised and did not help' in model.tool_output.replace('\\"', '"')
    [item] = after.active
    assert (item.approach, item.focus_id, item.exercises[0].attempts) == ("hands_on", plan.active[0].focus_id, [])
    assert item.past_tasks == [EXPLAIN["task"]]
    assert model.brief["open_weak_points"][0]["practice"][0]["still_missing"] == ["Còn index thì sao?"]


def test_a_way_that_was_never_practised_may_stay():
    after, _ = again(first_plan(), 2, practised=False, approach="contrast")
    assert after.active[0].approach == "contrast"


def test_every_way_tried_leaves_all_but_the_last_one():
    item = first_plan().active[0]
    item.exercises[0].attempts.append(ExerciseAttempt(at="", answer="a", passed=False))
    for approach in ("foundations", "worked_example", "hands_on", "scenario", "teach_back", "contrast"):
        item.rechecks.append(RecheckResult(session_id=approach, at="", question="?", score=2, outcome="stuck",
                                           approach=approach))
    assert may_use(item) == {"foundations", "worked_example", "hands_on", "scenario", "teach_back"}


def test_an_open_weak_point_cannot_be_dropped_or_given_the_same_exercise():
    plan = first_plan()
    other = focus(weak_point="Không biết kiểm tra truy vấn có dùng index hay không.")
    same_task = focus(focus_id=plan.active[0].focus_id, approach="foundations",
                      recheck_question="Nhập một triệu dòng vào bảng đang có nhiều index, bạn làm thế nào cho nhanh?")
    after, model = again(plan, 2, saved(other), saved(same_task))
    assert "Not solved yet" in model.tool_output
    assert "given before" in model.tool_output
    assert plan.active[0].focus_id in {item.focus_id for item in after.active}


def test_open_weak_point_stays_when_the_interview_did_not_ask_about_it():
    plan = first_plan()
    after, model = coach([interview("s2")], saved(focus(
        focus_id=plan.active[0].focus_id, exercises=[CODE], recheck_question="Khi nào bạn quyết định xoá bớt một index?")),
        plan=plan, past=[interview()])
    assert after.active[0].rechecks == []
    assert model.brief["open_weak_points"][0]["rechecks"] == "not asked again yet"


def test_a_solved_weak_point_that_comes_back_is_reopened_with_its_history():
    plan = first_plan()
    focus_id = plan.active[0].focus_id
    solved, _ = again(plan, 5, weak=())
    assert (solved.active, solved.focuses[0].rechecks[0].outcome) == ([], "solved")
    relapse = focus(focus_id=focus_id, weak_point="Quên rằng mỗi index đều phải được cập nhật.", exercises=[CODE], recheck_question="Khi nào bạn quyết định xoá bớt một index?")
    reopened, _ = coach([interview("s3")], saved(relapse), plan=solved, past=[interview()])
    [item] = reopened.focuses
    assert (item.focus_id, item.status, len(item.rechecks), item.past_tasks) == (focus_id, "active", 1, [EXPLAIN["task"]])
    # The next answer is compared with the relapse, not with the good answer before it.
    later, _ = coach([interview("s4", score=3, recheck=focus_id)], saved(focus(
        focus_id=focus_id, exercises=[{**EXPLAIN, "task": "Bảng có năm index, một lệnh INSERT phải ghi vào những đâu? Kể từng nơi."}],
        recheck_question="Bảng ít dòng thì có cần index không, vì sao bạn nghĩ vậy?")),
        plan=reopened, past=[interview()])
    assert later.active[0].rechecks[-1].outcome == "improved"


def test_weak_point_is_closed_when_the_candidate_takes_it_off_the_list():
    after, _ = coach([interview("s2", score=3)], plan=first_plan(), weak=(), past=[interview()])
    assert after.focuses[0].status == "closed"


# -- the next interview asks again ----------------------------------------------------------------

BANK = [BankQuestion(question_id=f"b{n}", competency_id="DATABASE", level="junior", language="en", text=f"Bank question {n}?",
                     type="behavioral" if n == 1 else "technical", bank_version="1") for n in (1, 2, 3)]


def test_recheck_opens_the_section_and_is_translated_when_needed():
    plan = first_plan()
    rows = recheck_questions(plan.active, "vi", "junior")
    chosen = {"DATABASE": [*rows["DATABASE"], *choose_openers({"DATABASE": 1}, BANK, "vi")["DATABASE"]]}
    [first, second] = opening_questions(chosen, {"b1": "Câu hỏi ngân hàng?"}, "vi")["DATABASE"]
    assert (first.text, first.source, first.based_on, first.type) == (
        plan.active[0].recheck_question, "generated", None, "technical")
    assert (first.recheck, second.recheck, second.based_on) == (plan.active[0].focus_id, None, "b1")
    [english] = opening_questions(rows, {plan.active[0].focus_id: "Which indexes would you choose?"}, "en")["DATABASE"]
    assert (english.text, english.recheck) == ("Which indexes would you choose?", plan.active[0].focus_id)


def test_interviewer_cannot_drop_the_recheck():
    state = interview(recheck=None)
    state.question_index, state.transcript = 0, state.transcript[:2]
    later = state.questions[1]
    later.recheck = "focus-1"
    with pytest.raises(PlanRejected, match="has to be asked"):
        revise_plan(state, RevisePlanArgs(reason="Bạn đã trả lời phần này.", drop_question_ids=[later.question_id]), remaining_seconds=600)


@pytest.mark.parametrize("coach_language", ["en", "vi"])
def test_prepared_interview_asks_the_coachs_question_early(coach_language):
    prepared = preparation()
    weak = first_plan().active[0].model_copy(update={"competency_id": "c1", "recheck_question": (
        "Which status code fits a request that was already handled?" if coach_language == "en" else
        "Mã trạng thái nào hợp với một yêu cầu đã được xử lý trước đó?")})
    prepared.dependencies.memory = SimpleNamespace(memory_read=lambda owner: same(
        memory(weak=("c1",)).model_copy(update={"target_role": "Backend"})))
    prepared.dependencies.coach = SimpleNamespace(load=lambda *key: same(
        CoachPlan(role="Backend", level="junior", language=coach_language, focuses=[weak]) if key == (
            "owner", "Backend", "junior") else None))
    prepared.run()
    state = prepared.state
    # The weak topic opens the interview: the candidate's own work first, then the question of the coach.
    assert [q.competency_id for q in state.scenario.questions[:2]] == ["c1", "c1"]
    recheck = state.scenario.questions[1]
    assert (recheck.recheck, recheck.type, recheck.source_refs, recheck.based_on) == (weak.focus_id, "technical", [], None)
    assert recheck.text == (weak.recheck_question if coach_language == "en" else f"Translated question {weak.focus_id}?")
    assert [q for q in state.scenario.questions if q.recheck] == [recheck]
    assert state.recheck_points == {weak.focus_id: weak.recheck_points}
    assert "Ít index" not in json.dumps(prepared.calls, ensure_ascii=False)  # The planner never sees the reference.


def test_graders_judge_the_recheck_by_the_coachs_reference():
    state = make_state({"q-db-1": "Em chỉ index cột hay tìm."})
    state.scenario.sections[0].questions[0].recheck = "focus-1"
    state.recheck_points = {"focus-1": ["Ít index vì ghi nhiều"]}
    grader = ScriptedGrader({"DATABASE": 4})
    _, report = asyncio.run(run_council(state, {name: grader for name in (TECH, BEHAV, CRITIC)}))
    assert {c.competency_id: c.score for c in report.competencies}["DATABASE"] == 4
    assert grader.calls[0][1]["question_answers"][0]["reference_answer"] == "- Ít index vì ghi nhiều"


# -- exercises ------------------------------------------------------------------------------------

def exercise(data):
    return CoachExercise(exercise_id="ex-1", **data)


def attempt(data, answer, reply=None):
    deps = SimpleNamespace(model=Model(structured=reply), privacy=SimpleNamespace(redact_text=same), coding_sandbox=Sandbox(),
                           clock=SimpleNamespace(now=lambda: 1.0))
    return asyncio.run(check_answer(exercise(data), answer, "vi", CTX, CoreSettings(), deps))


def test_explanation_passes_only_with_every_point_quoted_from_the_answer():
    answer = "Mỗi index đều phải ghi thêm, nên ghi chậm hơn."
    points = [{"number": 0, "quote": "Mỗi index đều phải ghi thêm"}, {"number": 1, "quote": "ghi chậm hơn"}]
    assert attempt(EXPLAIN, answer, {"points": points, "feedback": "Đúng rồi."}).passed
    points[1] = {"number": 1, "quote": "câu không có trong bài", "hint": "Nhiều index thì tốc độ ghi ra sao?"}
    result = attempt(EXPLAIN, answer, {"points": points, "feedback": "Còn thiếu."})
    assert (result.passed, result.missing) == (False, ["Nhiều index thì tốc độ ghi ra sao?"])


def test_code_passes_by_running_and_cannot_end_the_script_early():
    assert attempt(CODE, "def double(x):\n    return x + x").passed
    wrong = attempt(CODE, "def double(x):\n    return x")
    assert (wrong.passed, "phải bằng 4" in wrong.feedback) == (False, True)
    assert not attempt(CODE, "print('ok')").passed


# -- on PostgreSQL ----------------------------------------------------------------------------------

async def store_interview(sessions, state):
    async with sessions.operation("ana", None, "create", state.session_id, "fp", None) as op:
        await op.commit(state, CommandResult(http_status=200, body={}))


def service(sessions, *responses, structured=None):
    memories, plans = PostgresMemoryStore(sessions.engine), CoachStore(sessions.engine)
    deps = SimpleNamespace(model=Model(*responses, structured=structured), privacy=SimpleNamespace(redact_text=same), runs=None,
                           clock=SimpleNamespace(now=lambda: 1.0), coding_sandbox=Sandbox())
    return CoachService(plans, sessions, memories, CoreSettings(), deps), memories, plans


async def finished(service):
    while service._reviews:
        await asyncio.gather(*service._reviews.values())
        await asyncio.sleep(0)


def client(coach_service):
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse

    app = FastAPI()

    async def resolve(token):
        return SimpleNamespace(owner_id=token)

    @app.exception_handler(CoreError)
    async def core_error(_request, exc):
        return JSONResponse(exc.public(), status_code=exc.status)

    register_coach_routes(app, coach=coach_service, identity=SimpleNamespace(resolve=resolve))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test", headers={"Authorization": "Bearer ana"})


def test_missed_review_runs_when_the_page_is_opened_and_hides_the_answers(memory_store):
    async def run():
        coach_service, memories, _ = service(memory_store, saved(focus(exercises=[EXPLAIN, CODE])))
        await store_interview(memory_store, interview())
        await memories.memory_write("ana", memory(interview()))
        async with client(coach_service) as http:
            first = (await http.get("/api/v1/coach")).json()
            await finished(coach_service)
            ready = await http.get("/api/v1/coach")
            stranger = await http.get("/api/v1/coach", headers={"Authorization": "Bearer bob"})
        return first, ready, stranger.json()

    first, ready, stranger = asyncio.run(run())
    assert first == {"status": "working", "plan": None}
    assert stranger == {"status": "empty", "plan": None}
    body = ready.json()
    assert (body["status"], body["plan"]["focuses"][0]["exercises"][0]["solution"]) == ("ready", None)
    assert all(secret not in ready.text for secret in (
        focus()["recheck_question"], "Ít index vì ghi nhiều", "Ghi chậm hơn khi có nhiều index", "recheck_points"))


def test_attempts_are_checked_saved_and_limited(memory_store):
    reply = {"points": [], "feedback": "Hãy nghĩ thêm."}

    async def run():
        coach_service, memories, plans = service(memory_store, saved(focus(exercises=[EXPLAIN, CODE])), structured=reply)
        await store_interview(memory_store, interview())
        await memories.memory_write("ana", memory(interview()))
        coach_service.start("ana")
        await finished(coach_service)
        explain, code = (await plans.load("ana", ROLE, LEVEL)).active[0].exercises
        async with client(coach_service) as http:
            async def send(item, answer):
                return await http.post(f"/api/v1/coach/exercises/{item.exercise_id}/attempts", json={"answer": answer})
            wrong = [await send(explain, "Không rõ.") for _ in range(6)]
            right = await send(code, CODE["solution"])
            closed = await send(code, CODE["solution"])
            foreign = await http.post(f"/api/v1/coach/exercises/{code.exercise_id}/attempts", json={"answer": "a"},
                                      headers={"Authorization": "Bearer bob"})
        return wrong, right, closed, foreign

    wrong, right, closed, foreign = asyncio.run(run())
    assert [response.status_code for response in wrong] == [200] * 5 + [409]
    shown = [response.json()["plan"]["focuses"][0]["exercises"][0]["solution"] for response in wrong[:2]]
    assert shown == [None, EXPLAIN["solution"]]  # After a second try the solution helps more than another guess.
    assert right.json()["plan"]["focuses"][0]["exercises"][1]["passed"] is True
    assert (closed.status_code, foreign.status_code) == (409, 404)


def test_failed_review_is_reported_and_can_be_tried_again(memory_store):
    async def run():
        coach_service, memories, plans = service(memory_store, saved(focus(quote="bịa ra")))
        await store_interview(memory_store, interview())
        await memories.memory_write("ana", memory(interview()))
        async with client(coach_service) as http:
            coach_service.start("ana")
            await finished(coach_service)
            failed = (await http.get("/api/v1/coach")).json()["status"], await plans.load("ana", ROLE, LEVEL)
            coach_service.d.model.responses = [saved(focus())]
            retried = (await http.post("/api/v1/coach/review")).status_code
            await finished(coach_service)
            return failed, retried, (await http.get("/api/v1/coach")).json()["status"]

    assert asyncio.run(run()) == (("failed", None), 202, "ready")


def test_plan_is_deleted_with_the_memory_and_survives_an_update(memory_store):
    async def run():
        _, memories, plans = service(memory_store)
        await memories.memory_write("ana", memory(interview()))
        await plans.save("ana", first_plan_for_store)
        await memories.memory_write("ana", memory(interview(), interview("s2")))
        kept = await plans.load("ana", ROLE, LEVEL)
        await memories.memory_delete("ana")
        with memory_store.engine.connect() as db:
            return kept, db.execute(text("SELECT count(*) FROM coach_plans")).scalar()

    first_plan_for_store = first_plan()
    kept, left = asyncio.run(run())
    assert (kept.active[0].focus_id, left) == (first_plan_for_store.active[0].focus_id, 0)


def test_question_score_is_the_mean_of_the_graders_dimensions():
    state = interview()
    assert (question_score(state.report, "q-db-1"), question_score(state.report, "q-qa-1")) == (2, None)
