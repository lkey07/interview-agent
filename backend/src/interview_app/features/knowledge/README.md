# Khung chủ đề và ngân hàng câu hỏi

`catalog.py` đọc `competency_frameworks.json` và `question_bank.json` trong [`data/knowledge/`](../../../../../data/knowledge/README.md). Thiếu tệp hoặc tệp hỏng thì backend báo lỗi khi khởi động, không chạy với ngân hàng rỗng. Biến `INTERVIEW_QUESTION_CATALOG_DIR` trỏ sang thư mục khác có hai tệp cùng tên; test và evals dùng nó.

- `read_bank` tách bản tiếng Việt của một câu (`text_vi`) thành câu riêng có mã `…-VI`.
- `load_catalog` bỏ `expected_signals` và `follow_up_hints`, nên agent phỏng vấn và kho vector không có chúng. Chỉ người chấm đọc hai trường này, qua `QuestionGuidance` (`adapters/grading/rubric.py`).
- `signals.py` tìm ý chấm cho câu do model viết: theo câu gốc (`based_on`), rồi theo câu gần nghĩa nhất.
- Vị trí hoặc cấp không có trong khung thì dùng khung theo JD (`unbanked_framework`), và mọi câu được viết theo CV và JD.
- Một chủ đề thiếu câu ở ngôn ngữ của phiên thì câu ở ngôn ngữ kia được dịch thành câu `generated` có `based_on`, nên người chấm vẫn có ý chấm.
- Chủ đề không có câu nào trong ngân hàng được ghi cảnh báo `QUESTION_BANK_MISSING:<competency_id>`.
