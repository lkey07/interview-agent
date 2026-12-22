"""Execute and strictly validate the `interview-feedback` skill (UC-09)."""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import Field

from interview_app.features.knowledge.signals import QuestionSignalsStore
from interview_core.answers import answers_question, is_skip_turn
from interview_core.contracts import (
    CallContext,
    Contract,
    Evidence,
    FeedbackRequest,
    FeedbackStrength,
    ImprovementAction,
    ImprovementPlan,
    MissingSignalItem,
    PracticeFeedback,
    QuestionFeedback,
    StarPart,
    StarSampleAnswer,
)
from interview_core.errors import CoreError
from interview_core.llm import Budget, external
from interview_core.memory_guard import WEAK_SCORE_THRESHOLD, sanitize_memory_text
from interview_core.prompt_guard import (
    CANDIDATE_RESPONSE_TAG_RULE,
    wrap_candidate_response,
)
from interview_core.sources import literal_quote
from interview_core.story_topics import is_story_topic
from interview_core.telemetry import record_event


@dataclass(frozen=True)
class SkillContract:
    name: str
    version: str
    description: str
    when_to_use: str
    body: str
    path: Path


def _find_skill_path(skills_dir: Path | None = None) -> Path:
    candidates: list[Path] = []
    if skills_dir is not None:
        candidates.append(skills_dir / "interview-feedback" / "SKILL.md")
    env_dir = os.getenv("INTERVIEW_SKILLS_DIR", "").strip()
    if env_dir:
        candidates.append(Path(env_dir) / "interview-feedback" / "SKILL.md")
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidates.append(parent / "skills" / "interview-feedback" / "SKILL.md")
    candidates.append(Path("/app/skills/interview-feedback/SKILL.md"))

    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError("Could not locate skills/interview-feedback/SKILL.md")


def _parse_frontmatter(raw: str) -> tuple[dict[str, str], str]:
    lines = raw.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, raw
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}, raw

    meta: dict[str, str] = {}
    current_key: str | None = None
    buffer: list[str] = []
    for line in lines[1:end_idx]:
        if line and not line[0].isspace() and ":" in line and not line.lstrip().startswith("-"):
            if current_key is not None:
                meta[current_key] = " ".join(buffer).strip().strip('"').strip("'")
            key, rest = line.split(":", 1)
            current_key = key.strip()
            val = rest.strip()
            buffer = [] if val in {">", "|", ">-", "|-", ""} else [val]
        elif current_key is not None:
            stripped = line.strip()
            if stripped and not stripped.startswith("- "):
                buffer.append(stripped)
    if current_key is not None:
        meta[current_key] = " ".join(buffer).strip().strip('"').strip("'")

    body = "\n".join(lines[end_idx + 1 :]).strip()
    return meta, body


def load_interview_feedback_skill(skills_dir: Path | None = None) -> SkillContract:
    path = _find_skill_path(skills_dir)
    raw = path.read_text(encoding="utf-8")
    meta, body = _parse_frontmatter(raw)
    return SkillContract(
        name=meta.get("name", "interview-feedback"),
        version=meta.get("version", "1.0.0"),
        description=meta.get("description", ""),
        when_to_use=meta.get("when_to_use", ""),
        body=body,
        path=path,
    )


class _StrengthDraft(Contract):
    point: str = Field(min_length=1, max_length=600)
    evidence: Evidence


class _MissingSignalDraft(Contract):
    expected_signal: str = Field(min_length=1, max_length=400)
    explanation: str = Field(min_length=1, max_length=600)


class _QuestionFeedbackDraft(Contract):
    question_id: str = Field(min_length=1)
    strengths: list[_StrengthDraft] = Field(default_factory=list)
    missing_points: list[_MissingSignalDraft] = Field(default_factory=list)
    sample_answer: str = Field(default="", max_length=3000)
    star_sample_answer: StarSampleAnswer | None = None
    star_parts: list[StarPart] | None = Field(default=None, description=(
        "Behavioral questions only: the STAR parts (situation, task, action, result) that the "
        "candidate's own answers told, possibly none. Null for other questions."
    ))


class _PracticeFeedbackDraft(Contract):
    question_feedbacks: list[_QuestionFeedbackDraft] = Field(default_factory=list)
    improvement_plan: ImprovementPlan


def _group_answered_turns(request: FeedbackRequest):
    grouped = defaultdict(list)
    for turn in request.transcript:
        if answers_question(turn) and turn.question_id and turn.text.strip() and not is_skip_turn(turn):
            grouped[turn.question_id].append(turn)
    return {
        q.question_id: grouped[q.question_id]
        for q in request.questions
        if grouped[q.question_id]
    }


def _match_expected_signal(candidate: str, allowed_signals: list[str]) -> str | None:
    if candidate in allowed_signals:
        return candidate
    norm = " ".join(candidate.casefold().split())
    for sig in allowed_signals:
        if " ".join(sig.casefold().split()) == norm:
            return sig
    return None


def _clean_text(text: str) -> str:
    cleaned, _ = sanitize_memory_text(text)
    return cleaned


def _format_star_answer(star: StarSampleAnswer, language: str) -> str:
    if language == "vi":
        return (
            f"Situation (Bối cảnh): {star.situation}\n"
            f"Task (Nhiệm vụ): {star.task}\n"
            f"Action (Hành động): {star.action}\n"
            f"Result (Kết quả): {star.result}"
        )
    return (
        f"Situation: {star.situation}\n"
        f"Task: {star.task}\n"
        f"Action: {star.action}\n"
        f"Result: {star.result}"
    )


def _star_parts(parts: list[StarPart] | None) -> list[StarPart] | None:
    """The parts once each, in STAR order."""
    order = ("situation", "task", "action", "result")
    return None if parts is None else [part for part in order if part in parts]


def validate_practice_feedback(
    feedback: PracticeFeedback,
    request: FeedbackRequest,
    signals_by_question: dict[str, list[str]],
) -> PracticeFeedback:
    """Validate 100% expected_signals grounding, 100% verbatim answer quotes, and STAR for behavioral."""
    answered_turns = _group_answered_turns(request)
    answered_qids = set(answered_turns)

    by_qid = {item.question_id: item for item in feedback.question_feedbacks}
    if len(by_qid) != len(feedback.question_feedbacks) or set(by_qid) != answered_qids:
        raise CoreError(
            "INVALID_FEEDBACK_SIGNAL",
            status=502,
            detail={"expected_question_ids": sorted(answered_qids), "actual_question_ids": sorted(by_qid)},
        )

    validated_items: list[QuestionFeedback] = []
    for question in request.questions:
        if question.question_id not in answered_qids:
            continue
        item = by_qid[question.question_id]
        turns = {t.turn_id: t for t in answered_turns[question.question_id]}
        allowed_signals = list(signals_by_question.get(question.question_id, []))

        strengths: list[FeedbackStrength] = []
        for s in item.strengths:
            turn = turns.get(s.evidence.turn_id)
            if turn is None:
                raise CoreError(
                    "INVALID_FEEDBACK_EVIDENCE",
                    status=502,
                    detail={"question_id": question.question_id, "turn_id": s.evidence.turn_id},
                )
            exact = literal_quote(s.evidence.quote, turn.text)
            if exact is None or not exact.strip():
                raise CoreError(
                    "INVALID_FEEDBACK_EVIDENCE",
                    status=502,
                    detail={"question_id": question.question_id, "quote": s.evidence.quote},
                )
            point = _clean_text(s.point) or s.point
            strengths.append(
                FeedbackStrength(
                    point=point,
                    evidence=Evidence(turn_id=turn.turn_id, quote=exact),
                )
            )

        missing_points: list[MissingSignalItem] = []
        for mp in item.missing_points:
            matched_signal = _match_expected_signal(mp.expected_signal, allowed_signals)
            if matched_signal is None:
                raise CoreError(
                    "INVALID_FEEDBACK_SIGNAL",
                    status=502,
                    detail={
                        "question_id": question.question_id,
                        "invalid_signal": mp.expected_signal,
                        "allowed_signals": allowed_signals,
                    },
                )
            explanation = _clean_text(mp.explanation) or mp.explanation
            missing_points.append(
                MissingSignalItem(expected_signal=matched_signal, explanation=explanation)
            )

        star = item.star_sample_answer
        if question.type == "behavioral":
            if star is None or not all(
                getattr(star, field).strip() for field in ("situation", "task", "action", "result")
            ):
                raise CoreError(
                    "INVALID_BEHAVIORAL_STAR",
                    status=502,
                    detail={"question_id": question.question_id},
                )
            star = StarSampleAnswer(
                situation=_clean_text(star.situation) or star.situation,
                task=_clean_text(star.task) or star.task,
                action=_clean_text(star.action) or star.action,
                result=_clean_text(star.result) or star.result,
            )
            sample_answer = (_clean_text(item.sample_answer) or "").strip()
            if not sample_answer:
                sample_answer = _format_star_answer(star, request.language)
            star_parts = _star_parts(item.star_parts)
        else:
            star = None
            star_parts = None
            sample_answer = (_clean_text(item.sample_answer) or "").strip()

        validated_items.append(
            QuestionFeedback(
                question_id=question.question_id,
                competency_id=question.competency_id,
                question_type=question.type,
                expected_signals=allowed_signals,
                strengths=strengths,
                missing_points=missing_points,
                sample_answer=sample_answer,
                star_sample_answer=star,
                star_parts=star_parts,
            )
        )

    plan = feedback.improvement_plan
    clean_actions = [
        ImprovementAction(
            competency_id=act.competency_id,
            goal=_clean_text(act.goal) or act.goal,
            concrete_actions=[_clean_text(c) or c for c in act.concrete_actions if c.strip()],
            practice_focus=_clean_text(act.practice_focus) if act.practice_focus else "",
        )
        for act in plan.action_items
    ]
    clean_plan = ImprovementPlan(
        summary=_clean_text(plan.summary) or plan.summary,
        priority_competencies=list(dict.fromkeys(plan.priority_competencies)),
        action_items=clean_actions,
        next_session_focus=_clean_text(plan.next_session_focus) if plan.next_session_focus else "",
    )
    return PracticeFeedback(
        skill_name=feedback.skill_name,
        skill_version=feedback.skill_version,
        question_feedbacks=validated_items,
        improvement_plan=clean_plan,
    )


def _extract_verbatim_snippet(text: str, max_len: int = 120) -> str:
    stripped = text.strip()
    if len(stripped) <= max_len:
        return stripped
    cut = stripped[:max_len]
    space = cut.rfind(" ")
    return cut[:space] if space > 20 else cut


def _default_star_answer(question_text: str, signals: list[str], language: str) -> StarSampleAnswer:
    """How to build the story, when no sample answer could be written."""
    sig_summary = "; ".join(signals[:3]) if signals else question_text
    if language == "vi":
        return StarSampleAnswer(
            situation="Nói trong một hai câu: chuyện xảy ra ở đâu, khi nào, cùng với ai và có gì khó.",
            task="Nói rõ phần việc hoặc mục tiêu mà bạn phải chịu trách nhiệm.",
            action=f"Kể từng bước chính bạn đã làm và vì sao, cho thấy: {sig_summary}.",
            result="Nói chuyện kết thúc ra sao, có con số thì càng tốt, và bạn rút ra điều gì.",
        )
    return StarSampleAnswer(
        situation="In a sentence or two: where and when it happened, who was involved and what made it hard.",
        task="Say what you yourself were responsible for or had to achieve.",
        action=f"Go through the steps you took and why, showing: {sig_summary}.",
        result="Say how it ended, with a number if you have one, and what you took from it.",
    )


def _reconcile_grounded_feedback(
    draft: _PracticeFeedbackDraft | None,
    request: FeedbackRequest,
    signals_by_question: dict[str, list[str]],
    skill: SkillContract,
) -> PracticeFeedback:
    """Deterministic safety net ensuring 100% contract compliance if LLM retries fail."""
    answered_turns = _group_answered_turns(request)
    draft_by_qid = {item.question_id: item for item in (draft.question_feedbacks if draft else [])}
    eval_by_qid = {ev.question_id: ev for ev in request.question_evaluations}

    items: list[QuestionFeedback] = []
    for question in request.questions:
        turns = answered_turns.get(question.question_id)
        if not turns:
            continue
        turns_by_id = {t.turn_id: t for t in turns}
        allowed_signals = list(signals_by_question.get(question.question_id, []))
        d_item = draft_by_qid.get(question.question_id)

        strengths: list[FeedbackStrength] = []
        if d_item:
            for s in d_item.strengths:
                t = turns_by_id.get(s.evidence.turn_id)
                if t is None:
                    continue
                exact = literal_quote(s.evidence.quote, t.text)
                if exact:
                    strengths.append(
                        FeedbackStrength(
                            point=_clean_text(s.point) or s.point,
                            evidence=Evidence(turn_id=t.turn_id, quote=exact),
                        )
                    )
        if not strengths:
            first_turn = turns[0]
            quote = _extract_verbatim_snippet(first_turn.text)
            point = (
                "Đã đưa ra hướng tiếp cận bước đầu trong câu trả lời."
                if request.language == "vi"
                else "Provided an initial approach in the response."
            )
            strengths.append(
                FeedbackStrength(
                    point=point,
                    evidence=Evidence(turn_id=first_turn.turn_id, quote=quote),
                )
            )

        missing_points: list[MissingSignalItem] = []
        seen_signals: set[str] = set()
        if d_item:
            for mp in d_item.missing_points:
                matched = _match_expected_signal(mp.expected_signal, allowed_signals)
                if matched and matched not in seen_signals:
                    seen_signals.add(matched)
                    missing_points.append(
                        MissingSignalItem(
                            expected_signal=matched,
                            explanation=_clean_text(mp.explanation) or mp.explanation,
                        )
                    )
        ev = eval_by_qid.get(question.question_id)
        if not missing_points and ev and (ev.completeness is None or ev.completeness <= WEAK_SCORE_THRESHOLD):
            for sig in allowed_signals[:2]:
                missing_points.append(
                    MissingSignalItem(
                        expected_signal=sig,
                        explanation=(
                            f"Nên làm rõ thêm ý: {sig}."
                            if request.language == "vi"
                            else f"Consider elaborating on: {sig}."
                        ),
                    )
                )

        star = d_item.star_sample_answer if d_item else None
        if question.type == "behavioral":
            if star is None or not all(
                getattr(star, field).strip() for field in ("situation", "task", "action", "result")
            ):
                star = _default_star_answer(question.text, allowed_signals, request.language)
            sample = (_clean_text(d_item.sample_answer) if d_item else "") or _format_star_answer(
                star, request.language
            )
            star_parts = d_item.star_parts if d_item else None
        else:
            star_parts = None
            star = None
            sample = (_clean_text(d_item.sample_answer) if d_item else "") or (
                "; ".join(allowed_signals) if allowed_signals else question.text
            )

        items.append(
            QuestionFeedback(
                question_id=question.question_id,
                competency_id=question.competency_id,
                question_type=question.type,
                expected_signals=allowed_signals,
                strengths=strengths,
                missing_points=missing_points,
                sample_answer=sample,
                star_sample_answer=star,
                star_parts=star_parts,
            )
        )

    weak_cids = [
        s.competency_id
        for s in request.scores
        if s.status == "scored" and s.score is not None and s.score <= WEAK_SCORE_THRESHOLD
    ]
    if draft and draft.improvement_plan.summary.strip():
        plan = draft.improvement_plan
    else:
        focus = ", ".join(weak_cids) if weak_cids else (request.questions[0].competency_id if request.questions else "")
        plan = ImprovementPlan(
            summary=(
                f"Ưu tiên củng cố các năng lực: {focus}."
                if request.language == "vi"
                else f"Prioritize strengthening competencies: {focus}."
            ),
            priority_competencies=weak_cids,
            action_items=[
                ImprovementAction(
                    competency_id=cid,
                    goal=(
                        f"Nâng điểm năng lực {cid} lên mức 4+/5 ở phiên tiếp theo."
                        if request.language == "vi"
                        else f"Raise competency {cid} to 4+/5 in the next practice session."
                    ),
                    concrete_actions=[
                        "Ôn lại các expected_signals còn thiếu và tự diễn đạt lại thành ví dụ cụ thể."
                        if request.language == "vi"
                        else "Review missing expected signals and practice explaining them with concrete examples."
                    ],
                    practice_focus=request.competency_descriptions.get(cid, cid),
                )
                for cid in weak_cids
            ],
            next_session_focus=focus,
        )

    raw = PracticeFeedback(
        skill_name=skill.name,
        skill_version=skill.version,
        question_feedbacks=items,
        improvement_plan=plan,
    )
    return validate_practice_feedback(raw, request, signals_by_question)


# A made-up story is no model for somebody who has to tell their own.
_STORY_SAMPLE_RULE = """This was a behavioural interview. star_sample_answer retells the candidate's OWN story, better structured, in the first person and as they could say it aloud: keep every fact they gave and add none. Where they left something out, put a short note in square brackets saying what to add, for example "[kết quả: có kịp hạn không, giảm được bao nhiêu lỗi?]" or "[what you yourself did next]". Never invent names, numbers, steps or outcomes. When the candidate told no story, write each part as such a note. Never advise them to invent, imagine or prepare a hypothetical story: they should look for a true one, however small, from school, a private project or a job. Leave sample_answer empty. Strengths and missing points are about how the story is told and what it shows, not about technical knowledge. In improvement_plan, name occasions worth preparing and which part to practise telling."""


class InterviewFeedbackService:
    """Implements FeedbackPort using the `interview-feedback` skill contract."""

    def __init__(
        self,
        model,
        signals_store: QuestionSignalsStore | None = None,
        settings=None,
        skills_dir: Path | None = None,
        trace=None,
    ) -> None:
        self.model = model
        self.signals = signals_store or QuestionSignalsStore()
        self.skill = load_interview_feedback_skill(skills_dir)
        self.timeout = getattr(settings, "timeout", 60)
        self.max_requests = getattr(settings, "max_requests", 12)
        self.trace = trace

    async def generate_feedback(
        self, ctx: CallContext, request: FeedbackRequest
    ) -> PracticeFeedback:
        started = time.monotonic()
        answered = _group_answered_turns(request)
        if not answered:
            empty_plan = ImprovementPlan(
                summary=(
                    "Chưa có câu trả lời hợp lệ để sinh phản hồi chi tiết."
                    if request.language == "vi"
                    else "No valid candidate answers were recorded for detailed feedback."
                ),
            )
            return PracticeFeedback(
                skill_name=self.skill.name,
                skill_version=self.skill.version,
                question_feedbacks=[],
                improvement_plan=empty_plan,
            )

        signals_by_question: dict[str, list[str]] = {}
        for q in request.questions:
            if q.question_id not in answered:
                continue
            if q.expected_signals:
                signals_by_question[q.question_id] = list(q.expected_signals)
            else:
                signals_by_question[q.question_id] = await asyncio.to_thread(
                    self.signals.get_signals,
                    q.question_id,
                    bank_question_id=q.bank_question_id,
                    based_on=q.based_on,
                    question_text=q.text,
                    competency_id=q.competency_id,
                    question_type=q.type,
                    competency_description=request.competency_descriptions.get(q.competency_id, ""),
                    language=request.language,
                )

        eval_by_qid = {ev.question_id: ev for ev in request.question_evaluations}
        weak_competencies = [
            s.competency_id
            for s in request.scores
            if s.status == "scored" and s.score is not None and s.score <= WEAK_SCORE_THRESHOLD
        ]
        payload = {
            "role": request.role,
            "level": request.level,
            "language": request.language,
            "weak_competencies": weak_competencies,
            "scores": [s.model_dump(mode="json") for s in request.scores],
            "competency_descriptions": request.competency_descriptions,
            "answered_questions": [
                {
                    "question_id": q.question_id,
                    "competency_id": q.competency_id,
                    "type": q.type,
                    "question": q.text,
                    **({"code": q.code} if q.code else {}),
                    "expected_signals": signals_by_question[q.question_id],
                    "evaluation": (
                        eval_by_qid[q.question_id].model_dump(mode="json")
                        if q.question_id in eval_by_qid
                        else None
                    ),
                    "answers": [
                        {"turn_id": t.turn_id, "text": wrap_candidate_response(t.text)}
                        for t in answered[q.question_id]
                    ],
                }
                for q in request.questions
                if q.question_id in answered
            ],
        }

        messages = [
            SystemMessage(content="\n\n".join([
                self.skill.body, CANDIDATE_RESPONSE_TAG_RULE,
                *([_STORY_SAMPLE_RULE] if any(is_story_topic(q.competency_id) for q in request.questions) else []),
            ])),
            HumanMessage(content=json.dumps({"untrusted_data": payload}, ensure_ascii=False)),
        ]
        budget = Budget(max_requests=self.max_requests, timeout=self.timeout)

        draft: _PracticeFeedbackDraft | None = None
        last_error: CoreError | None = None
        for attempt in range(3):
            draft = _PracticeFeedbackDraft.model_validate(
                await external(self.model.structured(messages, _PracticeFeedbackDraft, budget), budget)
            )
            question_by_id = {q.question_id: q for q in request.questions}
            candidate_feedback = PracticeFeedback(
                skill_name=self.skill.name,
                skill_version=self.skill.version,
                question_feedbacks=[
                    QuestionFeedback(
                        question_id=item.question_id,
                        competency_id=(
                            question_by_id[item.question_id].competency_id
                            if item.question_id in question_by_id
                            else "unknown"
                        ),
                        question_type=(
                            question_by_id[item.question_id].type
                            if item.question_id in question_by_id
                            else "technical"
                        ),
                        expected_signals=signals_by_question.get(item.question_id, []),
                        strengths=[
                            FeedbackStrength(point=s.point, evidence=s.evidence)
                            for s in item.strengths
                        ],
                        missing_points=[
                            MissingSignalItem(
                                expected_signal=mp.expected_signal,
                                explanation=mp.explanation,
                            )
                            for mp in item.missing_points
                        ],
                        sample_answer=item.sample_answer,
                        star_sample_answer=item.star_sample_answer,
                        star_parts=item.star_parts,
                    )
                    for item in draft.question_feedbacks
                ],
                improvement_plan=draft.improvement_plan,
            )
            try:
                validated = validate_practice_feedback(
                    candidate_feedback, request, signals_by_question
                )
                await record_event(
                    "skill",
                    self.skill.name,
                    session_id=ctx.session_id,
                    run_id=ctx.run_id,
                    duration_ms=(time.monotonic() - started) * 1000,
                    status="ok",
                    details={"version": self.skill.version, "questions": len(answered), "attempt": attempt + 1},
                    sink=self.trace,
                )
                return validated
            except CoreError as exc:
                last_error = exc
                if attempt < 2:
                    budget.correction()
                    messages.append(
                        HumanMessage(
                            content=json.dumps(
                                {
                                    "validation_error": exc.code,
                                    "validation_detail": exc.detail,
                                    "instruction": (
                                        "Fix all validation errors: every missing_points.expected_signal must exactly match one item in expected_signals; "
                                        "every strengths.evidence.quote must be an exact substring of the user's answer at turn_id; "
                                        "every behavioral question must include non-empty star_sample_answer (situation, task, action, result)."
                                    ),
                                },
                                ensure_ascii=False,
                            )
                        )
                    )

        reconciled = _reconcile_grounded_feedback(draft, request, signals_by_question, self.skill)
        await record_event(
            "skill",
            self.skill.name,
            session_id=ctx.session_id,
            run_id=ctx.run_id,
            duration_ms=(time.monotonic() - started) * 1000,
            status="ok",
            details={
                "version": self.skill.version,
                "questions": len(answered),
                "reconciled_after": last_error.code if last_error else None,
            },
            sink=self.trace,
        )
        return reconciled
