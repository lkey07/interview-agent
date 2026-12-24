"""Long-term memory privacy guard, retention utilities, and progress calculations."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from .contracts import (
    CandidateMemory,
    CompetencyProgressPoint,
    CompetencyProgressTrend,
    JobReadiness,
    JobTarget,
    MemorySessionRecord,
    ProgressDashboard,
    ReadinessItem,
    SessionKind,
    ToldNote,
)
from .design_problems import is_design_side
from .errors import CoreError
from .job_lines import is_job_line, same_line
from .live_problems import is_live_side
from .story_topics import is_story_topic

DEFAULT_RETENTION_DAYS = 90
WEAK_SCORE_THRESHOLD = 3
MAX_JOB_TARGETS = 5
MAX_TOLD = 20
# Used for roles outside the catalog: what they mean depends on the job description, so a score
# says nothing about another one.
JD_ONLY_COMPETENCIES = frozenset({'jd_knowledge', 'jd_application'})
# Left by this module or by the redaction of uploaded documents.
_REMOVED = re.compile(r'\[(?:REDACTED|EMAIL|PHONE|NAME|PROFILE_URL|ID_NUMBER|DOB|ADDRESS|PERSONAL_INFO)\]')

ALLOWED_MEMORY_TOP_KEYS = frozenset({
    'candidate_id',
    'target_role',
    'target_level',
    'weak_competencies',
    'sessions',
    'improvement_plan',
    'candidate_note',
    'job_targets',
    'told',
    'retention_days',
    'updated_at',
    'expires_at',
})

ALLOWED_SESSION_KEYS = frozenset({
    'session_id',
    'date',
    'role',
    'level',
    'scores',
    'average_score',
    'mode',
    'kind',
    'jd_id',
    'problems',
})

FORBIDDEN_PII_KEY_TOKENS = (
    'name',
    'ho_ten',
    'full_name',
    'email',
    'phone',
    'sdt',
    'mobile',
    'address',
    'dia_chi',
    'dob',
    'birth',
    'age',
    'tuoi',
    'gender',
    'gioi_tinh',
    'hometown',
    'que_quan',
    'religion',
    'ton_giao',
    'ethnicity',
    'dan_toc',
    'marital',
    'hon_nhan',
    'photo',
    'avatar',
    'cccd',
    'cmnd',
    'passport',
    'cv_text',
    'raw_cv',
    'resume',
    'transcript',
)

_EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
_PHONE_INTL = re.compile(r'(?<![\w+])\+\d{1,3}[\s.\-]?\(?\d{1,4}\)?(?:[\s.\-]?\d{2,4}){2,4}(?!\d)')
_PHONE_VN = re.compile(r'(?<![\w.])0\d{2,3}(?:[\s.\-]?\d{3,4}){2}(?!\d)')
_ID_LABELED = re.compile(
    r'(?:cccd|cmnd|cmt|căn cước(?: công dân)?|chứng minh(?: nhân dân)?|passport|hộ chiếu|id number)'
    r'[^\n\d]{0,20}\d[\d\s.\-]{7,14}\d',
    re.IGNORECASE,
)
_PROFILE_URL = re.compile(
    r'(?:https?://)?(?:www\.)?'
    r'(?:linkedin\.com/in/|facebook\.com/|fb\.com/|zalo\.me/|t\.me/|instagram\.com/|twitter\.com/|x\.com/)[\w\-.%/]*',
    re.IGNORECASE,
)
_SURNAMES = (
    r'Nguyễn|Trần|Lê|Phạm|Hoàng|Huỳnh|Phan|Vũ|Võ|Đặng|Bùi|Đỗ|Hồ|Ngô|Dương|Lý|Đinh|'
    r'Trương|Đoàn|Trịnh|Lưu|Quách|Lương|Tạ|Phùng|Mạc|Triệu|Vương|Kiều|Tăng|Lâm|Hà|Mai|Cao|Thái|Châu|Tô|Hứa'
)
_SELF_NAME = re.compile(
    r'\b(?:họ\s*(?:và\s*)?tên|tên\s*(?:tôi|em|mình|đầy\s*đủ)\s*(?:là)?|tôi\s+tên\s*(?:là)?|'
    r'em\s+tên\s*(?:là)?|mình\s+tên\s*(?:là)?|full\s*name|my\s*name\s*is)\s*[:\-–]?\s*[^\n,.;!?]{2,60}',
    re.IGNORECASE,
)
_SELF_SURNAME = re.compile(
    rf'\b(?:em|tôi|mình|cháu|con)\s+là\s+(?:{_SURNAMES})\s+[A-ZÀ-Ỹ][^\W\d_]+(?:\s+[A-ZÀ-Ỹ][^\W\d_]+){{0,3}}\b',
    re.IGNORECASE,
)
_DOB_OR_AGE = re.compile(
    r'\b(?:ngày\s*sinh|sinh\s*ngày|sinh\s*năm|năm\s*sinh|date\s*of\s*birth|dob|birthday|born\s*(?:in|on))'
    r'\s*[:\-–]?\s*(?:\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}|\d{4})\b'
    r'|\b(?:\d{1,2}\s*(?:tuổi|years?\s*old)|tuổi\s*[:\-–]\s*\d{1,2}|(?<!-)age\s*[:\-–]?\s*\d{1,2})\b',
    re.IGNORECASE,
)
_GENDER = re.compile(
    r'\b(?:giới\s*tính|gender|sex)\s*[:\-–]\s*[^\n,.;!?]{1,25}'
    r'|\b(?:tôi|em|mình)\s+là\s+(?:nam|nữ|phụ\s*nữ|đàn\s*ông)\b'
    r'|\bI\s+am\s+(?:a\s+)?(?:male|female|man|woman)\b',
    re.IGNORECASE,
)
_MARITAL = re.compile(
    r'\b(?:tình\s*trạng\s*hôn\s*nhân|marital\s*status)\s*[:\-–]\s*[^\n,.;!?]{1,30}'
    r'|\b(?:đã\s*kết\s*hôn|độc\s*thân|ly\s*hôn|đang\s*mang\s*thai|mới\s*sinh\s*con|có\s*\d+\s*con|'
    r'(?:đang\s+)?nghỉ\s*(?:thai\s*sản|sinh)|(?:mẹ|bố)\s*đơn\s*thân|mẹ\s*bỉm(?:\s*sữa)?|'
    r'married|divorced|pregnant|(?:maternity|paternity|parental)\s+leave)\b',
    re.IGNORECASE,
)
_ETHNIC_GROUPS = (
    r"Kinh|Tày|Thái|Mường|Khmer|Khơ\s?me|Hoa|Nùng|H['’]?\s?Mông|Mông|Dao|Gia\s?Rai|Ê\s?Đê|Ba\s?Na|"
    r'Chăm|Sán\s?Dìu|Sán\s?Chay|Xơ\s?Đăng|Cơ\s?Ho|Hrê|Raglai|Thổ|Giáy|Hmong'
)
# Not "to address the bottleneck", "IP address" or "địa chỉ IP": feedback about an interview is full of them.
_ADDRESS_HOMETOWN = re.compile(
    r'\b(?:địa\s*chỉ(?!\s*(?:IP|MAC|URL|web|API|máy|mạng|bộ\s*nhớ|ô\s*nhớ|ảo|vật\s*lý|đích|nguồn)\b)'
    r'(?:\s*thường\s*trú|\s*liên\s*hệ)?|quê\s*quán|quê\s*(?:tôi|em|mình)?\s*ở|'
    r'nơi\s*ở(?:\s*hiện\s*tại)?|sống\s*tại|(?<!ip\s)(?<!mac\s)address\s*[:\-–]|'
    r'(?:my|home|current|permanent|residential|postal)\s+address(?:\s+is)?|hometown)\s*[:\-–]?\s*[^\n.;!?]{2,80}'
    r'|\b(?:em|tôi|mình)\s+là\s+người\s+[A-ZÀ-Ỹ][^\n,.;!?]{1,40}',
    re.IGNORECASE,
)
_RELIGION_ETHNICITY = re.compile(
    r'\b(?:tôn\s*giáo|dân\s*tộc|theo\s*đạo|religion|ethnicity)\s*[:\-–]?\s*[^\n,.;!?]{1,40}'
    rf'|\b(?:Phật\s*tử|Công\s*giáo|Tin\s*Lành|Hồi\s*giáo|đạo\s*(?:Phật|Thiên\s*Chúa|Công\s*giáo|Tin\s*Lành|Hồi)|'
    rf'người\s+(?:{_ETHNIC_GROUPS}))\b',
    re.IGNORECASE,
)

_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('email', _EMAIL),
    ('phone', _PHONE_INTL),
    ('phone', _PHONE_VN),
    ('id_number', _ID_LABELED),
    ('profile_url', _PROFILE_URL),
    ('name', _SELF_NAME),
    ('name', _SELF_SURNAME),
    ('dob_or_age', _DOB_OR_AGE),
    ('gender', _GENDER),
    ('marital_status', _MARITAL),
    ('religion_or_ethnicity', _RELIGION_ETHNICITY),
    ('address_or_hometown', _ADDRESS_HOMETOWN),
)

_CV_EXPLICIT_HEADER = re.compile(r'\b(?:curriculum\s+vitae|sơ\s+yếu\s+lý\s+lịch)\b', re.IGNORECASE)
_CV_SECTION_HEADERS = (
    re.compile(r'^(?:#{1,3}\s*)?(?:học\s+vấn|education)\b', re.IGNORECASE | re.MULTILINE),
    re.compile(r'^(?:#{1,3}\s*)?(?:kinh\s+nghiệm(?:\s+làm\s+việc)?|work\s+experience|experience)\b', re.IGNORECASE | re.MULTILINE),
    re.compile(r'^(?:#{1,3}\s*)?(?:kỹ\s+năng|skills)\b', re.IGNORECASE | re.MULTILINE),
    re.compile(r'^(?:#{1,3}\s*)?(?:dự\s+án|projects)\b', re.IGNORECASE | re.MULTILINE),
    re.compile(r'^(?:#{1,3}\s*)?(?:chứng\s+chỉ|certifications?)\b', re.IGNORECASE | re.MULTILINE),
    re.compile(r'^(?:#{1,3}\s*)?(?:mục\s+tiêu\s+nghề\s+nghiệp|career\s+objective|summary)\b', re.IGNORECASE | re.MULTILINE),
)

_OPAQUE_OR_TIME_KEYS = frozenset({
    'candidate_id', 'session_id', 'date', 'updated_at', 'expires_at',
    'jd_id', 'last_practiced', 'interview_date', 'note_id',
})


def iso_from_timestamp(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=UTC).isoformat()


def parse_iso_timestamp(value: str) -> float:
    normalized = value.strip()
    if normalized.endswith('Z'):
        normalized = normalized[:-1] + '+00:00'
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.timestamp()


def is_memory_expired(memory: CandidateMemory, now_ts: float) -> bool:
    try:
        return parse_iso_timestamp(memory.expires_at) <= now_ts
    except (ValueError, TypeError):
        return False


def looks_like_raw_cv(text: str) -> bool:
    if not text or len(text) < 80:
        return False
    if _CV_EXPLICIT_HEADER.search(text):
        return True
    lines = text.splitlines()
    if len(lines) < 4:
        return False
    matched_sections = sum(1 for pattern in _CV_SECTION_HEADERS if pattern.search(text))
    return matched_sections >= 3


def sanitize_memory_text(text: str) -> tuple[str, list[str]]:
    """Strip raw CV blocks and PII/protected attributes from memory strings."""
    if not text:
        return '', []
    categories: set[str] = set()
    cleaned = text
    if looks_like_raw_cv(cleaned):
        categories.add('raw_cv')
        return '', ['raw_cv']
    for category, pattern in _PII_PATTERNS:
        if pattern.search(cleaned):
            categories.add(category)
            cleaned = pattern.sub('[REDACTED]', cleaned)
    cleaned = re.sub(r'[ \t]{2,}', ' ', cleaned)
    cleaned = re.sub(r'\n{3,}', '\n\n', cleaned).strip()
    return cleaned, sorted(categories)


def sanitize_memory(memory: CandidateMemory) -> tuple[CandidateMemory, list[str]]:
    """Return a PII-free copy of CandidateMemory and all redacted category names."""
    all_categories: set[str] = set()

    clean_role, role_cats = sanitize_memory_text(memory.target_role)
    all_categories.update(role_cats)
    if '[REDACTED]' in clean_role:
        clean_role = clean_role.replace('[REDACTED]', '').strip(' ,;-')

    clean_weak: list[str] = []
    seen_weak: set[str] = set()
    for item in memory.weak_competencies:
        cleaned_item, item_cats = sanitize_memory_text(item)
        all_categories.update(item_cats)
        if not cleaned_item or '[REDACTED]' in cleaned_item or cleaned_item in seen_weak:
            continue
        seen_weak.add(cleaned_item)
        clean_weak.append(cleaned_item)

    clean_plan, plan_cats = sanitize_memory_text(memory.improvement_plan)
    all_categories.update(plan_cats)
    if len(clean_plan) > 4000:
        clean_plan = clean_plan[:4000].rstrip()
    clean_note, note_cats = sanitize_memory_text(memory.candidate_note)
    all_categories.update(note_cats)

    clean_sessions: list[MemorySessionRecord] = []
    for session in memory.sessions:
        session_role, s_cats = sanitize_memory_text(session.role)
        all_categories.update(s_cats)
        if '[REDACTED]' in session_role or not session_role:
            session_role = clean_role or 'Software role'
        clean_scores: dict[str, int] = {}
        for comp_id, score in session.scores.items():
            clean_cid, c_cats = sanitize_memory_text(comp_id)
            all_categories.update(c_cats)
            if clean_cid and '[REDACTED]' not in clean_cid:
                clean_scores[clean_cid] = score
        clean_sessions.append(
            session.model_copy(update={'role': session_role, 'scores': clean_scores})
        )

    clean_targets: list[JobTarget] = []
    for target in memory.job_targets:
        target_role, t_cats = sanitize_memory_text(target.role)
        all_categories.update(t_cats)
        if '[REDACTED]' in target_role or not target_role:
            target_role = clean_role or 'Software role'

        def clean_quotes(quotes: list[str]) -> list[str]:
            kept = []
            for quote in quotes:
                cleaned_quote, q_cats = sanitize_memory_text(quote)
                all_categories.update(q_cats)
                # A job description can carry a recruiter's contact; such a line is not worth showing.
                if cleaned_quote and not _REMOVED.search(cleaned_quote):
                    kept.append(cleaned_quote)
            return kept

        clean_targets.append(target.model_copy(update={
            'role': target_role,
            'requirements': [item.model_copy(update={
                'quote': next(iter(clean_quotes([item.quote])), ''),
                'more_quotes': clean_quotes(item.more_quotes),
            }) for item in target.requirements],
            'uncovered': clean_quotes(target.uncovered),
        }))

    clean_told: list[ToldNote] = []
    for note in memory.told:
        text, n_cats = sanitize_memory_text(note.text)
        all_categories.update(n_cats)
        if text and not _REMOVED.search(text):
            clean_told.append(note.model_copy(update={'text': text}))

    cleaned = memory.model_copy(update={
        'target_role': clean_role,
        'weak_competencies': clean_weak,
        'improvement_plan': clean_plan,
        'candidate_note': clean_note[:1000].rstrip(),
        'sessions': clean_sessions,
        'job_targets': clean_targets,
        'told': clean_told,
    })
    return cleaned, sorted(all_categories)


def _scan_string_for_pii(value: str, path: str, violations: list[str]) -> None:
    if looks_like_raw_cv(value):
        violations.append(f'{path}:raw_cv')
    for category, pattern in _PII_PATTERNS:
        if pattern.search(value):
            violations.append(f'{path}:{category}')


def audit_memory_pii(payload: CandidateMemory | dict[str, Any]) -> list[str]:
    """Verify long-term memory contains no extra PII keys, protected attributes, or raw CV text."""
    data = payload.model_dump(mode='json') if isinstance(payload, CandidateMemory) else dict(payload)
    violations: list[str] = []

    for key in data:
        if key not in ALLOWED_MEMORY_TOP_KEYS:
            violations.append(f'unexpected_key:{key}')
            lowered = str(key).strip().casefold()
            if any(token in lowered for token in FORBIDDEN_PII_KEY_TOKENS):
                violations.append(f'forbidden_pii_key:{key}')

    for idx, session in enumerate(data.get('sessions') or []):
        if not isinstance(session, dict):
            violations.append(f'sessions[{idx}]:invalid_type')
            continue
        for key in session:
            if key not in ALLOWED_SESSION_KEYS:
                violations.append(f'sessions[{idx}].unexpected_key:{key}')
                lowered = str(key).strip().casefold()
                if any(token in lowered for token in FORBIDDEN_PII_KEY_TOKENS):
                    violations.append(f'sessions[{idx}].forbidden_pii_key:{key}')

    def walk(node: Any, path: str, key_name: str = '') -> None:
        if isinstance(node, str):
            if key_name in _OPAQUE_OR_TIME_KEYS:
                return
            _scan_string_for_pii(node, path, violations)
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                walk(item, f'{path}[{idx}]', key_name)
        elif isinstance(node, dict):
            for k, v in node.items():
                walk(v, f'{path}.{k}' if path else str(k), str(k))

    walk(data, '')
    return sorted(set(violations))


def topic_kind(competency_id: str) -> SessionKind:
    """The kind of interview that scores this."""
    if is_story_topic(competency_id):
        return 'behavioral'
    if is_design_side(competency_id):
        return 'system_design'
    return 'live_code' if is_live_side(competency_id) else 'technical'


def weak_for_any_role(weak: list[str]) -> list[str]:
    """What stays weak when the target role changes.

    Soft skills, solving problems in code and designing systems are the same for every role; a line belongs to its job description.
    """
    return [cid for cid in weak if topic_kind(cid) != 'technical' or is_job_line(cid)]


def _with_earlier(target: JobTarget, before: JobTarget, kind: SessionKind) -> JobTarget:
    """Each kind of interview covers its own lines of the same job description.

    The new interview replaces what an earlier one of its kind found; what the other kinds cover stays, and so
    do the lines that were asked as topics of their own. A line is open only while nothing covers it.
    """
    others = [item for item in before.requirements if topic_kind(item.competency_id) != kind]
    now = {item.competency_id for item in target.requirements}
    asked = [item for item in before.requirements
             if item not in others and is_job_line(item.competency_id) and item.competency_id not in now]
    if not others and not asked:
        return target
    requirements = [*target.requirements, *others, *asked]
    seen = [quote for item in requirements for quote in (item.quote, *item.more_quotes) if quote]
    uncovered = []
    for line in (*target.uncovered, *(before.uncovered if others else [])):
        if not any(same_line(line, other) for other in seen):
            seen.append(line)
            uncovered.append(line)
    return target.model_copy(update={'requirements': requirements, 'uncovered': uncovered})


def merge_session_into_memory(
    existing: CandidateMemory | None,
    *,
    candidate_id: str,
    session: MemorySessionRecord,
    improvement_plan_text: str,
    now_ts: float,
    job_target: JobTarget | None = None,
    told: Sequence[tuple[str, str]] = (),  # Topic and text of each new note.
    weak_threshold: int = WEAK_SCORE_THRESHOLD,
    default_retention_days: int = DEFAULT_RETENTION_DAYS,
) -> CandidateMemory:
    """Merge a completed session into long-term candidate memory cleanly and without PII."""
    retention_days = existing.retention_days if existing else default_retention_days
    existing_sessions = list(existing.sessions) if existing else []
    merged_sessions: list[MemorySessionRecord] = [
        item for item in existing_sessions if item.session_id != session.session_id
    ]
    merged_sessions.append(session)
    merged_sessions.sort(key=lambda item: item.date)

    role_changed = bool(
        existing
        and existing.target_role
        and existing.target_role.strip().casefold() != session.role.strip().casefold()
    )

    weak = existing.weak_competencies if existing else []
    weak_set = set(weak_for_any_role(weak) if role_changed else weak)
    for competency_id, score in session.scores.items():
        if score <= weak_threshold:
            weak_set.add(competency_id)
        else:
            weak_set.discard(competency_id)

    clean_plan = improvement_plan_text.strip()
    if not clean_plan and existing and not role_changed:
        clean_plan = existing.improvement_plan

    job_targets = list(existing.job_targets) if existing else []
    if job_target is not None:
        same = next((item for item in job_targets if item.jd_id == job_target.jd_id), None)
        if same is not None:
            job_target = _with_earlier(job_target, same, session.kind)
            if job_target.interview_date is None:
                job_target = job_target.model_copy(update={'interview_date': same.interview_date})
        job_targets = [job_target, *(item for item in job_targets if item.jd_id != job_target.jd_id)]
    # Forget the oldest posting first, but one whose interview is still ahead only when all are.
    today = datetime.fromtimestamp(now_ts, tz=UTC).date()
    while len(job_targets) > MAX_JOB_TARGETS:
        past = [item for item in job_targets[1:] if item.interview_date is None or item.interview_date < today]
        job_targets.remove(past[-1] if past else job_targets[-1])
    known_lines = {item.competency_id for target in job_targets for item in target.requirements}
    sorted_weak = sorted(
        (cid for cid in weak_set if not is_job_line(cid) or cid in known_lines),
        key=lambda cid: (session.scores.get(cid, weak_threshold), cid),
    )

    draft = CandidateMemory(
        candidate_id=candidate_id,
        target_role=session.role,
        target_level=session.level,
        weak_competencies=sorted_weak,
        sessions=merged_sessions,
        improvement_plan=clean_plan,
        candidate_note=existing.candidate_note if existing and not role_changed else '',
        job_targets=job_targets,
        told=[*(ToldNote(note_id=f'{session.session_id}-{number}', session_id=session.session_id, date=session.date,
                         competency_id=topic, text=text) for number, (topic, text) in enumerate(told, 1)),
              *(note for note in (existing.told if existing else []) if note.session_id != session.session_id)][:MAX_TOLD],
        retention_days=retention_days,
        updated_at=iso_from_timestamp(now_ts),
        expires_at=iso_from_timestamp(now_ts + retention_days * 86400),
    )
    cleaned, _ = sanitize_memory(draft)
    violations = audit_memory_pii(cleaned)
    if violations:
        raise CoreError('MEMORY_PII_DETECTED', status=422, detail={'violations': violations})
    return cleaned


def build_progress_dashboard(
    memory: CandidateMemory | None,
    candidate_id: str,
) -> ProgressDashboard:
    """Aggregate multi-session competency trends directly from long-term memory."""
    if memory is None:
        return ProgressDashboard(candidate_id=candidate_id)

    ordered_sessions = sorted(memory.sessions, key=lambda item: item.date)
    # Only the same kind of interview compares: a story and a technical answer are scored differently.
    kind = ordered_sessions[-1].kind if ordered_sessions else 'technical'
    averages = [item.average_score for item in ordered_sessions
                if item.average_score is not None and item.kind == kind]
    first_avg = round(averages[0], 2) if averages else None
    latest_avg = round(averages[-1], 2) if averages else None
    avg_delta = round(latest_avg - first_avg, 2) if (first_avg is not None and latest_avg is not None and len(averages) >= 2) else None

    history_by_comp: dict[str, list[CompetencyProgressPoint]] = {}
    for session in ordered_sessions:
        for competency_id, score in session.scores.items():
            if is_job_line(competency_id):  # Shown with its job description, in the readiness map.
                continue
            history_by_comp.setdefault(competency_id, []).append(
                CompetencyProgressPoint(
                    session_id=session.session_id,
                    date=session.date,
                    score=score,
                )
            )

    weak_set = set(memory.weak_competencies)
    trends: list[CompetencyProgressTrend] = []
    for competency_id in sorted(history_by_comp):
        points = history_by_comp[competency_id]
        latest = points[-1].score
        previous = points[-2].score if len(points) >= 2 else None
        delta = (latest - previous) if previous is not None else None
        avg = round(sum(point.score for point in points) / len(points), 2)
        trends.append(
            CompetencyProgressTrend(
                competency_id=competency_id,
                latest_score=latest,
                previous_score=previous,
                delta=delta,
                average_score=avg,
                is_weak=competency_id in weak_set,
                history=points,
            )
        )

    return ProgressDashboard(
        candidate_id=candidate_id,
        target_role=memory.target_role,
        target_level=memory.target_level,
        total_sessions=len(ordered_sessions),
        weak_competencies=list(memory.weak_competencies),
        first_average=first_avg,
        latest_average=latest_avg,
        average_delta=avg_delta,
        sessions=ordered_sessions,
        competency_trends=trends,
        readiness=[_readiness(target, ordered_sessions) for target in memory.job_targets],
    )


_STATUS_ORDER = {'weak': 0, 'not_asked': 1, 'proven': 2}


def _readiness(target: JobTarget, sessions: list[MemorySessionRecord]) -> JobReadiness:
    """Where the candidate stands on each requirement of one job description.

    A score from any interview counts: a competency shown for one posting is shown for all,
    except the ones that only have a meaning within their job description.
    """
    latest_scores = {
        competency_id: score for session in sessions for competency_id, score in session.scores.items()
        if competency_id not in JD_ONLY_COMPETENCIES or session.jd_id == target.jd_id
    }
    items = [ReadinessItem(competency_id=None, quotes=[quote], status='not_asked') for quote in target.uncovered]
    for requirement in sorted(target.requirements, key=lambda item: -item.weight):
        score = latest_scores.get(requirement.competency_id)
        status = 'not_asked' if score is None else 'weak' if score <= WEAK_SCORE_THRESHOLD else 'proven'
        items.append(ReadinessItem(
            competency_id=None if is_job_line(requirement.competency_id) else requirement.competency_id,
            quotes=[quote for quote in (requirement.quote, *requirement.more_quotes) if quote],
            status=status,
            latest_score=score,
        ))
    items.sort(key=lambda item: (_STATUS_ORDER[item.status], item.competency_id is None))
    return JobReadiness(
        jd_id=target.jd_id,
        role=target.role,
        level=target.level,
        last_practiced=target.last_practiced,
        interview_date=target.interview_date,
        kinds=sorted({session.kind for session in sessions if session.jd_id == target.jd_id}, reverse=True),
        items=items,
    )
