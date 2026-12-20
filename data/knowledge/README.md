# Kho tri thức (`data/knowledge/`)

Kho tri thức cho RAG theo mục 2.1 của đề tài. Ứng dụng đọc dữ liệu runtime từ `private/` (khung năng lực, ngân hàng câu hỏi), từ `backend/src/interview_app/features/coding/bank.py` (bài tập code) và từ `rubrics/` ở đây. Ba file JSON đầu tiên là **bản xuất** từ các nguồn đó bằng `python scripts/export_knowledge.py`. Đừng sửa tay: sửa nguồn rồi chạy lại script, để hai bản không lệch nhau.

| File | Nội dung | Yêu cầu của đề (mục 2.1) |
| --- | --- | --- |
| [`competency_frameworks.json`](competency_frameworks.json) | 86 năng lực, 9 vị trí × 4 cấp Intern/Junior/Middle/Senior; mỗi năng lực có mô tả hành vi mong đợi ở cấp của nó | ≥ 3 vị trí, chia theo cấp |
| [`question_bank.json`](question_bank.json) | 1.567 câu (1.117 `en`, 450 `vi`; 879 kỹ thuật, 539 tình huống, 149 hành vi), năng lực nào cũng có câu tiếng Việt (mã `…-VI` là bản tiếng Việt của câu cùng mã), mỗi câu có `competency_id`, `level`, `type`, `language`, `difficulty`, `expected_signals`, `follow_up_hints` | ≥ 150 câu, đủ metadata |
| [`rubrics/`](rubrics/) | Rubric 1–5 cho cả 86 năng lực của khung, mỗi file có mô tả 5 mức và ví dụ câu trả lời mức 2 và mức 4; `index.json` có phiên bản `kb-rubric-v1`, cách áp dụng và alias cho id năng lực cũ của bộ điểm chuẩn (`DATABASE`→`BEJ-DATA`, `BACKEND_API`→`BEJ-API`, `QUALITY`→`BEJ-QUALITY`, `SYSTEM_DESIGN`→`BEJ-SYSTEM`, `VERSION_CONTROL`→`BEJ-GIT`) | Rubric cho từng năng lực |
| [`coding_exercises.json`](coding_exercises.json) | 24 bài Python/JavaScript, mỗi bài 3 test công khai và 25 test ẩn | ≥ 10 bài, có test ẩn |
| [`company_policy.md`](company_policy.md) | Chính sách của Công ty TNHH Phần mềm Sông Hàn (hư cấu): quy trình tuyển dụng, dữ liệu, thuộc tính bị cấm | Chính sách doanh nghiệp hư cấu |

Loại câu `code` của đề được tách thành bài tập trong `coding_exercises.json` (chạy trong sandbox, UC-04), nên `type` trong ngân hàng câu hỏi chỉ có `technical`, `situational`, `behavioral`.

## Rubric

Mỗi rubric được soạn qua [`scripts/draft_rubrics.py`](../../scripts/draft_rubrics.py) trong hai lượt gọi model: lượt đầu viết 5 mức chỉ từ mô tả năng lực, để mô tả mức áp được cho mọi câu của năng lực chứ không bám vào một câu hỏi; lượt sau viết hai câu trả lời ví dụ (mức 2 và mức 4) cho một câu kỹ thuật của năng lực, theo đúng các mức đó. Câu hỏi của 45 câu trả lời có điểm chuẩn không được dùng làm ví dụ.

Rubric dùng thế nào: hội đồng chấm (từ `council-rubric-v4`) đưa rubric của từng năng lực cho ba grader, không đưa cho moderator. Grader chỉ áp mô tả mức cho phần năng lực mà câu hỏi hỏi tới; hai câu ví dụ dùng để hiệu chỉnh độ khắt khe, không phải đáp án mẫu. `rubric_level_matched` trong kết quả là mô tả mức của rubric năng lực đó, và `rubric_version` ghi `council-rubric-v5+kb-rubric-v1`.

Kiểm tra:

- `python scripts/export_knowledge.py` kết thúc bằng kiểm tra mục 2.2 của đề: 45/45 câu trả lời có điểm chuẩn (`evals/uc06/data/scored_answers.json`) là câu trả lời cho câu hỏi có trong ngân hàng.
- `python scripts/draft_rubrics.py --check`: đủ 86 file, đủ 5 mức, không ví dụ nào dùng câu hỏi của bộ điểm chuẩn, độ giống cao nhất giữa một ví dụ và một câu trả lời điểm chuẩn là 0,33 (ngưỡng 0,6).
- `python scripts/draft_rubrics.py --calibrate`: một model khác model soạn chỉ đọc 5 mức rồi chấm hai câu ví dụ (đảo thứ tự, không nhãn); chỉ rubric đổi nội dung kể từ lần trước mới được chấm lại. Kết quả ở [`evals/knowledge/rubric_calibration.json`](../../evals/knowledge/rubric_calibration.json) (model `gemini-3.7-flash`, `gemini-3.6-flash`, `gemini-3.5-flash-lite`, `gemini-3.8-flash`):

  | | Trước khi duyệt | Sau khi duyệt |
  |---|---|---|
  | Cả hai câu lệch không quá 1 điểm so với nhãn | 86/86 | 86/86 |
  | Câu mức 2 được chấm thấp hơn câu mức 4 | 86/86 | 86/86 |
  | Khớp đúng cả hai (2 và 4) | 45/86 | 67/86 |
  | MAE | 0,291 | 0,14 |
  | Câu mức 2 bị chấm 1 / bị chấm 3 | 32 / 3 | 3 / 8 |
  | Câu mức 4 bị chấm 5 / bị chấm 3 | 12 / 3 | 8 / 5 |

  Trước khi duyệt, lệch dồn về một phía (câu mức 2 quá yếu); sau khi duyệt, lệch còn lại chia về cả hai phía.

Duyệt (13/12/2026): đọc cả 86 rubric, đối chiếu mô tả mức với mô tả năng lực và ví dụ với mô tả mức.

- Mô tả mức: đúng chủ đề của năng lực và tăng dần theo mức; sửa 2 chỗ lệch khỏi năng lực (`FSM-DATA` mức 4 nói về chuẩn hoá lược đồ, năng lực không có; `FEJ-QUALITY` mức 4 chỉ nói unit test, năng lực đòi component/integration test).
- Ví dụ: ở lần hiệu chỉnh đầu, câu mức 2 bị chấm 1 ở 32/86 rubric vì thường gồm nhiều khẳng định sai cộng thái độ hời hợt. 46 rubric (cả các rubric có câu mức 4 bị chấm 5 hoặc 3, câu ví dụ tự nhận mình thiếu ý, câu trả lời khác ngôn ngữ câu hỏi) được viết lại phần ví dụ, giữ nguyên mô tả mức và câu hỏi: câu mức 2 phải có ít nhất một ý đúng và tối đa một khẳng định sai cốt lõi, câu mức 4 thiếu đúng một ý mà mức 5 yêu cầu, câu trả lời cùng ngôn ngữ câu hỏi. Hai câu mức 2 còn sai được sửa tay (`DSJ-VALIDATE`: tự mâu thuẫn; `FSJ-DESIGN`: lỗi vô lý tới mức 1).

## Tài liệu mật đối với ứng viên

Rubric, `expected_signals`, `follow_up_hints` và test ẩn là tài liệu mật đối với ứng viên (mục 2.1). Bản trong repo là bản nộp của đồ án. Lúc chạy, agent hỏi không đọc chúng: interviewer chỉ có scope `questions:read` của MCP server `interview-kb`, còn grader và skill `coding-assessment` có thêm `rubric:read` (UC-11, [`docs/uc11-interview-kb-mcp.md`](../../docs/uc11-interview-kb-mcp.md)). Kịch bản phỏng vấn không chứa `expected_signals` hay rubric (UC-02).

## Nguồn và giấy phép

| Phần | Nguồn | Giấy phép |
| --- | --- | --- |
| Khung năng lực (86 năng lực) | Nhóm 14 tự viết, có dùng AI hỗ trợ soạn thảo. Không chép từ khung công khai nào. | Như phần còn lại của repo đồ án |
| 96 câu `Q_…` và `expected_signals` của chúng | Chọn lọc từ `it_interview_question_bank.csv` (2.884 dòng), do thành viên nhóm (Bùi Hữu Tài) soạn với AI hỗ trợ, thêm vào repo ở commit `7bdf07e` (13/11/2026); `expected_signals` lấy từ cột đáp án của CSV (4 câu thêm ngày 13/12/2026 được mở rộng theo mức Junior) | Như phần còn lại của repo đồ án |
| 364 câu `…-VI` (20/12/2026) | Bản tiếng Việt của câu tiếng Anh cùng mã, dùng chung `expected_signals`; dịch với AI hỗ trợ (Claude) | Như phần còn lại của repo |
| 8 câu mới về Git và hệ thống junior, mỗi câu hai ngôn ngữ (20/12/2026) | Soạn với AI hỗ trợ (Claude) | Như phần còn lại của repo |
| 1.091 câu còn lại (seed AI Engineer, Backend, câu song ngữ Software Engineer/Data Science, bản mở rộng `uc02-v2`) | Nhóm 14 tự viết, có dùng AI hỗ trợ soạn thảo, thành viên duyệt | Như phần còn lại của repo đồ án |
| Bài tập code | Nhóm 14 tự viết; test ẩn sinh tất định từ lời giải mẫu trong `bank.py` | Như phần còn lại của repo đồ án |
| Rubric | Nhóm 14; bản nháp do `gemini-3.1-flash-lite` soạn qua `scripts/draft_rubrics.py`, được duyệt với AI hỗ trợ (Claude) theo yêu cầu của nhóm ngày 13/12/2026 (trường `provenance` của từng file); hiệu chỉnh bằng `gemini-3.7-flash` và `gemini-3.5-flash-lite` | Như phần còn lại của repo đồ án |
| Chính sách doanh nghiệp | Nhóm 14 tự viết, mô tả hành vi thật của hệ thống | Như phần còn lại của repo đồ án |

Việc dùng AI để soạn các phần trên được ghi trong mục minh bạch sử dụng AI của báo cáo.
