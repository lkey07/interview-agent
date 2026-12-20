# Catalog tri thức UC02

Dữ liệu runtime cho ngân hàng câu hỏi phỏng vấn UC02 (phiên bản `uc02-v2`). Toàn bộ dữ liệu này là riêng tư (issue #39): không nằm trong git hay image, mà được chia sẻ riêng trong nhóm.

## Tổng quan số liệu (`uc02-v2`)

- **Khung năng lực**: **86** mô tả năng lực (30 năng lực gốc + 54 năng lực tiếng Anh bổ sung + 2 năng lực Backend Junior `BEJ-SYSTEM`, `BEJ-GIT` thêm ngày 13/12/2026) trải đều trên **9 vai trò × 4 cấp độ** (`intern`, `junior`, `middle`, `senior`).
- **Câu hỏi**: **1.567 mục** (**1.171 câu gốc**), gồm **1.117** mục tiếng Anh (`en`) và **450** mục tiếng Việt (`vi`).
  - Theo độ khó: **404** `easy`, **405** `medium`, **378** `hard`.
  - Theo loại câu hỏi: **879** `technical`, **539** `situational`, **149** `behavioral`.
- **Hướng dẫn đánh giá nội bộ**: **1.567 mục**, khớp 1–1 theo `question_id`.

Phần nền ban đầu (194 mục / 170 câu gốc) gồm 36 câu AI Engineer từ seed AE, 3 câu GenAI mức Intern, 15 câu Backend Junior từ seed Backend, 24 câu gốc song ngữ (`vi`/`en`, 48 mục) cho Software Engineer và Data Science, cùng 92 câu tiếng Anh chọn từ CSV IT. Bản mở rộng giữ nguyên toàn bộ 194 mục này và bổ sung 989 câu tiếng Anh (`en`); ngày 13/12/2026 thêm 4 câu CSV (`Q_00063`, `Q_00072`, `Q_00073`, `Q_00103`) vì bộ 45 câu trả lời có điểm chuẩn ở `evals/uc06/data/` dùng chúng (mục 2.2 của đề: điểm chuẩn phải cho câu hỏi trong ngân hàng), để mỗi cặp `(role, level)` đều có tối thiểu **30 câu tiếng Anh** (**>= 10 `easy`, >= 10 `medium`, >= 10 `hard`**). Các ID nguồn được lưu trong `origin_id`.

## Cấu trúc dữ liệu

| File | Vai trò | Cấu trúc chính |
| :--- | :--- | :--- |
| `private/catalog/catalog_frameworks.json` (ngoài git, ngoài package) | Khung năng lực (runtime, riêng tư) | `{ "version": "uc02-v2", "competencies": [{ competency_id, title, description, role, level }] }` |
| `private/catalog/catalog_questions.json` (ngoài git, ngoài package) | Ngân hàng câu hỏi (runtime, riêng tư; interviewer được đọc) | `[{ question_id, competency_id, role, level, type, language, difficulty, text, bank_version, origin_id }]` |
| `private/question_guidance.json` (ngoài git, ngoài package) | Tiêu chí chấm & gợi ý hỏi tiếp (riêng tư, chỉ grader đọc) | `{ "<question_id>": { expected_signals: string[], follow_up_hints: string[] } }` |

## Thống kê theo vai trò và cấp độ

Mỗi ô bên dưới thể hiện số câu tiếng Anh `en` (`easy`/`medium`/`hard`) trên tổng số mục (gồm cả `vi` nếu có):

| Vai trò (`role`) | Số năng lực | Intern (`en` / tổng) | Junior (`en` / tổng) | Middle (`en` / tổng) | Senior (`en` / tổng) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **AI Engineer** | 13 | 30 (10E/10M/10H) / 42 | 34 (14E/10M/10H) / 43 | 30 (10E/10M/10H) / 39 | 30 (10E/10M/10H) / 39 |
| **Backend Engineer** | 14 | 30 (10E/10M/10H) / 30 | 37 (13E/14M/10H) / 52 | 30 (10E/10M/10H) / 30 | 30 (10E/10M/10H) / 30 |
| **Data Engineer** | 11 | 30 (10E/10M/10H) / 30 | 44 (24E/10M/10H) / 44 | 30 (10E/10M/10H) / 30 | 30 (10E/10M/10H) / 30 |
| **Data Science** | 4 | 30 (10E/10M/10H) / 33 | 30 (10E/10M/10H) / 33 | 30 (10E/10M/10H) / 33 | 30 (10E/10M/10H) / 33 |
| **DevOps Engineer** | 10 | 30 (10E/10M/10H) / 30 | 34 (14E/10M/10H) / 34 | 30 (10E/10M/10H) / 30 | 30 (10E/10M/10H) / 30 |
| **Frontend Engineer** | 10 | 30 (10E/10M/10H) / 30 | 30 (10E/10M/10H) / 30 | 30 (10E/10M/10H) / 30 | 30 (10E/10M/10H) / 30 |
| **Fullstack Engineer** | 10 | 30 (10E/10M/10H) / 30 | 30 (10E/10M/10H) / 30 | 30 (10E/10M/10H) / 30 | 30 (10E/10M/10H) / 30 |
| **QA Engineer** | 10 | 30 (10E/10M/10H) / 30 | 30 (10E/10M/10H) / 30 | 30 (10E/10M/10H) / 30 | 30 (10E/10M/10H) / 30 |
| **Software Engineer** | 4 | 30 (10E/10M/10H) / 33 | 30 (10E/10M/10H) / 33 | 30 (10E/10M/10H) / 33 | 30 (10E/10M/10H) / 33 |

## Quy tắc vận hành & nguồn dữ liệu

- Catalog (`catalog_frameworks.json`, `catalog_questions.json`) là dữ liệu riêng tư (issue #39): không commit vào git, không đóng vào image. Mỗi người đặt thư mục được chia sẻ riêng vào `private/catalog/` và trỏ `INTERVIEW_QUESTION_CATALOG_DIR` tới nó; Docker Compose mặc định `/app/private/catalog` (mount `./private` chỉ đọc). Biến trống, thiếu file hoặc file hỏng thì backend báo lỗi khi khởi động, không chạy với ngân hàng rỗng. Loader catalog, pgvector và interviewer chỉ đọc đề câu hỏi và khung năng lực từ hai file này, không đọc file guidance. Tín hiệu chấm điểm của 92 câu IT ban đầu trong file guidance được lấy từ đáp án sẵn có trong CSV; 4 câu thêm sau có tín hiệu mở rộng từ đáp án CSV theo kỳ vọng mức Junior.
- File guidance là dữ liệu riêng tư (issue #39): không commit vào git, không đóng vào image (`.gitignore`, `.dockerignore` loại `private/`). Mỗi người đặt file được chia sẻ riêng vào `private/question_guidance.json` và trỏ `INTERVIEW_QUESTION_GUIDANCE_PATH` tới nó; Docker Compose mount `./private` vào `/app/private` chỉ đọc. Chỉ grader của hội đồng đọc file này qua `QuestionGuidance` (`adapters/grading/rubric.py`): `expected_signals` thành `reference_answer` của câu hỏi, tra theo `source` hoặc `based_on`. Biến để trống thì grader chấm không có đáp án tham chiếu; đường dẫn sai hoặc file hỏng thì backend báo lỗi khi khởi động.
- Phần lớn catalog là tiếng Anh. Khi ngôn ngữ phiên có ít hơn 2 câu neo cho mỗi câu hỏi chính của một năng lực, planner lấy thêm câu ở ngôn ngữ còn lại và dịch thành câu `generated` có `based_on` trỏ về ID gốc, nên grader vẫn có đáp án tham chiếu.
- Mỗi câu được gán một năng lực và cấp độ có mô tả trong khung. Metadata của phiên chỉ quyết định bộ lọc. Khi cập nhật catalog, đọc nội dung câu để chọn `competency_id`, `level` và `type`; giữ ngôn ngữ và độ khó từ nguồn. Model sinh câu hỏi chỉ nhận phần đề và metadata của câu, không nhận guidance.
- CSV nguồn có 1.224 dòng. Ngoài 96 câu được dùng, CSV giữ 60 câu đã phân loại nhưng nằm ngoài bộ rút gọn, 123 dòng mang nhãn Coding và 945 dòng chưa xác nhận đủ năng lực và cấp độ. Các câu được chọn phủ đủ các nhóm năng lực và ngôn ngữ đã có trong catalog trước khi rút gọn.
- Role/cấp độ ngoài catalog dùng khung theo JD. Nếu bộ lọc hợp lệ trả rỗng, planner nhận cảnh báo `QUESTION_BANK_MISSING:<competency_id>` và có thể tạo câu hỏi theo CV/JD với `based_on=null`. Lỗi provider/DB trả lỗi retryable. Xem [hướng dẫn index và rollback](../../adapters/rag/QUESTION_BANK.md).
