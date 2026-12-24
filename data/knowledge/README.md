# Kho tri thức (`data/knowledge/`)

Ứng dụng đọc thẳng các tệp ở đây. Sửa tệp rồi khởi động lại là xong: không có bước xuất, cũng không có bản riêng trong `private/`.

| Tệp | Nội dung |
| --- | --- |
| [`competency_frameworks.json`](competency_frameworks.json) | 111 chủ đề cho 9 vị trí × 4 cấp (`intern`, `junior`, `middle`, `senior`), mỗi vị trí và cấp có 3–5 chủ đề, mỗi chủ đề có tên bằng hai ngôn ngữ và mô tả |
| [`question_bank.json`](question_bank.json) | 1.188 câu: 691 kỹ thuật, 402 tình huống, 95 hành vi. Mỗi câu có chủ đề, cấp, loại, độ khó, ý chấm (`expected_signals`) và gợi ý hỏi tiếp (`follow_up_hints`) |
| [`rubrics/`](rubrics/) | Thang 1–5 cho từng chủ đề: mô tả 5 mức và một câu trả lời mẫu ở mức 2, một ở mức 4 |
| [`company_policy.md`](company_policy.md) | Chính sách của một công ty hư cấu |

## Ngân hàng câu hỏi

- **Hai ngôn ngữ, một câu.** `text` là câu gốc, `text_vi` là bản tiếng Việt. Khi đọc vào, bản tiếng Việt thành câu riêng có mã `…-VI` và dùng chung ý chấm. Người đã gặp một câu bằng ngôn ngữ này thì không bị hỏi lại bằng ngôn ngữ kia. 44 câu chỉ có tiếng Việt.
- **Đủ câu để luyện lại.** Mỗi chủ đề có ít nhất 6 câu kỹ thuật hoặc tình huống ở mỗi ngôn ngữ.
- **Nghe một lần là nhớ được.** Câu hỏi được đọc thành tiếng, nên dài nhất 40 chữ tiếng Việt hoặc 32 từ tiếng Anh, và chỉ hỏi một việc. Tên riêng và mã (`` `git rebase` ``) giữ nguyên trong bản tiếng Việt.
- **Người chấm biết câu trả lời tốt gồm gì.** Mỗi câu có 2–5 ý chấm, mỗi ý đứng được một mình, và ít nhất một gợi ý hỏi tiếp.
- **Mã câu không cho biết chủ đề.** Khi một chủ đề lớn được tách ra, câu giữ nguyên mã cũ. Chủ đề nằm ở `competency_id`.
- Giữ nguyên `version` khi sửa: lúc khởi động, chỉ những câu đổi nội dung mới được tạo lại vector ([cách tạo index](../../backend/src/interview_app/adapters/rag/QUESTION_BANK.md)).

Test `backend/tests/test_it_question_bank.py` giữ các quy tắc này.

Câu hành vi trong ngân hàng chưa được loại phỏng vấn nào dùng: bài phỏng vấn kỹ thuật không hỏi hành vi, còn bài phỏng vấn hành vi tự viết câu theo CV.

## Thang chấm

Ba người chấm của hội đồng nhận thang của từng chủ đề ([cách chấm](../../backend/src/interview_app/adapters/grading/README.md)). Họ chỉ áp mô tả mức cho phần mà câu hỏi hỏi tới. Hai câu trả lời mẫu dùng để chỉnh độ khắt khe, không phải đáp án. `rubric_version` của từng tệp được lưu cùng điểm, ví dụ `council-rubric-v5+kb-rubric-v2`.

Quy tắc khi viết:

- Mô tả mức nêu kiến thức cụ thể và phủ hết chủ đề, không dùng lời khen chung chung, không nhắc tới thuộc tính cá nhân.
- Câu mẫu mức 2 có ít nhất một ý đúng và nhiều nhất một lỗi cốt lõi. Câu mẫu mức 4 đúng, chỉ thiếu một ý mà mức 5 đòi.
- Câu hỏi của 45 câu trả lời có điểm chuẩn ([`evals/grading/answers.json`](../../evals/grading/answers.json)) không được dùng làm ví dụ.

```bash
python scripts/draft_rubrics.py --check       # đủ thang, câu ví dụ còn trong ngân hàng và đúng chủ đề, không trùng bộ điểm chuẩn
python scripts/draft_rubrics.py --calibrate   # một model khác chấm hai câu mẫu của những thang đã đổi (cần khóa Gemini)
```

Kết quả đo ở [`evals/knowledge/rubric_calibration.json`](../../evals/knowledge/rubric_calibration.json). 64 thang đã đo: cả 64 lệch không quá 1 điểm, 53 khớp đúng cả hai câu mẫu, sai số trung bình 0,11. **47 thang chưa đo:** 25 thang mới và 22 thang đã sửa ngày 23/12/2026.

## Tài liệu mật đối với ứng viên

Agent phỏng vấn không đọc ý chấm và thang chấm: kho vector chỉ có câu hỏi, và qua MCP server `interview-kb` nó chỉ có quyền `questions:read`, còn người chấm có thêm `rubric:read` ([cách phân quyền](../../docs/interview-kb-mcp.md)).

## Nguồn

| Phần | Nguồn |
| --- | --- |
| Khung chủ đề | Nhóm 14 tự viết với AI hỗ trợ; ngày 23/12/2026 tách 13 chủ đề quá rộng thành 38 (Claude) |
| 96 câu `Q_…` | Chọn lọc từ `it_interview_question_bank.csv` do thành viên nhóm (Bùi Hữu Tài) soạn với AI hỗ trợ |
| Các câu còn lại | Nhóm 14 tự viết với AI hỗ trợ |
| Bản tiếng Việt, 8 câu về Git và hệ thống (20/12/2026), 27 câu mới, phần rút gọn và ý chấm viết lại (23/12/2026) | Soạn với AI hỗ trợ (Claude) |
| Thang chấm | 73 thang do `gemini-3.1-flash-lite` soạn, duyệt với AI hỗ trợ ngày 13/12/2026; 38 thang viết với AI hỗ trợ (Claude) ngày 23/12/2026. Trường `provenance` của từng tệp ghi rõ |
| Chính sách công ty | Nhóm 14 tự viết |
