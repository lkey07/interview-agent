"""How many questions each topic gets, and what they are about."""

from types import SimpleNamespace

import pytest
from council_fakes import make_state

from interview_core.assessment import grade_questions
from interview_core.contracts import (
    CodeFinding,
    CompetencyDefinition,
    CompetencyFramework,
    CompetencyProfile,
    CompetencyProfileDraft,
    EvidenceChunk,
    OtherRequirement,
    ProfileEvidence,
    Question,
    Requirement,
    SessionConfig,
    SourceRef,
)
from interview_core.job_lines import (
    choose_job_lines,
    is_job_line,
    job_line_id,
    same_line,
)
from interview_core.planning import (
    allocate_questions,
    job_line_count,
    ordered_sections,
    own_work,
    question_focus,
    question_slots,
    share_bank_questions,
)


@pytest.mark.parametrize("total, topics, lines", [
    (9, 1, 4), (9, 2, 4), (9, 3, 3), (6, 3, 2), (12, 5, 4),
    (6, 5, 1), (4, 5, 1), (2, 3, 0), (1, 1, 0),  # Never at the cost of the topics.
])
def test_lines_of_the_job_description_get_a_third_or_half_when_topics_are_few(total, topics, lines):
    assert job_line_count(total, topics) == lines


@pytest.mark.parametrize("weights, total, expected", [
    ({"a": 1, "b": 1, "c": 1}, 6, {"a": 2, "b": 2, "c": 2}),
    ({"a": 0.3, "b": 0.3, "c": 0.4}, 12, {"c": 5, "a": 4, "b": 3}),
    ({"a": 2, "b": 3}, 6, {"b": 4, "a": 2}),
    ({"a": 1, "b": 10}, 6, {"b": 5, "a": 1}),
    ({"a": 7}, 6, {"a": 6}),
    (dict.fromkeys("abcde", 1), 2, dict.fromkeys("abcde", 1)),  # Every topic gets one, even in a short interview.
])
def test_questions_follow_the_weight_of_the_topics(weights, total, expected):
    counts = allocate_questions(weights, total)
    assert list(counts.items()) == list(expected.items())  # The heaviest topic first.


@pytest.mark.parametrize("weights, total, most, weak", [
    ({"a": 1, "b": 1, "c": 1}, 6, 12, {"b"}), ({"a": 5, "b": 1}, 9, 12, {"b"}),
    ({"a": 1, "b": 1, "c": 1, "d": 1}, 6, 12, {"a", "d"}), ({"a": 1, "b": 1}, 1, 12, {"a"})])
def test_topics_that_went_badly_get_most_questions(weights, total, most, weak):
    counts = allocate_questions(weights, total, most=most, weak=weak)
    assert sum(counts[key] for key in weak) >= 0.6 * sum(counts.values()) and min(counts.values()) >= 1
    assert sum(counts.values()) <= most


def test_a_short_interview_stays_short():
    assert sum(allocate_questions(dict.fromkeys("abcde", 1), 2, most=5, weak={"a"}).values()) == 5


@pytest.mark.parametrize("counts, rows, shown, expected", [
    ({"a": 3, "b": 3, "c": 3}, {"a": 9, "b": 9, "c": 9}, {"a"}, {"a": 0, "b": 2, "c": 2}),  # The CV shows work on a.
    ({"a": 9}, {"a": 50}, {"a"}, {"a": 4}),
    ({"a": 5, "b": 1}, {"a": 9, "b": 9}, {"a", "b"}, {"a": 2, "b": 0}),  # The only question on b is about the CV.
    ({"a": 3, "b": 3}, {"a": 1}, set(), {"a": 1, "b": 0}),
    ({"a": 2, "b": 2}, {}, set(), {"a": 0, "b": 0})])
def test_about_two_in_five_questions_come_from_the_bank(counts, rows, shown, expected):
    assert share_bank_questions(counts, rows, shown) == expected


def ref(quote, source="cv", chunk="cv"):
    return SourceRef(source_id=source, version="1", chunk_id=chunk, quote=quote)


def profile(*evidence):
    return CompetencyProfile(role="r", target_level="junior", required_competencies=[], evidence_in_cv=[
        {"competency_id": key, "strength": strength, "source_ref": ref(quote)} for key, strength, quote in evidence])


def test_own_work_is_whole_lines_in_the_order_of_the_cv():
    cv = [EvidenceChunk(ref=ref("Jobs"), text="Jobs\n- Built a shop with Go; cut costs by 9%\n- Led a team\nSkills: Go")]
    found = own_work(profile(("b", "strong", "Led a team"), ("a", "strong", "cut costs by 9%"),
                             ("a", "strong", "Built a shop"), ("a", "weak", "Skills: Go"), ("c", "weak", "Go")), cv)
    assert found == {"a": ["- Built a shop with Go; cut costs by 9%"], "b": ["- Led a team"]}
    found = own_work(profile((None, "strong", "Led a team"), ("a", "strong", "Built a shop")), cv)
    assert found == {"a": ["- Built a shop with Go; cut costs by 9%"], None: ["- Led a team"]}
    # Someone without any work to show is asked about what the CV mentions.
    assert own_work(profile(("a", "weak", "Skills: Go")), cv) == {"a": ["Skills: Go"]}


def slots(counts, shown, code=(), earlier=()):
    keys = list(counts)
    return [(slot.competency_id, slot.source, slot.evidence) for slot in question_slots(
        counts, shown, {key: [f"needs {key}"] for key in keys}, list(code), {key: key.upper() for key in keys}, earlier)]


def finding(key, number=1):
    chunk = EvidenceChunk(ref=ref("def f", "code", f"k{number}"), text=f"def f{number}(): ...")
    return CodeFinding(competency_id=key, repository="r", path="p", start_line=1, end_line=1, observation="o",
                       question_angle="q"), chunk


def test_half_of_the_written_questions_are_about_own_work():
    assert slots({"a": 2, "b": 2, "line": 1}, {"a": ["one", "two"], "b": ["three"]}) == [
        ("a", "cv", "one"), ("b", "cv", "three"), ("a", "cv", "two"), ("b", "job", None), ("line", "job", None)]
    assert [source for _, source, _ in slots({"a": 3, "b": 2}, {})] == ["job"] * 5


def test_one_line_of_the_cv_does_not_carry_the_whole_interview():
    assert slots({"a": 6}, {"a": ["one"]}) == [("a", "cv", "one")] * 2 + [("a", "job", None)] * 4
    # The same line can show two competencies; it is not asked about for each of them first.
    assert slots({"a": 2, "b": 2}, {"a": ["both", "other"], "b": ["both"]})[:2] == [
        ("a", "cv", "both"), ("a", "cv", "other")]


def test_what_earlier_interviews_asked_about_comes_last():
    lines = {"a": ["built the shop in Go", "cut costs by 9%", "wrote the tests"]}
    earlier = [ref("the shop"), ref("cut costs"), ref("def f", "code", "repo:shop.py:1-9")]
    assert [line for _, source, line in slots({"a": 4}, lines, earlier=earlier) if source == "cv"] == [
        "wrote the tests", "built the shop in Go"]
    seen, other = finding("a"), finding("a", 2)
    seen[1].ref.chunk_id, other[1].ref.chunk_id = "repo:shop.py:3-12", "repo:cart.py:1-5"
    found = question_slots({"a": 2}, {}, {"a": []}, [seen, other], {"a": "A"}, earlier)
    assert [slot.ref.chunk_id for slot in found if slot.source == "code"] == ["repo:cart.py:1-5"]


def test_work_that_shows_none_of_the_topics_is_asked_about_after_the_other_work():
    line = job_line_id("Kafka")
    assert slots({"a": 4, "b": 2, line: 1}, {"a": ["one"], None: ["app", "game"]}) == [
        ("a", "cv", "one"), ("b", "cv", "app"), ("a", "cv", "game"), ("a", "cv", "one"),
        ("a", "job", None), ("b", "job", None), (line, "job", None)]


def test_code_of_the_candidate_takes_part_of_the_own_work():
    found = slots({"a": 3, "b": 3}, {"a": ["one"], "b": ["two"]}, [finding("a"), finding("b", 2), finding("c", 3)])
    assert found == [("b", "cv", "two"), ("a", "cv", "one"), ("a", "code", None), ("a", "job", None),
                     ("b", "job", None), ("b", "job", None)]
    assert [source for _, source, _ in slots({"a": 1, "b": 1}, {}, [finding("b")])] == ["code", "job"]


def question(name):
    return Question(question_id=name, competency_id="x", source="generated", text=name)


def test_own_work_and_bank_questions_take_turns_and_situations_of_the_job_end_a_topic():
    sections = ordered_sections(["a", "b"], ["line"], {"a": [question("bank1"), question("bank2")]}, {
        "a": {"own": [question("own")], "job": [question("job")]}, "line": {"job": [question("line")]}}, 30)
    assert [(s.competency_id, [q.question_id for q in s.questions], s.time_budget_min) for s in sections] == [
        ("a", ["own", "bank1", "bank2", "job"], 24), ("line", ["line"], 6)]


# -- lines of the job description -----------------------------------------------------------------

@pytest.mark.parametrize("one, other, same", [
    ("Work with Kafka event streams", "- work with Kafka  event streams.", True),
    ("Kafka", "Work with Kafka event streams", True),
    ("Java", "JavaScript and React", False),
    ("C", "C++", False), ("C++", "Nắm vững C++, con trỏ", True), ("Node", "Node.js", False),
    ("Xử lý tồn kho", "Xử lý vượt tồn kho", False)])
def test_a_line_is_recognised_however_it_was_cut(one, other, same):
    assert same_line(one, other) is same and same_line(other, one) is same


def line(quote, importance="core", competency_id=None):
    return OtherRequirement(quote=quote, importance=importance, competency_id=competency_id)


def chosen(lines, count=9, *, jd_id="jd", memory=None, preferred_too=False):
    return [item.quote for item in choose_job_lines(
        lines, count, jd_id=jd_id, memory=memory, preferred_too=preferred_too).values()]


LINES = [line("Rust", "plus"), line("Kafka"), line("Teamwork", "none"), line("Tests", competency_id="a"), line("Vault")]


def test_the_main_work_of_the_job_is_asked_before_what_is_only_preferred():
    assert chosen(LINES) == ["Kafka", "Vault"] and chosen(LINES, 1) == ["Kafka"] and chosen(LINES, 0) == []
    assert chosen(LINES, preferred_too=True) == ["Kafka", "Vault", "Rust"]


def earlier(scores, weak=()):
    asked = [SimpleNamespace(competency_id=job_line_id(quote), quote=quote) for quote in scores]
    return SimpleNamespace(job_targets=[SimpleNamespace(jd_id="jd", requirements=asked)], weak_competencies=[
        job_line_id(quote) for quote in weak], sessions=[SimpleNamespace(scores={
            job_line_id(quote): score for quote, score in scores.items()})])


def test_the_next_interview_starts_with_weak_lines_and_goes_on_with_new_ones():
    assert chosen(LINES, memory=earlier({"Kafka": 4})) == ["Vault", "Rust", "Kafka"]
    assert chosen(LINES, memory=earlier({"Kafka": 4, "Vault": 1}, ["Vault"])) == ["Vault", "Rust", "Kafka"]
    # Another job has lines of its own.
    assert chosen(LINES, jd_id="other", memory=earlier({"Kafka": 4})) == ["Vault", "Kafka"]


def test_a_line_keeps_its_id_when_the_model_cuts_it_differently():
    memory = earlier({"Kafka": 2}, ["Kafka"])
    [key] = choose_job_lines([line("Run Kafka in production")], 1, jd_id="jd", memory=memory, preferred_too=False)
    assert key == job_line_id("Kafka") and is_job_line(key)


def test_graders_get_what_a_good_answer_to_a_written_question_says():
    state = make_state({"q-db-1": "Em chỉ index cột hay tìm."})
    state.answer_points = {"q-db-1": ["Ít index vì ghi nhiều"]}
    assert {q.question_id: q.expected_signals for q in grade_questions(state) if q.expected_signals} == state.answer_points


def test_the_draft_of_a_profile_takes_plain_quotes():
    fields = CompetencyProfileDraft.model_json_schema()["$defs"]
    assert set(fields["RequirementDraft"]["required"]) == {"competency_id", "weight", "quote"}
    assert set(fields["EvidenceDraft"]["required"]) == {"competency_id", "strength", "quote"}


def test_profiles_of_older_interviews_still_load():
    source = {"source_id": "doc", "version": "1", "chunk_id": "chunk", "quote": "text"}
    old = CompetencyProfile.model_validate({
        "role": "Backend", "target_level": "junior",
        "required_competencies": [{"competency_id": "api", "weight": 1, "source_ref": source}],
        "evidence_in_cv": [{"competency_id": "api", "source_ref": source}],
        "gaps_to_probe": ["api"], "red_flags": ["Clarify the dates."], "red_flag_refs": [[source]]})
    assert old.evidence_in_cv[0].strength == "weak"


def test_question_focus_uses_the_jd_requirement_and_cv_evidence():
    cv_ref = SourceRef(source_id="cv", version="1", chunk_id="c1", quote="Docker, Git, Azure DevOps")
    jd_ref = SourceRef(source_id="jd", version="1", chunk_id="j1", quote="Thành thạo Python và LangChain")
    profile = CompetencyProfile(
        role="DevOps Engineer", target_level="junior",
        required_competencies=[Requirement(competency_id="jd_knowledge", weight=1, source_ref=jd_ref)],
        evidence_in_cv=[ProfileEvidence(competency_id="jd_knowledge", source_ref=cv_ref)])
    framework = CompetencyFramework(version="1", competencies=[CompetencyDefinition(
        competency_id="jd_knowledge", level="junior", title="Kiến thức theo JD", description="d")])
    config = SessionConfig(role="DevOps Engineer", level="junior", cv_id="cv", jd_id="jd", consent_ref="c")
    focus = question_focus(profile, framework, config)["jd_knowledge"]
    assert "Thành thạo Python và LangChain" in focus and cv_ref.quote in focus and "DevOps Engineer" in focus
