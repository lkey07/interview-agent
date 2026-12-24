"""Practice reminders as calendar files and links; nothing is stored."""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime, timedelta, timezone, tzinfo
from typing import Literal
from urllib.parse import urlencode
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ConfigDict, Field, model_validator

from interview_core.contracts import CandidateMemory, Contract
from interview_core.errors import CoreError
from interview_core.memory_guard import sanitize_memory_text

_FALLBACK_TZ_OFFSETS: dict[str, int] = {
    "UTC": 0,
    "Etc/UTC": 0,
    "GMT": 0,
    "Europe/London": 0,
    "Asia/Ho_Chi_Minh": 7,
    "Asia/Saigon": 7,
    "Asia/Bangkok": 7,
    "Asia/Jakarta": 7,
    "Asia/Singapore": 8,
    "Asia/Shanghai": 8,
    "Asia/Hong_Kong": 8,
    "Asia/Taipei": 8,
    "Asia/Tokyo": 9,
    "Asia/Seoul": 9,
    "America/New_York": -5,
    "America/Chicago": -6,
    "America/Denver": -7,
    "America/Los_Angeles": -8,
}

_WORDS: dict[str, dict[str, str]] = {
    "vi": {
        "title_role": "Luyện phỏng vấn: {}",
        "title_focus": "Luyện tập phỏng vấn ({})",
        "title": "Luyện tập phỏng vấn",
        "role": "Vị trí mục tiêu: {}",
        "focus": "Năng lực ưu tiên ôn tập: {}",
        "plan": "Kế hoạch luyện tập:\n{}",
        "no_plan": "Ôn lại các câu hỏi trọng tâm và thực hành trả lời rõ ý, có ví dụ cụ thể.",
        "note": "Lưu ý: Lịch nhắc luyện tập tự chọn, không chứa điểm số hay dữ liệu cá nhân.",
    },
    "en": {
        "title_role": "Interview practice: {}",
        "title_focus": "Interview practice ({})",
        "title": "Interview practice",
        "role": "Target role: {}",
        "focus": "Topics to work on first: {}",
        "plan": "Practice plan:\n{}",
        "no_plan": "Go over the main questions again and practise clear answers with concrete examples.",
        "note": "Note: this is a reminder you set yourself. It contains no scores and no personal data.",
    },
}

_RESULT_VERDICT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:recommend_level|quyết\s*định\s*tuyển\s*dụng|kết\s*quả\s*phỏng\s*vấn)\s*[:=\-]?\s*[^\n.;]*",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:đề\s*xuất|quyết\s*định|decision|verdict|status)\s*[:=\-]\s*(?:advance|reject|hold|strong|moderate|weak|insufficient)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:trúng\s+tuyển|đậu\s+phỏng\s+vấn|rớt\s+phỏng\s+vấn|bị\s+loại)\b",
        re.IGNORECASE,
    ),
)


class PracticeScheduleRequest(Contract):
    """Input contract for generating a pre-approved practice reminder."""

    title: str | None = Field(default=None, max_length=200)
    start_at: str = Field(min_length=1, max_length=64)
    duration_min: int = Field(default=30, ge=15, le=120)
    timezone: str = Field(default="Asia/Ho_Chi_Minh", min_length=1, max_length=64)
    recurrence: str = Field(default="none")
    occurrences: int = Field(default=1, ge=1, le=12)
    reminder_minutes: int = Field(default=15)
    focus_competencies: list[str] | None = None
    notes: str | None = Field(default=None, max_length=2000)
    approved: bool = True
    language: Literal["vi", "en"] = "vi"

    @model_validator(mode="after")
    def validate_schedule_fields(self) -> PracticeScheduleRequest:
        if self.recurrence not in {"none", "daily", "weekly"}:
            raise ValueError("recurrence must be one of: none, daily, weekly")
        if self.reminder_minutes not in {0, 15, 30, 60}:
            raise ValueError("reminder_minutes must be one of: 0, 15, 30, 60")
        if self.recurrence == "none":
            self.occurrences = 1
        elif self.occurrences < 2:
            raise ValueError("occurrences must be at least 2 for recurring schedules")
        return self


class PracticeScheduleResult(Contract):
    """Output contract containing `.ics` content and pre-filled calendar URLs."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    event_uid: str
    filename: str
    title: str
    description: str
    start_at_utc: str
    end_at_utc: str
    timezone: str
    duration_min: int
    recurrence: str
    occurrences: int
    rrule: str | None = None
    reminder_minutes: int
    focus_competencies: list[str] = Field(default_factory=list)
    ics_content: str
    google_calendar_url: str
    outlook_calendar_url: str
    outlook_supports_recurrence: bool
    sanitized_pii_types: list[str] = Field(default_factory=list)


def _resolve_timezone(tz_name: str) -> tzinfo:
    cleaned = tz_name.strip()
    if not cleaned:
        raise CoreError("INVALID_TIMEZONE", status=400)
    try:
        return ZoneInfo(cleaned)
    except ZoneInfoNotFoundError:
        offset_hours = _FALLBACK_TZ_OFFSETS.get(cleaned)
        if offset_hours is not None:
            return timezone(timedelta(hours=offset_hours), name=cleaned)
        raise CoreError("INVALID_TIMEZONE", status=400, detail={"timezone": cleaned}) from None


def _parse_start_utc(start_at: str, tz_name: str) -> datetime:
    normalized = start_at.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise CoreError("INVALID_SCHEDULE_TIME", status=400, detail={"start_at": start_at}) from exc

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_resolve_timezone(tz_name))
    else:
        _resolve_timezone(tz_name)
    return dt.astimezone(UTC)


def _strip_interview_result_phrases(text: str) -> str:
    cleaned = text
    for pattern in _RESULT_VERDICT_PATTERNS:
        cleaned = pattern.sub("", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip(" \t\n,;-")


def _clean_schedule_text(text: str, categories: set[str]) -> str:
    sanitized, pii_cats = sanitize_memory_text(text)
    categories.update(pii_cats)
    return _strip_interview_result_phrases(sanitized)


def _escape_ics_text(value: str) -> str:
    normalized = value.replace("\r\n", "\n").replace("\r", "\n")
    return (
        normalized.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def _fold_ics_line(line: str, limit: int = 75) -> str:
    """Fold an iCalendar property line to <= 75 UTF-8 octets without splitting characters."""
    if len(line.encode("utf-8")) <= limit:
        return line

    chunks: list[str] = []
    current: list[str] = []
    current_bytes = 0
    max_bytes = limit

    for ch in line:
        ch_bytes = len(ch.encode("utf-8"))
        if current and current_bytes + ch_bytes > max_bytes:
            chunks.append("".join(current))
            current = [" " + ch]
            current_bytes = 1 + ch_bytes
            max_bytes = limit
        else:
            current.append(ch)
            current_bytes += ch_bytes

    if current:
        chunks.append("".join(current))
    return "\r\n".join(chunks)


def _format_ics_utc(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def build_ics_content(
    *,
    event_uid: str,
    dtstamp_utc: datetime,
    start_utc: datetime,
    end_utc: datetime,
    title: str,
    description: str,
    rrule: str | None = None,
    reminder_minutes: int = 15,
) -> str:
    """Build an RFC 5545 compliant iCalendar string."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Interview Agent//Practice Scheduler//VI",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{_escape_ics_text(event_uid)}",
        f"DTSTAMP:{_format_ics_utc(dtstamp_utc)}",
        f"DTSTART:{_format_ics_utc(start_utc)}",
        f"DTEND:{_format_ics_utc(end_utc)}",
        f"SUMMARY:{_escape_ics_text(title)}",
        f"DESCRIPTION:{_escape_ics_text(description)}",
    ]
    if rrule:
        lines.append(f"RRULE:{rrule}")
    if reminder_minutes > 0:
        lines.extend([
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"TRIGGER:-PT{reminder_minutes}M",
            f"DESCRIPTION:{_escape_ics_text(title)}",
            "END:VALARM",
        ])
    lines.extend(["END:VEVENT", "END:VCALENDAR"])
    folded = [_fold_ics_line(line) for line in lines]
    return "\r\n".join(folded) + "\r\n"


def build_google_calendar_url(
    *,
    title: str,
    description: str,
    start_utc: datetime,
    end_utc: datetime,
    timezone_name: str,
    rrule: str | None = None,
) -> str:
    """Build a pre-filled Google Calendar TEMPLATE link."""
    params: dict[str, str] = {
        "action": "TEMPLATE",
        "text": title,
        "dates": f"{_format_ics_utc(start_utc)}/{_format_ics_utc(end_utc)}",
        "details": description,
        "ctz": timezone_name,
    }
    if rrule:
        params["recur"] = f"RRULE:{rrule}"
    return f"https://calendar.google.com/calendar/render?{urlencode(params)}"


def build_outlook_calendar_url(
    *,
    title: str,
    description: str,
    start_utc: datetime,
    end_utc: datetime,
) -> str:
    """Build a pre-filled Outlook Web calendar compose link."""
    params = {
        "path": "/calendar/action/compose",
        "rru": "addevent",
        "subject": title,
        "body": description,
        "startdt": start_utc.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "enddt": end_utc.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return f"https://outlook.live.com/calendar/0/deeplink/compose?{urlencode(params)}"


async def schedule_practice(
    request: PracticeScheduleRequest,
    *,
    memory: CandidateMemory | None = None,
    clock=None,
) -> PracticeScheduleResult:
    """Create a practice reminder (.ics + Google/Outlook links) without PII or interview verdicts."""
    if not request.approved:
        raise CoreError("SCHEDULE_APPROVAL_REQUIRED", status=400)

    tz_obj = _resolve_timezone(request.timezone)
    start_utc = _parse_start_utc(request.start_at, request.timezone)
    end_utc = start_utc + timedelta(minutes=request.duration_min)
    now_ts = clock.now() if clock is not None else time.time()
    dtstamp_utc = datetime.fromtimestamp(now_ts, tz=UTC)

    pii_categories: set[str] = set()

    # Read ONLY non-score coaching fields from long-term memory.
    raw_role = memory.target_role if memory and memory.target_role else ""
    clean_role = _clean_schedule_text(raw_role, pii_categories).replace("[REDACTED]", "").strip(" ,;-")

    raw_focus = (
        request.focus_competencies
        if request.focus_competencies is not None
        else (list(memory.weak_competencies) if memory else [])
    )
    focus_competencies: list[str] = []
    seen_focus: set[str] = set()
    for item in raw_focus:
        cleaned = _clean_schedule_text(item, pii_categories)
        if not cleaned or "[REDACTED]" in cleaned or cleaned in seen_focus:
            continue
        seen_focus.add(cleaned)
        focus_competencies.append(cleaned)

    words = _WORDS[request.language]
    raw_title = (request.title or "").strip()
    clean_title = _clean_schedule_text(raw_title, pii_categories).replace("[REDACTED]", "").strip(" ,;-")
    if not clean_title:
        if clean_role:
            clean_title = words["title_role"].format(clean_role)
        elif focus_competencies:
            clean_title = words["title_focus"].format(", ".join(focus_competencies[:2]))
        else:
            clean_title = words["title"]

    raw_notes = request.notes if request.notes is not None else (memory.improvement_plan if memory else "")
    clean_notes = _clean_schedule_text(raw_notes or "", pii_categories)

    description_lines: list[str] = []
    if clean_role:
        description_lines.append(words["role"].format(clean_role))
    if focus_competencies:
        description_lines.append(words["focus"].format(", ".join(focus_competencies)))
    if clean_notes:
        description_lines.append(words["plan"].format(clean_notes))
    else:
        description_lines.append(words["no_plan"])
    description_lines.append(words["note"])
    description = "\n\n".join(description_lines)

    rrule: str | None = None
    if request.recurrence == "daily":
        rrule = f"FREQ=DAILY;COUNT={request.occurrences}"
    elif request.recurrence == "weekly":
        rrule = f"FREQ=WEEKLY;COUNT={request.occurrences}"

    event_uid = f"practice-{uuid4().hex}@interview-agent.local"
    local_date = start_utc.astimezone(tz_obj).strftime("%Y%m%d")
    filename = f"practice-reminder-{local_date}.ics"

    ics_content = build_ics_content(
        event_uid=event_uid,
        dtstamp_utc=dtstamp_utc,
        start_utc=start_utc,
        end_utc=end_utc,
        title=clean_title,
        description=description,
        rrule=rrule,
        reminder_minutes=request.reminder_minutes,
    )
    google_url = build_google_calendar_url(
        title=clean_title,
        description=description,
        start_utc=start_utc,
        end_utc=end_utc,
        timezone_name=request.timezone.strip(),
        rrule=rrule,
    )
    outlook_url = build_outlook_calendar_url(
        title=clean_title,
        description=description,
        start_utc=start_utc,
        end_utc=end_utc,
    )

    return PracticeScheduleResult(
        event_uid=event_uid,
        filename=filename,
        title=clean_title,
        description=description,
        start_at_utc=start_utc.isoformat(),
        end_at_utc=end_utc.isoformat(),
        timezone=request.timezone.strip(),
        duration_min=request.duration_min,
        recurrence=request.recurrence,
        occurrences=request.occurrences,
        rrule=rrule,
        reminder_minutes=request.reminder_minutes,
        focus_competencies=focus_competencies,
        ics_content=ics_content,
        google_calendar_url=google_url,
        outlook_calendar_url=outlook_url,
        outlook_supports_recurrence=(rrule is None),
        sanitized_pii_types=sorted(pii_categories),
    )
