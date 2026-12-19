"""Che thông tin cá nhân (PII) trong CV/JD trước khi tạo embedding.

Dùng regex nên nhanh, không cần model và chạy offline. Phạm vi:
- Che theo mẫu: email, số điện thoại, số CCCD/CMND, link mạng xã hội cá nhân.
- Che theo nhãn: ngày sinh, tuổi, giới tính, quê quán, dân tộc, tôn giáo, hôn nhân, quốc tịch, địa chỉ
  khi đứng sau nhãn như "Địa chỉ:".
- Tên người: che khi truyền vào `known_names`; `detect_names` nhận ra tên ứng viên ở nhãn "Họ và tên:"
  hoặc dòng đầu CV, không đoán tên ở chỗ khác.
"""

import re
from collections import Counter
from dataclasses import dataclass, field

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

# SĐT quốc tế (+84 912 345 678) và SĐT Việt Nam (0912345678, 091.234.5678).
_PHONE_INTL = re.compile(r"(?<![\w+])\+\d{1,3}[\s.\-]?\(?\d{1,4}\)?(?:[\s.\-]?\d{2,4}){2,4}(?!\d)")
_PHONE_VN = re.compile(r"(?<![\w.])0\d{2,3}(?:[\s.\-]?\d{3,4}){2}(?!\d)")

# CCCD 12 số, CMND 9 số, khi đứng sau nhãn để tránh nhầm với số khác.
_ID_LABELED = re.compile(
    r"(?i)((?:cccd|cmnd|cmt|căn cước(?: công dân)?|chứng minh(?: nhân dân)?|passport|hộ chiếu|id number)"
    r"[^\n\d]{0,20})(\d[\d\s.\-]{7,14}\d)"
)

# Link hồ sơ cá nhân. Giữ lại link công ty/dự án (github.com/org/repo).
_PROFILE_URL = re.compile(
    r"(?i)(?:https?://)?(?:www\.)?"
    r"(?:linkedin\.com/in/|facebook\.com/|fb\.com/|github\.com/(?=[\w-]+/?(?:\s|$|[,;)]))|"
    r"twitter\.com/|x\.com/|instagram\.com/|zalo\.me/|t\.me/)[\w\-.%/]*"
)

# Giá trị đứng sau nhãn: che đến hết dòng.
_LABELED_LINE = re.compile(
    r"(?im)^(\W*(?:ngày sinh|sinh ngày|date of birth|dob|birthday|"
    r"địa chỉ(?: thường trú| liên hệ)?|address|nơi ở(?: hiện tại)?|quê quán|hometown|"
    r"giới tính|gender|tình trạng hôn nhân|marital status|tuổi|age|dân tộc|ethnicity|"
    r"tôn giáo|religion|quốc tịch|nationality)\s*[:\-–]\s*)(.+)$"
)

# Tên ứng viên: sau nhãn "Họ và tên:" hoặc là dòng đầu CV (2-5 từ viết hoa, không phải chức danh).
_NAME_LABEL = re.compile(r"(?im)^\W*(?:họ\s*(?:và\s*)?tên|full\s*name|name)\s*[:\-–]\s*(.+)$")
_NOT_A_NAME = {
    "curriculum", "vitae", "resume", "cv", "sơ", "yếu", "lý", "lịch", "developer", "engineer",
    "analyst", "tester", "manager", "intern", "designer", "scientist", "architect", "consultant",
}
_HEADER_LINES = 3

_LABEL_TO_TAG = (
    (re.compile(r"(?i)sinh|birth|dob"), "[DOB]"),
    (re.compile(r"(?i)địa chỉ|address|nơi ở|quê|hometown"), "[ADDRESS]"),
)


@dataclass
class RedactionResult:
    text: str
    counts: Counter = field(default_factory=Counter)

    @property
    def redacted(self) -> bool:
        return bool(self.counts)


def detect_names(text: str) -> list[str]:
    """Tên ứng viên nhận ra từ nhãn "Họ và tên:" hoặc từ vài dòng đầu của CV.

    Dòng tên phải đứng riêng một dòng; vì vậy trang PDF được trích với nhãn "Trang N:" ở dòng riêng.
    """
    names = [match.group(1).strip() for match in _NAME_LABEL.finditer(text)]
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for line in lines[:_HEADER_LINES]:
        words = line.split()
        if (2 <= len(words) <= 5 and all(w.isalpha() and w[0].isupper() for w in words)
                and not _NOT_A_NAME & {w.lower() for w in words}):
            names.append(line)
            break
    return names


def _labeled_tag(label: str) -> str:
    for pattern, tag in _LABEL_TO_TAG:
        if pattern.search(label):
            return tag
    return "[PERSONAL_INFO]"


def redact_pii(text: str, known_names: list[str] | None = None) -> RedactionResult:
    """Trả về text đã che và số lượng từng loại PII đã che (không chứa giá trị gốc)."""
    counts: Counter = Counter()

    def sub(pattern: re.Pattern, replacement, value: str, key: str) -> str:
        value, n = pattern.subn(replacement, value)
        if n:
            counts[key] += n
        return value

    text = sub(_LABELED_LINE, lambda m: m.group(1) + _labeled_tag(m.group(1)), text, "labeled")
    text = sub(_ID_LABELED, lambda m: m.group(1) + "[ID_NUMBER]", text, "id_number")
    text = sub(_EMAIL, "[EMAIL]", text, "email")
    text = sub(_PROFILE_URL, "[PROFILE_URL]", text, "profile_url")
    text = sub(_PHONE_INTL, "[PHONE]", text, "phone")
    text = sub(_PHONE_VN, "[PHONE]", text, "phone")

    for name in known_names or []:
        name = name.strip()
        if len(name) >= 2:
            text = sub(re.compile(re.escape(name), re.IGNORECASE), "[NAME]", text, "name")

    return RedactionResult(text=text, counts=counts)
