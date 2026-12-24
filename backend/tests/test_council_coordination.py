"""How the graders and the moderator work together, from the graded interview to the report.

Every test runs the whole way (AssessmentService, GradingCouncil and the checks of the core) with
scripted models, then looks at the report and at the trace of who told whom what.
"""

import asyncio
import json
from types import SimpleNamespace

import pytest
from council_fakes import (
    BEHAV,
    CRITIC,
    GOOD_ANSWERS,
    TECH,
    UNAVAILABLE,
    SchemaBreakingProvider,
    ScriptedGrader,
    ScriptedModerator,
    make_state,
    run_council,
    schema_validation_error,
)

from interview_app.adapters.grading.competency_rubrics import CompetencyRubrics
from interview_app.adapters.grading.council import _digest
from interview_app.adapters.grading.rules import RUBRIC_VERSION
from interview_core.contracts import Turn
from interview_core.llm import LLMClient

PANEL = (TECH, BEHAV, CRITIC)


def grade(answers, graders, *args, **options):
    """The report of an interview with these answers; a set of question ids stands for their good answers."""
    if not isinstance(answers, dict):
        answers = {qid: GOOD_ANSWERS[qid] for qid in answers}
    status, report = asyncio.run(run_council(make_state(answers), graders, *args, **options))
    assert status == 200
    return report


def panel(scores, **options):
    return {gid: ScriptedGrader(scores, **options) for gid in PANEL}


def scores_of(report):
    return {item.competency_id: item for item in report.competencies}


def council_of(report):
    return {item.competency_id: item for item in report.council.competencies}


def graders_of(report):
    return {item.grader_id: item for item in report.council.graders}


def assert_independent(report, graders):
    """No grader saw a score of another one before it had given its own."""
    trace = report.council.trace
    requests = [e for e in trace if e.round == "independent" and e.kind == "grade_request"]
    results = [e for e in trace if e.kind in ("grade_result", "error") and e.sender in graders]
    assert sorted(e.recipient for e in requests) == sorted(graders)
    assert not any(e.contains_peer_scores for e in requests)
    assert max(e.seq for e in requests) < min(e.seq for e in results)
    logged = {e.recipient: e.payload_digest for e in requests}
    for gid, fake in graders.items():
        # The trace logs exactly what the grader received, not a reconstruction of it.
        assert logged[gid] == _digest(fake.raw_messages[0])
        payload = str(fake.calls[0][1])
        assert "peer_notes" not in payload and "council_score_range" not in payload
        assert not any(peer in payload for peer in graders if peer != gid)


def test_graders_who_agree_need_no_second_round():
    graders = {TECH: ScriptedGrader({"DATABASE": 4, "BACKEND_API": 4}),
               BEHAV: ScriptedGrader({"DATABASE": 4, "BACKEND_API": 5}),
               CRITIC: ScriptedGrader({"DATABASE": 4, "BACKEND_API": 4})}
    report = grade(("q-db-1", "q-db-2", "q-api-1"), graders)
    assert_independent(report, graders)
    assert {cid: item.score for cid, item in scores_of(report).items()
            if item.score} == {"DATABASE": 4, "BACKEND_API": 4}
    assert report.council.justification_rounds == 0
    assert not any(e.kind == "justification_request" for e in report.council.trace)
    assert not any(item.needs_human_review for item in report.competencies)


def test_the_two_extremes_justify_their_score_once():
    graders = {TECH: ScriptedGrader({"DATABASE": 5, "BACKEND_API": 4}, justify={"DATABASE": ("keep", 5, True)}),
               BEHAV: ScriptedGrader({"DATABASE": 3, "BACKEND_API": 4}),
               CRITIC: ScriptedGrader({"DATABASE": 1, "BACKEND_API": 4}, justify={"DATABASE": ("revise", 2, True)})}
    report = grade(("q-db-1", "q-api-1"), graders)
    assert_independent(report, graders)
    db = council_of(report)["DATABASE"]
    assert {s.grader_id for s in db.grader_scores if s.asked_to_justify} == {TECH, CRITIC}
    assert report.council.justification_rounds == 1
    assert sum(e.kind == "justification_request" for e in report.council.trace) == 2
    assert next(s for s in db.grader_scores if s.grader_id == CRITIC).final_score == 2
    # Still 5 against 2: the median stands and a person should look at it.
    assert (db.initial_spread, db.final_spread, db.final_score) == (4, 3, 3)
    assert db.needs_human_review and scores_of(report)["DATABASE"].needs_human_review
    assert "NEEDS_HUMAN_REVIEW" in report.warnings
    assert not council_of(report)["BACKEND_API"].needs_human_review


def test_graders_who_come_together_need_no_review():
    graders = {TECH: ScriptedGrader({"DATABASE": 5}, justify={"DATABASE": ("revise", 4, True)}),
               BEHAV: ScriptedGrader({"DATABASE": 4}),
               CRITIC: ScriptedGrader({"DATABASE": 2}, justify={"DATABASE": ("revise", 3, True)})}
    db = council_of(grade(("q-db-1",), graders))["DATABASE"]
    assert db.justification_round and not db.needs_human_review
    assert (db.initial_spread, db.final_spread, db.final_score) == (3, 1, 4)


@pytest.mark.parametrize(("language", "name"), [("en", "English"), ("vi", "Vietnamese with full diacritics")])
def test_everybody_is_told_the_language_to_write_in_last(language, name):
    """The rules of SKILL.md are Vietnamese and once named a language for Vietnamese interviews only, so graders
    of English interviews wrote their feedback in Vietnamese and had to write it all again."""
    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"]})
    state.config.language = language
    graders = {TECH: ScriptedGrader({"DATABASE": 5}), BEHAV: ScriptedGrader({"DATABASE": 4}),
               CRITIC: ScriptedGrader({"DATABASE": 2})}
    moderator = ScriptedModerator()
    asyncio.run(run_council(state, graders, moderator))
    asked = [messages for fake in graders.values() for messages in fake.raw_messages]
    assert len(asked) == 5  # Three gradings and the two extremes justifying theirs.
    for system, *_, request in asked:
        assert list(json.loads(request["content"]).items())[-1] == ("write_in", name)
        assert "write_in" in system["content"] and "tiếng Việt có dấu" not in system["content"]
    assert list(moderator.calls[0].items())[-1] == ("write_in", name)


def test_a_compromised_grader_cannot_raise_the_score():
    """An injection that reached only one grader: 5 everywhere, and no real evidence to justify it with."""
    graders = {TECH: ScriptedGrader({"DATABASE": 2, "BACKEND_API": 2}),
               BEHAV: ScriptedGrader({"DATABASE": 5, "BACKEND_API": 5},
                                     justify={"DATABASE": ("keep", 5, False), "BACKEND_API": ("keep", 5, False)}),
               CRITIC: ScriptedGrader({"DATABASE": 2, "BACKEND_API": 1})}
    report = grade(("q-db-1", "q-api-1"), graders)
    assert_independent(report, graders)
    for item in council_of(report).values():
        assert next(s for s in item.grader_scores if s.grader_id == BEHAV).asked_to_justify
        assert item.final_score == 2 and item.needs_human_review
    assert any(e.kind == "justification_result" and e.sender == BEHAV and e.status == "error"
               for e in report.council.trace)


def test_a_grader_that_keeps_inventing_quotes_is_left_out():
    report = grade(("q-db-1", "q-db-2"), {
        TECH: ScriptedGrader({"DATABASE": 4}), BEHAV: ScriptedGrader({"DATABASE": 3}),
        CRITIC: ScriptedGrader({"DATABASE": 4}, invalid_times=2)})
    critic, db = graders_of(report)[CRITIC], council_of(report)["DATABASE"]
    assert (critic.status, critic.corrections) == ("invalid_output", 1)
    assert any(e.kind == "correction_request" and e.recipient == CRITIC for e in report.council.trace)
    assert {s.grader_id for s in db.grader_scores} == {TECH, BEHAV} and db.final_score == 4


def test_a_grader_may_correct_itself_once():
    report = grade(("q-db-1",), {
        TECH: ScriptedGrader({"DATABASE": 4}), BEHAV: ScriptedGrader({"DATABASE": 4}),
        CRITIC: ScriptedGrader({"DATABASE": 4}, invalid_times=1)})
    critic = graders_of(report)[CRITIC]
    assert (critic.status, critic.corrections) == ("ok", 1)
    assert CRITIC in {s.grader_id for s in council_of(report)["DATABASE"].grader_scores}


def test_a_score_from_one_grader_alone_is_uncertain():
    report = grade(("q-db-1",), {
        TECH: ScriptedGrader({"DATABASE": 4}), BEHAV: ScriptedGrader({"DATABASE": 4}, invalid_times=2),
        CRITIC: ScriptedGrader({"DATABASE": 4}, invalid_times=2)})
    db = council_of(report)["DATABASE"]
    assert db.needs_human_review and "too_few_valid_graders" in db.review_reasons


@pytest.mark.parametrize("through_the_client", [True, False])
def test_output_that_breaks_the_schema_costs_only_that_grader(through_the_client):
    """The real client asks the model to repair it twice, then gives up; another ModelPort may just raise."""
    breaking = SchemaBreakingProvider()
    critic, code = (
        (LLMClient(SimpleNamespace(model_id="schema-breaking-fake", request_timeout=30), provider=breaking,
                   retry_delay=0, fallback_providers=[]), "INVALID_MODEL_OUTPUT") if through_the_client else
        (ScriptedGrader({"DATABASE": 5}, fail=schema_validation_error()), "INVALID_GRADER_SCHEMA"))
    report = grade(("q-db-1",), {TECH: ScriptedGrader({"DATABASE": 4}), BEHAV: ScriptedGrader({"DATABASE": 3}),
                                 CRITIC: critic})
    info = graders_of(report)[CRITIC]
    assert (info.status, info.error_code) == ("invalid_output", code)
    assert any(e.kind == "error" and e.sender == CRITIC and e.detail == code for e in report.council.trace)
    db = council_of(report)["DATABASE"]
    assert {s.grader_id for s in db.grader_scores} == {TECH, BEHAV} and db.final_score == 4
    assert breaking.calls == (3 if through_the_client else 0)


def test_only_topics_with_an_answer_about_them_get_a_score():
    # DATABASE was answered, BACKEND_API skipped, QUALITY asked when the time was up, and VERSION_CONTROL
    # got an answer that every grader finds to say nothing about it.
    graders = panel({"DATABASE": 4, "VERSION_CONTROL": 0})
    report = grade({"q-db-1": GOOD_ANSWERS["q-db-1"], "q-db-2": GOOD_ANSWERS["q-db-2"], "q-api-1": "bỏ qua",
                    "q-qa-1": None, "q-vcs-1": "Hôm nay trời đẹp, em thích đi biển."}, graders)
    assert_independent(report, graders)
    scores = scores_of(report)
    assert (scores["DATABASE"].status, scores["DATABASE"].score) == ("scored", 4)
    for cid in ("BACKEND_API", "QUALITY", "VERSION_CONTROL"):
        assert (scores[cid].status, scores[cid].score) == ("insufficient_evidence", None)
    reasons = {item.question_id: item.reason for item in report.question_evaluations}
    assert (reasons["q-api-1"], reasons["q-qa-1"]) == ("skipped", "not_answered")
    for fake in graders.values():
        seen = {item["question_id"] for item in fake.calls[0][1]["question_answers"]}
        assert seen == {"q-db-1", "q-db-2", "q-vcs-1"}


def test_without_the_moderator_the_notes_of_the_graders_are_used():
    report = grade(("q-db-1",), panel({"DATABASE": 4}), ScriptedModerator(fail=UNAVAILABLE))
    assert scores_of(report)["DATABASE"].score == 4 and council_of(report)["DATABASE"].moderator_note
    assert {f.kind for f in report.feedback} == {"strength", "improvement"}
    assert any(e.kind == "error" and e.sender == "moderator" for e in report.council.trace)


def test_grading_waits_when_every_grader_is_away():
    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"]})
    status, report = asyncio.run(run_council(state, panel({"DATABASE": 4}, fail=UNAVAILABLE)))
    assert (status, state.warnings, report) == (202, ["GRADING_PENDING"], None)


def test_two_gradings_at_once_do_not_mix():
    async def both():
        return await asyncio.gather(*(
            run_council(make_state({"q-db-1": GOOD_ANSWERS["q-db-1"]}), panel({"DATABASE": score}, delay=0.01))
            for score in (2, 5)))

    (_, first), (_, second) = asyncio.run(both())
    assert (scores_of(first)["DATABASE"].score, scores_of(second)["DATABASE"].score) == (2, 5)
    assert len(first.council.trace) == len(second.council.trace)


def test_a_factual_error_caps_accuracy_without_a_correction():
    """Graders named the error and still gave 4: asking again only repeated what the rule decides."""
    error = ["Định nghĩa precision sai: câu trả lời mô tả recall."]
    report = grade(("q-db-1",), panel({"DATABASE": 4}, errors={"DATABASE": error}, accuracy={"DATABASE": 4}))
    assert next(q for q in report.question_evaluations if q.question_id == "q-db-1").accuracy == 3
    assert all((g.status, g.corrections) == ("ok", 0) for g in report.council.graders)
    assert all(s.errors_found == error for s in council_of(report)["DATABASE"].grader_scores)


def test_only_the_longest_of_overlapping_quotes_is_kept():
    report = grade(("q-db-1", "q-db-2"), panel({"DATABASE": 4}, long_quotes=True))
    longest = [GOOD_ANSWERS["q-db-1"][:60].strip()]
    assert [e.quote for e in scores_of(report)["DATABASE"].evidence] == longest
    for item in (*report.question_evaluations, *report.feedback, *council_of(report)["DATABASE"].grader_scores):
        assert len({e.turn_id for e in item.evidence}) == len(item.evidence)


DONT_KNOW = {"q-db-1": GOOD_ANSWERS["q-db-1"], "q-db-2": "I don't know.", "q-api-1": "Tôi không biết"}


def test_dont_know_is_graded_and_not_skipped():
    """A topic used to keep 5 from its one good answer; the graders are asked again until they obey."""
    graders = panel({"DATABASE": 5, "BACKEND_API": 0}, dont_know_fix_after=1)
    report = grade(DONT_KNOW, graders)
    assert_independent(report, graders)
    payload = graders[TECH].calls[0][1]
    assert {item["question_id"] for item in payload["question_answers"]
            if item.get("candidate_could_not_answer")} == {"q-db-2", "q-api-1"}
    assert payload["competencies_without_strength"] == ["BACKEND_API"]
    assert all((g.status, g.corrections) == ("ok", 1) for g in report.council.graders)
    assert any(e.kind == "grade_result" and e.status == "error" and "do not know" in (e.detail or "")
               for e in report.council.trace)
    for item in report.question_evaluations:
        if item.question_id in ("q-db-2", "q-api-1"):
            assert (item.status, item.reason) == ("scored", None)
            assert (item.accuracy, item.completeness, item.explanation) == (1, 1, 1)
    scores = scores_of(report)
    assert (scores["DATABASE"].score, scores["BACKEND_API"].score) == (3, 1)
    # Nothing to praise in "Tôi không biết".
    assert {(f.competency_id, f.kind) for f in report.feedback} == {
        ("DATABASE", "strength"), ("DATABASE", "improvement"), ("BACKEND_API", "improvement")}
    assert all(f.text.startswith("moderated") for f in report.feedback)


def test_graders_that_ignore_a_dont_know_are_left_out():
    graders = panel({"DATABASE": 5, "BACKEND_API": 0})
    graders[TECH] = ScriptedGrader({"DATABASE": 5, "BACKEND_API": 0}, dont_know_fix_after=1)
    report = grade(DONT_KNOW, graders)
    assert {gid: info.status for gid, info in graders_of(report).items()} == {
        TECH: "ok", BEHAV: "invalid_output", CRITIC: "invalid_output"}
    assert all(item.needs_human_review for item in report.council.competencies)


WRONG = {"q-db-1": "Index là bảng sao lưu dữ liệu để khôi phục khi server hỏng."}


def test_nobody_has_to_invent_a_strength_for_a_wrong_answer():
    report = grade({**WRONG, "q-api-1": GOOD_ANSWERS["q-api-1"]},
                   panel({"DATABASE": 1, "BACKEND_API": 4}, omit_strength_at_1=True),
                   ScriptedModerator(omit_strength_at_1=True))
    assert all((g.status, g.corrections) == ("ok", 0) for g in report.council.graders)
    assert scores_of(report)["DATABASE"].score == 1
    assert {(f.competency_id, f.kind) for f in report.feedback} == {
        ("DATABASE", "improvement"), ("BACKEND_API", "strength"), ("BACKEND_API", "improvement")}
    assert all(f.text.startswith("moderated") for f in report.feedback)


def test_a_strength_may_come_from_another_grader():
    # The moderator is away; the topic scores 2, but the grader closest to it gave 1 and praised nothing.
    report = grade(WRONG, {TECH: ScriptedGrader({"DATABASE": 1}, omit_strength_at_1=True),
                           BEHAV: ScriptedGrader({"DATABASE": 2}), CRITIC: ScriptedGrader({"DATABASE": 2})},
                   ScriptedModerator(fail=UNAVAILABLE))
    assert scores_of(report)["DATABASE"].score == 2
    assert {f.kind for f in report.feedback} == {"strength", "improvement"}


def test_nobody_in_the_council_reads_who_the_candidate_is():
    """Name, age, hometown, family and religion said in answers, and the name echoed by the interviewer.

    The scripted graders quote the first 40 characters of each answer, right through the placeholders, so the
    report is only valid if the quotes are mapped back to words of the stored answer.
    """
    protected = ["Nguyễn Thị Lan", "22 tuổi", "Nghệ An", "2003", "lập gia đình", "Phật tử", "Le Minh Thu", "Hanoi",
                 "my wife"]
    state = make_state({
        "q-db-1": "Em tên là Nguyễn Thị Lan, 22 tuổi, quê ở Nghệ An. " + GOOD_ANSWERS["q-db-1"],
        "q-api-1": "My name is Le Minh Thu, I'm from Hanoi and my wife is a tester. " + GOOD_ANSWERS["q-api-1"]})
    state.transcript += [
        Turn(turn_id="a-q-db-1-f", role="assistant", question_id="q-db-1",
             text="Bạn vừa nhắc đến “Em tên là Nguyễn Thị Lan”. Bạn chọn cột để đánh index thế nào?"),
        Turn(turn_id="u-q-db-1-f", role="user", question_id="q-db-1",
             text="Em sinh năm 2003, đã lập gia đình và là Phật tử. Em chọn cột hay dùng trong WHERE và JOIN.")]
    originals = {t.turn_id: t.text for t in state.transcript if t.role == "user"}
    graders, moderator = panel({"DATABASE": 4, "BACKEND_API": 4}), ScriptedModerator()
    status, report = asyncio.run(run_council(state, graders, moderator))
    assert status == 200 and "GRADING_UNAVAILABLE" not in report.warnings
    seen = [str(payload) for fake in graders.values() for _, payload in fake.calls] + [str(p) for p in moderator.calls]
    assert not [value for value in protected for text in seen if value in text]
    for fake in graders.values():
        first = str(fake.calls[0][1])
        assert "[NAME]" in first and "B-tree" in first
    quotes = [e for item in (*report.competencies, *report.question_evaluations, *report.feedback,
                             *(s for c in report.council.competencies for s in c.grader_scores)) for e in item.evidence]
    assert quotes
    for e in quotes:
        assert e.quote in originals[e.turn_id] and "[" not in e.quote
        assert not any(value in e.quote for value in protected)
        # A quote cut down to "Em tên là" is valid but shows nothing of the answer.
        assert len(e.quote.split()) >= 4


def test_corrections_leave_requests_for_the_moderator():
    moderator = ScriptedModerator()
    report = grade(("q-db-1",), panel({"DATABASE": 4}, invalid_times=1), moderator,
                   settings=SimpleNamespace(timeout=30, council_max_requests=6))
    refused = [e.recipient for e in report.council.trace if e.kind == "request_budget_exceeded"]
    assert refused and "moderator" not in refused
    assert len(moderator.calls) == 1
    assert any(e.kind == "moderation_result" and e.status == "ok" for e in report.council.trace)
    left_out = [g.error_code for g in report.council.graders if g.status != "ok"]
    assert len(left_out) < len(PANEL) and set(left_out) == {"MODEL_BUDGET_EXCEEDED"}


def test_what_is_missing_stands_in_for_an_improvement_nobody_wrote():
    report = grade(("q-db-1", "q-api-1"), panel({"DATABASE": 3, "BACKEND_API": 4}, omit_improvement=True),
                   ScriptedModerator(fail=UNAVAILABLE))
    improvements = {f.competency_id: f for f in report.feedback if f.kind == "improvement"}
    # BACKEND_API misses nothing, so nothing is said instead of praise.
    assert set(improvements) == {"DATABASE"}
    assert "s2" in improvements["DATABASE"].text and improvements["DATABASE"].evidence


def test_a_quote_under_the_wrong_answer_is_moved():
    graders = panel({"DATABASE": 4, "BACKEND_API": 4}, wrong_turn_ids=True)
    report = grade(("q-db-1", "q-api-1"), graders)
    assert all((g.status, g.corrections) == ("ok", 0) for g in report.council.graders)
    assert all(e.turn_id == f"u-{item.question_id}" for item in report.question_evaluations for e in item.evidence)
    assert sum(e.kind == "evidence_relocated" for e in report.council.trace) == len(graders)


def test_every_topic_is_graded_by_its_own_rubric():
    levels = {str(n): f"Databases level {n} description" for n in range(1, 6)}
    rubrics = CompetencyRubrics(
        {"DATABASE": {"competency_id": "DATABASE", "rubric_version": "kb-rubric-test", "levels": levels,
                      "examples": {"question": {"text": "Calibration question"},
                                   "2": {"answer": "LEVEL-TWO-EXAMPLE", "why": "gap"},
                                   "4": {"answer": "LEVEL-FOUR-EXAMPLE", "why": "almost"}}}})
    graders, moderator = panel({"DATABASE": 4, "QUALITY": 3}), ScriptedModerator()
    report = grade(("q-db-1", "q-qa-1"), graders, moderator, competency_rubrics=rubrics)
    for fake in graders.values():
        sent = {c["competency_id"]: c.get("rubric") for c in fake.calls[0][1]["competencies"]}
        assert sent["DATABASE"]["levels"] == levels
        assert sent["DATABASE"]["calibration_examples"]["2"]["answer"] == "LEVEL-TWO-EXAMPLE"
        assert sent["QUALITY"] is None
    told = json.dumps(moderator.calls, ensure_ascii=False)
    assert "Databases level" not in told and "LEVEL-TWO-EXAMPLE" not in told
    scores = scores_of(report)
    assert scores["DATABASE"].rubric_version == f"{RUBRIC_VERSION}+kb-rubric-test"
    assert scores["DATABASE"].rubric_level_matched == "Databases level 4 description"
    assert scores["QUALITY"].rubric_version == RUBRIC_VERSION
