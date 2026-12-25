"""From what the graders and the moderator wrote to the report the candidate reads."""

import asyncio
from types import SimpleNamespace

import pytest
from council_fakes import (
    BEHAV,
    CRITIC,
    GOOD_ANSWERS,
    TECH,
    UNAVAILABLE,
    NoopPrivacy,
    ScriptedGrader,
    ScriptedModerator,
    make_state,
    run_council,
)

from interview_app.adapters.grading import GradingCouncil
from interview_app.adapters.grading.council import (
    DEFAULT_PANEL,
    MODERATOR_SECONDS,
    RUBRIC_LEVELS,
)
from interview_app.main import build_grader, parse_agent_models
from interview_core.assessment import (
    AssessmentService,
    backfill_competency_signals,
    pick_council_signals,
)
from interview_core.contracts import (
    CallContext,
    CouncilCompetency,
    CouncilGraderInfo,
    CouncilGraderScore,
    CouncilKeyPoint,
    CouncilSummary,
    Evidence,
    FeedbackReport,
    Principal,
    PublicScore,
    Question,
)
from interview_core.errors import CoreError
from interview_core.llm import Budget
from interview_core.service import CoreService


def test_council_requires_three_distinct_graders():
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


def test_agents_of_the_council_may_use_other_models(monkeypatch):
    settings = SimpleNamespace(timeout=30, model_id="gemini-test")
    monkeypatch.delenv("COUNCIL_AGENT_MODELS", raising=False)
    assert build_grader(object(), settings).model_labels["grader_critic"] == "gemini-test"
    assert parse_agent_models("grader_critic=gemini-2.5-flash, moderator=m2") == {
        "grader_critic": "gemini-2.5-flash", "moderator": "m2"}
    with pytest.raises(ValueError):
        parse_agent_models("grader_critic")
    with pytest.raises(ValueError):
        build_grader(object(), settings, agent_models="interviewer=gemini-2.5-flash")


def _grade_database(scores, **grader):
    """The council's database score for a strong answer and an admission."""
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


def test_council_keeps_a_competency_next_to_its_questions():
    # Every grader gives both questions its holistic score; the admission is then set to 1.
    assert _grade_database((5, 5, 5)).score == 3


def test_report_carries_titles_rubric_level_and_signals():
    """The report shows readable titles, the rubric level matched and the signals behind a score."""
    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"]})
    state.scenario_topics = {"DATABASE": "Cơ sở dữ liệu"}
    graders = {gid: ScriptedGrader({"DATABASE": 3}) for gid in (TECH, BEHAV, CRITIC)}
    status, report = asyncio.run(run_council(state, graders))
    score = next(item for item in report.competencies if item.competency_id == "DATABASE")
    assert status == 200 and score.score == 3
    assert score.rubric_level_matched == RUBRIC_LEVELS["vi"][3]
    assert score.signals_found == ["s1"] and score.signals_missing == ["s2"]
    assert report.competency_titles == {"DATABASE": "Cơ sở dữ liệu"}


def test_pick_council_signals_falls_back_to_aligned_grader_and_key_points():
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
    config = state.config
    assert [result.body[key] for key in ("kind", "mode", "role", "level", "language", "duration_min")] == [
        config.kind, config.mode, config.role, config.level, config.language, config.duration_min]


def test_public_score_preserves_and_backfills_confidence():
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
    state = make_state(
        {"q-gen-1": "Index giúp tăng tốc truy vấn WHERE nhưng làm chậm thao tác INSERT/UPDATE."},
        questions=[("q-gen-1", "DATABASE", "Khi nào tạo index trong database giúp tăng tốc đọc và đánh đổi khi ghi là gì?")],
    )
    # Added by the interviewer: no bank question stands behind it, so there is no reference answer to show.
    state.scenario.sections[0].questions[0].source = "generated"
    assert state.scenario.sections[0].questions[0].bank_question_id is None

    graders = {gid: ScriptedGrader({"DATABASE": 4}) for gid in (TECH, BEHAV, CRITIC)}
    council = GradingCouncil(
        ScriptedModerator(), models=graders, reference_answers=lambda key: f"answer of {key}" if key else None,
    )
    deps = SimpleNamespace(grader=council, privacy=NoopPrivacy())
    ctx = CallContext(owner_id=state.owner_id, session_id=state.session_id, run_id="r", operation_id="op")
    status = asyncio.run(AssessmentService(SimpleNamespace(), deps).finish(state, ctx, Budget(max_tools=6, timeout=60)))

    assert status == 200
    # The rules of SKILL.md are in the prompt of every grader.
    for gid in (TECH, BEHAV, CRITIC):
        system_msg = graders[gid].raw_messages[0][0]["content"]
        assert "Skill contract constraints (skills/rubric-grading/SKILL.md):" in system_msg
        _, payload = graders[gid].calls[0]
        assert not payload["question_answers"][0].get("reference_answer")


def test_quote_from_another_answer_does_not_void_the_grading():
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


def _report_with(moderator=None, *, answer=None, change=lambda draft: None, score=3, away=()):
    """The report for one topic when ``change`` alters what every grader wrote and the graders ``away`` failed."""

    class Grader(ScriptedGrader):
        def _grade(self, payload, fabricate):
            draft = super()._grade(payload, fabricate)
            change(draft)
            return draft

    state = make_state({"q-db-1": answer or GOOD_ANSWERS["q-db-1"]})
    graders = {gid: Grader({"DATABASE": score}, dont_know_fix_after=0, fail=UNAVAILABLE if gid in away else None)
               for gid in (TECH, BEHAV, CRITIC)}
    status, report = asyncio.run(run_council(state, graders, moderator))
    assert status == 200 and report is not None
    return report, {f.kind: f.text for f in report.feedback}


def _database_score(report):
    return next(c.score for c in report.competencies if c.competency_id == "DATABASE")


def _moderator(change):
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


def test_bad_feedback_of_a_grader_does_not_cost_a_second_grading():
    """21 of 29 gradings that were sent back had nothing wrong but this fallback; each took 4 to 46 seconds more."""
    def spoil(draft):
        strength, improvement = draft["feedback"]
        strength["text"] = "This answer explains the idea well."  # The interview is in Vietnamese.
        improvement["evidence"][0]["quote"] = "Nobody ever said this"

    report, feedback = _report_with(ScriptedModerator(fail=UNAVAILABLE), change=spoil)
    assert all((g.status, g.corrections) == ("ok", 0) for g in report.council.graders)
    results = [e for e in report.council.trace if e.kind == "grade_result"]
    assert all(e.status == "ok" and "tiếng Việt có dấu" in e.detail and "verbatim" in e.detail for e in results)
    # Without the moderator too, what the graders noted down is said instead.
    assert set(feedback) == {"strength", "improvement"}
    assert not {"This answer explains the idea well.", "improvement for DATABASE"} & set(feedback.values())


def test_the_report_does_not_wait_long_for_the_moderator():
    class Moderator(ScriptedModerator):
        async def structured(self, messages, schema, budget):
            self.timeout = budget.timeout
            return await super().structured(messages, schema, budget)

    moderator = Moderator()
    _report_with(moderator)
    assert moderator.timeout <= MODERATOR_SECONDS


def test_only_the_bad_part_of_the_moderator_feedback_is_replaced():
    def fabricate(draft):
        next(f for f in draft.feedback if f.kind == "strength").evidence[0].quote = "Nobody ever said this"

    _, feedback = _report_with(_moderator(fabricate))
    assert feedback == {"strength": "strength for DATABASE", "improvement": "Nhận xét của người tổng hợp"}


def test_report_survives_when_nobody_wrote_a_strength():
    # What the graders ticked off as covered is said instead.
    _, feedback = _report_with(ScriptedModerator(fail=UNAVAILABLE), change=_no_strength)
    assert feedback == {"strength": "Đã nêu được: point 1; point 2", "improvement": "improvement for DATABASE"}
    # Without even that, the score still stands and the strength is left out.
    def nothing_covered(draft):
        _no_strength(draft)
        for question in draft["questions"]:
            question["key_points"] = [{**point, "coverage": "missing", "quote": None} for point in question["key_points"]]

    report, feedback = _report_with(ScriptedModerator(fail=UNAVAILABLE), change=nothing_covered)
    assert _database_score(report) == 3 and set(feedback) == {"improvement"}


def test_praise_for_an_admission_is_left_out_instead_of_losing_the_report():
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
    def no_improvement(draft):
        draft["feedback"] = [f for f in draft["feedback"] if f["kind"] != "improvement"]
        for item in draft["competencies"]:
            item.update({"signals_missing": [], "rationale": "rationale for DATABASE", **found})

    report, feedback = _report_with(ScriptedModerator(fail=UNAVAILABLE), change=no_improvement, score=score)
    assert _database_score(report) == score and feedback.get("improvement") == text
    assert (report.conclusion.improvement and report.conclusion.improvement.text) == text


def test_praise_written_as_an_improvement_is_left_out_at_full_marks():
    for moderator in (ScriptedModerator(), ScriptedModerator(fail=UNAVAILABLE)):
        report, feedback = _report_with(moderator, score=5, change=lambda draft: [
            item.update(signals_missing=[]) for item in draft["competencies"]])
        assert _database_score(report) == 5 and set(feedback) == {"strength"}
        assert report.conclusion.improvement is None


def test_a_single_grader_is_not_reported_as_a_disagreement():
    report, _ = _report_with(ScriptedModerator(fail=UNAVAILABLE), away=(BEHAV, CRITIC))
    item = report.council.competencies[0]
    assert item.review_reasons == ["too_few_valid_graders"]
    assert "quá ít grader" in item.moderator_note and "lệch" not in item.moderator_note


class _Feedback:
    def __init__(self):
        self.requests, self.began = [], asyncio.Event()

    async def generate_feedback(self, ctx, request):
        self.requests.append(request)
        self.began.set()
        raise CoreError("INVALID_MODEL_OUTPUT")


def test_the_feedback_is_written_while_the_council_words_its_summary():
    """It gets the final scores with quotes the candidate really said; those the moderator reads stay as they are."""
    feedback, answer = _Feedback(), f"Em tên là Nguyễn Thị Lan. {GOOD_ANSWERS['q-db-1']}"

    class Moderator(ScriptedModerator):
        async def structured(self, *args):
            async with asyncio.timeout(5):
                await feedback.began.wait()
            return await super().structured(*args)

    state, moderator = make_state({"q-db-1": answer}), Moderator()
    graders = {gid: ScriptedGrader({"DATABASE": 4}) for gid in (TECH, BEHAV, CRITIC)}
    status, report = asyncio.run(run_council(state, graders, moderator, feedback=feedback))
    assert status == 200 and report.warnings == ["PRACTICE_FEEDBACK_UNAVAILABLE"]
    [request] = feedback.requests
    scores = {score.competency_id: score for score in request.scores}
    assert scores["DATABASE"].score == 4 and scores["QUALITY"].status == "insufficient_evidence"
    assert scores["DATABASE"].evidence[0].quote in answer
    assert "[NAME]" in moderator.calls[0]["council_results"][0]["graders"][0]["evidence"][0]["quote"]
    assert report.feedback[0].text.startswith("moderated")


def test_council_outcome_is_retryable_when_a_grader_hit_an_outage():
    """One grader down (503) and two with invalid output: grade again later, not a final empty report."""
    graders = {TECH: ScriptedGrader({"DATABASE": 4},
                                    fail=CoreError("MODEL_UNAVAILABLE", status=503, retryable=True)),
               BEHAV: ScriptedGrader({"DATABASE": 4}, invalid_times=5),
               CRITIC: ScriptedGrader({"DATABASE": 4}, invalid_times=5)}
    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"]})
    feedback = _Feedback()
    status, report = asyncio.run(run_council(state, graders, feedback=feedback))
    assert status == 202 and report is None and feedback.requests == []
    assert state.warnings == ["GRADING_PENDING"]
