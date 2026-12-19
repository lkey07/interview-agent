"""Opening bank questions: chosen and worded by the application, not by the planner.

Opening questions do not depend on the CV, so a model adds nothing but risk when it copies them
(an English bank row copied verbatim into a Vietnamese session, an anchor reused, a rejected
scenario that has to be regenerated whole). The application picks them from the bank; a row in
another language is translated in one small call. The planner then writes only the
personalized questions, and the two are merged per competency.
"""

from .contracts import (
    BankQuestion,
    CoachFocus,
    Question,
    Scenario,
    Section,
    SectionAllocation,
)
from .language import has_vietnamese_diacritics, has_vietnamese_prose


def _key(text: str) -> str:
    return ' '.join(text.casefold().split())


class RecheckQuestion(BankQuestion):
    """The coach's question about an earlier weak point, in the place of a bank question."""
    # Only fixes the type; the graders get the coach's own reference (SessionState.recheck_points).
    anchor_id: str | None


def recheck_questions(focuses: list[CoachFocus], language: str, bank: list[BankQuestion]) -> dict[str, list[BankQuestion]]:
    questions: dict[str, list[BankQuestion]] = {}
    for focus in focuses:
        rows = [q for q in bank if q.competency_id == focus.competency_id]
        anchor = next((q for q in rows if q.type == 'technical'), rows[0] if rows else None)
        questions.setdefault(focus.competency_id, []).append(RecheckQuestion(
            question_id=focus.focus_id, competency_id=focus.competency_id, language=language, text=focus.recheck_question,
            level=anchor.level if anchor else 'junior', type=anchor.type if anchor else 'technical',
            bank_version='coach', anchor_id=anchor.question_id if anchor else None))
    return questions


def choose_openers(allocation: list[SectionAllocation], bank: list[BankQuestion],
                   language: str) -> dict[str, list[BankQuestion]]:
    """bank_question_count distinct bank rows per competency; rows in the session language first,
    each group in the bank's own (relevance) order."""
    chosen = {}
    for item in allocation:
        if not item.bank_question_count:
            continue
        rows = [q for q in bank if q.competency_id == item.competency_id]
        ranked = [q for q in rows if q.language == language] + [q for q in rows if q.language != language]
        picked, seen = [], set()
        for row in ranked:
            if _key(row.text) not in seen:
                picked.append(row)
                seen.add(_key(row.text))
            if len(picked) == item.bank_question_count:
                break
        chosen[item.competency_id] = picked
    return chosen


def translation_problems(requested: dict[str, BankQuestion], translations: dict[str, str],
                         language: str) -> list[str]:
    """IDs whose translation is missing, unchanged, or in the wrong language."""
    problems = []
    for question_id, row in requested.items():
        text = translations.get(question_id, '').strip()
        if (not text or _key(text) == _key(row.text)
                or (language == 'vi' and not has_vietnamese_diacritics(text))
                or (language == 'en' and has_vietnamese_prose(text))):
            problems.append(question_id)
    return problems


def opening_questions(chosen: dict[str, list[BankQuestion]], translations: dict[str, str],
                      language: str) -> dict[str, list[Question]]:
    """Questions asked as the bank wrote them: verbatim in the session language, else the
    translation (generated, based_on the row). Rows without a usable translation are left out."""
    questions, number = {}, 0
    for competency_id, rows in chosen.items():
        for row in rows:
            recheck = isinstance(row, RecheckQuestion)
            if row.language == language:
                source, based_on, text = row.question_id, None, row.text
            elif row.question_id in translations:
                source, based_on, text = 'generated', row.question_id, translations[row.question_id]
            else:
                continue
            if recheck:
                source, based_on = 'generated', row.anchor_id
            number += 1
            questions.setdefault(competency_id, []).append(Question(
                question_id=f'opening-{number}', competency_id=competency_id, type=row.type,
                source=source, based_on=based_on, source_refs=[], text=text,
                recheck=row.question_id if recheck else None))
    return questions


def with_openers(allocation: list[SectionAllocation],
                 openers: dict[str, list[Question]]) -> list[SectionAllocation]:
    """Match bank_question_count to the opening questions actually available."""
    return [item.model_copy(update={'bank_question_count': len(openers.get(item.competency_id, []))})
            for item in allocation]


def planner_allocation(allocation: list[SectionAllocation]) -> list[SectionAllocation]:
    """The personalized part of each section, with its share of the section's time."""
    planned = []
    for item in allocation:
        personalized = item.question_count - item.bank_question_count
        if personalized > 0:
            planned.append(SectionAllocation(
                competency_id=item.competency_id, question_count=personalized,
                time_budget_min=item.time_budget_min * personalized / item.question_count))
    return planned


def merge_openers(planned: Scenario | None, openers: dict[str, list[Question]],
                  allocation: list[SectionAllocation], titles: dict[str, str], config) -> Scenario:
    """One section per allocation item: its opening questions, then the planner's questions."""
    by_id = {section.competency_id: section for section in planned.sections} if planned else {}
    sections = []
    for item in allocation:
        section = by_id.get(item.competency_id)
        sections.append(Section(
            competency_id=item.competency_id,
            title=(section.title if section else None) or titles.get(item.competency_id),
            time_budget_min=item.time_budget_min,
            questions=list(openers.get(item.competency_id, [])) + (list(section.questions) if section else []),
        ))
    return Scenario(role=planned.role if planned else config.role,
                    level=planned.level if planned else config.level,
                    duration_min=planned.duration_min if planned else config.duration_min,
                    sections=sections)
