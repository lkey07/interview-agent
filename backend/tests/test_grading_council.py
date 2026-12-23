"""UC-06 grading council: offline coordination cases and wiring."""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.uc06 import cases
from evals.uc06.metrics import icc_2_1, krippendorff_alpha, mae
from interview_app.adapters.grading import BasicGrader, GradingCouncil
from interview_app.main import build_grader
from interview_core.contracts import FeedbackReport


@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_council_case(case):
    result = asyncio.run(case())
    failed = [name for name, ok in result.checks.items() if not ok]
    assert result.passed, f"{result.name}: failed checks {failed} {result.details}"


def test_build_grader_modes():
    settings = SimpleNamespace(timeout=30)
    assert isinstance(build_grader(object(), settings, "council"), GradingCouncil)
    assert isinstance(build_grader(object(), settings, "basic"), BasicGrader)
    with pytest.raises(ValueError):
        build_grader(object(), settings, "unknown")


def test_council_requires_three_distinct_graders():
    from interview_app.adapters.grading.council import DEFAULT_PANEL
    with pytest.raises(ValueError):
        GradingCouncil(object(), panel=DEFAULT_PANEL[:2])
    with pytest.raises(ValueError):
        GradingCouncil(object(), panel=(DEFAULT_PANEL[0],) * 3)


def test_reports_saved_before_council_still_load():
    old = {"summary": "s", "competencies": [{"competency_id": "c", "status": "scored", "score": 3,
                                              "evidence": [{"turn_id": "t", "quote": "q"}],
                                              "rubric_version": "basic-v1"}]}
    report = FeedbackReport.model_validate(old)
    assert report.council is None and report.competencies[0].needs_human_review is False


def test_agreement_metrics():
    assert krippendorff_alpha([[1, 1], [3, 3], [5, 5]]) == 1.0
    assert krippendorff_alpha([[1, 5], [5, 1], [3, 3]]) < 0
    assert icc_2_1([[1, 1, 1], [3, 3, 3], [5, 5, 5]]) == 1.0
    assert mae([1, 2, None], [2, 2, 5]) == 0.5


def test_merge_evidence_keeps_longest_overlapping_quote():
    from interview_app.adapters.grading.council import _merge_evidence
    from interview_core.contracts import Evidence

    items = [Evidence(turn_id="t1", quote="tăng số epoch"),
             Evidence(turn_id="t1", quote="Em sẽ tăng số epoch lên"),
             Evidence(turn_id="t2", quote="tăng số epoch"),
             Evidence(turn_id="t1", quote="tăng số epoch"),
             Evidence(turn_id="t1", quote="Dataset")]
    merged = _merge_evidence(items)
    assert [(e.turn_id, e.quote) for e in merged] == [
        ("t1", "Em sẽ tăng số epoch lên"), ("t2", "tăng số epoch"), ("t1", "Dataset")]
    assert len(_merge_evidence(items, limit=2)) == 2


def test_build_grader_council_options(monkeypatch):
    from interview_app.main import parse_agent_models

    settings = SimpleNamespace(timeout=30, model_id="gemini-test")
    monkeypatch.delenv("COUNCIL_RUBRIC_VERSION", raising=False)
    monkeypatch.delenv("COUNCIL_AGENT_MODELS", raising=False)
    council = build_grader(object(), settings, "council")
    assert council.rubric_version == "council-rubric-v5"
    assert council.model_labels["grader_critic"] == "gemini-test"

    monkeypatch.setenv("COUNCIL_RUBRIC_VERSION", "council-rubric-v1")
    assert build_grader(object(), settings, "council").rubric_version == "council-rubric-v1"
    with pytest.raises(ValueError):
        build_grader(object(), settings, "council", rubric_version="council-rubric-v9")

    assert parse_agent_models("grader_critic=gemini-2.5-flash, moderator=m2") == {
        "grader_critic": "gemini-2.5-flash", "moderator": "m2"}
    with pytest.raises(ValueError):
        parse_agent_models("grader_critic")
    with pytest.raises(ValueError):
        build_grader(object(), settings, "council", agent_models="interviewer=gemini-2.5-flash")


@pytest.mark.parametrize("text,skip,dont_know", [
    ("bỏ qua", True, False), ("Skip.", True, False),
    ("I don't know.", False, True), ("I don’t know", False, True), ("Tôi không biết", False, True),
    ("em không biết!", False, True), ("không rõ", False, True),
    ("I don't know Kubernetes well, but a Deployment has replicas.", False, False),
    # Variants that must generalise, not just the phrases seen in demo runs.
    ("Em không biết ạ, em chưa học phần này", False, True),
    ("Sorry, I really don't know the answer to this question.", False, True),
    ("I'm not sure.", False, True), ("No idea", False, True), ("idk", False, True),
    ("Em chịu", False, True), ("Mình không nhớ", False, True), ("I haven't used Terraform", False, True),
    ("Em không trả lời được câu này", False, True), ("Honestly, I don't know.", False, True),
    ("Tôi chưa nghĩ ra.", False, True), ("Em nghĩ mãi không ra ạ", False, True), ("Em quên mất rồi", False, True),
    ("Phần này em chưa nắm được ạ", False, True), ("Em không nắm rõ nữa", False, True), ("I can't recall.", False, True),
    ("I've completely forgotten.", False, True), ("I'm not familiar with Kafka", False, True),
    ("Để em nghĩ một chút. Em không biết ạ.", False, True), ("Let me think. I don't know.", False, True),
    ("Em không biết, mình qua câu khác nhé", False, True),
    ("Bỏ qua câu này ạ", True, False), ("Skip this one please", True, False), ("next question", True, False),
    ("cho em qua câu khác", True, False),
    # Real answers or stop-word utterances (handled by UI /finish button, not chat text).
    ("dừng lại", False, False), ("dừng", False, False),
    ("Nếu không biết trước tải thì dùng autoscaling", False, False),
    ("I'm not sure, maybe it uses YAML?", False, False),
    ("Em không chắc nhưng em nghĩ CI là tích hợp liên tục", False, False),
    ("Hệ thống chịu tải bằng load balancer", False, False),
    ("Em chưa làm thực tế nhưng em biết Terraform dùng HCL", False, False),
    ("Em không hiểu rõ câu hỏi ạ", False, False), ("I forgot to close the connection", False, False),
    ("Do quên đóng kết nối nên hết pool", False, False), ("Để em nghĩ một chút", False, False),
    ("A skip list", False, False), ("skip connections in ResNet", False, False),
])
def test_skip_and_dont_know_are_distinct(text, skip, dont_know):
    from interview_core.answers import (
        ends_question,
        is_dont_know_answer,
        is_skip_answer,
    )

    assert is_skip_answer(text) is skip
    assert is_dont_know_answer(text) is dont_know
    assert ends_question(text) is (skip or dont_know)


@pytest.mark.parametrize("label", ["skip", "dont_know"])
@pytest.mark.parametrize("text", [
    ("Trong quá trình xây dựng code, tôi có sử dụng AI để code phần này nên bây giờ tôi cũng không nắm rõ nữa. "
    "Hãy bỏ qua câu này nhé."),
    "Phần này giống như trước, trong lúc code em sử dụng AI nên bây giờ em chưa nắm rõ code. Mình bỏ qua câu này nhé.",
    "I let an assistant write that part of the project, so I can't explain how it works any more. Can we skip it?",
])
def test_the_same_admission_is_graded_whichever_label_the_model_gives(text, label):
    from interview_core.answers import answer_kind

    assert answer_kind(text, label) == "dont_know"


def test_a_fragment_does_not_hide_an_admission():
    from interview_app.adapters.grading.basic import _dont_know_question_ids
    from interview_core.contracts import Turn

    def turns(*texts):
        return [Turn(turn_id=f"u{i}", role="user", question_id="q", text=text) for i, text in enumerate(texts)]

    assert _dont_know_question_ids({"q": turns("Ô là", "Tôi chưa nghĩ ra.")}) == {"q"}
    assert _dont_know_question_ids({"q": turns("Index giúp tìm nhanh.", "Tôi chưa nghĩ ra.")}) == set()
    assert _dont_know_question_ids({"q": turns("Ô là")}) == set()


def _grade_database(scores, **grader):
    """The council's database score for a strong answer and an admission."""
    from evals.uc06.cases import (
        BEHAV,
        CRITIC,
        GOOD_ANSWERS,
        TECH,
        make_state,
        run_council,
    )
    from evals.uc06.fakes import ScriptedGrader
    from interview_core.contracts import Question

    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"]})
    first = state.scenario.sections[0].questions[0]
    second = Question(**{**first.model_dump(), "question_id": "q-db-9", "text": "Deadlock là gì?"})
    state.scenario.sections[0].questions.append(second)
    state.transcript += [
        state.transcript[0].model_copy(update={"turn_id": "q9", "role": "assistant", "question_id": "q-db-9", "text": second.text}),
        state.transcript[0].model_copy(update={"turn_id": "a9", "role": "user", "question_id": "q-db-9", "text": "Em không biết ạ."})]
    graders = {gid: ScriptedGrader({"DATABASE": score}, **grader) for gid, score in zip((TECH, BEHAV, CRITIC), scores)}
    status, report = asyncio.run(run_council(state, graders))
    assert status == 200
    return next(item for item in report.competencies if item.competency_id == "DATABASE")


def test_a_competency_scores_around_the_average_of_its_questions():
    from types import SimpleNamespace

    from interview_app.adapters.grading.council import near_question_average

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


def test_council_keeps_a_competency_next_to_its_questions():
    # Every grader gives both questions its holistic score; the admission is then set to 1.
    assert _grade_database((5, 5, 5)).score == 3


def test_basic_grader_scores_dont_know_lowest_and_caps_competency():
    import json as _json

    from interview_app.adapters.grading.basic import _GraderDraft
    from interview_core.contracts import CallContext, GradeQuestion, GradeRequest, Turn

    class GenerousModel:
        """Ignores the rule and gives 5 everywhere; the adapter must enforce it."""
        def __init__(self):
            self.payload = None

        async def structured(self, messages, schema, budget):
            from interview_core.prompt_guard import unwrap_candidate_response

            self.payload = _json.loads(messages[1].content)
            items = self.payload["question_answers"]
            ev = lambda item: [{"turn_id": item["answers"][0]["turn_id"],
                                "quote": unwrap_candidate_response(item["answers"][0]["text"])[:10]}]
            return _GraderDraft.model_validate({
                "questions": [{"question_id": i["question_id"], "accuracy": 5, "completeness": 5, "explanation": 5,
                               "comment": "ok", "evidence": ev(i)} for i in items],
                "feedback": [{"competency_id": "C", "kind": k, "text": k, "evidence": ev(items[0])}
                             for k in ("strength", "improvement")],
            })

    questions = [GradeQuestion(question_id=q, competency_id="C", text=f"Q {q}", based_on=None) for q in ("q1", "q2", "q3")]
    transcript = [Turn(turn_id="u1", role="user", question_id="q1", text="A full and correct answer."),
                  Turn(turn_id="u2", role="user", question_id="q2", text="Another correct answer."),
                  Turn(turn_id="u3", role="user", question_id="q3", text="I don't know.")]
    request = GradeRequest(questions=questions, competency_ids=["C"], transcript=transcript,
                           language="en", role="DevOps Engineer", level="junior")
    model = GenerousModel()
    outcome = asyncio.run(BasicGrader(model).grade(
        CallContext(owner_id="o", session_id="s", run_id="r", operation_id="op"), request))

    by_id = {q.question_id: q for q in outcome.question_evaluations}
    assert (by_id["q3"].status, by_id["q3"].accuracy, by_id["q3"].completeness, by_id["q3"].explanation) == (
        "scored", 1, 1, 1)
    assert by_id["q1"].accuracy == 5
    assert outcome.scores[0].score == 3  # mean of 5,5,1 rounds to 4, capped at 3
    flagged = [i["question_id"] for i in model.payload["question_answers"] if i.get("candidate_could_not_answer")]
    assert flagged == ["q3"]


def test_basic_grader_drops_strength_for_dont_know_only_competency():
    import json as _json

    from interview_app.adapters.grading.basic import _GraderDraft
    from interview_core.contracts import CallContext, GradeQuestion, GradeRequest, Turn

    class PraisingModel:
        async def structured(self, messages, schema, budget):
            from interview_core.prompt_guard import unwrap_candidate_response

            payload = _json.loads(messages[1].content)
            item = payload["question_answers"][0]
            ev = [{"turn_id": item["answers"][0]["turn_id"],
                   "quote": unwrap_candidate_response(item["answers"][0]["text"])}]
            return _GraderDraft.model_validate({
                "questions": [{"question_id": item["question_id"], "accuracy": 1, "completeness": 1,
                               "explanation": 1, "comment": "could not answer", "evidence": ev}],
                "feedback": [{"competency_id": "C", "kind": k, "text": k, "evidence": ev}
                             for k in ("strength", "improvement")],
            })

    request = GradeRequest(
        questions=[GradeQuestion(question_id="q1", competency_id="C", text="Q", based_on=None)],
        competency_ids=["C"], language="vi", role="DevOps Engineer", level="junior",
        transcript=[Turn(turn_id="u1", role="user", question_id="q1", text="Tôi không biết")])
    outcome = asyncio.run(BasicGrader(PraisingModel()).grade(
        CallContext(owner_id="o", session_id="s", run_id="r", operation_id="op"), request))
    assert [(f.competency_id, f.kind) for f in outcome.public_feedback] == [("C", "improvement")]
    assert outcome.scores[0].score == 1


def test_feedback_coverage_rules():
    from interview_core.answers import feedback_coverage_ok as ok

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


def test_report_carries_titles_rubric_level_and_signals():
    """The report shows readable titles, the rubric level matched and the signals behind a score."""
    from evals.uc06.cases import (
        BEHAV,
        CRITIC,
        GOOD_ANSWERS,
        TECH,
        make_state,
        run_council,
    )
    from evals.uc06.fakes import ScriptedGrader
    from interview_app.adapters.grading.council import RUBRIC_LEVELS

    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"]})
    state.scenario_topics = {"DATABASE": "Cơ sở dữ liệu"}
    graders = {gid: ScriptedGrader({"DATABASE": 3}) for gid in (TECH, BEHAV, CRITIC)}
    status, report = asyncio.run(run_council(state, graders))
    score = next(item for item in report.competencies if item.competency_id == "DATABASE")
    assert status == 200 and score.score == 3
    assert score.rubric_level_matched == RUBRIC_LEVELS["vi"][3]
    assert score.signals_found == ["s1"] and score.signals_missing == ["s2"]
    assert report.competency_titles == {"DATABASE": "Cơ sở dữ liệu"}


class _ScriptedBasicModel:
    """BasicGrader model fake: returns the scripted drafts in order and records every call."""

    def __init__(self, *drafts):
        self.drafts = list(drafts)
        self.messages = []

    async def structured(self, messages, schema, budget):
        self.messages.append(messages)
        return schema.model_validate(self.drafts.pop(0) if len(self.drafts) > 1 else self.drafts[0])


def _basic_request():
    from interview_core.contracts import GradeQuestion, GradeRequest, Turn

    return GradeRequest(
        questions=[GradeQuestion(question_id="q1", competency_id="C", text="What is an index?", based_on=None),
                   GradeQuestion(question_id="q2", competency_id="D", text="What is a lock?", based_on=None)],
        competency_ids=["C", "D"], language="en", role="Backend Engineer", level="junior",
        transcript=[Turn(turn_id="u1", role="user", question_id="q1", text="An index is a sorted structure for lookups."),
                    Turn(turn_id="u2", role="user", question_id="q2", text="A lock lets one thread change data at a time.")])


def _basic_draft(*, q1_turn="u1", improvement_c=True, extra_bad_quote=False):
    ev1 = [{"turn_id": q1_turn, "quote": "An index is a sorted structure"}]
    if extra_bad_quote:
        ev1.append({"turn_id": "u1", "quote": "a quote the candidate never said"})
    ev2 = [{"turn_id": "u2", "quote": "A lock lets one thread change data"}]
    feedback = [{"competency_id": "C", "kind": "strength", "text": "s", "evidence": ev1},
                {"competency_id": "D", "kind": "strength", "text": "s", "evidence": ev2},
                {"competency_id": "D", "kind": "improvement", "text": "i", "evidence": ev2}]
    if improvement_c:
        feedback.append({"competency_id": "C", "kind": "improvement", "text": "i", "evidence": ev1})
    return {"questions": [{"question_id": "q1", "accuracy": 4, "completeness": 4, "explanation": 4,
                           "comment": "c", "evidence": ev1},
                          {"question_id": "q2", "accuracy": 3, "completeness": 3, "explanation": 3,
                           "comment": "c", "evidence": ev2}],
            "feedback": feedback}


def _basic_ctx():
    from interview_core.contracts import CallContext

    return CallContext(owner_id="o", session_id="s", run_id="r", operation_id="op")


def test_basic_grader_moves_quote_cited_under_wrong_turn():
    model = _ScriptedBasicModel(_basic_draft(q1_turn="u2", extra_bad_quote=True))
    outcome = asyncio.run(BasicGrader(model).grade(_basic_ctx(), _basic_request()))
    q1 = next(e for e in outcome.question_evaluations if e.question_id == "q1")
    assert len(model.messages) == 1  # repaired without a correction round
    assert [(e.turn_id, e.quote) for e in q1.evidence] == [("u1", "An index is a sorted structure")]


def test_basic_grader_correction_round_fixes_missing_improvement():
    model = _ScriptedBasicModel(_basic_draft(improvement_c=False), _basic_draft())
    outcome = asyncio.run(BasicGrader(model).grade(_basic_ctx(), _basic_request()))
    assert len(model.messages) == 2
    correction = model.messages[1][-1].content
    assert "validation_errors" in correction and "feedback must contain" in correction
    assert {(f.competency_id, f.kind) for f in outcome.public_feedback} == {
        ("C", "strength"), ("C", "improvement"), ("D", "strength"), ("D", "improvement")}


def test_basic_grader_failure_after_correction_is_retryable():
    from interview_core.assessment import AssessmentService
    from interview_core.contracts import CallContext
    from interview_core.errors import CoreError
    from interview_core.llm import Budget

    model = _ScriptedBasicModel(_basic_draft(improvement_c=False))
    with pytest.raises(CoreError) as error:
        asyncio.run(BasicGrader(model).grade(_basic_ctx(), _basic_request()))
    assert error.value.code == "INVALID_PUBLIC_FEEDBACK" and error.value.retryable and len(model.messages) == 2

    # Through the core: the session waits for another grading (202) instead of failing with 502.
    from evals.uc06.cases import _NoopPrivacy, make_state

    state = make_state({"q-db-1": "Index là cấu trúc B-tree giúp tìm nhanh."},
                       questions=[("q-db-1", "DATABASE", "Index là gì?")])
    bad = _ScriptedBasicModel({"questions": [{"question_id": "q-db-1", "accuracy": 4, "completeness": 4,
                                              "explanation": 4, "comment": "c",
                                              "evidence": [{"turn_id": "u-q-db-1", "quote": "never said"}]}],
                               "feedback": []})
    deps = SimpleNamespace(grader=BasicGrader(bad), privacy=_NoopPrivacy())
    ctx = CallContext(owner_id=state.owner_id, session_id=state.session_id, run_id="r", operation_id="op")
    status = asyncio.run(AssessmentService(SimpleNamespace(), deps).finish(state, ctx, Budget(max_tools=4, timeout=60)))
    assert status == 202 and state.status == "FINISHING"


def test_pick_council_signals_falls_back_to_aligned_grader_and_key_points():
    from interview_core.assessment import (
        backfill_competency_signals,
        pick_council_signals,
    )
    from interview_core.contracts import (
        CouncilCompetency,
        CouncilGraderInfo,
        CouncilGraderScore,
        CouncilKeyPoint,
        CouncilSummary,
        Evidence,
        PublicScore,
    )

    # Exact case seen in live runs: behavioral/critic match median (1) with empty signals,
    # while technical (2, diff=1) reported the signals.
    deploy = CouncilCompetency(
        competency_id="AEJ-DEPLOY",
        final_score=1,
        method="median",
        grader_scores=[
            CouncilGraderScore(
                grader_id="grader_technical", initial_score=2, final_score=2,
                signals_found=[], signals_missing=["Đóng gói Docker", "Validate FastAPI"],
            ),
            CouncilGraderScore(grader_id="grader_behavioral", initial_score=1, final_score=1),
            CouncilGraderScore(grader_id="grader_critic", initial_score=1, final_score=1),
        ],
    )
    assert pick_council_signals(deploy) == ([], ["Đóng gói Docker", "Validate FastAPI"])

    # Disagreement guard: closest graders have key_points (no explicit signals), while a distant
    # dissenter (diff=3) has contradictory signals — derive from closest grader's key_points instead.
    ml = CouncilCompetency(
        competency_id="AEJ-ML",
        final_score=5,
        method="median",
        grader_scores=[
            CouncilGraderScore(
                grader_id="grader_technical", initial_score=2, final_score=2,
                signals_found=[], signals_missing=["Everything wrong"],
            ),
            CouncilGraderScore(
                grader_id="grader_behavioral", initial_score=5, final_score=5,
                key_points=[
                    CouncilKeyPoint(question_id="q1", point="Stratified K-Fold", coverage="covered", quote="K-Fold"),
                    CouncilKeyPoint(question_id="q1", point="Regularization tuning", coverage="partial", quote="L2"),
                    CouncilKeyPoint(question_id="q1", point="Calibration curve", coverage="missing"),
                ],
            ),
            CouncilGraderScore(grader_id="grader_critic", initial_score=5, final_score=5),
        ],
    )
    assert pick_council_signals(ml) == (["Stratified K-Fold"], ["Calibration curve"])

    # Backfill helper fills empty saved scores from stored council without overwriting populated ones.
    council = CouncilSummary(
        council_version="council-v1",
        rubric_version="council-rubric-v4",
        graders=[CouncilGraderInfo(grader_id="grader_technical", role="technical_expert", status="ok")],
        competencies=[deploy, ml],
    )
    saved = [
        PublicScore(
            competency_id="AEJ-DEPLOY", status="scored", score=1,
            evidence=[Evidence(turn_id="u1", quote="chưa làm")],
        ),
        PublicScore(
            competency_id="AEJ-ML", status="scored", score=5,
            evidence=[Evidence(turn_id="u2", quote="K-Fold")],
            signals_found=["Existing signal"], signals_missing=[],
        ),
    ]
    filled = backfill_competency_signals(saved, council)
    assert filled[0].signals_missing == ["Đóng gói Docker", "Validate FastAPI"]
    assert filled[1].signals_found == ["Existing signal"] and filled[1].signals_missing == []


def test_report_records_and_backfills_spoken_turn_ids():
    from evals.uc06.cases import (
        BEHAV,
        CRITIC,
        GOOD_ANSWERS,
        TECH,
        make_state,
        run_council,
    )
    from evals.uc06.fakes import ScriptedGrader
    from interview_core.contracts import Principal
    from interview_core.service import CoreService

    state = make_state({
        "q-db-1": GOOD_ANSWERS["q-db-1"],
        "q-api-1": GOOD_ANSWERS["q-api-1"],
    })
    for turn in state.transcript:
        if turn.turn_id == "u-q-db-1":
            turn.input_mode = "voice"

    graders = {gid: ScriptedGrader({"DATABASE": 4, "API": 4}) for gid in (TECH, BEHAV, CRITIC)}
    status, report = asyncio.run(run_council(state, graders))
    assert status == 200
    assert report.spoken_turn_ids == ["u-q-db-1"]

    # Simulate an older report saved before spoken_turn_ids and signal backfill existed.
    state.report = state.report.model_copy(update={
        "spoken_turn_ids": [],
        "competencies": [
            c.model_copy(update={"signals_found": [], "signals_missing": []})
            for c in state.report.competencies
        ],
    })

    class _FakeStore:
        async def get_owned(self, sid, owner_id):
            assert sid == state.session_id and owner_id == state.owner_id
            return state

    service = CoreService(SimpleNamespace(), SimpleNamespace(store=_FakeStore(), past_coding=None))
    result = asyncio.run(service.report(Principal(owner_id=state.owner_id), state.session_id))
    assert result.body["spoken_turn_ids"] == ["u-q-db-1"]
    scored = [c for c in result.body["competencies"] if c["status"] == "scored"]
    assert len(scored) == 2 and all(c["signals_found"] for c in scored)
    assert all(c["confidence"] > 0 for c in scored)


def test_public_score_preserves_and_backfills_confidence():
    from evals.uc06.cases import (
        BEHAV,
        CRITIC,
        GOOD_ANSWERS,
        TECH,
        make_state,
        run_council,
    )
    from evals.uc06.fakes import ScriptedGrader
    from interview_core.assessment import backfill_competency_signals

    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"]})
    graders = {gid: ScriptedGrader({"DATABASE": 4}) for gid in (TECH, BEHAV, CRITIC)}
    status, report = asyncio.run(run_council(state, graders))
    assert status == 200
    db = next(c for c in report.competencies if c.competency_id == "DATABASE")
    assert db.confidence > 0

    # Saved report with legacy confidence=0 gets backfilled from council confidences.
    stripped = [c.model_copy(update={"confidence": 0.0}) for c in report.competencies]
    restored = backfill_competency_signals(stripped, report.council)
    db_restored = next(c for c in restored if c.competency_id == "DATABASE")
    assert db_restored.confidence == db.confidence


def test_council_loads_skill_md_and_invents_no_reference_answer():
    from evals.uc06.cases import BEHAV, CRITIC, TECH, make_state
    from evals.uc06.fakes import ScriptedGrader, ScriptedModerator
    from interview_app.adapters.grading import GradingCouncil
    from interview_app.main import build_grader
    from interview_core.telemetry import start_event_collection, stop_event_collection

    state = make_state(
        {"q-gen-1": "Index giúp tăng tốc truy vấn WHERE nhưng làm chậm thao tác INSERT/UPDATE."},
        questions=[("q-gen-1", "DATABASE", "Khi nào tạo index trong database giúp tăng tốc đọc và đánh đổi khi ghi là gì?")],
    )
    # Added by the interviewer: no bank question stands behind it, so there is no reference answer to show.
    state.scenario.sections[0].questions[0].source = "generated"
    assert state.scenario.sections[0].questions[0].bank_question_id is None

    graders = {gid: ScriptedGrader({"DATABASE": 4}) for gid in (TECH, BEHAV, CRITIC)}
    events, token = start_event_collection()
    try:
        council = GradingCouncil(
            ScriptedModerator(), models=graders, reference_answers=lambda key: f"answer of {key}" if key else None,
            rubric_version="council-rubric-v4",
        )
        from evals.uc06.cases import _NoopPrivacy
        from interview_core.assessment import AssessmentService
        from interview_core.contracts import CallContext
        from interview_core.llm import Budget

        deps = SimpleNamespace(grader=council, privacy=_NoopPrivacy())
        ctx = CallContext(owner_id=state.owner_id, session_id=state.session_id, run_id="r", operation_id="op")
        status = asyncio.run(AssessmentService(SimpleNamespace(), deps).finish(state, ctx, Budget(max_tools=6, timeout=60)))
    finally:
        stop_event_collection(token)

    assert status == 200
    # 1. SKILL.md rules were dynamically injected into every grader's system prompt and traced.
    for gid in (TECH, BEHAV, CRITIC):
        system_msg = graders[gid].raw_messages[0][0]["content"]
        assert "Skill contract constraints (skills/rubric-grading/SKILL.md):" in system_msg
        _, payload = graders[gid].calls[0]
        assert not payload["question_answers"][0].get("reference_answer")
    skill_events = [e for e in events if e.kind == "skill" and e.name == "rubric-grading"]
    assert len(skill_events) == 3
    assert all(e.details.get("skill_loaded") for e in skill_events)

    # 2. build_grader builds the council by default.
    built = build_grader(ScriptedModerator(), SimpleNamespace(model_id="test"), mode="council")
    assert isinstance(built, GradingCouncil)


def test_quote_from_another_answer_does_not_void_the_grading():
    from evals.uc06.cases import (
        BEHAV,
        CRITIC,
        GOOD_ANSWERS,
        TECH,
        make_state,
        run_council,
    )
    from evals.uc06.fakes import ScriptedGrader

    class Misplacing(ScriptedGrader):
        """Keeps quoting the API answer under the database question, also after a correction."""
        invented = False

        def _grade(self, payload, fabricate):
            draft = super()._grade(payload, fabricate)
            other = GOOD_ANSWERS["q-api-1"][:40] if not self.invented else "Câu không ai nói"
            for question in draft["questions"]:
                if question["question_id"] == "q-db-1":
                    question["evidence"] = [{"turn_id": "u-q-api-1", "quote": other}]
            return draft

    answers = {"q-db-1": "Em dùng Pydantic để kiểm tra đầu vào.", "q-api-1": GOOD_ANSWERS["q-api-1"]}
    grader = Misplacing({"DATABASE": 1, "BACKEND_API": 4})
    _, report = asyncio.run(run_council(make_state(answers), dict.fromkeys((TECH, BEHAV, CRITIC), grader)))
    scores = {item.competency_id: item.score for item in report.competencies}
    assert (scores["DATABASE"], scores["BACKEND_API"]) == (1, 4)
    evaluation = next(item for item in report.question_evaluations if item.question_id == "q-db-1")
    assert [(e.turn_id, e.quote) for e in evaluation.evidence] == [("u-q-db-1", answers["q-db-1"])]

    grader = Misplacing({"DATABASE": 1, "BACKEND_API": 4})
    grader.invented = True
    _, report = asyncio.run(run_council(make_state(answers), dict.fromkeys((TECH, BEHAV, CRITIC), grader)))
    assert "GRADING_UNAVAILABLE" in report.warnings  # A quote nobody said is never repaired.


def _report_with(moderator=None, *, rubric_version="council-rubric-v5", answer=None, change=lambda draft: None,
                 score=3, away=()):
    """The report for one topic when ``change`` alters what every grader wrote and the graders ``away`` failed."""
    from evals.uc06.cases import (
        BEHAV,
        CRITIC,
        GOOD_ANSWERS,
        TECH,
        make_state,
        run_council,
    )
    from evals.uc06.fakes import UNAVAILABLE, ScriptedGrader

    class Grader(ScriptedGrader):
        def _grade(self, payload, fabricate):
            draft = super()._grade(payload, fabricate)
            change(draft)
            return draft

    state = make_state({"q-db-1": answer or GOOD_ANSWERS["q-db-1"]})
    graders = {gid: Grader({"DATABASE": score}, dont_know_fix_after=0, fail=UNAVAILABLE if gid in away else None)
               for gid in (TECH, BEHAV, CRITIC)}
    status, report = asyncio.run(run_council(state, graders, moderator, rubric_version=rubric_version))
    assert status == 200 and report is not None
    return report, {f.kind: f.text for f in report.feedback}


def _database_score(report):
    return next(c.score for c in report.competencies if c.competency_id == "DATABASE")


def _moderator(change):
    from evals.uc06.fakes import ScriptedModerator

    class Moderator(ScriptedModerator):
        async def structured(self, messages, schema, budget):
            draft = await super().structured(messages, schema, budget)
            for item in draft.feedback:
                item.text = "Nhận xét của người tổng hợp"
            change(draft)
            return draft

    return Moderator()


def _no_strength(draft):
    draft["feedback"] = [f for f in draft["feedback"] if f["kind"] != "strength"]
    for item in draft["competencies"]:
        item["signals_found"] = []


def test_notes_in_another_language_do_not_cost_the_feedback():
    def english(draft):
        for note in draft.competencies:
            note.moderator_note = "The graders agreed that this topic was answered well."

    report, feedback = _report_with(_moderator(english), change=_no_strength)
    assert set(feedback.values()) == {"Nhận xét của người tổng hợp"} and len(feedback) == 2
    assert report.council.competencies[0].moderator_note.startswith("Điểm các grader")


def test_only_the_bad_part_of_the_moderator_feedback_is_replaced():
    def fabricate(draft):
        next(f for f in draft.feedback if f.kind == "strength").evidence[0].quote = "Nobody ever said this"

    _, feedback = _report_with(_moderator(fabricate))
    assert feedback == {"strength": "strength for DATABASE", "improvement": "Nhận xét của người tổng hợp"}


def test_report_survives_when_nobody_wrote_a_strength():
    from evals.uc06.fakes import UNAVAILABLE, ScriptedModerator

    # What the graders ticked off as covered is said instead.
    _, feedback = _report_with(ScriptedModerator(fail=UNAVAILABLE), change=_no_strength)
    assert feedback == {"strength": "Đã nêu được: point 1; point 2", "improvement": "improvement for DATABASE"}
    # Without even that, the score still stands and the strength is left out.
    report, feedback = _report_with(ScriptedModerator(fail=UNAVAILABLE), change=_no_strength,
                                    rubric_version="council-rubric-v2")
    assert _database_score(report) == 3 and set(feedback) == {"improvement"}


def test_praise_for_an_admission_is_left_out_instead_of_losing_the_report():
    from evals.uc06.fakes import UNAVAILABLE, ScriptedModerator

    def praise(draft):
        draft["feedback"].append({**draft["feedback"][0], "kind": "strength"})

    report, feedback = _report_with(ScriptedModerator(fail=UNAVAILABLE), answer="Em không biết ạ", change=praise)
    assert _database_score(report) == 1 and set(feedback) == {"improvement"}


@pytest.mark.parametrize(("score", "found", "text"), [
    (5, {}, None),  # The rationale of a full score is praise, so it is not shown as something to improve.
    (4, {}, None),
    (2, {}, "rationale for DATABASE"),
    (5, {"signals_missing": ["Chưa nói về khoá"]}, "Cần bổ sung: Chưa nói về khoá"),
    (3, {"errors_found": ["Khoá chính không cho phép NULL"]}, "Cần sửa: Khoá chính không cho phép NULL"),
])
def test_what_to_improve_is_never_praise(score, found, text):
    from evals.uc06.fakes import UNAVAILABLE, ScriptedModerator

    def no_improvement(draft):
        draft["feedback"] = [f for f in draft["feedback"] if f["kind"] != "improvement"]
        for item in draft["competencies"]:
            item.update({"signals_missing": [], "rationale": "rationale for DATABASE", **found})

    report, feedback = _report_with(ScriptedModerator(fail=UNAVAILABLE), change=no_improvement, score=score,
                                    rubric_version="council-rubric-v1")
    assert _database_score(report) == score and feedback.get("improvement") == text
    assert (report.conclusion.improvement and report.conclusion.improvement.text) == text


def test_a_single_grader_is_not_reported_as_a_disagreement():
    from evals.uc06.cases import BEHAV, CRITIC
    from evals.uc06.fakes import UNAVAILABLE, ScriptedModerator

    report, _ = _report_with(ScriptedModerator(fail=UNAVAILABLE), away=(BEHAV, CRITIC))
    item = report.council.competencies[0]
    assert item.review_reasons == ["too_few_valid_graders"]
    assert "quá ít grader" in item.moderator_note and "lệch" not in item.moderator_note
