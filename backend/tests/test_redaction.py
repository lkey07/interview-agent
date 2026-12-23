import sys
from pathlib import Path

BACKEND_SRC = Path(__file__).resolve().parent.parent / "src"
if str(BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(BACKEND_SRC))

from interview_app.adapters.rag.redaction import redact_pii


def test_redacts_email_and_phones():
    r = redact_pii("tai@gmail.com | +84 912 345 678 | 0912345678 | 091.234.5678")
    assert r.text == "[EMAIL] | [PHONE] | [PHONE] | [PHONE]"
    assert r.counts["email"] == 1 and r.counts["phone"] == 3


def test_redacts_labeled_fields():
    r = redact_pii("Ngày sinh: 12/03/2000\nĐịa chỉ: 12 Nguyễn Huệ, Q1\nCCCD: 079 200 012 345")
    assert "2000" not in r.text and "Nguyễn Huệ" not in r.text and "012 345" not in r.text


def test_keeps_project_links_but_redacts_profiles():
    r = redact_pii("linkedin.com/in/someone github.com/someone github.com/org/repo/issues")
    assert r.text.count("[PROFILE_URL]") == 2
    assert "github.com/org/repo/issues" in r.text


def test_does_not_touch_years_salary_versions():
    text = "2019 - 2023 Backend, salary 1500-2500 USD, Python 3.12, v1.2.3, 100000000"
    r = redact_pii(text)
    assert r.text == text and not r.redacted


def test_known_names_case_insensitive():
    r = redact_pii("Bui Huu Tai, bui huu tai", ["Bui Huu Tai"])
    assert r.text == "[NAME], [NAME]"


def test_ingested_chunks_are_nfc_so_llm_quotes_match():
    import unicodedata
    from types import SimpleNamespace

    from interview_app.adapters.rag.embedding import convert

    nfd = unicodedata.normalize("NFD", "Đảm bảo chất lượng dữ liệu")
    [doc] = convert("file:///jd.txt", "jd.txt", "jd", "a" * 64, [SimpleNamespace(text=nfd)])
    assert doc.page_content == unicodedata.normalize("NFC", nfd)


def test_redacts_more_protected_attributes_after_labels():
    text = "Giới tính: Nữ\nTuổi: 27\nDân tộc: Kinh\nTôn giáo: Không\nQuốc tịch: Việt Nam\nTình trạng hôn nhân: Độc thân"
    r = redact_pii(text)
    assert all(word not in r.text for word in ("Nữ", "27", "Kinh", "Độc thân", "Việt Nam"))


def test_detects_candidate_name_from_label_or_header():
    from interview_app.adapters.rag.redaction import detect_names

    assert detect_names("Họ và tên: Trần Văn Hùng\nBackend Developer") == ["Trần Văn Hùng"]
    assert detect_names("CURRICULUM VITAE\nNGUYỄN THỊ LAN\nBackend Developer") == ["NGUYỄN THỊ LAN"]
    assert detect_names("Backend Developer\nPython, SQL, Docker") == []


def test_the_name_may_share_its_line_with_the_title():
    from interview_app.adapters.rag.redaction import detect_names

    for header in ("Nguyễn Văn An - Backend Developer", "BACKEND DEVELOPER | An Nguyen", "Họ tên | Nguyễn Văn An",
                   "THÔNG TIN CÁ NHÂN\nĐỗ Minh Thông"):
        [name] = detect_names(header + "\nJava | Spring Boot")
        assert name in {"Nguyễn Văn An", "An Nguyen", "Đỗ Minh Thông"}
    assert detect_names("Backend Developer | Spring Boot\nCông ty ABC") == []


def test_labels_inside_a_line_in_a_table_or_above_their_value():
    assert redact_pii("Email: a@b.com | Địa chỉ: 12 Lê Lợi, Huế | Kỹ năng: Python").text == (
        "Email: [EMAIL] | Địa chỉ: [ADDRESS] | Kỹ năng: Python")
    assert redact_pii("SĐT: 0901234567 Ngày sinh: 01/02/2001").text == "SĐT: [PHONE] Ngày sinh: [DOB]"
    assert redact_pii("Quê quán | Nha Trang\nSQL | 3 năm").text == "Quê quán | [ADDRESS]\nSQL | 3 năm"
    assert redact_pii("Ngày sinh\n01/02/2001\nGiới tính\nĐịa chỉ\n12 Lê Lợi").text == (
        "Ngày sinh\n[DOB]\nGiới tính\nĐịa chỉ\n[ADDRESS]")
    # Words that only look like a label.
    text = "Validated the IP address: 10.0.0.1 and a MAC address - based filter"
    assert redact_pii(text).text == text


def test_redacting_a_prompt_in_json_keeps_everything_after_the_value():
    import json

    prompt = {"cv": ["SĐT: 0901234567 | Địa chỉ: 12 Lê Lợi\nKỸ NĂNG: Python", "Tuổi: 25"], "address": "Huế", "job": "Java"}
    assert json.loads(redact_pii(json.dumps(prompt, ensure_ascii=False)).text) == {
        **prompt, "cv": ["SĐT: [PHONE] | Địa chỉ: [ADDRESS]\nKỸ NĂNG: Python", "Tuổi: 25"]}
