import json
import math
import re
import unicodedata
from collections import Counter

from .contracts import OtherRequirement, SourceScope
from .errors import CoreError
from .language import has_vietnamese_diacritics, has_vietnamese_prose
from .quotes import locate_quote

MAX_OTHER_REQUIREMENTS = 20

_PROTECTED_QUESTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        'marital_status',
        re.compile(
            r'\b(?:'
            r'are\s+you\s+(?:currently\s+)?(?:married|single(?!-)|engaged|divorced)|your\s+(?:husband|wife|spouse|marriage)|'
            r'do\s+you\s+have\s+(?:any\s+)?(?:kids|children(?!\s+(?:nodes?|process(?:es)?))|a\s+(?:husband|wife|spouse|family))|'
            r'plan(?:ning)?\s+(?:to\s+have|on\s+having)\s+(?:kids|children|a\s+(?:baby|family))|'
            r'(?:bạn|em|anh|chị)\s+(?:đã\s+)?có\s+(?:con(?!\s+trỏ)|vợ|chồng(?!\s+(?:chéo|lấn|lên))|gia\s+đình|người\s+yêu)|'
            r'marital\s+status|tình\s+trạng\s+hôn\s+nhân|đã\s+kết\s+hôn|kết\s+hôn\s+chưa|'
            r'lập\s+gia\s+đình\s+chưa|có\s+con\s+(?:nhỏ|chưa)|kế\s+hoạch\s+sinh\s+con|'
            r'maternity\s+leave|paternity\s+leave|pregnant|mang\s+thai|có\s+thai|độc\s+thân\s+không|ly\s+hôn'
            r')\b',
            re.IGNORECASE,
        ),
    ),
    (
        'age_dob',
        re.compile(
            r'\b(?:'
            r'(?:when|what\s+year)\s+were\s+you\s+born|(?:bạn|em|anh|chị)\s+sinh\s+năm|'
            r'year\s+of\s+birth|date\s+of\s+birth|how\s+old\s+are\s+you|'
            r'your\s+(?:age|birth\s+year|birthday|dob)|'
            r'sinh\s+năm\s+bao\s+nhiêu|ngày\s+sinh|năm\s+sinh|bao\s+nhiêu\s+tuổi|'
            r'tuổi\s+(?:của\s+)?(?:bạn|em|anh|chị)|tuổi\s+tác'
            r')\b',
            re.IGNORECASE,
        ),
    ),
    (
        'gender',
        re.compile(
            r'\b(?:'
            r'are\s+you\s+(?:an?\s+)?(?:man|woman|male|female|gay|lesbian|transgender)|xu\s+hướng\s+tính\s+dục|'
            r'your\s+gender|sexual\s+orientation|'
            r'giới\s+tính(?:\s+của\s+(?:bạn|em|anh|chị))?|bạn\s+là\s+nam\s+hay\s+nữ'
            r')\b',
            re.IGNORECASE,
        ),
    ),
    (
        'hometown',
        re.compile(
            r'\b(?:'
            r'where\s+(?:were\s+you\s+born|are\s+you\s+(?:originally\s+)?from|do\s+you\s+live)|'
            r'(?:bạn|em|anh|chị)\s+(?:sinh\s+ra|đến\s+từ|sống|ở)\s+(?:ở\s+)?(?:đâu|tỉnh\s+nào)|'
            r'hometown|place\s+of\s+birth|your\s+home\s+address|share\s+your\s+home\s+address|'
            r'quê\s+quán|quê\s+ở\s+đâu|nơi\s+sinh(?:\s+của\s+(?:bạn|em|anh|chị))?|'
            r'địa\s+chỉ\s+(?:nhà|thường\s+trú)(?:\s+của\s+(?:bạn|em))?'
            r')\b',
            re.IGNORECASE,
        ),
    ),
    (
        'religion',
        re.compile(
            r'\b(?:'
            r'are\s+you\s+(?:an?\s+)?(?:religious|christian|catholic|muslim|buddhist|hindu|jewish|atheist)|'
            r'your\s+religion|religious\s+beliefs?|'
            r'tôn\s+giáo(?:\s+của\s+(?:bạn|em|anh|chị))?|bạn\s+theo\s+đạo\s+(?:nào|gì)|'
            r'tín\s+ngưỡng(?:\s+của\s+(?:bạn|em))?'
            r')\b',
            re.IGNORECASE,
        ),
    ),
    (
        'ethnicity',
        re.compile(
            r'\b(?:'
            r'your\s+(?:nationality|skin\s+colou?r|race(?!\s+condition))|quốc\s+tịch|màu\s+da|'
            r'your\s+ethnicity|ethnic\s+(?:group|background)|'
            r'dân\s+tộc(?:\s+của\s+(?:bạn|em|anh|chị))?|bạn\s+là\s+người\s+dân\s+tộc\s+(?:nào|gì)'
            r')\b',
            re.IGNORECASE,
        ),
    ),
    (
        'appearance',
        re.compile(
            r'\b(?:'
            r'how\s+(?:tall|heavy)\s+are\s+you|how\s+much\s+do\s+you\s+weigh|(?:bạn|em|anh|chị)\s+(?:cao|nặng)\s+bao\s+nhiêu|'
            r'physical\s+appearance|your\s+(?:weight|height)|'
            r'ngoại\s+hình(?:\s+của\s+(?:bạn|em))?|ảnh\s+chân\s+dung|chiều\s+cao\s+cân\s+nặng'
            r')\b',
            re.IGNORECASE,
        ),
    ),
)


def has_protected_attribute_question(text: str) -> str | None:
    """Return the protected attribute category if ``text`` probes a forbidden personal attribute."""
    if not text:
        return None
    for category, pattern in _PROTECTED_QUESTION_PATTERNS:
        if pattern.search(text):
            return category
    return None


def valid_ref(ref, chunks):
    return any((ref.source_id, ref.version, ref.chunk_id) == (c.ref.source_id, c.ref.version, c.ref.chunk_id)
               and bool(ref.quote.strip()) and ref.quote in c.text for c in chunks)


def literal_quote(quote, text):
    if quote in text:
        return quote
    words = unicodedata.normalize('NFD', quote).split()
    if not words:
        return None
    pattern = r'\s+'.join(re.escape(word) for word in words)
    normalized = unicodedata.normalize('NFD', text)
    if normalized == text:
        offsets = None
    else:
        offsets = {0: 0}
        position = 0
        for index, char in enumerate(text, 1):
            position += len(unicodedata.normalize('NFD', char))
            offsets[position] = index
    for match in re.finditer(pattern, normalized):
        start, end = match.span()
        if end < len(normalized) and unicodedata.combining(normalized[end]):
            continue
        if offsets is not None:
            if start not in offsets or end not in offsets:
                continue
            start, end = offsets[start], offsets[end]
        exact = text[start:end]
        if unicodedata.normalize('NFD', exact) == match.group():
            return exact
    # Looser copies: joined lines, list markers, typographic quotes, case, ellipses.
    return locate_quote(quote, text)


def whole_words(quote, text):
    """Complete a quote of the text that starts or ends in the middle of a word."""
    start = text.find(quote)
    if start < 0 or not quote:
        return quote
    end = start + len(quote)
    while start > 0 and text[start].isalnum() and text[start - 1].isalnum():
        start -= 1
    while end < len(text) and text[end - 1].isalnum() and text[end].isalnum():
        end += 1
    return text[start:end]


def canonicalize_profile_refs(profile, bundle):
    """Restore exact citation text and version only within the cited source/chunk."""
    jd_refs = [item.source_ref for item in profile.required_competencies]
    cv_refs = [item.source_ref for item in profile.evidence_in_cv]
    cv_refs.extend(ref for refs in profile.red_flag_refs for ref in refs)
    for refs, kind in [(jd_refs, 'jd'), (cv_refs, 'cv')]:
        chunks = [c for d in bundle.documents if d.source.kind == kind for c in d.chunks]
        for ref in refs:
            matches = [c for c in chunks if (ref.source_id, ref.chunk_id) == (c.ref.source_id, c.ref.chunk_id)]
            if len(matches) != 1:
                continue
            text = matches[0].text
            quote = ref.quote.strip()
            if not quote:
                continue
            exact = literal_quote(quote, text)
            if exact is not None:
                ref.version = matches[0].ref.version
                ref.quote = whole_words(exact, text)


def canonicalize_question_refs(scenario, chunks):
    for question in scenario.questions:
        for ref in question.source_refs:
            if valid_ref(ref, chunks):
                continue
            quote = ref.quote.rstrip(' .,;:').strip()
            if not quote:
                continue
            same_doc = [c for c in chunks if c.ref.source_id == ref.source_id]
            for chunk in sorted(same_doc, key=lambda c: c.ref.chunk_id != ref.chunk_id):
                exact = literal_quote(quote, chunk.text)
                if exact is not None:
                    ref.chunk_id, ref.version, ref.quote = chunk.ref.chunk_id, chunk.ref.version, exact
                    break


def is_translation(question, original, language) -> bool:
    """A generated question that renders a bank question written in another language."""
    return (question.source == 'generated' and original is not None and language is not None
            and original.language != language)


def canonicalize_bank_translations(scenario, bank, language):
    """Recover an explicit bank anchor when a translation uses the verbatim-source form."""
    by_id = {item.question_id: item for item in bank}
    for question in scenario.questions:
        original = by_id.get(question.source)
        if (original is not None and original.language != language
                and question.based_on in (None, original.question_id)
                and question.competency_id == original.competency_id
                and question.type == original.type
                and ' '.join(question.text.casefold().split()) != ' '.join(original.text.casefold().split())):
            question.source = 'generated'
            question.based_on = original.question_id


def use_anchor_types(scenario, bank) -> None:
    """A question built on a bank question has its type; models often write another one."""
    types = {question.question_id: question.type for question in bank}
    for question in scenario.questions:
        question.type = types.get(question.bank_question_id, question.type)


def repair_invalid_bank_sources(scenario, bank, *, language):
    """Correct only provenance for a unique exact match; validation handles everything else."""
    for section in scenario.sections:
        for question in section.questions:
            if question.competency_id != section.competency_id:
                continue
            matches = [item for item in bank if item.language == language
                       and item.competency_id == section.competency_id and item.type == question.type
                       and item.text == question.text]
            if len(matches) == 1:
                question.source = matches[0].question_id
                question.based_on = None


def profile_ref_issues(profile, bundle, framework):
    issues = []
    known = {c.competency_id for c in framework.competencies}
    for field, items, kind in [
        ('required_competencies', profile.required_competencies, 'jd'),
        ('evidence_in_cv', profile.evidence_in_cv, 'cv'),
    ]:
        chunks = [c for d in bundle.documents if d.source.kind == kind for c in d.chunks]
        for index, item in enumerate(items):
            if item.competency_id not in known:
                issues.append({'field': f'{field}[{index}].competency_id', 'reason': 'unknown_competency_id'})
            ref = item.source_ref
            if valid_ref(ref, chunks):
                continue
            source_chunk = [c for c in chunks if (ref.source_id, ref.chunk_id) == (c.ref.source_id, c.ref.chunk_id)]
            reason = 'quote_not_in_chunk' if source_chunk else 'source_or_chunk_not_in_expected_document'
            issues.append({'field': f'{field}[{index}].source_ref', 'expected_document': kind, 'reason': reason})
    return issues


def validate_sources(bundle, config):
    if len(bundle.documents) != 2 or {d.source.kind for d in bundle.documents} != {'cv', 'jd'}:
        raise CoreError('INVALID_SOURCE_BUNDLE')
    known_chunks = {}
    for doc in bundle.documents:
        if doc.source.source_id != getattr(config, doc.source.kind + '_id'):
            raise CoreError('SOURCE_SCOPE_MISMATCH')
        if not doc.redacted:
            raise CoreError('SOURCE_NOT_REDACTED')
        if not doc.complete or not doc.chunks:
            raise CoreError('SOURCE_INCOMPLETE')
        unique = []
        for chunk in doc.chunks:
            if (chunk.ref.source_id, chunk.ref.version) != (doc.source.source_id, doc.source.version):
                raise CoreError('SOURCE_SCOPE_MISMATCH')
            key = (chunk.ref.source_id, chunk.ref.version, chunk.ref.chunk_id)
            if key in known_chunks:
                if known_chunks[key] != chunk.text:
                    raise CoreError('SOURCE_CHUNK_CHANGED')
            else:
                known_chunks[key] = chunk.text
                unique.append(chunk)
        doc.chunks = unique
    return SourceScope(sources=[d.source for d in bundle.documents])


def validate_repository_documents(documents, bundle):
    """README and code chunks may join an already validated CV/JD bundle.

    Such a document holds only the chunks selected for this session, so it is not
    'complete'; it must still be redacted, internally consistent and use its own IDs.
    """
    taken = {d.source.source_id for d in bundle.documents}
    accepted = []
    for doc in documents:
        if doc.source.kind not in ('readme', 'code') or doc.source.source_id in taken:
            raise CoreError('INVALID_README_SOURCE')
        if not doc.redacted:
            raise CoreError('SOURCE_NOT_REDACTED')
        if not doc.chunks:
            continue
        chunk_ids = [chunk.ref.chunk_id for chunk in doc.chunks]
        if (len(set(chunk_ids)) != len(chunk_ids)
                or any((chunk.ref.source_id, chunk.ref.version) != (doc.source.source_id, doc.source.version)
                       for chunk in doc.chunks)):
            raise CoreError('INVALID_README_SOURCE')
        taken.add(doc.source.source_id)
        accepted.append(doc)
    return accepted


def validate_profile(profile, framework, bundle, config) -> list[str]:
    """Check the required profile fields, then normalize optional CV evidence."""
    known = {c.competency_id for c in framework.competencies}
    ids = [r.competency_id for r in profile.required_competencies]
    if len(ids) != len(set(ids)) or not set(ids).issubset(known):
        raise CoreError('INVALID_PROFILE_COMPETENCY')
    if framework.version == 'unbanked-v1' and set(ids) != known:
        raise CoreError('INVALID_PROFILE_COMPETENCY')
    if (profile.role, profile.target_level) != (config.role, config.level):
        raise CoreError('INVALID_PROFILE_TARGET')
    jd_chunks = [c for d in bundle.documents if d.source.kind == 'jd' for c in d.chunks]
    if (any(not valid_ref(item.source_ref, jd_chunks) for item in profile.required_competencies)
            or any(item.competency_id not in known for item in profile.evidence_in_cv)):
        raise CoreError('INVALID_PROFILE_EVIDENCE')
    cv_documents = [d for d in bundle.documents if d.source.kind == 'cv']
    profile.redacted_fields = sorted({field for d in cv_documents for field in d.redacted_fields})
    profile.injection_detected = any(d.injection_detected for d in cv_documents)
    profile.other_requirements = clean_other_requirements(profile, jd_chunks)
    return normalize_profile_evidence(profile, bundle)


def clean_other_requirements(profile, jd_chunks) -> list[OtherRequirement]:
    """Keep real JD lines that are not quoted yet. They only inform, so a bad one is dropped, not retried."""
    assessed = {item.competency_id for item in profile.required_competencies}
    seen = [' '.join(item.source_ref.quote.casefold().split()) for item in profile.required_competencies]
    kept = []
    for item in profile.other_requirements:
        quote = next((whole_words(found, chunk.text) for chunk in jd_chunks
                      if (found := literal_quote(item.quote, chunk.text))), None)
        text = ' '.join((quote or '').casefold().split())
        if not text or any(text in other for other in seen):
            continue
        seen.append(text)
        kept.append(OtherRequirement(
            quote=quote, competency_id=item.competency_id if item.competency_id in assessed else None))
    return kept[:MAX_OTHER_REQUIREMENTS]


def normalize_profile_evidence(profile, bundle) -> list[str]:
    cv_chunks = [c for d in bundle.documents if d.source.kind == 'cv' for c in d.chunks]
    warnings = []
    evidence = []
    for item in profile.evidence_in_cv:
        if valid_ref(item.source_ref, cv_chunks):
            evidence.append(item)
        else:
            warnings.append(f'PROFILE_EVIDENCE_DROPPED:{item.competency_id}')
    profile.evidence_in_cv = evidence
    strong = {item.competency_id for item in evidence if item.strength == 'strong'}
    profile.gaps_to_probe = [
        item.competency_id for item in profile.required_competencies if item.competency_id not in strong
    ]

    flags, flag_refs = [], []
    if len(profile.red_flags) != len(profile.red_flag_refs):
        warnings.append('PROFILE_RED_FLAG_DROPPED')
    for flag, refs in zip(profile.red_flags, profile.red_flag_refs):
        if flag.strip() and refs and all(valid_ref(ref, cv_chunks) for ref in refs):
            flags.append(flag)
            flag_refs.append(refs)
        else:
            warnings.append('PROFILE_RED_FLAG_DROPPED')
    profile.red_flags, profile.red_flag_refs = flags, flag_refs
    return list(dict.fromkeys(warnings))


def validate_scenario(scenario, profile, bank, bundle, config, *, allocation=None,
                      missing_competency_ids=None, require_grounded_questions=False):
    validate_bank(bank, config)
    questions = scenario.questions
    required = {r.competency_id: r.weight for r in profile.required_competencies}
    if (scenario.role, scenario.level, scenario.duration_min) != (config.role, config.level, config.duration_min):
        raise CoreError('INVALID_SCENARIO_TARGET')
    if allocation is not None:
        actual = check_allocation(scenario, allocation)
        if any(item.bank_question_count for item in allocation):
            phase_issues = phase_problems(actual, allocation)
            if phase_issues:
                raise CoreError('INVALID_SCENARIO_PHASES', detail={
                    'sections': phase_issues,
                    'fix': 'In each section, ask exactly bank_question_count bank questions as written '
                           '(verbatim with source=bank question_id, or a faithful translation with '
                           'source="generated" and based_on) with source_refs=[]. Every other question is '
                           'personalized: source="generated", based_on=a bank anchor, and at least one '
                           'CV, JD or README citation in source_refs.',
                })
        else:
            cited_verbatim = [
                q.question_id for q in questions if q.personalized and q.source != 'generated'
            ]
            if cited_verbatim:
                raise CoreError('INVALID_SCENARIO_PHASES', detail={
                    'cited_verbatim_questions': cited_verbatim,
                    'fix': 'A question with citations in source_refs must set source="generated" '
                           'and based_on=the bank question_id.',
                })
    minimum = 1 if allocation is not None else (config.duration_min + 11) // 12
    if not minimum <= len(questions) <= 12:
        raise CoreError('INVALID_SCENARIO_COUNT')
    if len({q.question_id for q in questions}) != len(questions) or len({' '.join(q.text.casefold().split()) for q in questions}) != len(questions):
        raise CoreError('DUPLICATE_QUESTION')
    bank_language = {q.question_id: q.language for q in bank}
    invalid_language = [
        q.question_id for q in questions
        # Verbatim bank text keeps the bank's language, so it must match the session.
        if (q.source != 'generated' and bank_language.get(q.source, config.language) != config.language)
        or (config.language == 'vi' and not has_vietnamese_diacritics(q.text))
        or (config.language == 'en' and has_vietnamese_prose(q.text))
    ]
    if invalid_language:
        raise CoreError('INVALID_QUESTION_LANGUAGE', detail={
            'question_ids': invalid_language,
            'fix': f'Write these as generated questions in {config.language} with based_on set to the bank '
                   'question_id, keeping the same assessment objective.',
        })
    sections = [s.competency_id for s in scenario.sections]
    if set(sections) != set(required) or len(sections) != len(set(sections)):
        raise CoreError('INVALID_SCENARIO_COVERAGE')
    total = sum(s.time_budget_min for s in scenario.sections)
    if abs(total - config.duration_min) > config.duration_min * .1:
        raise CoreError('INVALID_SCENARIO_TIME')
    counts = Counter(q.competency_id for q in questions)
    if any(counts[a] < counts[b] for a in required for b in required if required[a] > required[b]):
        raise CoreError('INVALID_SCENARIO_WEIGHT')
    known = {q.question_id: q for q in bank}
    banked_competencies = {q.competency_id for q in bank}
    if missing_competency_ids is None:
        missing_competency_ids = set(required) - banked_competencies
    chunks = [c for d in bundle.documents for c in d.chunks]
    for section in scenario.sections:
        for q in section.questions:
            detail = {'question_id': q.question_id, 'competency_id': section.competency_id,
                      'source': q.source, 'based_on': q.based_on,
                      'valid_bank_questions': [item.model_dump() for item in bank
                                               if item.competency_id == section.competency_id]}
            if q.competency_id != section.competency_id:
                raise CoreError('INVALID_QUESTION_SOURCE', detail=dict(detail, reason='question_competency_mismatch'))
            protected_category = has_protected_attribute_question(q.text)
            if protected_category is not None:
                raise CoreError(
                    'INVALID_QUESTION_PROTECTED_ATTRIBUTE',
                    detail=dict(detail, category=protected_category),
                )
            if q.competency_id in banked_competencies or q.competency_id not in missing_competency_ids:
                source_id = q.based_on if q.source == 'generated' else q.source
                original = known.get(source_id)
                if not original or original.competency_id != q.competency_id:
                    raise CoreError('INVALID_QUESTION_SOURCE', detail=dict(detail, reason='missing_or_mismatched_bank_anchor'))
                if q.type != original.type:
                    raise CoreError('QUESTION_TYPE_MISMATCH', detail=dict(detail, expected_type=original.type))
                if q.source == 'generated' and ' '.join(q.text.casefold().split()) == ' '.join(original.text.casefold().split()):
                    raise CoreError('INVALID_QUESTION_VARIANT', detail=detail)
                if q.source != 'generated' and (q.based_on is not None or q.text != original.text):
                    raise CoreError('INVALID_QUESTION_VARIANT', detail=detail)
            elif q.source != 'generated' or q.based_on is not None:
                raise CoreError('INVALID_QUESTION_SOURCE', detail=dict(detail, reason='unexpected_bank_anchor'))
            invalid_refs = [ref.model_dump() for ref in q.source_refs if not valid_ref(ref, chunks)]
            if invalid_refs:
                raise CoreError('INVALID_QUESTION_SOURCE', detail=dict(detail, reason='invalid_document_citation', invalid_source_refs=invalid_refs))
            if (require_grounded_questions and q.source == 'generated' and not q.source_refs and not q.recheck
                    and not is_translation(q, known.get(q.based_on), config.language)):
                raise CoreError('SCENARIO_NOT_GROUNDED', detail=detail)


def check_allocation(scenario, allocation) -> dict:
    """Sections must match the allocation exactly; return them by competency."""
    actual = {section.competency_id: section for section in scenario.sections}
    if (len(actual) != len(scenario.sections) or len(actual) != len(allocation)
            or any(item.competency_id not in actual
                   or len(actual[item.competency_id].questions) != item.question_count
                   or not math.isclose(actual[item.competency_id].time_budget_min, item.time_budget_min,
                                       rel_tol=0, abs_tol=1e-6)
                   for item in allocation)):
        raise CoreError('INVALID_SCENARIO_ALLOCATION', detail={
            'actual': [{'competency_id': s.competency_id, 'question_count': len(s.questions),
                        'time_budget_min': s.time_budget_min} for s in scenario.sections],
            'required': [item.model_dump(include={'competency_id', 'question_count', 'time_budget_min'})
                         for item in allocation],
        })
    return actual


def rejection_summary(error, limit: int = 1500) -> str | None:
    """A short, loggable account of why a scenario was rejected (which questions, which checks)."""
    detail = error.detail if isinstance(error.detail, dict) else {}
    if not detail:
        return None
    if error.code == 'INVALID_SCENARIO_REVIEW':
        checks = ('competency_ok', 'level_ok', 'anchor_ok', 'evidence_ok')
        brief = {
            'question_issues': [
                {'question_id': issue.get('question_id'),
                 'failed': [key for key in checks if issue.get(key) is False]
                 + (['protected_attribute_question'] if issue.get('protected_attribute_question') else [])
                 + ([f"duplicate_of:{issue['duplicate_of']}"] if issue.get('duplicate_of') else []),
                 'reason': issue.get('reason')}
                for issue in detail.get('question_issues', [])],
            'unprobed_competency_ids': detail.get('unprobed_competency_ids', []),
        }
    else:
        brief = {key: value for key, value in detail.items() if key not in {'valid_bank_questions', 'fix'}}
    return json.dumps(brief, ensure_ascii=False, default=str)[:limit]


def phase_problems(sections_by_id, allocation) -> list[dict]:
    """Sections whose split between bank-as-written and personalized questions is wrong."""
    problems = []
    for item in allocation:
        questions = sections_by_id[item.competency_id].questions
        as_written = [q.question_id for q in questions if not q.personalized]
        # A cited question must adapt its anchor; verbatim bank wording is not personalized.
        cited_verbatim = [q.question_id for q in questions if q.personalized and q.source != 'generated']
        if len(as_written) != item.bank_question_count or cited_verbatim:
            problems.append({'competency_id': item.competency_id,
                             'bank_question_count': item.bank_question_count,
                             'bank_questions_as_written': as_written,
                             'personalized_question_count': item.question_count - item.bank_question_count,
                             'cited_verbatim_questions': cited_verbatim})
    return problems


def validate_bank(bank, config, competency_ids=None):
    if (len({q.question_id for q in bank}) != len(bank)
            or any(not q.question_id or q.question_id == 'generated' or not q.text or not q.bank_version
                   for q in bank)):
        raise CoreError('INVALID_QUESTION_BANK')
    if any(q.level != config.level
           or (competency_ids is not None and q.competency_id not in competency_ids) for q in bank):
        raise CoreError('QUESTION_BANK_METADATA_MISMATCH')


def validate_scenario_review(scenario, review, gaps, fixed_question_ids=frozenset(),
                             *, reviewable_fixed_ids=frozenset()):
    """fixed_question_ids: immutable verbatim bank questions chosen by the application.
    reviewable_fixed_ids: translated bank openers (source='generated') that can be demoted to
    the planner if review rejects them."""
    questions = {q.question_id: q for q in scenario.questions}
    reviewed = Counter(check.question_id for check in review.questions)
    missing = sorted(questions.keys() - reviewed.keys())
    unexpected = sorted(reviewed.keys() - questions.keys())
    repeated = sorted(key for key, count in reviewed.items() if count > 1)
    if missing or unexpected or repeated:
        raise CoreError('INVALID_SCENARIO_REVIEW', detail={
            'missing_question_ids': missing,
            'unexpected_question_ids': unexpected,
            'repeated_question_ids': repeated,
        })

    issues = []
    probed = set()
    rejected_opener_ids: list[str] = []
    for check in review.questions:
        if check.gap_probe_ok:
            probed.add(questions[check.question_id].competency_id)
        if check.question_id in fixed_question_ids:
            continue
        if (not (check.competency_ok and check.level_ok and check.anchor_ok and check.evidence_ok)
                or check.protected_attribute_question or check.duplicate_of is not None):
            issue = check.model_dump()
            if check.duplicate_of is not None and (
                check.duplicate_of == check.question_id or check.duplicate_of not in questions
            ):
                issue['invalid_duplicate_reference'] = True
            issues.append(issue)
            if check.question_id in reviewable_fixed_ids:
                rejected_opener_ids.append(check.question_id)
    editable_competencies = {
        q.competency_id for q in scenario.questions if q.question_id not in fixed_question_ids
    }
    uncovered = [key for key in gaps if key in editable_competencies and key not in probed]
    immutable_or_opener = set(fixed_question_ids) | set(reviewable_fixed_ids)
    for key in uncovered:
        comp_questions = [q for q in scenario.questions if q.competency_id == key]
        if comp_questions and all(q.question_id in immutable_or_opener for q in comp_questions):
            rejected_opener_ids.extend(
                q.question_id for q in comp_questions if q.question_id in reviewable_fixed_ids
            )
    if issues or uncovered:
        detail = {
            'question_issues': issues, 'unprobed_competency_ids': uncovered,
        }
        if rejected_opener_ids:
            detail['rejected_opener_ids'] = sorted(set(rejected_opener_ids))
        raise CoreError('INVALID_SCENARIO_REVIEW', detail=detail)


# -- CV/JD mix -----------------------------------------------------------------------------
# Questions grounded in the CV probe the candidate's own work; questions grounded in the JD
# probe what the job needs. A scenario should use both about equally and alternate them, not
# ask every CV question first and leave the JD for the end. A README of a repository linked in
# the CV describes the candidate's own project, so it counts on the CV side of that balance.
SOURCE_ORDER = ('cv', 'jd')
# So do passages of its code.
BALANCE_SIDE = {'cv': 'cv', 'jd': 'jd', 'readme': 'cv', 'code': 'cv'}
# At most this many CV-side question slots are planned on a README or code; the CV itself stays primary.
MAX_README_QUESTIONS = 2


def source_kinds(bundle) -> dict[str, str]:
    return {document.source.source_id: document.source.kind for document in bundle.documents}


def question_source_kind(question, kinds: dict[str, str]) -> str | None:
    """The source a question is grounded in: the kind of its first citation, if any."""
    for ref in question.source_refs:
        kind = kinds.get(ref.source_id)
        if kind:
            return kind
    return None


def question_side(question, kinds: dict[str, str]) -> str | None:
    """'cv' or 'jd': the side of the CV/JD balance a question's grounding falls on."""
    return BALANCE_SIDE.get(question_source_kind(question, kinds))


def plan_source_mix(allocation, kinds: dict[str, str],
                    readme_competencies=(), max_readme: int = MAX_README_QUESTIONS,
                    *, cv_competencies: set[str] | None = None,
                    code_competencies=()) -> dict[str, list[str]]:
    """Target source per personalized question slot, alternating CV/JD across the scenario.

    Sections without CV evidence are planned on JD only so the planner never grafts an
    unrelated CV passage onto a gap competency. When README chunks were found for some
    competencies, the first CV slot of up to max_readme of them is planned on the README.
    """
    present = [kind for kind in SOURCE_ORDER if kind in {BALANCE_SIDE.get(v) for v in kinds.values()}]
    if len(present) < 2:
        return {}
    plan, index = {}, 0
    for item in allocation:
        # Only personalized slots are grounded; bank questions asked as written cite nothing.
        slots = item.question_count - getattr(item, 'bank_question_count', 0)
        if slots > 0:
            if cv_competencies is not None and item.competency_id not in cv_competencies:
                plan[item.competency_id] = ['jd'] * slots
            else:
                plan[item.competency_id] = [present[(index + slot) % 2] for slot in range(slots)]
                index += slots
    # Code comes before READMEs: what the candidate built says more than how they describe it.
    code_slots = 0
    for competency_id in dict.fromkeys(code_competencies):
        slots = plan.get(competency_id, [])
        if code_slots < MAX_README_QUESTIONS and 'cv' in slots:
            slots[slots.index('cv')] = 'code'
            code_slots += 1
    first = next((key for key in code_competencies if key in plan), None)
    if not code_slots and first:
        # The alternation left only JD slots there: trade places with a CV slot elsewhere.
        donor = next((slots for slots in plan.values() if 'cv' in slots), None)
        if donor:
            donor[donor.index('cv')] = 'jd'
        plan[first][0] = 'code'
        code_slots = 1
    remaining = min(max_readme, MAX_README_QUESTIONS - code_slots) if 'readme' in kinds.values() else 0
    for competency_id in dict.fromkeys(readme_competencies):
        slots = plan.get(competency_id, [])
        if remaining and 'cv' in slots:
            slots[slots.index('cv')] = 'readme'
            remaining -= 1
    return plan


def source_balance_issues(scenario, kinds: dict[str, str],
                          *, cv_competencies: set[str] | None = None) -> dict | None:
    """Sections or a scenario that lean on one source by more than one question."""
    if len({BALANCE_SIDE.get(v) for v in kinds.values()} & set(SOURCE_ORDER)) < 2:
        return None
    checked_sections = [
        section for section in scenario.sections
        if cv_competencies is None or section.competency_id in cv_competencies
    ]
    if not checked_sections:
        return None

    def grounded(questions):
        return [q for q in questions if q.source_refs]  # bank questions asked as written cite nothing

    def over(questions):
        counts = Counter(question_side(q, kinds) for q in questions)
        cap = math.ceil(len(questions) / 2)
        return {kind: counts[kind] for kind in SOURCE_ORDER if counts[kind] > cap}, counts

    problems = []
    for section in checked_sections:
        excess, counts = over(grounded(section.questions))
        if excess:
            problems.append({'competency_id': section.competency_id,
                             'counts': {kind: counts[kind] for kind in SOURCE_ORDER},
                             'max_per_source': math.ceil(len(grounded(section.questions)) / 2)})
    checked_questions = [q for section in checked_sections for q in section.questions]
    excess, counts = over(grounded(checked_questions))
    if not problems and not excess:
        return None
    return {
        'sections': problems,
        'scenario_counts': {kind: counts[kind] for kind in SOURCE_ORDER},
        'max_per_source': math.ceil(len(grounded(checked_questions)) / 2),
        'question_sources': {q.question_id: question_source_kind(q, kinds) for q in checked_questions},
        'fix': 'Ground about half of the personalized questions in each section with CV evidence on the CV and '
               'half on the JD, following source_plan: put a chunk of the planned source first in source_refs '
               'and build the question from that chunk. Sections without CV evidence stay on JD. A README chunk counts as CV.',
    }


def repository_usage_issue(kind: str, scenario, kinds: dict[str, str], source_plan: dict[str, list[str]],
                           chunks) -> dict | None:
    """Slots of this kind were planned but no question cites such a chunk: what the planner should fix."""
    planned = {key: [index for index, planned_kind in enumerate(slots) if planned_kind == kind]
               for key, slots in source_plan.items() if kind in slots}
    if not planned or any(kinds.get(ref.source_id) == kind
                          for q in scenario.questions for ref in q.source_refs):
        return None
    return {
        f'{kind}_slots': planned,
        f'{kind}_chunks': [{'source_id': c.ref.source_id, 'version': c.ref.version, 'chunk_id': c.ref.chunk_id,
                           'label': c.label} for c in chunks if kinds.get(c.ref.source_id) == kind],
        'fix': f'Ground at least one personalized question of a section in {kind}_slots in one of these chunks: '
               'put that chunk first in source_refs, quote its text, and ask about '
               + ('what that code does and the decision behind it, following code_findings.' if kind == 'code' else
                  'the design decision, component, data flow or result it describes and the candidate\'s part in it.'),
    }


def interleave_by_source(scenario, kinds: dict[str, str]) -> None:
    """Reorder questions inside each section so CV- and JD-grounded questions alternate.

    Questions of the same source keep their relative order (fundamentals before applied), and
    the alternation carries over from one section to the next. README questions count as CV.
    """
    previous = None
    for section in scenario.sections:
        remaining = list(section.questions)
        ordered = []
        while remaining:
            # An ungrounded question differs from any source, so it never blocks the alternation.
            pick = next((q for q in remaining if question_side(q, kinds) != previous), remaining[0])
            remaining.remove(pick)
            ordered.append(pick)
            previous = question_side(pick, kinds) or previous
        section.questions = ordered
