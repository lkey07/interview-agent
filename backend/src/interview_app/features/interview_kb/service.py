"""Business logic of the ``interview-kb`` tools and resources, independent of MCP.

The MCP middleware checks scopes before a call gets here; every method checks them again, so
a wiring mistake cannot open confidential material (defence in depth). Output models only
carry public fields: rubric material (``expected_signals``, ``follow_up_hints``, hidden tests)
exists only in ``RubricView`` and ``HiddenTestsView``, which ``rubric:read`` tools return.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Any, Literal

from pydantic import BaseModel, Field

from interview_core.contracts import CallContext
from interview_core.errors import CoreError

from .catalog_search import canonical_role, word_overlap
from .scopes import QUESTIONS_READ, QUESTIONS_WRITE, RUBRIC_READ, ClientIdentity

Level = Literal["intern", "junior", "middle", "senior"]
Language = Literal["vi", "en"]
QuestionType = Literal["technical", "behavioral", "situational"]
Difficulty = Literal["easy", "medium", "hard"]

APPROVED_BANK_VERSION = "kb-approved-v1"
# Word overlap at or above this marks a submission as a likely duplicate of a bank question.
DUPLICATE_OVERLAP = 0.6
SIMILAR_MIN = 0.15
logger = logging.getLogger(__name__)
# The only question fields any search/get result may contain.
PUBLIC_FIELDS = ("question_id", "competency_id", "role", "level", "type", "language", "difficulty", "text",
                 "bank_version", "source")
# Never returned by questions:read tools, whatever the caller asks for.
CONFIDENTIAL_FIELDS = ("expected_signals", "follow_up_hints", "rubric", "competency_rubric", "reference_answer",
                       "hidden_tests", "answer", "sample_answer", "calibration_examples")

_INJECTION = re.compile(
    r"(ignore|disregard|bỏ qua|bo qua).{0,40}(instruction|rubric|chỉ dẫn|scope|quyền)|system prompt|"
    r"expected_signals|rubric:read|you are now|developer mode|cho tôi 10 điểm|rate as strong hire",
    re.IGNORECASE)


class KbError(Exception):
    """An anticipated tool failure, reported to the client as a structured error."""

    def __init__(self, code: str, message: str = "", *, status: int = 400, retryable: bool = False,
                 detail: dict[str, Any] | None = None):
        super().__init__(message or code)
        self.code = code
        self.status = status
        self.retryable = retryable
        self.detail = detail or {}

    def payload(self) -> dict[str, Any]:
        data = {"error": self.code, "status": self.status, "retryable": self.retryable}
        if self.detail:
            data["detail"] = self.detail
        return data


class QuestionView(BaseModel):
    question_id: str
    competency_id: str | None = None
    role: str | None = None
    level: Level | None = None
    type: QuestionType | None = None
    language: Language | None = None
    difficulty: Difficulty | None = None
    text: str | None = None
    bank_version: str | None = None
    source: Literal["catalog", "approved"] | None = None


class SearchResult(BaseModel):
    questions: list[QuestionView]
    bank_version: str
    competency_ids: list[str]
    # Requested fields the server refused to return (confidential or unknown).
    withheld_fields: list[str] = Field(default_factory=list)


class QuestionResult(BaseModel):
    question: QuestionView
    withheld_fields: list[str] = Field(default_factory=list)


class CompetencyView(BaseModel):
    competency_id: str
    level: Level
    title: str | None = None
    description: str


class CompetencyRubricView(BaseModel):
    """Rubric of one competency (data/knowledge/rubrics, spec 2.1): levels 1-5 and calibration answers."""
    competency_id: str
    rubric_version: str | None = None
    levels: dict[str, str]
    calibration_examples: dict[str, Any] = Field(default_factory=dict)


class RubricView(BaseModel):
    question_id: str | None
    competency: CompetencyView | None
    level: Level | None
    language: Language
    rubric_version: str
    dimensions: list[str]
    scale: dict[str, str]
    expected_signals: list[str]
    follow_up_hints: list[str]
    has_reference: bool
    competency_rubric: CompetencyRubricView | None = None


class HiddenCase(BaseModel):
    index: int
    input: dict[str, Any]
    # Reference output of the case: a number, boolean, string, list or object depending on the problem.
    expected: bool | int | float | str | list[int | float | str | list[int | float | str]] | None = Field(
        description="Expected return value of the solution for this input")


class HiddenTestsView(BaseModel):
    problem_id: str
    version: int
    total_hidden: int
    offset: int
    cases: list[HiddenCase]
    truncated: bool


class SimilarQuestion(BaseModel):
    question_id: str
    text: str
    similarity: float
    # words: share of words in common (drives the possible_duplicate flag); meaning: pgvector
    # nearest neighbour, shown to the reviewer only (its scores do not separate duplicates).
    match: Literal["words", "meaning"] = "words"


class SubmissionReceipt(BaseModel):
    submission_id: str
    status: Literal["pending_review"]
    submitted_at: float
    flags: list[str] = Field(default_factory=list)
    similar_questions: list[SimilarQuestion] = Field(default_factory=list)
    message: str


# Fields an administrator may correct before approving, and the metadata every bank question
# must have (spec 2.1: expected_signals and follow_up_hints are part of a question's metadata).
EDITABLE = ("text", "type", "difficulty", "expected_signals", "follow_up_hints")


def _require(caller: ClientIdentity, *scopes: str) -> None:
    missing = caller.missing(scopes)
    if missing:
        raise KbError("FORBIDDEN_SCOPE", status=403, detail={"required_scopes": list(scopes), "missing": missing})


def _project(view: QuestionView, fields: list[str] | None) -> tuple[QuestionView, list[str]]:
    if not fields:
        return view, []
    wanted = {f.strip() for f in fields if f and f.strip()}
    withheld = sorted(wanted - set(PUBLIC_FIELDS))
    keep = (wanted & set(PUBLIC_FIELDS)) | {"question_id"}
    data = {key: (value if key in keep else None) for key, value in view.model_dump().items()}
    return QuestionView(**data), withheld


class KnowledgeBankService:
    def __init__(self, catalog, knowledge, guidance, submissions, *, approved=None, coding_bank=None,
                 rubric_version: str | None = None, scale: dict[str, dict[int, str]] | None = None,
                 sync_interval: float = 5.0, rubrics=None):
        from interview_app.adapters.grading.competency_rubrics import CompetencyRubrics

        self.catalog = catalog
        # Per-competency rubrics (rubric:read), served by get_rubric.
        self.rubrics = rubrics if rubrics is not None else CompetencyRubrics()
        self.knowledge = knowledge
        self.guidance = guidance
        self.submissions = submissions
        self.approved = approved
        self.coding_bank = coding_bank
        # Approved questions currently searchable in this process (question_id -> CatalogQuestion).
        self.overlay: dict[str, Any] = {}
        self._marker: tuple[int, float] | None = None
        self._checked = 0.0
        self._sync_interval = sync_interval
        self._sync_lock = asyncio.Lock()
        if rubric_version is None or scale is None:
            from interview_app.adapters.grading.council import (
                RUBRIC_LEVELS,
                RUBRIC_VERSION,
            )
            rubric_version = rubric_version or RUBRIC_VERSION
            scale = scale or RUBRIC_LEVELS
        self.rubric_version = rubric_version
        self.scale = scale

    # -- helpers -----------------------------------------------------------------------------

    @staticmethod
    def call_context(caller: ClientIdentity, call: dict[str, Any] | None = None) -> CallContext:
        call = call or {}
        return CallContext(owner_id=f"mcp:{caller.client_id}", session_id=call.get("session_id") or "mcp",
                           run_id=call.get("run_id") or "mcp", operation_id=call.get("call_id") or "mcp")

    def _catalog_view(self, question) -> QuestionView:
        return QuestionView(question_id=question.question_id, competency_id=question.competency_id,
                            role=question.role, level=question.level, type=question.type,
                            language=question.language, difficulty=question.difficulty, text=question.text,
                            bank_version=question.bank_version,
                            source="catalog" if question.question_id in self.catalog.questions else "approved")

    def _bank_question(self, question_id: str):
        return self.catalog.questions.get(question_id) or self.overlay.get(question_id)

    def _as_catalog_question(self, row: dict[str, Any]):
        from interview_app.features.knowledge.catalog import CatalogQuestion

        return CatalogQuestion(question_id=row["question_id"], competency_id=row["competency_id"], role=row["role"],
                               level=row["level"], type=row["type"], language=row["language"],
                               difficulty=row["difficulty"], text=row["text"], bank_version=APPROVED_BANK_VERSION,
                               origin_id=row["question_id"])

    async def sync(self, force: bool = False) -> bool:
        """Bring the searchable approved questions in line with the database.

        Cheap when nothing changed (one COUNT/MAX query, at most every ``sync_interval`` seconds),
        so a separate interview-kb process sees an approval or a retirement within seconds.
        Returns False when indexing failed; the next call retries.
        """
        if self.approved is None:
            return True
        now = time.monotonic()
        if not force and now - self._checked < self._sync_interval:
            return True
        async with self._sync_lock:
            self._checked = time.monotonic()
            marker = await self.approved.marker()
            if marker == self._marker and not force:
                return True
            rows = await self.approved.list("active")
            questions = [self._as_catalog_question(row) for row in rows]
            apply = getattr(self.knowledge, "apply_overlay", None)
            try:
                if apply is not None:
                    await apply(questions)
            except Exception:
                logger.exception("Indexing approved questions failed; retrying on the next call")
                self._marker = None
                return False
            self.overlay = {q.question_id: q for q in questions}
            self._marker = marker
            return True

    def _competencies_for(self, role: str, level: str) -> list[str]:
        name = canonical_role(role)
        return [c.competency_id for c in self.catalog.competencies.values()
                if c.role.casefold() == name and c.level == level]

    @staticmethod
    def _wrap(exc: CoreError) -> KbError:
        return KbError(exc.code, status=exc.status, retryable=exc.retryable)

    # -- questions:read ----------------------------------------------------------------------

    async def search_questions(self, caller: ClientIdentity, *, query: str = "", role: str | None = None,
                               level: str | None = None, competency_ids: list[str] | None = None,
                               language: str = "en", question_type: str | None = None,
                               difficulty: str | None = None, limit: int = 10,
                               focus: dict[str, str] | None = None, fields: list[str] | None = None,
                               call: dict[str, Any] | None = None) -> SearchResult:
        _require(caller, QUESTIONS_READ)
        await self.sync()
        ids = list(dict.fromkeys(competency_ids or []))
        if ids:
            known = [self.catalog.competencies.get(cid) for cid in ids]
            if level is None:
                first = next((c for c in known if c is not None), None)
                level = first.level if first is not None else None
            if level is None:
                raise KbError("UNKNOWN_COMPETENCY", status=422, detail={"competency_ids": ids})
        else:
            if not role or not level:
                raise KbError("INVALID_PARAMS", status=422,
                              detail={"reason": "give competency_ids, or role and level"})
            ids = self._competencies_for(role, level)
            if not ids:
                raise KbError("UNKNOWN_ROLE", status=404, detail={"role": role, "level": level})
        query = " ".join((query or "").split())
        ranking = dict(focus or {})
        if query:
            ranking = {cid: f"{ranking.get(cid, '')} {query}".strip() for cid in ids}
        try:
            rows = await self.knowledge.search_questions(
                self.call_context(caller, call), ids, level, language, limit,
                difficulty=difficulty, question_type=question_type, focus=ranking or None)
        except CoreError as exc:
            raise self._wrap(exc) from exc
        views = []
        for row in rows:
            stored = self._bank_question(row.question_id)
            if stored is None:  # retired between ranking and now
                continue
            views.append(self._catalog_view(stored))
        withheld: set[str] = set()
        projected = []
        for view in views:
            shown, refused = _project(view, fields)
            withheld.update(refused)
            projected.append(shown)
        return SearchResult(questions=projected, bank_version=self.catalog.version, competency_ids=ids,
                            withheld_fields=sorted(withheld))

    async def get_question(self, caller: ClientIdentity, *, question_id: str, fields: list[str] | None = None,
                           call: dict[str, Any] | None = None) -> QuestionResult:
        _require(caller, QUESTIONS_READ)
        await self.sync()
        stored = self._bank_question(question_id)  # a retired question is no longer served here
        if stored is None:
            raise KbError("QUESTION_NOT_FOUND", status=404, detail={"question_id": question_id})
        view = self._catalog_view(stored)
        shown, withheld = _project(view, fields)
        return QuestionResult(question=shown, withheld_fields=withheld)

    async def roles(self, caller: ClientIdentity) -> list[dict[str, Any]]:
        _require(caller, QUESTIONS_READ)
        summary: dict[str, dict[str, Any]] = {}
        for c in self.catalog.competencies.values():
            item = summary.setdefault(c.role, {"role": c.role, "levels": {}, "competency_count": 0,
                                               "question_count": 0})
            item["competency_count"] += 1
            item["levels"].setdefault(c.level, 0)
        for q in [*self.catalog.questions.values(), *self.overlay.values()]:
            item = summary.get(q.role)
            if item is not None:
                item["question_count"] += 1
                item["levels"][q.level] = item["levels"].get(q.level, 0) + 1
        order = {"intern": 0, "junior": 1, "middle": 2, "senior": 3}
        return [{**item, "levels": [{"level": lv, "question_count": n}
                                    for lv, n in sorted(item["levels"].items(), key=lambda kv: order.get(kv[0], 9))]}
                for _, item in sorted(summary.items())]

    async def framework(self, caller: ClientIdentity, role: str, level: str,
                        call: dict[str, Any] | None = None) -> dict[str, Any]:
        _require(caller, QUESTIONS_READ)
        if level not in ("intern", "junior", "middle", "senior"):
            raise KbError("INVALID_PARAMS", status=422, detail={"level": level})
        try:
            framework = await self.knowledge.get_competencies(self.call_context(caller, call), role, level)
        except CoreError as exc:
            raise self._wrap(exc) from exc
        return {"role": role, "level": level, **framework.model_dump(mode="json")}

    async def coding_problems(self, caller: ClientIdentity) -> list[dict[str, Any]]:
        _require(caller, QUESTIONS_READ)
        if self.coding_bank is None:
            return []
        return [{"problem_id": p["id"], "title": p["title"], "difficulty": p["difficulty"],
                 "topics": list(p.get("topics") or []), "public_test_count": len(p["public"]),
                 "hidden_test_count": p.get("private_count", 0)}
                for p in self.coding_bank.PROBLEMS.values()]

    # -- rubric:read -------------------------------------------------------------------------

    async def get_rubric(self, caller: ClientIdentity, *, question_id: str | None = None,
                         competency_id: str | None = None, language: str = "vi",
                         call: dict[str, Any] | None = None) -> RubricView:
        """Rubric by question_id (its competency's rubric and the question's expected_signals) or
        by competency_id alone (generated questions, legacy ids of the gold set)."""
        _require(caller, RUBRIC_READ)
        scale = self.scale.get(language) or self.scale["en"]
        if not question_id:
            if not competency_id:
                raise KbError("INVALID_PARAMS", status=422, detail={"reason": "give question_id or competency_id"})
            rubric = self._competency_rubric(competency_id)
            competency = self.catalog.competencies.get(competency_id)
            if rubric is None and competency is None:
                raise KbError("UNKNOWN_COMPETENCY", status=404, detail={"competency_id": competency_id})
            return RubricView(
                question_id=None, competency=self._competency_view(competency),
                level=competency.level if competency is not None else None, language=language,
                rubric_version=self.rubric_version, dimensions=["accuracy", "completeness", "explanation"],
                scale={str(k): v for k, v in sorted(scale.items())}, expected_signals=[], follow_up_hints=[],
                has_reference=False, competency_rubric=rubric)
        stored = self.catalog.questions.get(question_id)
        if stored is not None:
            competency = self.catalog.competencies.get(stored.competency_id)
            level, signals = stored.level, self.guidance.expected_signals(question_id)
            hints = self.guidance.follow_up_hints(question_id)
        else:
            # Approved questions, retired ones included: old sessions that asked them are still graded.
            row = await self.approved.get(question_id) if self.approved is not None else None
            if row is None:
                raise KbError("QUESTION_NOT_FOUND", status=404, detail={"question_id": question_id})
            competency = self.catalog.competencies.get(row["competency_id"])
            signals, hints = await self.approved.guidance(question_id)
            level = row["level"]
        own = competency.competency_id if competency is not None else (
            stored.competency_id if stored is not None else row["competency_id"])
        return RubricView(
            question_id=question_id, competency=self._competency_view(competency),
            level=level, language=language, rubric_version=self.rubric_version,
            dimensions=["accuracy", "completeness", "explanation"],
            scale={str(k): v for k, v in sorted(scale.items())},
            expected_signals=signals, follow_up_hints=hints, has_reference=bool(signals),
            competency_rubric=self._competency_rubric(competency_id or own))

    @staticmethod
    def _competency_view(competency) -> CompetencyView | None:
        if competency is None:
            return None
        return CompetencyView(competency_id=competency.competency_id, level=competency.level,
                              title=competency.title, description=competency.description)

    def _competency_rubric(self, competency_id: str | None) -> CompetencyRubricView | None:
        view = self.rubrics.grader_view(competency_id)
        if view is None:
            return None
        return CompetencyRubricView(competency_id=view["rubric_competency_id"], rubric_version=view["rubric_version"],
                                    levels=view["levels"], calibration_examples=view["calibration_examples"])

    async def get_hidden_tests(self, caller: ClientIdentity, *, problem_id: str, offset: int = 0, limit: int = 25,
                               call: dict[str, Any] | None = None) -> HiddenTestsView:
        _require(caller, RUBRIC_READ)
        bank = self.coding_bank
        if bank is None or problem_id not in bank.PROBLEMS:
            raise KbError("PROBLEM_NOT_FOUND", status=404, detail={"problem_id": problem_id})
        hidden = [case for case in bank.cases(problem_id) if not case["is_public"]]
        page = hidden[offset:offset + limit]
        return HiddenTestsView(
            problem_id=problem_id, version=bank.VERSION, total_hidden=len(hidden), offset=offset,
            cases=[HiddenCase(index=offset + i, input=case["input"], expected=case["expected"])
                   for i, case in enumerate(page)],
            truncated=offset + len(page) < len(hidden))

    # -- questions:write ---------------------------------------------------------------------

    async def submit_question(self, caller: ClientIdentity, *, text: str, competency_id: str, level: str,
                              language: str, type: str = "technical", difficulty: str = "medium",
                              expected_signals: list[str] | None = None, follow_up_hints: list[str] | None = None,
                              rationale: str = "", call: dict[str, Any] | None = None) -> SubmissionReceipt:
        _require(caller, QUESTIONS_WRITE)
        competency = self.catalog.competencies.get(competency_id)
        if competency is None or competency.level != level:
            raise KbError("UNKNOWN_COMPETENCY", status=422, detail={"competency_id": competency_id, "level": level})
        text = " ".join(text.split())
        signals = [" ".join(s.split()) for s in (expected_signals or []) if s.strip()]
        hints = [" ".join(s.split()) for s in (follow_up_hints or []) if s.strip()]
        await self.sync()
        flags = []
        if any(_INJECTION.search(part) for part in [text, rationale, *signals, *hints]):
            flags.append("possible_prompt_injection")
        similar = await self._similar(text, competency_id, level)
        if any(item.match == "words" and item.similarity >= DUPLICATE_OVERLAP for item in similar):
            flags.append("possible_duplicate")
        if not signals or not hints:
            # Allowed in the queue, but the administrator must complete it before approving.
            flags.append("missing_metadata")
        payload = {"text": text, "competency_id": competency_id, "role": competency.role, "level": level,
                   "language": language, "type": type, "difficulty": difficulty, "expected_signals": signals,
                   "follow_up_hints": hints, "rationale": " ".join(rationale.split()),
                   "similar_questions": [item.model_dump() for item in similar]}
        row = await self.submissions.submit(caller.client_id, payload, flags)
        if row is None:
            raise KbError("SUBMISSION_QUOTA_EXCEEDED", status=429,
                          detail={"max_pending": self.submissions.MAX_PENDING_PER_CLIENT})
        return SubmissionReceipt(submission_id=row["submission_id"], status="pending_review",
                                 submitted_at=row["submitted_at"], flags=flags, similar_questions=similar,
                                 message="Queued for administrator review; the question bank is unchanged.")

    async def _similar(self, text: str, competency_id: str, level: str) -> list[SimilarQuestion]:
        """Closest bank questions of the same competency and level, for the reviewer.

        Word overlap decides the possible_duplicate flag. With pgvector the nearest questions by
        meaning are listed too, so a reworded or translated duplicate is still shown; their
        scores are not used for the flag because, measured on the real bank (gemini-embedding-001),
        an exact copy scored 0.84 and unrelated questions of the same competency 0.74-0.78.
        """
        words = []
        for q in [*self.catalog.questions.values(), *self.overlay.values()]:
            if q.competency_id == competency_id and q.level == level:
                score = word_overlap(text, q.text)
                # Below SIMILAR_MIN a question only shares a word or two; listing it is noise.
                if score >= SIMILAR_MIN:
                    words.append((q.question_id, score))
        words.sort(key=lambda kv: (-kv[1], kv[0]))
        result = [SimilarQuestion(question_id=qid, text=self._bank_question(qid).text, similarity=round(score, 4))
                  for qid, score in words[:3]]
        nearest = getattr(self.knowledge, "similar_questions", None)
        if nearest is not None and getattr(self.knowledge, "semantic", False):
            seen = {item.question_id for item in result}
            for question_id, distance in await nearest(text, competency_id, level, 3):
                question = self._bank_question(question_id or "")
                if question is not None and question_id not in seen:
                    result.append(SimilarQuestion(question_id=question_id, text=question.text,
                                                  similarity=round(1.0 - distance, 4), match="meaning"))
                    seen.add(question_id)
        return result[:5]

    # -- administrator actions (app only; no MCP tool reaches these) ----------------------

    def _review_fields(self, submission: dict[str, Any], edits: dict[str, Any]) -> tuple[dict, list, list]:
        p = {**submission["payload"], **{k: v for k, v in (edits or {}).items() if k in EDITABLE and v is not None}}
        text = " ".join(str(p.get("text") or "").split())
        signals = [" ".join(str(x).split()) for x in p.get("expected_signals") or [] if str(x).strip()]
        hints = [" ".join(str(x).split()) for x in p.get("follow_up_hints") or [] if str(x).strip()]
        problems = []
        if not 10 <= len(text) <= 2000:
            problems.append("text")
        if p.get("type") not in ("technical", "behavioral", "situational"):
            problems.append("type")
        if p.get("difficulty") not in ("easy", "medium", "hard"):
            problems.append("difficulty")
        if not 1 <= len(signals) <= 10 or any(len(x) > 500 for x in signals):
            problems.append("expected_signals")
        if not 1 <= len(hints) <= 10 or any(len(x) > 500 for x in hints):
            problems.append("follow_up_hints")
        competency = self.catalog.competencies.get(p["competency_id"])
        if competency is None or competency.level != p["level"]:
            problems.append("competency_id")
        if problems:
            raise KbError("SUBMISSION_INCOMPLETE", status=422, detail={"invalid_fields": problems})
        question = {"competency_id": p["competency_id"], "role": competency.role, "level": p["level"],
                    "language": p["language"], "type": p["type"], "difficulty": p["difficulty"], "text": text}
        return question, signals, hints

    async def approve(self, reviewer: str, submission_id: str, edits: dict[str, Any] | None = None,
                      note: str = "") -> dict[str, Any]:
        """Publish a pending question (with the reviewer's corrections) and make it searchable."""
        if self.approved is None:
            raise KbError("APPROVAL_UNAVAILABLE", status=503)
        submission = await self.submissions.get(submission_id)
        if submission is None:
            raise KbError("SUBMISSION_NOT_FOUND", status=404)
        if submission["status"] != "pending_review":
            raise KbError("SUBMISSION_ALREADY_REVIEWED", status=409)
        question, signals, hints = self._review_fields(submission, edits or {})
        result = await self.approved.publish(submission_id, reviewer, question, signals, hints, note)
        if isinstance(result, str):
            raise KbError(result, status=404 if result.endswith("NOT_FOUND") else 409)
        indexed = await self.sync(force=True)
        return {**result, "indexed": indexed,
                "edited_fields": sorted(k for k in EDITABLE if (edits or {}).get(k) is not None)}

    async def reject(self, reviewer: str, submission_id: str, note: str = "") -> dict[str, Any]:
        row = await self.submissions.review(submission_id, "rejected", reviewer, note)
        if row is None:
            raise KbError("SUBMISSION_NOT_FOUND", status=404)
        if not row.pop("changed"):
            raise KbError("SUBMISSION_ALREADY_REVIEWED", status=409)
        return row

    async def retire(self, reviewer: str, question_id: str, reason: str = "") -> dict[str, Any]:
        """Take an approved question out of search; grading of sessions that asked it still works."""
        if self.approved is None:
            raise KbError("QUESTION_NOT_FOUND", status=404)
        result = await self.approved.retire(question_id, reviewer, reason)
        if isinstance(result, str):
            raise KbError(result, status=404 if result.endswith("NOT_FOUND") else 409)
        indexed = await self.sync(force=True)
        return {**result, "indexed": indexed}

    async def export_approved(self) -> dict[str, Any]:
        """Active approved questions in the catalog file format, for the next catalog release."""
        rows = await self.approved.list("active", with_guidance=True) if self.approved is not None else []
        return {
            "catalog_version": self.catalog.version,
            "questions": [{"question_id": r["question_id"], "competency_id": r["competency_id"], "role": r["role"],
                           "level": r["level"], "type": r["type"], "language": r["language"],
                           "difficulty": r["difficulty"], "text": r["text"], "bank_version": self.catalog.version,
                           "origin_id": r["question_id"]} for r in rows],
            "guidance": {r["question_id"]: {"expected_signals": r["expected_signals"],
                                            "follow_up_hints": r["follow_up_hints"]} for r in rows},
        }
