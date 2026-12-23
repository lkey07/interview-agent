import re
import unicodedata

from .contracts import (
    CompetencyProfile,
    OtherRequirement,
    ProfileEvidence,
    Requirement,
    SourceRef,
    SourceScope,
)
from .errors import CoreError
from .language import (
    MAX_QUESTION_WORDS,
    has_vietnamese_diacritics,
    has_vietnamese_prose,
    too_long_to_hear,
)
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


def whole_lines(quote: str, text: str) -> str:
    """The lines of the text that a quote was taken from."""
    start = text.index(quote)
    end = text.find('\n', start + len(quote))
    return text[text.rfind('\n', 0, start) + 1:end if end >= 0 else len(text)].strip()


def locate(quote: str, chunks) -> SourceRef | None:
    """Where a passage says this, with the passage's own wording."""
    for chunk in chunks:
        if exact := literal_quote(quote.strip(), chunk.text):
            return chunk.ref.model_copy(update={'quote': whole_words(exact, chunk.text)})
    return None


def question_problem(text: str, language: str, *, quote: str = '') -> str | None:
    """Why the interviewer cannot ask this question as it is, if it cannot. ``quote`` may be in any language."""
    wrong_language = (not has_vietnamese_diacritics(text) if language == 'vi'
                      else has_vietnamese_prose(text, excluded_spans=(quote,)))
    if wrong_language:
        return f'Write the question in {"Vietnamese with full diacritics" if language == "vi" else "English"}.'
    if has_protected_attribute_question(text):
        return 'The question must not touch a protected personal attribute.'
    if too_long_to_hear(text):
        return f'The question is read aloud: ask for one thing in at most {MAX_QUESTION_WORDS[language]} words.'
    return None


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


def build_profile(draft, framework, bundle, config) -> tuple[CompetencyProfile, list[str], list[str]]:
    """The profile with the place of every quote, its warnings, and what the model has to repair in the draft.

    A requirement that is wrong is left out, so the profile can be used without the repair.
    """
    known = [item.competency_id for item in framework.competencies]
    documents = {doc.source.kind: doc for doc in bundle.documents}
    problems: list[str] = []
    required: dict[str, Requirement] = {}
    for item in draft.required_competencies:
        ref = locate(item.quote, documents['jd'].chunks)
        if item.competency_id not in known:
            problems.append(f'{item.competency_id} is not a competency_id of framework.')
        elif ref is None:
            problems.append(f'The JD does not contain the quote of {item.competency_id}.')
        else:
            required.setdefault(item.competency_id, Requirement(
                competency_id=item.competency_id, weight=item.weight, source_ref=ref))
    if framework.version == 'unbanked-v1':
        problems += [f'{key} is missing in required_competencies.' for key in known if key not in required]
    warnings, evidence = [], []
    for item in draft.evidence_in_cv:
        if ref := locate(item.quote, documents['cv'].chunks):
            evidence.append(ProfileEvidence(competency_id=item.competency_id if item.competency_id in required else None,
                                            source_ref=ref, strength=item.strength))
        else:
            warnings.append(f'PROFILE_EVIDENCE_DROPPED:{item.competency_id}')
    profile = CompetencyProfile(
        role=config.role, target_level=config.level, required_competencies=list(required.values()),
        other_requirements=draft.other_requirements, evidence_in_cv=evidence,
        redacted_fields=sorted(set(documents['cv'].redacted_fields)),
        injection_detected=documents['cv'].injection_detected)
    profile.other_requirements = clean_other_requirements(profile, documents['jd'].chunks)
    return profile, list(dict.fromkeys(warnings)), problems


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
        kept.append(item.model_copy(update={
            'quote': quote, 'competency_id': item.competency_id if item.competency_id in assessed else None}))
    return kept[:MAX_OTHER_REQUIREMENTS]


def validate_bank(bank, config, competency_ids=None):
    if (len({q.question_id for q in bank}) != len(bank)
            or any(not q.question_id or q.question_id == 'generated' or not q.text or not q.bank_version
                   for q in bank)):
        raise CoreError('INVALID_QUESTION_BANK')
    if any(q.level != config.level
           or (competency_ids is not None and q.competency_id not in competency_ids) for q in bank):
        raise CoreError('QUESTION_BANK_METADATA_MISMATCH')
