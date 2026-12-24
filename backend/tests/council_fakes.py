"""An interview to grade, and scripted graders and a moderator to grade it with."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from interview_app.adapters.grading.council import (
    DEFAULT_PANEL,
    GraderDraft,
    GradingCouncil,
    JustificationDraft,
    ModeratorDraft,
)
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
from interview_core.errors import CoreError
from interview_core.llm import Budget
from interview_core.prompt_guard import unwrap_candidate_response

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


class NoopPrivacy:
    async def redact_text(self, text: str) -> str:
        return text


def make_state(answers: dict[str, str | None], questions=QUESTIONS) -> SessionState:
    """A finished interview in which ``answers`` were given; None for a question asked and not answered."""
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
        session_id="graded-session", owner_id="candidate",
        config=SessionConfig(cv_id="cv", jd_id="jd", role="Backend Developer", level="junior",
                             language="vi", duration_min=30, consent_ref="consent"),
        status="FINISHING", scenario=scenario, transcript=transcript, grading_operation_id="op",
    )


async def run_council(state, graders: dict, moderator=None, settings=None, competency_rubrics=None, **others):
    """(status, report) of the whole way: the request, the council and the checks of the core.

    ``others``: more parts of the application, such as ``feedback``, ``memory`` and ``clock``.
    """
    council = GradingCouncil(moderator or ScriptedModerator(), settings or SimpleNamespace(timeout=30),
                             models=graders, competency_rubrics=competency_rubrics)
    deps = SimpleNamespace(**{"grader": council, "privacy": NoopPrivacy(), "trace": None, **others})
    ctx = CallContext(owner_id=state.owner_id, session_id=state.session_id, run_id="run", operation_id="op")
    status = await AssessmentService(settings or SimpleNamespace(), deps).finish(state, ctx, Budget(max_tools=4, timeout=60))
    return status, state.report


def _quote(text: str) -> str:
    return unwrap_candidate_response(text)[:40].strip()


class ScriptedGrader:
    """ModelPort fake for one grader.

    scores: competency_id -> holistic score (0 = insufficient evidence).
    justify: competency_id -> (decision, score, cite_valid_evidence) for the justification round.
    invalid_times: how many leading calls return a fabricated quote (fails evidence validation).
    fail: a CoreError raised on every call (simulates an unavailable model).
    errors: competency_id -> factual errors the grader reports for each of its questions.
    accuracy: competency_id -> accuracy to report (defaults to the holistic score).
    long_quotes: also cite a longer and a shorter overlapping quote of the same answer.
    omit_strength_at_1: write no strength for a competency it scores 1 (nothing to praise).
    dont_know_fix_after: after this many GraderDraft calls, apply the "I don't know" rule to
        questions marked candidate_could_not_answer (all dimensions 1, competency scored and
        capped at 3). Until then, or when None, the grader ignores the flag like the live run.
    """

    def __init__(self, scores, *, justify=None, invalid_times=0, fail=None, delay=0.0,
                 errors=None, accuracy=None, long_quotes=False,
                 dont_know_fix_after=None, omit_strength_at_1=False, omit_improvement=False,
                 wrong_turn_ids=False):
        self.dont_know_fix_after = dont_know_fix_after
        self.omit_improvement = omit_improvement
        self.wrong_turn_ids = wrong_turn_ids
        self.omit_strength_at_1 = omit_strength_at_1
        self.errors = errors or {}
        self.accuracy = accuracy or {}
        self.long_quotes = long_quotes
        self.grade_calls = 0
        self.scores = scores
        self.justify = justify or {}
        self.invalid_times = invalid_times
        self.fail = fail
        self.delay = delay
        self.calls: list[tuple[str, dict]] = []
        self.raw_messages: list[list[dict]] = []

    async def structured(self, messages, schema, budget):
        payload = json.loads(messages[1].content)
        self.calls.append((schema.__name__, payload))
        self.raw_messages.append([{"role": m.type, "content": m.content} for m in messages])
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail is not None:
            raise self.fail
        if schema is GraderDraft:
            self.grade_calls += 1
            fabricate = self.invalid_times > 0
            self.invalid_times -= 1
            return GraderDraft.model_validate(self._grade(payload, fabricate))
        if schema is JustificationDraft:
            return JustificationDraft.model_validate(self._justify(payload))
        raise AssertionError(f"unexpected schema {schema}")

    def _evidence(self, item, fabricate=False):
        answer = item["answers"][0]
        quote = "Fabricated claim that never appears" if fabricate else _quote(answer["text"])
        evidence = [{"turn_id": answer["turn_id"], "quote": quote}]
        if self.long_quotes and not fabricate:
            # Same sentence quoted twice at different lengths, as real graders do.
            inner = unwrap_candidate_response(answer["text"])
            evidence += [{"turn_id": answer["turn_id"], "quote": inner[:60].strip()},
                         {"turn_id": answer["turn_id"], "quote": inner[:20].strip()}]
        return evidence

    def _grade(self, payload, fabricate):
        draft = self._grade_draft(payload, fabricate)
        if self.wrong_turn_ids:
            # Right words under the neighbouring answer's turn_id, a common model slip.
            turn_ids = [a["turn_id"] for item in payload["question_answers"] for a in item["answers"]]
            def shift(evidence):
                for e in evidence:
                    e["turn_id"] = turn_ids[(turn_ids.index(e["turn_id"]) + 1) % len(turn_ids)]
            for part in ("questions", "competencies", "feedback"):
                for entry in draft[part]:
                    shift(entry["evidence"])
        return draft

    def _grade_draft(self, payload, fabricate):
        by_competency = {}
        for item in payload["question_answers"]:
            by_competency.setdefault(item["competency_id"], []).append(item)
        questions, competencies, feedback = [], [], []
        for cid, items in by_competency.items():
            score = self.scores.get(cid, 3)
            dim = max(1, score)
            errors = self.errors.get(cid, [])
            accuracy = self.accuracy.get(cid, dim)
            obey_dont_know = (self.dont_know_fix_after is not None
                              and self.grade_calls > self.dont_know_fix_after)
            unknown = [item for item in items if item.get("candidate_could_not_answer")]
            if obey_dont_know and unknown:
                score = 1 if len(unknown) == len(items) else min(max(score, 1), 3)
            for item in items:
                dims = (1, 1, 1) if obey_dont_know and item in unknown else (accuracy, dim, dim)
                evidence = self._evidence(item, fabricate)
                questions.append({
                    "question_id": item["question_id"], "accuracy": dims[0],
                    "completeness": dims[1], "errors_found": list(errors),
                    "explanation": dims[2], "comment": f"score {dims[1]}", "evidence": evidence,
                    # Both are covered by the quoted answer.
                    "key_points": [{"point": f"point {n}", "coverage": "covered", "quote": evidence[0]["quote"]}
                                   for n in (1, 2)]})
            competencies.append({"competency_id": cid, "insufficient_evidence": score == 0, "score": score,
                                     "rationale": f"holistic {score}",
                                     "evidence": [] if score == 0 else self._evidence(items[0], fabricate),
                                     "signals_found": ["s1"] if score >= 3 else [],
                                     "signals_missing": [] if score >= 4 else ["s2"],
                                     "errors_found": list(errors), "confidence": 0.8})
            only_unknown = obey_dont_know and unknown and len(unknown) == len(items)
            no_praise = only_unknown or (self.omit_strength_at_1 and score == 1)
            kinds = ("improvement",) if no_praise else ("strength", "improvement")
            if self.omit_improvement:
                kinds = tuple(k for k in kinds if k != "improvement")
            for kind in kinds:
                feedback.append({"competency_id": cid, "kind": kind, "text": f"{kind} for {cid}",
                                     "evidence": self._evidence(items[0])})
        return {"questions": questions, "competencies": competencies, "feedback": feedback}

    def _justify(self, payload):
        answers = {item["competency_id"]: item for item in payload["question_answers"]}
        items = []
        for case in payload["disagreements"]:
            cid = case["competency_id"]
            decision, score, valid = self.justify.get(cid, ("keep", case["your_score"], True))
            evidence = self._evidence(answers[cid], fabricate=not valid) if score else []
            items.append({"competency_id": cid, "decision": decision, "score": score,
                              "justification": f"{decision} at {score}", "evidence": evidence})
        return {"items": items}


class ScriptedModerator:
    def __init__(self, *, fail=None, omit_strength_at_1=False):
        self.fail = fail
        self.omit_strength_at_1 = omit_strength_at_1
        self.calls: list[dict] = []

    async def structured(self, messages, schema, budget):
        payload = json.loads(messages[1].content)
        self.calls.append(payload)
        if self.fail is not None:
            raise self.fail
        assert schema is ModeratorDraft
        answers = {}
        for item in payload["question_answers"]:
            answers.setdefault(item["competency_id"], item)
        notes, feedback = [], []
        for result in payload["council_results"]:
            cid = result["competency_id"]
            notes.append({"competency_id": cid, "moderator_note": f"final {result['final_score']}"})
            answer = answers[cid]["answers"][0]
            no_strength = (cid in payload.get("competencies_without_strength", [])
                           or (self.omit_strength_at_1 and result["final_score"] == 1))
            for kind in ("improvement",) if no_strength else ("strength", "improvement"):
                feedback.append({"competency_id": cid, "kind": kind, "text": f"moderated {kind} {cid}",
                                     "evidence": [{"turn_id": answer["turn_id"], "quote": _quote(answer["text"])}]})
        return ModeratorDraft.model_validate({"competencies": notes, "feedback": feedback})


UNAVAILABLE = CoreError("MODEL_UNAVAILABLE", status=503, retryable=True)
_SCHEMA_BREAKING_OUTPUT = {"questions": [{"question_id": "q", "accuracy": 9}], "competencies": []}


class SchemaBreakingProvider:
    """LangChain-style chat model for the real LLMClient whose structured output never fits the schema
    (missing fields, a score of 9), as a model that keeps ignoring the JSON schema would. The client's
    own repair turns run against it; ``calls`` counts them."""

    def __init__(self):
        self.calls = 0

    def with_structured_output(self, schema, method=None, include_raw=False):
        provider = self

        class _Runnable:
            async def ainvoke(self, messages, config=None):
                provider.calls += 1
                try:
                    schema.model_validate(_SCHEMA_BREAKING_OUTPUT)
                except Exception as exc:  # pydantic.ValidationError, as LangChain reports it
                    return {"raw": None, "parsed": None, "parsing_error": exc}
                raise AssertionError("the output was meant to break the schema")

        return _Runnable()


def schema_validation_error():
    """The pydantic error a GraderDraft with missing fields and an out-of-range score raises."""
    try:
        GraderDraft.model_validate(_SCHEMA_BREAKING_OUTPUT)
    except Exception as exc:  # pydantic.ValidationError
        return exc
    raise AssertionError("expected a schema error")
