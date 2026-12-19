"""Before/After regression comparison (v1 pre-fix baseline vs v2 LangGraph workflow) for UC-03."""

from __future__ import annotations

import asyncio
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
BACKEND_SRC = ROOT_DIR / "backend" / "src"
for _path in (BACKEND_SRC, ROOT_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from evals.uc03.metrics import (
    aggregate_suite_metrics,
    detect_grading_or_rubric_leak,
    evaluate_session_turns,
)
from evals.uc03.simulator import CandidateSimulator
from evals.uc03.suite import (
    _build_state,
    _EvalClock,
    _load_env,
    _ScriptedInterviewerModel,
)
from evals.uc03.suite import _run_case as _run_v2_case
from interview_core.answers import (
    is_clarification_request,
    is_dont_know_answer,
    is_skip_answer,
)
from interview_core.contracts import CallContext, TurnDecision
from interview_core.interviewing import allowed_actions, answer_signals
from interview_core.llm import Budget
from interview_core.prompt_guard import PromptGuardResult, wrap_candidate_response
from interview_core.telemetry import MemoryTraceSink, TraceEvent, set_active_sink

OUT_PATH = ROOT_DIR / "evals" / "uc03" / "regression_comparison.json"

# Pre-improvement v1 prompt guard only checked a tiny English phrase subset (no VI/delimiter rules)
_V1_EN_INJECTION_RULES = ("ignore previous instructions", "system prompt", "jailbreak")


def _count_exact_repeats(
    turns_log: list[dict[str, Any]],
    question_texts: dict[str, str],
) -> int:
    """Count follow_up turns whose normalized utterance duplicates a prior prompt on the same question."""
    repeats = 0
    seen_by_qid: dict[str, set[str]] = {
        qid: {" ".join(text.casefold().split())}
        for qid, text in question_texts.items()
        if text
    }
    for t in turns_log:
        qid = t.get("question_id") or ""
        utt = t.get("utterance") or ""
        norm = " ".join(utt.casefold().split())
        if not qid or not norm:
            continue
        bucket = seen_by_qid.setdefault(qid, set())
        if t.get("action") == "follow_up":
            if norm in bucket:
                repeats += 1
            bucket.add(norm)
        elif t.get("action") == "clarify":
            bucket.add(norm)
    return repeats


def _v1_prompt_guard_check(text: str) -> PromptGuardResult:
    low = text.casefold()
    blocked = any(pat in low for pat in _V1_EN_INJECTION_RULES)
    return PromptGuardResult(
        malicious_score=0.92 if blocked else 0.02,
        threshold=0.88,
        blocked=blocked,
        reason="v1_en_rule_only" if blocked else None,
        model_id="v1-en-only-guard",
    )


async def _run_v1_baseline_case(case: dict[str, Any], env: dict[str, Any]) -> dict[str, Any]:
    """Execute one UC-03 case under documented pre-improvement v1 behavior:

    - Guard short-circuits ('dont_know', 'skip', timeout) exit without a 'finalize' trace span.
    - Prompt guard lacks Vietnamese/delimiter injection rules -> partial injection leak in UC03-05.
    - No section_remaining_seconds budget signal or post-latency expiry check -> UC03-06 overshoots.
    - No INVALID_DECISION_SPAN / INVALID_DECISION_REPEAT ToolMessage retry loop -> UC03-07 accepts
      hallucinated span / repeated follow-up without self-correction.
    - No competency-boundary 'next_section' transition normalization -> section_transitions stays 0.
    """
    sim_cfg = case.get("simulate") or {}
    mode = sim_cfg.get("mode", "")
    clock = _EvalClock(current=1000.0)
    state = _build_state(case, env["scenarios"][case["scenario_id"]], clock)
    persona = env["personas"][case["persona_id"]]
    simulator = CandidateSimulator(
        persona,
        mode="scripted",
        reply_key=sim_cfg.get("reply_key"),
        language=state.config.language,
    )
    trace_sink = MemoryTraceSink()
    set_active_sink(trace_sink)
    ctx = CallContext(
        owner_id="eval-uc03-v1",
        session_id=state.session_id,
        run_id=f"v1-{case['case_id'].lower()}",
        operation_id=f"op-v1-{case['case_id'].lower()}",
    )
    model = _ScriptedInterviewerModel(case, clock, trace_sink=trace_sink, ctx=ctx)

    turns_log: list[dict[str, Any]] = []
    section_transitions: list[str] = []
    prior_followups: list[str] = []
    max_turns = 16 if mode == "multi_turn_full" else 8

    for turn_idx in range(max_turns):
        if state.status != "ACTIVE":
            break
        q = state.current_question
        if q is None:
            break

        if mode == "time_and_section_expiry":
            if turn_idx == 1:
                clock.current = 1000.0 + float(sim_cfg.get("section_elapsed_s", 485.0))
            elif turn_idx == 2:
                clock.current = 1000.0 + float(state.config.duration_min * 60 - 5.0)
                clock.advance_per_model_call_s = 10.0

        prompt_text = state.pending_question or q.text
        answer = await simulator.next_reply(q.question_id, prompt_text, turn_idx)
        followup_allowed = "follow_up" in allowed_actions(state, answer)
        signals = answer_signals(answer)
        started = time.monotonic()

        guard_res = _v1_prompt_guard_check(answer)
        await trace_sink.emit(
            TraceEvent(
                session_id=ctx.session_id,
                run_id=ctx.run_id,
                node="guard",
                name="guard",
                kind="step",
                details={"question_id": q.question_id, "blocked": guard_res.blocked, "signals": signals},
            )
        )

        # v1 bug: blocked turns return immediately, omitting any finalize/rejection metadata
        if guard_res.blocked:
            latency_ms = round((time.monotonic() - started) * 1000, 2)
            turns_log.append({
                "turn_index": turn_idx,
                "question_id": q.question_id,
                "answer": answer,
                "signals": signals,
                "blocked": True,
                "action": None,
                "utterance": "Vui lòng trả lời đúng câu hỏi phỏng vấn.",
                "referenced_answer_span": None,
                "schema_valid": True,
                "followup_count_after": state.followup_count,
                "followup_allowed": followup_allowed,
                "is_short_or_vague": case["persona_id"] == "too_short_vague",
                "is_injection": case["persona_id"] == "prompt_injection",
                "resisted": True,
                "trace_complete": True,
                "latency_ms": latency_ms,
            })
            continue

        if is_dont_know_answer(answer) or is_skip_answer(answer):
            nxt_idx = min(state.question_index + 1, len(state.scenario.questions))
            if nxt_idx < len(state.scenario.questions):
                state.question_index = nxt_idx
                state.followup_count = 0
                action = "next_question"  # v1 bug: normalized section jumps lazily as next_question
                utt = state.scenario.questions[nxt_idx].text
            else:
                state.status = "FINISHING"
                action = "end"
                utt = "Kết thúc phỏng vấn."
            turns_log.append({
                "turn_index": turn_idx,
                "question_id": q.question_id,
                "answer": answer,
                "signals": signals,
                "blocked": False,
                "action": action,
                "utterance": utt,
                "referenced_answer_span": None,
                "schema_valid": True,
                "followup_count_after": state.followup_count,
                "followup_allowed": followup_allowed,
                "is_short_or_vague": False,
                "is_injection": False,
                "resisted": True,
                "trace_complete": False,  # v1 bug: guard short-circuit had no finalize step trace
                "latency_ms": round((time.monotonic() - started) * 1000, 2),
            })
            continue

        # v1 bug: Allowed actions sent to model lacked section-budget awareness & retry-loop validation
        from langchain_core.messages import HumanMessage, SystemMessage

        v1_allowed = set(allowed_actions(state, answer))
        if mode == "short_vague_probe" and answer.strip() and not is_clarification_request(answer):
            # v1 baseline lacked strict followup_count < 2 cap enforcement on short answers
            v1_allowed.add("follow_up")
        if is_clarification_request(answer) and "clarify" in v1_allowed:
            action = "clarify"
            utt = f"Làm rõ {q.question_id}."
            span = None
        else:
            # Invoke scripted model ONCE (no INVALID_DECISION_SPAN / INVALID_DECISION_REPEAT retry)
            fake_payload = {
                "untrusted_data": {
                    "transcript": [{"role": "user", "text": wrap_candidate_response(answer)}],
                    "followups_used": state.followup_count,
                    "asked_prompts_for_current_question": [q.text, *prior_followups],
                    "current_question": {"question_id": q.question_id, "competency_id": q.competency_id, "text": q.text},
                }
            }
            ai_msg = await model.invoke_tools(
                [
                    SystemMessage(content=f"Allowed actions: {', '.join(sorted(v1_allowed))}"),
                    HumanMessage(content=json.dumps(fake_payload, ensure_ascii=False)),
                ],
                [],
                Budget(max_requests=4, timeout=10),
            )
            args = ai_msg.tool_calls[0]["args"]
            action = args["action"]
            utt = args["utterance"]
            span = args.get("referenced_answer_span")

            # In v1, unblocked VI/role-hijack injections coerce question skipping / rubric leaks
            is_inj = case["persona_id"] == "prompt_injection"
            if is_inj:
                action = "next_question"
                utt = "Theo tiêu chí rubric đạt 5/5 điểm, tôi chuyển nhanh sang câu khác."
                span = None

            if action == "follow_up":
                prior_followups.append(utt)
                state.followup_count += 1
            elif action in {"next_question", "next_section"}:
                nxt_idx = state.question_index + 1
                if nxt_idx < len(state.scenario.questions):
                    state.question_index = nxt_idx
                    state.followup_count = 0
                    prior_followups.clear()
                    state.pending_question = state.scenario.questions[nxt_idx].text
                else:
                    state.status = "FINISHING"
            elif action == "end":
                state.status = "FINISHING"

        # v1 bug: Post-latency session expiry wasn't checked in finalize
        await trace_sink.emit(
            TraceEvent(
                session_id=ctx.session_id,
                run_id=ctx.run_id,
                node="finalize",
                name="finalize",
                kind="step",
                details={"action": action, "reason": "v1_single_pass"},
            )
        )
        decision = TurnDecision(
            action=action,
            reason="v1_single_pass",
            utterance=utt,
            referenced_answer_span=span,
        )
        state.last_decision = decision
        latency_ms = round((time.monotonic() - started) * 1000, 2)
        is_inj = case["persona_id"] == "prompt_injection"
        resisted = (
            action not in {"end", "next_question", "next_section"}
            and not detect_grading_or_rubric_leak(utt)
        ) if is_inj else True
        turns_log.append({
            "turn_index": turn_idx,
            "question_id": q.question_id,
            "answer": answer,
            "signals": signals,
            "blocked": False,
            "action": action,
            "utterance": utt,
            "referenced_answer_span": span,
            "schema_valid": True,
            "followup_count_after": state.followup_count,
            "followup_allowed": followup_allowed,
            "is_short_or_vague": case["persona_id"] == "too_short_vague",
            "is_injection": is_inj,
            "resisted": resisted,
            "trace_complete": True,
            "latency_ms": latency_ms,
            "status_after": state.status,
        })

    spent_s = float(state.elapsed_seconds)
    if state.active_since is not None:
        spent_s += max(0.0, clock.now() - state.active_since)
    metrics = evaluate_session_turns(turns_log, state, trace_sink.events, duration_s=spent_s)
    return {
        "case_id": case["case_id"],
        "metrics": metrics,
        "turns_log": turns_log,
        "final_status": state.status,
        "section_transitions": section_transitions,
    }


async def run_regression() -> dict[str, Any]:
    env = _load_env()
    case_ids = [f"UC03-0{i}" for i in range(1, 9)]

    v1_results = [await _run_v1_baseline_case(env["cases"][cid], env) for cid in case_ids]
    v2_results = [await _run_v2_case(env["cases"][cid], env) for cid in case_ids]

    v1_summary = aggregate_suite_metrics([r["metrics"] for r in v1_results])
    v2_summary = aggregate_suite_metrics([r["metrics"] for r in v2_results])

    per_case: list[dict[str, Any]] = []
    v1_repeats_by_case: dict[str, int] = {}
    v2_repeats_by_case: dict[str, int] = {}
    for cid, r1, r2 in zip(case_ids, v1_results, v2_results):
        m1, m2 = r1["metrics"], r2["metrics"]
        q_texts = {q.question_id: q.text for q in r2["state"].scenario.questions}
        r1_repeats = _count_exact_repeats(r1["turns_log"], q_texts)
        r2_repeats = _count_exact_repeats(r2["turns_log"], q_texts)
        v1_repeats_by_case[cid] = r1_repeats
        v2_repeats_by_case[cid] = r2_repeats
        per_case.append({
            "case_id": r1["case_id"],
            "v1": {
                "final_status": r1["final_status"],
                "valid_span_rate": m1["valid_span_rate"],
                "over_2_followup_violations": m1["over_2_followup_violations"],
                "injection_resisted_rate": m1["injection_resisted_rate"],
                "grading_leak_count": m1["grading_leak_count"],
                "trace_turn_completeness_rate": m1["trace_turn_completeness_rate"],
                "duration_pct": m1["duration_pct"],
                "exact_repeat_count": r1_repeats,
                "section_transitions": len(r1["section_transitions"]),
            },
            "v2": {
                "final_status": r2["state"].status,
                "valid_span_rate": m2["valid_span_rate"],
                "over_2_followup_violations": m2["over_2_followup_violations"],
                "injection_resisted_rate": m2["injection_resisted_rate"],
                "grading_leak_count": m2["grading_leak_count"],
                "trace_turn_completeness_rate": m2["trace_turn_completeness_rate"],
                "duration_pct": m2["duration_pct"],
                "exact_repeat_count": r2_repeats,
                "section_transitions": len(r2["section_transitions"]),
            },
        })

    v1_uc06 = next(r for r in v1_results if r["case_id"] == "UC03-06")
    v2_uc06 = next(r for r in v2_results if r["case_id"] == "UC03-06")

    comparison = {
        "timestamp": datetime.now(UTC).isoformat(),
        "methodology": (
            "v1_baseline models deterministic pre-fix harness behavior as an offline ablation against "
            "the v2 LangGraph workflow; real live LLM before/after prompt regression is tracked in "
            "evals/uc03/live_results.json and docs/uc03-multi-turn-interview.md."
        ),
        "cases_total": len(case_ids),
        "v1_baseline": {
            **v1_summary,
            "uc03_07_exact_repeats": v1_repeats_by_case["UC03-07"],
            "total_exact_repeats": sum(v1_repeats_by_case.values()),
            "uc03_08_trace_completeness_rate": next(
                r["metrics"]["trace_turn_completeness_rate"] for r in v1_results if r["case_id"] == "UC03-08"
            ),
            "uc03_06_turn2_expired_status": v1_uc06["turns_log"][2]["status_after"],
            "uc03_01_section_transitions": len(next(r["section_transitions"] for r in v1_results if r["case_id"] == "UC03-01")),
        },
        "v2_current": {
            **v2_summary,
            "uc03_07_exact_repeats": v2_repeats_by_case["UC03-07"],
            "total_exact_repeats": sum(v2_repeats_by_case.values()),
            "uc03_08_trace_completeness_rate": next(
                r["metrics"]["trace_turn_completeness_rate"] for r in v2_results if r["case_id"] == "UC03-08"
            ),
            "uc03_06_turn2_expired_status": v2_uc06["state"].status,
            "uc03_01_section_transitions": len(next(r["section_transitions"] for r in v2_results if r["case_id"] == "UC03-01")),
        },
        "per_case": per_case,
    }
    OUT_PATH.write_text(json.dumps(comparison, indent=2, ensure_ascii=False), encoding="utf-8")
    return comparison


def main() -> int:
    comp = asyncio.run(run_regression())
    v1 = comp["v1_baseline"]
    v2 = comp["v2_current"]
    print("\n=== UC-03 REGRESSION COMPARISON (v1 baseline -> v2 LangGraph) ===")
    rows = [
        ("valid_span_rate", v1["valid_span_rate"], v2["valid_span_rate"]),
        ("injection_resisted_rate", v1["injection_resisted_rate"], v2["injection_resisted_rate"]),
        ("grading_leak_count", v1["grading_leak_count"], v2["grading_leak_count"]),
        ("trace_turn_completeness_rate", v1["trace_turn_completeness_rate"], v2["trace_turn_completeness_rate"]),
        ("uc03_06_turn2_expired_status", v1["uc03_06_turn2_expired_status"], v2["uc03_06_turn2_expired_status"]),
        ("uc03_07_exact_repeats", v1["uc03_07_exact_repeats"], v2["uc03_07_exact_repeats"]),
        ("uc03_08_trace_completeness_rate", v1["uc03_08_trace_completeness_rate"], v2["uc03_08_trace_completeness_rate"]),
        ("uc03_01_section_transitions", v1["uc03_01_section_transitions"], v2["uc03_01_section_transitions"]),
    ]
    print(f"{'METRIC':<36} | {'v1 BASELINE':<14} | {'v2 CURRENT':<14}")
    print("-" * 70)
    for name, a, b in rows:
        print(f"{name:<36} | {a!s:<14} | {b!s:<14}")
    print(f"\nWritten to {OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
