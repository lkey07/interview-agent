"""Bank questions asked as written: chosen and worded by the application.

They do not depend on the CV, so a model would add nothing but risk when it copies them (an English
row copied into a Vietnamese session, a row used twice). The application picks them from the bank; a
row in another language is translated in one small call.
"""

from .contracts import BankQuestion, CoachFocus, Question
from .language import has_vietnamese_diacritics, has_vietnamese_prose


def _key(text: str) -> str:
    return ' '.join(text.casefold().split())


def bank_key(question_id: str) -> str:
    """The same for a question of the bank and its version in the other language, "X-EN" or "X" and "X-VI"."""
    return question_id.removesuffix('-VI').removesuffix('-EN')


class RecheckQuestion(BankQuestion):
    """The coach's question about an earlier weak point, in the place of a bank question."""


def recheck_questions(focuses: list[CoachFocus], language: str, level: str) -> dict[str, list[BankQuestion]]:
    questions: dict[str, list[BankQuestion]] = {}
    for focus in focuses:
        questions.setdefault(focus.competency_id, []).append(RecheckQuestion(
            question_id=focus.focus_id, competency_id=focus.competency_id, language=language,
            text=focus.recheck_question, level=level, bank_version='coach'))
    return questions


def choose_openers(wanted: dict[str, int], bank: list[BankQuestion],
                   language: str) -> dict[str, list[BankQuestion]]:
    """The wanted number of distinct bank rows per competency; rows in the session language first,
    each group in the bank's own (relevance) order."""
    chosen = {}
    for competency_id, count in wanted.items():
        if not count:
            continue
        rows = [q for q in bank if q.competency_id == competency_id]
        ranked = [q for q in rows if q.language == language] + [q for q in rows if q.language != language]
        picked, seen = [], set()
        for row in ranked:
            if _key(row.text) not in seen:
                picked.append(row)
                seen.add(_key(row.text))
            if len(picked) == count:
                break
        chosen[competency_id] = picked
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
    questions = {}
    for competency_id, rows in chosen.items():
        for row in rows:
            if row.language == language:
                source, based_on, text = row.question_id, None, row.text
            elif row.question_id in translations:
                source, based_on, text = 'generated', row.question_id, translations[row.question_id]
            else:
                continue
            if recheck := isinstance(row, RecheckQuestion):  # Not a question of the bank.
                source, based_on = 'generated', None
            questions.setdefault(competency_id, []).append(Question(
                question_id=row.question_id, competency_id=competency_id, type=row.type,
                source=source, based_on=based_on, source_refs=[], text=text,
                recheck=row.question_id if recheck else None))
    return questions
