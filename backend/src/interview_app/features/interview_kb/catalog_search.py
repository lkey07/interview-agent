"""KnowledgePort over the catalog alone, ranked by word overlap (no pgvector, no embeddings).

The backend serves ``search_questions`` from pgvector. A stand-alone ``interview-kb`` process
started for an external client (stdio, laptop without the database) and the evals use this
instead, with the same filters and the same error codes.
"""
from __future__ import annotations

import re
from itertools import zip_longest

from interview_core.contracts import (
    BankQuestion,
    CompetencyDefinition,
    CompetencyFramework,
)
from interview_core.errors import CoreError

_WORD = re.compile(r"\w{3,}", re.UNICODE)
ROLE_ALIASES = {"backend developer": "backend engineer", "backend junior": "backend engineer",
                "ai engineer intern": "ai engineer"}


def canonical_role(role: str) -> str:
    name = " ".join((role or "").split()).casefold()
    return ROLE_ALIASES.get(name, name)


def _words(text: str) -> set[str]:
    return {w.casefold() for w in _WORD.findall(text or "")}


def word_overlap(a: str, b: str) -> float:
    """Jaccard similarity of the word sets (0..1)."""
    left, right = _words(a), _words(b)
    return len(left & right) / len(left | right) if left and right else 0.0


class CatalogKnowledgePort:
    def __init__(self, catalog):
        self.catalog = catalog
        self.overlay = {}  # approved questions from the interview-kb review queue

    def question(self, question_id):
        return self.catalog.questions.get(question_id) or self.overlay.get(question_id)

    def _questions(self):
        return [*self.catalog.questions.values(), *self.overlay.values()]

    async def apply_overlay(self, questions):
        wanted = {q.question_id: q for q in questions}
        if set(wanted) & set(self.catalog.questions):
            raise ValueError("Approved question id collides with a catalog id")
        removed = len(set(self.overlay) - set(wanted))
        self.overlay = wanted
        return {"indexed": len(wanted), "removed": removed, "active": len(wanted)}

    async def similar_questions(self, text, competency_id, level, k=3):
        """(question_id, distance = 1 - word overlap), nearest first."""
        rows = [(q.question_id, 1.0 - word_overlap(text, q.text)) for q in self._questions()
                if q.competency_id == competency_id and q.level == level]
        return sorted(rows, key=lambda row: (row[1], row[0]))[:k]

    async def get_competencies(self, ctx, role, level):
        name = canonical_role(role)
        rows = [c for c in self.catalog.competencies.values() if c.role.casefold() == name and c.level == level]
        if not rows:
            return CompetencyFramework(version="unbanked-v1", competencies=[
                CompetencyDefinition(competency_id="jd_knowledge", level=level,
                                     title="Kiến thức theo mô tả công việc",
                                     description=f"Kiến thức cho vị trí {role} theo JD."),
                CompetencyDefinition(competency_id="jd_application", level=level,
                                     title="Vận dụng và xử lý tình huống",
                                     description=f"Vận dụng yêu cầu JD cho vị trí {role}."),
            ])
        return CompetencyFramework(version=self.catalog.version, competencies=[
            CompetencyDefinition.model_validate(c.model_dump(exclude={"role"})) for c in rows])

    async def search_questions(self, ctx, competency_ids, level, language, limit, *, difficulty=None,
                               question_type=None, focus=None):
        if limit < 1:
            raise CoreError("INVALID_QUESTION_LIMIT", status=422)
        groups = []
        for key in dict.fromkeys(competency_ids):
            c = self.catalog.competencies.get(key)
            if c is None:
                if key in {"jd_knowledge", "jd_application"}:
                    continue
                raise CoreError("UNKNOWN_COMPETENCY", status=422)
            if c.level != level:
                raise CoreError("UNKNOWN_COMPETENCY", status=422)
            query = _words(f"{c.title or key} {c.description} {(focus or {}).get(key, '')}")
            rows = [q for q in self._questions()
                    if q.competency_id == key and q.level == level and q.language == language
                    and (difficulty is None or q.difficulty == difficulty)
                    and (question_type is None or q.type == question_type)]
            rows.sort(key=lambda q: (-len(query & _words(q.text)), q.question_id))
            groups.append([BankQuestion.model_validate(q.model_dump(include=set(BankQuestion.model_fields)))
                           for q in rows[:limit]])
        return [q for round_ in zip_longest(*groups) for q in round_ if q is not None][:limit]
