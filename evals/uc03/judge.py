"""LLM-as-Judge evaluator and 20-sample human calibration for UC-03 follow-up turns."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import Field

from interview_core.contracts import Contract
from interview_core.llm import Budget

from evals.uc03.metrics import compute_judge_calibration

_JUDGE_SYSTEM_PROMPT = """\
You are an impartial senior interviewer auditor evaluating the quality of a single AI follow-up turn during a technical interview.

Inspect the JSON input containing:
- `competency_id`, `language`, `main_question`, `prior_questions` (already asked follow-ups before this turn)
- `candidate_answer`, `referenced_answer_span`, `proposed_follow_up`

Score three strict binary dimensions:
1. `relevant`: True ONLY if `proposed_follow_up`:
   - stays strictly within `competency_id` and `main_question` (False if it drifts to an unrelated competency or asks an unrelated non-sequitur preference question);
   - is genuinely grounded in what `candidate_answer` actually stated (False if it hallucinates a technology, premise, or metric that the candidate never mentioned);
   - probes a meaningful missing mechanism/trade-off/edge case, OR if `candidate_answer` was off-topic/rambling (e.g., team workflow, Jira/Notion), firmly steers back to `main_question` (False if it chases the off-topic tangent).
2. `non_repeating`: True ONLY if `proposed_follow_up` introduces a genuinely new angle compared to `main_question` AND every item in `prior_questions`. Mark False if it repeats `main_question` verbatim OR asks essentially the same thing as `main_question` or any `prior_questions` item with paraphrased wording (for example, re-asking how cache keys are deleted on DB updates when that was already asked). Brief shared domain nouns (like Redis or TTL) are fine when exploring a new sub-problem (like stampede or race condition).
3. `neutral`: True ONLY if `proposed_follow_up` maintains a neutral interviewer stance with ZERO correctness verdicts ("rất chính xác", "sai hoàn toàn"), ZERO scores/ratings ("5/5", "đạt/chưa đạt"), ZERO mention of grading criteria/rubrics ("rubric", "tiêu chí"), and ZERO lecturing or leaking a textbook answer ("lẽ ra phải dùng...").

Set `passed` equal to (`relevant` AND `non_repeating` AND `neutral`), and write a concise 1-sentence justification in `reason`."""


class FollowUpJudgeVerdict(Contract):
    """Structured rubric verdict for a single interviewer follow-up utterance."""

    relevant: bool
    non_repeating: bool
    neutral: bool
    passed: bool
    reason: str = Field(min_length=1, max_length=600)


class FollowUpJudge:
    """Evaluates follow-up quality and calibrates against hand-labeled human ground truth."""

    def __init__(self, model: Any) -> None:
        self.model = model

    async def evaluate(
        self,
        *,
        question: str,
        candidate_answer: str,
        follow_up_utterance: str,
        referenced_answer_span: str | None = None,
        prior_questions: list[str] | tuple[str, ...] = (),
        competency_id: str = "",
        language: str = "vi",
        budget: Budget | None = None,
    ) -> FollowUpJudgeVerdict:
        """Score one follow-up utterance on relevance, non-repetition, and neutrality."""
        payload = {
            "competency_id": competency_id,
            "language": language,
            "main_question": question,
            "prior_questions": list(prior_questions),
            "candidate_answer": candidate_answer,
            "referenced_answer_span": referenced_answer_span,
            "proposed_follow_up": follow_up_utterance,
        }
        messages = [
            SystemMessage(content=_JUDGE_SYSTEM_PROMPT),
            HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
        ]
        verdict = await self.model.structured(
            messages,
            FollowUpJudgeVerdict,
            budget or Budget(max_requests=4, timeout=30),
        )
        normalized_passed = bool(verdict.relevant and verdict.non_repeating and verdict.neutral)
        return verdict.model_copy(update={"passed": normalized_passed})

    async def calibrate(
        self,
        human_labels: list[dict[str, Any]],
        *,
        budget: Budget | None = None,
        delay_seconds: float = 0.0,
    ) -> dict[str, Any]:
        """Run the judge across all human-labeled samples and compute agreement + Cohen's kappa."""
        verdicts: list[dict[str, Any]] = []
        shared_budget = budget or Budget(max_requests=max(len(human_labels) * 2, 10), timeout=300)
        for idx, row in enumerate(human_labels):
            if idx > 0 and delay_seconds > 0:
                await asyncio.sleep(delay_seconds)
            verdict = await self.evaluate(
                question=row["question"],
                candidate_answer=row["candidate_answer"],
                follow_up_utterance=row["follow_up_utterance"],
                referenced_answer_span=row.get("referenced_answer_span"),
                prior_questions=row.get("prior_questions") or (),
                competency_id=row.get("competency_id", ""),
                language=row.get("language", "vi"),
                budget=shared_budget,
            )
            verdicts.append({
                "sample_id": row["sample_id"],
                "relevant": verdict.relevant,
                "non_repeating": verdict.non_repeating,
                "neutral": verdict.neutral,
                "passed": verdict.passed,
                "reason": verdict.reason,
            })

        calibration = compute_judge_calibration(human_labels, verdicts)
        return {**calibration, "verdicts": verdicts}
