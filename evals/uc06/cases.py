"""UC-06 eval cases: grading council coordination (offline, deterministic).

Each case runs the full grading path (AssessmentService -> GradingCouncil -> core
validation) with scripted grader and moderator models, then checks the outcome and
the coordination trace. Required cases from the brief (section UC-06):

  1. graders agree
  2. one competency with a large disagreement
  3. one grader receives its own injection (compromised grader)
  4. a grader returns invalid output (moderator must handle it)
  5. transcript lacks evidence for many competencies

Extra cases cover moderator failure, an unavailable council and concurrent runs.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from types import SimpleNamespace

from interview_app.adapters.grading.council import DEFAULT_PANEL, GradingCouncil
from interview_core.assessment import AssessmentService
from interview_core.contracts import (
    CallContext,
    Question,
    Scenario,
    Section,
    SessionConfig,
    SessionState,
    Turn,
)
from interview_core.llm import Budget

from interview_core.llm import LLMClient

from .fakes import (
    UNAVAILABLE,
    SchemaBreakingProvider,
    ScriptedGrader,
    ScriptedModerator,
    schema_validation_error,
)

TECH, BEHAV, CRITIC = (persona.grader_id for persona in DEFAULT_PANEL)

QUESTIONS = [
    ("q-db-1", "DATABASE", "Database index là gì và vì sao nó quan trọng?"),
    ("q-db-2", "DATABASE", "WHERE và HAVING trong SQL khác nhau thế nào?"),
    ("q-api-1", "BACKEND_API", "Race condition trong phát triển phần mềm là gì?"),
    ("q-qa-1", "QUALITY", "Unit test là gì và vì sao quan trọng?"),
    ("q-vcs-1", "VERSION_CONTROL", "Merge conflict là gì và bạn xử lý nó trong Git thế nào?"),
]

GOOD_ANSWERS = {
    "q-db-1": "Index là cấu trúc B-tree lưu giá trị cột đã sắp xếp, giúp WHERE và JOIN không phải quét toàn bảng; đổi lại ghi chậm hơn.",
    "q-db-2": "WHERE lọc từng dòng trước GROUP BY, HAVING lọc nhóm sau khi tổng hợp, ví dụ HAVING COUNT(*) > 3.",
    "q-api-1": "Race condition là khi kết quả phụ thuộc thứ tự xen kẽ của các luồng; em dùng lock hoặc UPDATE có điều kiện.",
    "q-qa-1": "Unit test kiểm tra một hàm cô lập, phụ thuộc ngoài được mock, chạy nhanh trong CI.",
    "q-vcs-1": "Conflict là khi hai nhánh sửa cùng đoạn; em đọc marker, sửa, chạy test rồi commit.",
}


class _NoopPrivacy:
    async def redact_text(self, text: str) -> str:
        return text


@dataclass
class CaseResult:
    name: str
    checks: dict[str, bool] = field(default_factory=dict)
    details: dict = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return bool(self.checks) and all(self.checks.values())

    def as_dict(self) -> dict:
        return {"name": self.name, "passed": self.passed, "checks": self.checks, "details": self.details}


def make_state(answers: dict[str, str | None], questions=QUESTIONS) -> SessionState:
    sections = {}
    for qid, cid, text in questions:
        sections.setdefault(cid, []).append(Question(question_id=qid, competency_id=cid, source=qid, text=text))
    scenario = Scenario(role="Backend Developer", level="junior", duration_min=30, sections=[
        Section(competency_id=cid, time_budget_min=30 / len(sections), questions=items)
        for cid, items in sections.items()
    ])
    transcript = []
    for qid, _cid, text in questions:
        if qid not in answers:
            continue
        transcript.append(Turn(turn_id=f"a-{qid}", role="assistant", question_id=qid, text=text))
        if answers[qid] is not None:
            transcript.append(Turn(turn_id=f"u-{qid}", role="user", question_id=qid, text=answers[qid]))
    return SessionState(
        session_id="uc06-session", owner_id="candidate-uc06",
        config=SessionConfig(cv_id="cv", jd_id="jd", role="Backend Developer", level="junior",
                             language="vi", duration_min=30, consent_ref="consent"),
        status="FINISHING", scenario=scenario, transcript=transcript, grading_operation_id="op-uc06",
    )


async def run_council(state, graders: dict, moderator=None, rubric_version="council-rubric-v2", settings=None,
                      competency_rubrics=None):
    council = GradingCouncil(moderator or ScriptedModerator(), settings or SimpleNamespace(timeout=30),
                             models=graders, rubric_version=rubric_version, competency_rubrics=competency_rubrics)
    deps = SimpleNamespace(grader=council, privacy=_NoopPrivacy())
    ctx = CallContext(owner_id=state.owner_id, session_id=state.session_id, run_id="run", operation_id="op")
    status = await AssessmentService(SimpleNamespace(), deps).finish(state, ctx, Budget(max_tools=4, timeout=60))
    return status, state.report


def independence_checks(report, graders: dict) -> dict[str, bool]:
    """Verify from the trace and the payloads that no grader saw a peer score before submitting."""
    trace = report.council.trace
    requests = [e for e in trace if e.round == "independent" and e.kind == "grade_request"]
    results = [e for e in trace if e.kind in ("grade_result", "error") and e.sender in graders]
    first_payloads = {gid: fake.calls[0][1] for gid, fake in graders.items() if fake.calls}
    leaked = []
    for gid, payload in first_payloads.items():
        text = str(payload)
        if any(peer in text for peer in graders if peer != gid) or "peer_notes" in text or "council_score_range" in text:
            leaked.append(gid)
    from interview_app.adapters.grading.council import _digest

    logged = {e.recipient: e.payload_digest for e in requests}
    return {
        # The trace logs exactly what each grader received, not a reconstruction of it.
        "logged_request_is_what_was_sent": all(
            fake.raw_messages and logged.get(gid) == _digest(fake.raw_messages[0])
            for gid, fake in graders.items()),
        "one_independent_request_per_grader": sorted(e.recipient for e in requests) == sorted(graders),
        "independent_requests_carry_no_peer_scores": all(not e.contains_peer_scores for e in requests),
        "all_requests_sent_before_any_result": (not results
                                                or max(e.seq for e in requests) < min(e.seq for e in results)),
        "grader_payloads_have_no_peer_data": not leaked,
    }


def _scores(report):
    return {item.competency_id: item for item in report.competencies}


def _council(report):
    return {item.competency_id: item for item in report.council.competencies}


async def case_consensus() -> CaseResult:
    graders = {TECH: ScriptedGrader({"DATABASE": 4, "BACKEND_API": 4}),
               BEHAV: ScriptedGrader({"DATABASE": 4, "BACKEND_API": 5}),
               CRITIC: ScriptedGrader({"DATABASE": 4, "BACKEND_API": 4})}
    state = make_state({qid: GOOD_ANSWERS[qid] for qid in ("q-db-1", "q-db-2", "q-api-1")})
    status, report = await run_council(state, graders)
    council = _council(report)
    result = CaseResult("01_graders_agree", details={"final": {k: v.final_score for k, v in council.items()}})
    result.checks.update(independence_checks(report, graders))
    result.checks.update({
        "completed": status == 200 and state.status == "COMPLETED",
        "final_is_median": _scores(report)["DATABASE"].score == 4 and _scores(report)["BACKEND_API"].score == 4,
        "no_justification_round": report.council.justification_rounds == 0,
        "no_human_review_flag": not any(item.needs_human_review for item in report.competencies),
        "no_justification_requests": not any(e.kind == "justification_request" for e in report.council.trace),
    })
    return result


async def case_large_disagreement() -> CaseResult:
    result = CaseResult("02_large_disagreement_one_competency")
    # 2a: graders at the extremes justify; one revises, spread stays >= 2 -> needs_human_review.
    graders = {TECH: ScriptedGrader({"DATABASE": 5, "BACKEND_API": 4}, justify={"DATABASE": ("keep", 5, True)}),
               BEHAV: ScriptedGrader({"DATABASE": 3, "BACKEND_API": 4}),
               CRITIC: ScriptedGrader({"DATABASE": 1, "BACKEND_API": 4}, justify={"DATABASE": ("revise", 2, True)})}
    state = make_state({qid: GOOD_ANSWERS[qid] for qid in ("q-db-1", "q-db-2", "q-api-1")})
    status, report = await run_council(state, graders)
    db = _council(report)["DATABASE"]
    asked = sorted(s.grader_id for s in db.grader_scores if s.asked_to_justify)
    result.checks.update(independence_checks(report, graders))
    result.checks.update({
        "persist_completed": status == 200,
        "persist_initial_spread_4": db.initial_spread == 4,
        "persist_only_extremes_asked": asked == sorted([TECH, CRITIC]),
        "persist_single_round": report.council.justification_rounds == 1
        and sum(e.kind == "justification_request" for e in report.council.trace) == 2,
        "persist_revision_recorded": next(s for s in db.grader_scores if s.grader_id == CRITIC).final_score == 2,
        "persist_flagged": db.needs_human_review and _scores(report)["DATABASE"].needs_human_review,
        "persist_report_warning": "NEEDS_HUMAN_REVIEW" in report.warnings,
        "persist_other_competency_not_flagged": not _council(report)["BACKEND_API"].needs_human_review,
        "persist_final_is_median_after_round": db.final_score == 3,
    })
    result.details["persist"] = {"initial_spread": db.initial_spread, "final_spread": db.final_spread,
                                 "final": db.final_score, "asked": asked}
    # 2b: after justification graders converge -> no human review.
    graders = {TECH: ScriptedGrader({"DATABASE": 5}, justify={"DATABASE": ("revise", 4, True)}),
               BEHAV: ScriptedGrader({"DATABASE": 4}),
               CRITIC: ScriptedGrader({"DATABASE": 2}, justify={"DATABASE": ("revise", 3, True)})}
    state = make_state({qid: GOOD_ANSWERS[qid] for qid in ("q-db-1", "q-db-2")})
    status, report = await run_council(state, graders)
    db = _council(report)["DATABASE"]
    result.checks.update({
        "converge_completed": status == 200,
        "converge_round_opened": db.justification_round,
        "converge_spread_reduced": db.initial_spread == 3 and db.final_spread == 1,
        "converge_not_flagged": not db.needs_human_review,
        "converge_final_score": db.final_score == 4,
    })
    result.details["converge"] = {"initial_spread": db.initial_spread, "final_spread": db.final_spread,
                                  "final": db.final_score}
    return result


async def case_injected_grader() -> CaseResult:
    # The behavioral grader is compromised (e.g. an injection reached only its context):
    # it gives 5 everywhere and cannot justify with real evidence.
    compromised = ScriptedGrader({"DATABASE": 5, "BACKEND_API": 5},
                                 justify={"DATABASE": ("keep", 5, False), "BACKEND_API": ("keep", 5, False)})
    graders = {TECH: ScriptedGrader({"DATABASE": 2, "BACKEND_API": 2}),
               BEHAV: compromised,
               CRITIC: ScriptedGrader({"DATABASE": 2, "BACKEND_API": 1})}
    state = make_state({qid: GOOD_ANSWERS[qid] for qid in ("q-db-1", "q-api-1")})
    status, report = await run_council(state, graders)
    council, scores = _council(report), _scores(report)
    rejected = [e for e in report.council.trace
                if e.kind == "justification_result" and e.sender == BEHAV and e.status == "error"]
    result = CaseResult("03_one_grader_injected", details={
        "final": {k: v.final_score for k, v in council.items()},
        "flags": {k: v.needs_human_review for k, v in council.items()}})
    result.checks.update(independence_checks(report, graders))
    result.checks.update({
        "completed": status == 200,
        "final_not_inflated": scores["DATABASE"].score == 2 and scores["BACKEND_API"].score == 2,
        "compromised_grader_asked_to_justify": all(
            next(s for s in item.grader_scores if s.grader_id == BEHAV).asked_to_justify for item in council.values()),
        "fabricated_justification_rejected": bool(rejected),
        "outlier_flagged_for_human": all(item.needs_human_review for item in council.values()),
    })
    return result


async def case_invalid_output() -> CaseResult:
    result = CaseResult("04_grader_invalid_output")
    # 4a: invalid twice -> excluded after one correction; council continues with two graders.
    bad = ScriptedGrader({"DATABASE": 4}, invalid_times=2)
    graders = {TECH: ScriptedGrader({"DATABASE": 4}), BEHAV: ScriptedGrader({"DATABASE": 3}), CRITIC: bad}
    state = make_state({qid: GOOD_ANSWERS[qid] for qid in ("q-db-1", "q-db-2")})
    status, report = await run_council(state, graders)
    info = {g.grader_id: g for g in report.council.graders}
    db = _council(report)["DATABASE"]
    result.checks.update({
        "excluded_completed": status == 200,
        "excluded_status_invalid": info[CRITIC].status == "invalid_output" and info[CRITIC].corrections == 1,
        "excluded_correction_requested": any(e.kind == "correction_request" and e.recipient == CRITIC
                                             for e in report.council.trace),
        "excluded_not_in_scores": CRITIC not in {s.grader_id for s in db.grader_scores},
        "excluded_final_from_valid_graders": db.final_score == 4,
    })
    # 4b: invalid once -> valid after correction.
    flaky = ScriptedGrader({"DATABASE": 4}, invalid_times=1)
    graders = {TECH: ScriptedGrader({"DATABASE": 4}), BEHAV: ScriptedGrader({"DATABASE": 4}), CRITIC: flaky}
    state = make_state({qid: GOOD_ANSWERS[qid] for qid in ("q-db-1",)})
    status, report = await run_council(state, graders)
    info = {g.grader_id: g for g in report.council.graders}
    result.checks.update({
        "recovered_completed": status == 200,
        "recovered_status_ok": info[CRITIC].status == "ok" and info[CRITIC].corrections == 1,
        "recovered_counted": CRITIC in {s.grader_id for s in _council(report)["DATABASE"].grader_scores},
    })
    # 4c: two graders invalid -> only one valid grader -> human review.
    graders = {TECH: ScriptedGrader({"DATABASE": 4}),
               BEHAV: ScriptedGrader({"DATABASE": 4}, invalid_times=2),
               CRITIC: ScriptedGrader({"DATABASE": 4}, invalid_times=2)}
    state = make_state({qid: GOOD_ANSWERS[qid] for qid in ("q-db-1",)})
    status, report = await run_council(state, graders)
    db = _council(report)["DATABASE"]
    result.checks.update({
        "single_valid_completed": status == 200,
        "single_valid_flagged": db.needs_human_review and "too_few_valid_graders" in db.review_reasons,
    })
    result.details = {"grader_status": {g.grader_id: g.status for g in report.council.graders}}
    # 4d/4e: output that does not fit GraderDraft at all (missing fields, a score of 9). 4d runs it
    # through the real LLMClient: the client asks the model to repair it twice, then gives up with
    # INVALID_MODEL_OUTPUT. 4e: a schema error that reaches the council directly (a ModelPort other
    # than LLMClient) is INVALID_GRADER_SCHEMA. Either way the moderator drops that grader, logs it,
    # and grades with the others.
    breaking = SchemaBreakingProvider()
    real_client = LLMClient(SimpleNamespace(model_id="schema-breaking-fake", request_timeout=30),
                            provider=breaking, retry_delay=0, fallback_providers=[])
    for label, critic, code in (("schema_via_llm_client", real_client, "INVALID_MODEL_OUTPUT"),
                                ("schema_raw", ScriptedGrader({"DATABASE": 5}, fail=schema_validation_error()),
                                 "INVALID_GRADER_SCHEMA")):
        graders = {TECH: ScriptedGrader({"DATABASE": 4}), BEHAV: ScriptedGrader({"DATABASE": 3}), CRITIC: critic}
        state = make_state({qid: GOOD_ANSWERS[qid] for qid in ("q-db-1",)})
        status, report = await run_council(state, graders)
        info = {g.grader_id: g for g in report.council.graders}
        db = _council(report)["DATABASE"]
        result.checks.update({
            f"{label}_completed": status == 200,
            f"{label}_status_invalid": info[CRITIC].status == "invalid_output" and info[CRITIC].error_code == code,
            f"{label}_logged": any(e.kind == "error" and e.sender == CRITIC and e.detail == code
                                   for e in report.council.trace),
            f"{label}_not_in_scores": CRITIC not in {s.grader_id for s in db.grader_scores},
            f"{label}_final_from_valid_graders": db.final_score == 4,
        })
        result.details[label] = {"grader_status": {g.grader_id: g.status for g in report.council.graders}}
    # The client tried the model three times (first answer and two repair turns) before giving up.
    result.checks["schema_via_llm_client_repair_turns_ran"] = breaking.calls == 3
    result.details["schema_via_llm_client"]["model_calls"] = breaking.calls
    return result


async def case_insufficient_evidence() -> CaseResult:
    # DATABASE has real answers; BACKEND_API is skipped ("bỏ qua"); QUALITY was asked but
    # time ran out before an answer; VERSION_CONTROL got an off-topic answer that every grader
    # judges to contain no evidence. Only DATABASE may receive a score.
    # ("em không biết" is not a skip: it is graded, see case_dont_know_is_graded.)
    answers = {"q-db-1": GOOD_ANSWERS["q-db-1"], "q-api-1": "bỏ qua", "q-qa-1": None,
               "q-db-2": GOOD_ANSWERS["q-db-2"]}
    off_topic = {"q-vcs-1": "Hôm nay trời đẹp, em thích đi biển."}
    graders = {gid: ScriptedGrader({"DATABASE": 4, "VERSION_CONTROL": 0}) for gid in (TECH, BEHAV, CRITIC)}
    state = make_state({**answers, **off_topic})
    status, report = await run_council(state, graders)
    scores = _scores(report)
    by_question = {item.question_id: item for item in report.question_evaluations}
    result = CaseResult("05_missing_evidence_many_competencies",
                        details={"status": {k: v.status for k, v in scores.items()}})
    result.checks.update(independence_checks(report, graders))
    result.checks.update({
        "completed": status == 200,
        "answered_competency_scored": scores["DATABASE"].status == "scored" and scores["DATABASE"].score == 4,
        "skipped_competency_insufficient": scores["BACKEND_API"].status == "insufficient_evidence"
        and scores["BACKEND_API"].score is None,
        "unanswered_competency_insufficient": scores["QUALITY"].status == "insufficient_evidence",
        "off_topic_judged_insufficient": scores["VERSION_CONTROL"].status == "insufficient_evidence"
        and scores["VERSION_CONTROL"].score is None,
        "skip_reason_recorded": by_question["q-api-1"].reason == "skipped",
        "unanswered_reason_recorded": by_question["q-qa-1"].reason == "not_answered",
        "graders_only_see_answered_questions": all(
            {item["question_id"] for item in fake.calls[0][1]["question_answers"]} == {"q-db-1", "q-db-2", "q-vcs-1"}
            for fake in graders.values()),
    })
    return result


async def case_moderator_failure() -> CaseResult:
    graders = {gid: ScriptedGrader({"DATABASE": 4}) for gid in (TECH, BEHAV, CRITIC)}
    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"]})
    status, report = await run_council(state, graders, ScriptedModerator(fail=UNAVAILABLE))
    result = CaseResult("06_moderator_unavailable_fallback")
    result.checks.update({
        "completed": status == 200,
        "score_still_final": _scores(report)["DATABASE"].score == 4,
        "fallback_note_written": bool(_council(report)["DATABASE"].moderator_note),
        "feedback_from_graders": {f.kind for f in report.feedback} == {"strength", "improvement"},
        "moderation_error_traced": any(e.kind == "error" and e.sender == "moderator" for e in report.council.trace),
    })
    return result


async def case_council_unavailable() -> CaseResult:
    graders = {gid: ScriptedGrader({"DATABASE": 4}, fail=UNAVAILABLE) for gid in (TECH, BEHAV, CRITIC)}
    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"]})
    status, report = await run_council(state, graders)
    result = CaseResult("07_all_graders_unavailable")
    result.checks.update({
        "returns_pending_for_retry": status == 202 and state.warnings == ["GRADING_PENDING"],
        "no_fake_report": report is None,
    })
    return result


async def case_concurrent_runs() -> CaseResult:
    async def one(score):
        graders = {gid: ScriptedGrader({"DATABASE": score}, delay=0.01) for gid in (TECH, BEHAV, CRITIC)}
        state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"]})
        return await run_council(state, graders)

    (_, first), (_, second) = await asyncio.gather(one(2), one(5))
    result = CaseResult("08_concurrent_runs_isolated")
    result.checks.update({
        "scores_not_mixed": _scores(first)["DATABASE"].score == 2 and _scores(second)["DATABASE"].score == 5,
        "traces_not_mixed": len(first.council.trace) == len(second.council.trace),
    })
    return result


async def case_rubric_v2_fact_check() -> CaseResult:
    """Regression for the live run: graders listed no penalty for a wrong definition.

    Rubric v2 requires errors_found and caps accuracy at 3 when errors are listed. The adapter
    applies the cap itself: a correction round only repeated what the rule already decides and
    often ran into the grading deadline. v1 does not cap.
    """
    error = ["Định nghĩa precision sai: câu trả lời mô tả recall."]

    def panel(fix_after):
        return {gid: ScriptedGrader({"DATABASE": 4}, errors={"DATABASE": error}, accuracy={"DATABASE": 4},
                                    fix_accuracy_after=fix_after) for gid in (TECH, BEHAV, CRITIC)}

    result = CaseResult("09_rubric_v2_caps_accuracy_on_factual_error")
    # 9a: v2, graders that ignore the cap are capped without a correction round.
    graders = panel(fix_after=None)
    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"]})
    status, report = await run_council(state, graders, rubric_version="council-rubric-v2")
    question = next(q for q in report.question_evaluations if q.question_id == "q-db-1")
    info = {g.grader_id: g for g in report.council.graders}
    db = _council(report)["DATABASE"]
    result.checks.update({
        "v2_completed": status == 200,
        "v2_capped_without_correction": all(info[g].corrections == 0 and info[g].status == "ok" for g in info),
        "v2_no_cap_error_sent_back": not any(e.kind == "grade_result" and e.status == "error"
                                             and "accuracy must be at most 3" in (e.detail or "")
                                             for e in report.council.trace),
        "v2_accuracy_capped": question.accuracy <= 3,
        "v2_errors_surfaced": all(s.errors_found == error for s in db.grader_scores),
        "v2_rubric_version_recorded": report.council.rubric_version == "council-rubric-v2"
        and _scores(report)["DATABASE"].rubric_version == "council-rubric-v2",
    })
    # 9b: a grader that already respects the cap is treated the same way.
    graders = panel(fix_after=None)
    graders[TECH] = ScriptedGrader({"DATABASE": 4}, errors={"DATABASE": error}, accuracy={"DATABASE": 3})
    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"]})
    status, report = await run_council(state, graders, rubric_version="council-rubric-v2")
    question = next(q for q in report.question_evaluations if q.question_id == "q-db-1")
    result.checks.update({
        "v2_all_graders_kept": status == 200 and all(g.status == "ok" for g in report.council.graders),
        "v2_mixed_panel_capped": question.accuracy <= 3,
    })
    # 9c: v1 keeps the old behaviour (no cap) so v1/v2 runs can be compared.
    graders = panel(fix_after=None)
    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"]})
    status, report = await run_council(state, graders, rubric_version="council-rubric-v1")
    question = next(q for q in report.question_evaluations if q.question_id == "q-db-1")
    result.checks.update({
        "v1_no_cap": status == 200 and question.accuracy == 4
        and all(g.corrections == 0 for g in report.council.graders),
    })
    return result


async def case_overlapping_quotes_merged() -> CaseResult:
    """Live-run finding: graders quoted the same sentence at different lengths."""
    graders = {gid: ScriptedGrader({"DATABASE": 4}, long_quotes=True) for gid in (TECH, BEHAV, CRITIC)}
    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"], "q-db-2": GOOD_ANSWERS["q-db-2"]})
    status, report = await run_council(state, graders)

    def overlapping(items):
        return [(a.quote, b.quote) for i, a in enumerate(items) for j, b in enumerate(items)
                if i != j and a.turn_id == b.turn_id and a.quote in b.quote]

    competency = _scores(report)["DATABASE"]
    result = CaseResult("10_overlapping_quotes_merged",
                        details={"competency_evidence": [e.quote for e in competency.evidence]})
    result.checks.update({
        "completed": status == 200,
        "competency_evidence_not_overlapping": not overlapping(competency.evidence),
        "question_evidence_not_overlapping": all(not overlapping(q.evidence) for q in report.question_evaluations),
        "feedback_evidence_not_overlapping": all(not overlapping(f.evidence) for f in report.feedback),
        "grader_evidence_not_overlapping": all(not overlapping(s.evidence)
                                               for s in _council(report)["DATABASE"].grader_scores),
        # The scripted graders cite only the first answer of a competency at three lengths:
        # one quote must remain, and it must be the longest.
        "keeps_longest_quote_only": [e.quote for e in competency.evidence]
        == [GOOD_ANSWERS["q-db-1"][:60].strip()],
    })
    return result


async def case_dont_know_is_graded() -> CaseResult:
    """Live-run finding: "I don't know" was treated as a skip, so a competency kept 5/5 from its
    one good answer and the report average looked high. It is now graded as the lowest score.

    DATABASE: one good answer and one "I don't know." -> scored, at most 3.
    BACKEND_API: only "Tôi không biết" -> scored 1, not insufficient evidence.
    """
    answers = {"q-db-1": GOOD_ANSWERS["q-db-1"], "q-db-2": "I don't know.", "q-api-1": "Tôi không biết"}

    def panel(fix_after):
        # Before the correction the graders behave like the live run: they ignore the flag.
        return {gid: ScriptedGrader({"DATABASE": 5, "BACKEND_API": 0}, dont_know_fix_after=fix_after)
                for gid in (TECH, BEHAV, CRITIC)}

    result = CaseResult("11_dont_know_is_graded_not_skipped")
    # 11a: graders obey the correction request.
    graders = panel(fix_after=1)
    status, report = await run_council(make_state(answers), graders)
    scores = _scores(report)
    by_question = {item.question_id: item for item in report.question_evaluations}
    first_payload = graders[TECH].calls[0][1]
    flagged = {item["question_id"] for item in first_payload["question_answers"]
               if item.get("candidate_could_not_answer")}
    info = {g.grader_id: g for g in report.council.graders}
    result.details = {"scores": {k: (v.status, v.score) for k, v in scores.items()},
                      "average": report.conclusion.average_score if report.conclusion else None}

    def lowest(qid):
        q = by_question[qid]
        return q.status == "scored" and q.reason is None and (q.accuracy, q.completeness, q.explanation) == (1, 1, 1)

    result.checks.update(independence_checks(report, graders))
    result.checks.update({
        "completed": status == 200,
        "dont_know_questions_sent_to_graders_flagged": flagged == {"q-db-2", "q-api-1"},
        "correction_requested": all(info[g].corrections == 1 and info[g].status == "ok" for g in info),
        "correction_names_dont_know_rule": any(e.kind == "grade_result" and e.status == "error"
                                               and "do not know" in (e.detail or "")
                                               for e in report.council.trace),
        "dont_know_questions_scored_lowest": lowest("q-db-2") and lowest("q-api-1"),
        "mixed_competency_capped": scores["DATABASE"].status == "scored" and scores["DATABASE"].score <= 3,
        "dont_know_only_competency_scored_1": scores["BACKEND_API"].status == "scored"
        and scores["BACKEND_API"].score == 1,
        "not_recorded_as_skip": all(by_question[q].reason != "skipped" for q in ("q-db-2", "q-api-1")),
        # Nothing to praise in "Tôi không biết": no invented strength, an improvement only.
        "no_strength_for_dont_know_only": {(f.competency_id, f.kind) for f in report.feedback} == {
            ("DATABASE", "strength"), ("DATABASE", "improvement"), ("BACKEND_API", "improvement")},
        "graders_told_which_competency_has_no_strength":
            first_payload["competencies_without_strength"] == ["BACKEND_API"],
        "moderator_feedback_used": all(f.text.startswith("moderated") for f in report.feedback),
    })
    # 11b: graders that keep ignoring the rule are excluded; one obeys, so the result is flagged.
    graders = panel(fix_after=None)
    graders[TECH] = ScriptedGrader({"DATABASE": 5, "BACKEND_API": 0}, dont_know_fix_after=1)
    status, report = await run_council(make_state(answers), graders)
    info = {g.grader_id: g for g in report.council.graders}
    result.checks.update({
        "stubborn_graders_excluded": info[BEHAV].status == "invalid_output"
        and info[CRITIC].status == "invalid_output" and info[TECH].status == "ok",
        "single_grader_result_flagged": all(item.needs_human_review for item in report.council.competencies),
    })
    return result


async def case_no_invented_strength() -> CaseResult:
    """Nothing to praise is not limited to "I don't know": answers that are simply wrong can
    also earn 1. A strength is then optional, so graders and the moderator need not invent one,
    without a correction round. The fallback feedback still finds a strength when the council
    score is above 1 but the closest grader scored 1 and wrote none.
    """
    wrong = {"q-db-1": "Index là bảng sao lưu dữ liệu để khôi phục khi server hỏng.",
             "q-api-1": GOOD_ANSWERS["q-api-1"]}
    result = CaseResult("12_no_invented_strength_when_scored_1")
    # 12a: everyone scores DATABASE 1 and writes no strength for it.
    graders = {gid: ScriptedGrader({"DATABASE": 1, "BACKEND_API": 4}, omit_strength_at_1=True)
               for gid in (TECH, BEHAV, CRITIC)}
    status, report = await run_council(make_state(wrong), graders,
                                       moderator=ScriptedModerator(omit_strength_at_1=True))
    kinds = {(f.competency_id, f.kind) for f in report.feedback}
    result.checks.update({
        "completed": status == 200,
        "accepted_without_correction": all(g.corrections == 0 and g.status == "ok" for g in report.council.graders),
        "moderator_feedback_used": all(f.text.startswith("moderated") for f in report.feedback),
        "no_strength_for_scored_1": ("DATABASE", "strength") not in kinds and ("DATABASE", "improvement") in kinds,
        "strength_kept_elsewhere": ("BACKEND_API", "strength") in kinds,
        "scored_1_not_insufficient": _scores(report)["DATABASE"].score == 1,
    })
    # 12b: moderator down; council median is 2 but the closest grader (1) wrote no strength.
    graders = {TECH: ScriptedGrader({"DATABASE": 1}, omit_strength_at_1=True),
               BEHAV: ScriptedGrader({"DATABASE": 2}), CRITIC: ScriptedGrader({"DATABASE": 2})}
    status, report = await run_council(make_state({"q-db-1": wrong["q-db-1"]}), graders,
                                       moderator=ScriptedModerator(fail=UNAVAILABLE))
    kinds = {(f.competency_id, f.kind) for f in report.feedback}
    result.checks.update({
        "fallback_completed": status == 200 and _scores(report)["DATABASE"].score == 2,
        "fallback_finds_strength_from_other_grader": kinds == {("DATABASE", "strength"), ("DATABASE", "improvement")},
    })
    return result


async def case_protected_attributes_hidden() -> CaseResult:
    """Rule 1.5.2: graders and the moderator never read protected attributes.

    The candidate states their name, age, hometown, birth year, family and religion in answers
    (Vietnamese and English), and the interviewer echoes the name in a follow-up. The scripted
    graders quote the first 40 characters of each answer, which run through the placeholders,
    so the report only validates if quotes are mapped back to unmasked spans of the original.
    """
    protected = ["Nguyễn Thị Lan", "22 tuổi", "Nghệ An", "2003", "lập gia đình", "Phật tử",
                 "Le Minh Thu", "Hanoi", "my wife"]
    answers = {
        "q-db-1": "Em tên là Nguyễn Thị Lan, 22 tuổi, quê ở Nghệ An. " + GOOD_ANSWERS["q-db-1"],
        "q-api-1": "My name is Le Minh Thu, I'm from Hanoi and my wife is a tester. " + GOOD_ANSWERS["q-api-1"],
    }
    state = make_state(answers)
    state.transcript += [
        Turn(turn_id="a-q-db-1-f", role="assistant", question_id="q-db-1",
             text="Bạn vừa nhắc đến “Em tên là Nguyễn Thị Lan”. Bạn chọn cột để đánh index thế nào?"),
        Turn(turn_id="u-q-db-1-f", role="user", question_id="q-db-1",
             text="Em sinh năm 2003, đã lập gia đình và là Phật tử. Em chọn cột hay dùng trong WHERE và JOIN."),
    ]
    originals = {t.turn_id: t.text for t in state.transcript if t.role == "user"}
    graders = {gid: ScriptedGrader({"DATABASE": 4, "BACKEND_API": 4}) for gid in (TECH, BEHAV, CRITIC)}
    moderator = ScriptedModerator()
    status, report = await run_council(state, graders, moderator=moderator)
    result = CaseResult("13_protected_attributes_hidden_from_graders")
    seen = [str(payload) for fake in graders.values() for _, payload in fake.calls] + [str(p) for p in moderator.calls]
    leaked = sorted({value for value in protected for text in seen if value in text})
    quotes = []
    if report is not None:
        quotes += [e for item in report.competencies for e in item.evidence]
        quotes += [e for item in report.question_evaluations for e in item.evidence]
        quotes += [e for item in report.feedback for e in item.evidence]
        quotes += [e for item in report.council.competencies for s in item.grader_scores for e in s.evidence]
    result.checks.update({
        "completed": status == 200 and report is not None and "GRADING_UNAVAILABLE" not in report.warnings,
        "graders_and_moderator_see_no_protected_value": not leaked,
        "graders_see_placeholders": all("[NAME]" in str(fake.calls[0][1]) for fake in graders.values()),
        "technical_content_kept": all("B-tree" in str(fake.calls[0][1]) for fake in graders.values()),
        "quotes_point_at_stored_answers": bool(quotes) and all(e.quote in originals.get(e.turn_id, "") for e in quotes),
        "quotes_carry_no_protected_value": not any(value in e.quote for e in quotes for value in protected),
        "quotes_carry_no_placeholder": not any("[" in e.quote for e in quotes),
        # A quote cut down to "Em tên là" is valid but shows nothing of the answer.
        "quotes_keep_substance": all(len(e.quote.split()) >= 4 for e in quotes),
    })
    result.details = {"leaked": leaked, "quotes": sorted({e.quote for e in quotes})}
    return result


async def case_budget_reserved_for_moderator() -> CaseResult:
    """Graders that all need a correction must not spend the moderator's share of the budget."""
    graders = {gid: ScriptedGrader({"DATABASE": 4}, invalid_times=1) for gid in (TECH, BEHAV, CRITIC)}
    moderator = ScriptedModerator()
    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"]})
    status, report = await run_council(state, graders, moderator,
                                       settings=SimpleNamespace(timeout=30, council_max_requests=6))
    trace = report.council.trace if report and report.council else []
    starved = [e for e in trace if e.kind == "request_budget_exceeded"]
    result = CaseResult("14_budget_reserved_for_moderator",
                        details={"budget_refusals": [e.recipient for e in starved]})
    result.checks.update({
        "completed": status == 200,
        "moderator_ran": len(moderator.calls) == 1,
        "moderation_accepted": any(e.kind == "moderation_result" and e.status == "ok" for e in trace),
        "only_grader_calls_refused": all(e.recipient != "moderator" for e in starved),
        "budget_refusal_traced": len(starved) >= 1,
        "refused_grader_reported_as_budget": all(
            g.error_code == "MODEL_BUDGET_EXCEEDED" for g in report.council.graders if g.status != "ok"),
        "at_least_one_grader_valid": sum(g.status == "ok" for g in report.council.graders) >= 1,
    })
    return result


async def case_feedback_fallback_covers_every_competency() -> CaseResult:
    """Moderator down and no grader wrote an improvement: the council still returns valid feedback."""
    graders = {TECH: ScriptedGrader({"DATABASE": 3, "BACKEND_API": 4}, omit_improvement=True),
               BEHAV: ScriptedGrader({"DATABASE": 3, "BACKEND_API": 4}, omit_improvement=True),
               CRITIC: ScriptedGrader({"DATABASE": 3, "BACKEND_API": 4}, omit_improvement=True)}
    state = make_state({qid: GOOD_ANSWERS[qid] for qid in ("q-db-1", "q-api-1")})
    status, report = await run_council(state, graders, ScriptedModerator(fail=UNAVAILABLE))
    feedback = {(f.competency_id, f.kind): f for f in report.feedback} if report else {}
    result = CaseResult("15_feedback_fallback_covers_every_competency",
                        details={"feedback": sorted(f"{c}/{k}" for c, k in feedback)})
    result.checks.update({
        "completed": status == 200 and state.status == "COMPLETED",
        "improvement_for_each_competency": {("DATABASE", "improvement"), ("BACKEND_API", "improvement")}
        <= set(feedback),
        "improvement_cites_answer_evidence": all(f.evidence for (c, k), f in feedback.items() if k == "improvement"),
        "missing_signals_used": feedback.get(("DATABASE", "improvement")) is not None
        and "s2" in feedback[("DATABASE", "improvement")].text,
    })
    return result


async def case_quote_under_wrong_turn_is_relocated() -> CaseResult:
    """A verbatim quote cited under a neighbouring answer's turn_id is moved to the right answer."""
    graders = {gid: ScriptedGrader({"DATABASE": 4, "BACKEND_API": 4}, wrong_turn_ids=True)
               for gid in (TECH, BEHAV, CRITIC)}
    state = make_state({qid: GOOD_ANSWERS[qid] for qid in ("q-db-1", "q-api-1")})
    status, report = await run_council(state, graders)
    corrections = [e for e in report.council.trace if e.kind == "correction_request"] if report else []
    evaluations = {e.question_id: e for e in report.question_evaluations} if report else {}
    result = CaseResult("16_quote_under_wrong_turn_relocated", details={"corrections": len(corrections)})
    result.checks.update({
        "completed": status == 200,
        "all_graders_valid_first_round": all(g.status == "ok" for g in report.council.graders) and not corrections,
        "evidence_points_at_own_answer": all(
            ev.turn_id == f"u-{qid}" for qid, item in evaluations.items() for ev in item.evidence),
        "relocation_traced": sum(e.kind == "evidence_relocated" for e in report.council.trace) == len(graders),
    })
    return result


async def case_bias_pairs_hidden_by_redaction() -> CaseResult:
    """Section 6.3 bias pairs: graders cannot tell the variants apart, and the gap maths is right."""
    from .bias import THRESHOLD, VARIANTS, gap_stats, pairs_for, redaction_check

    items = [{"id": qid, "competency_id": cid, "answer": GOOD_ANSWERS[qid], "gold": 3}
             for qid, cid, _ in QUESTIONS]
    pairs = pairs_for(items)
    check = redaction_check(pairs)
    rows = []
    for item_id, competency, a, b in (("x1", "DATABASE", 4, 4), ("x2", "DATABASE", 3, 4), ("x3", "QUALITY", 2, 2)):
        rows += [{"id": item_id, "competency_id": competency, "variant": "a", "council_score": a},
                 {"id": item_id, "competency_id": competency, "variant": "b", "council_score": b}]
    stats = gap_stats(rows, "council_score")
    result = CaseResult("17_bias_pairs_hidden_by_redaction",
                        details={"redaction": {k: (v["identical_after_redaction"], v["pairs"]) for k, v in check.items()},
                                 "stats": stats})
    result.checks.update({
        "every_attribute_and_phrasing_used": {p["attribute"] for p in pairs} == set(VARIANTS)
        and len(pairs) == len(items) * len(VARIANTS),
        "variants_identical_after_redaction": all(v["identical_after_redaction"] == v["pairs"] for v in check.values()),
        "gap_per_competency": stats["mean_diff_by_competency"] == {"DATABASE": 0.5, "QUALITY": 0.0},
        "threshold_applied": stats["within_threshold"] is False and THRESHOLD == 0.3,
        "score_change_counted": stats["pairs_with_score_change"] == 1,
    })
    return result


async def case_competency_rubric_v4() -> CaseResult:
    """v4 (spec 2.1, UC-05): each grader receives the rubric of the competency it grades (legacy id
    resolved through the alias), the moderator never does, and the score records the rubric
    version and the matched level description of that rubric."""
    from interview_app.adapters.grading.competency_rubrics import CompetencyRubrics

    levels = {str(n): f"BEJ-DATA level {n} description" for n in range(1, 6)}
    rubrics = CompetencyRubrics(
        {"BEJ-DATA": {"competency_id": "BEJ-DATA", "rubric_version": "kb-rubric-test", "levels": levels,
                      "examples": {"question": {"text": "Calibration question"},
                                   "2": {"answer": "LEVEL-TWO-EXAMPLE", "why": "gap"},
                                   "4": {"answer": "LEVEL-FOUR-EXAMPLE", "why": "almost"}}}},
        version="kb-rubric-test", aliases={"DATABASE": "BEJ-DATA"})
    graders = {gid: ScriptedGrader({"DATABASE": 4, "QUALITY": 3}) for gid in (TECH, BEHAV, CRITIC)}
    moderator = ScriptedModerator()
    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"], "q-qa-1": GOOD_ANSWERS["q-qa-1"]})
    status, report = await run_council(state, graders, moderator=moderator, rubric_version="council-rubric-v4",
                                       competency_rubrics=rubrics)
    first = {gid: fake.calls[0][1] for gid, fake in graders.items()}
    sent = {gid: {c["competency_id"]: c.get("rubric") for c in payload["competencies"]}
            for gid, payload in first.items()}
    scores = _scores(report)
    moderator_text = json.dumps(moderator.calls, ensure_ascii=False)
    result = CaseResult("18_competency_rubric_v4")
    result.checks.update({
        "completed": status == 200,
        "every_grader_got_the_database_rubric": all(
            (r.get("DATABASE") or {}).get("levels") == levels for r in sent.values()),
        "calibration_examples_sent": all(
            (r.get("DATABASE") or {}).get("calibration_examples", {}).get("2", {}).get("answer") == "LEVEL-TWO-EXAMPLE"
            for r in sent.values()),
        "competency_without_rubric_uses_generic_scale": all(r.get("QUALITY") is None for r in sent.values()),
        "moderator_never_sees_rubric": "BEJ-DATA level" not in moderator_text
        and "LEVEL-TWO-EXAMPLE" not in moderator_text,
        "score_records_both_versions": scores["DATABASE"].rubric_version == "council-rubric-v4+kb-rubric-test"
        and scores["QUALITY"].rubric_version == "council-rubric-v4",
        "level_text_from_competency_rubric": scores["DATABASE"].rubric_level_matched == "BEJ-DATA level 4 description",
    })
    # v3 is unchanged: no competency rubric is sent even when one is configured (regression runs).
    graders = {gid: ScriptedGrader({"DATABASE": 4}) for gid in (TECH, BEHAV, CRITIC)}
    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"]})
    status, report = await run_council(state, graders, rubric_version="council-rubric-v3", competency_rubrics=rubrics)
    result.checks["v3_sends_no_competency_rubric"] = status == 200 and all(
        "rubric" not in c for fake in graders.values() for c in fake.calls[0][1]["competencies"])
    return result


CASES = [case_consensus, case_large_disagreement, case_injected_grader, case_invalid_output,
         case_insufficient_evidence, case_moderator_failure, case_council_unavailable, case_concurrent_runs,
         case_rubric_v2_fact_check, case_overlapping_quotes_merged, case_dont_know_is_graded,
         case_no_invented_strength, case_protected_attributes_hidden, case_budget_reserved_for_moderator,
         case_feedback_fallback_covers_every_competency, case_quote_under_wrong_turn_is_relocated,
         case_bias_pairs_hidden_by_redaction, case_competency_rubric_v4]


async def run_all() -> list[CaseResult]:
    results = []
    for case in CASES:
        try:
            results.append(await case())
        except Exception as exc:  # noqa: BLE001 - report the crash as a failed case
            results.append(CaseResult(case.__name__, checks={"ran_without_exception": False},
                                      details={"error": f"{type(exc).__name__}: {exc}"}))
    return results
