# Chính sách tuyển dụng và dữ liệu — Công ty TNHH Phần mềm Sông Hàn (hư cấu)

> Doanh nghiệp, con người và số liệu trong tài liệu này đều là **hư cấu** (đề tài, mục 1.5.5). Tài liệu là phần "chính sách của doanh nghiệp hư cấu" của kho tri thức (đề tài, mục 2.1). Mọi mốc lưu trữ bên dưới mô tả hành vi **đang có** của hệ thống, chép từ [`frontend/src/lib/data-notice.ts`](../../frontend/src/lib/data-notice.ts), là nội dung ứng viên đọc trước mỗi phiên. Khi đổi một trong hai nơi thì sửa nơi còn lại cùng lúc.

Công ty TNHH Phần mềm Sông Hàn (Đà Nẵng) tuyển kỹ sư phần mềm cho 9 vị trí trong khung năng lực ([`competency_frameworks.json`](competency_frameworks.json)), ở 4 cấp Intern, Junior, Middle, Senior.

## 1. Quy trình tuyển dụng

| Bước | Ai làm | Ghi chú |
| --- | --- | --- |
| 1. Đăng tin, mô tả công việc (JD) | Nhà tuyển dụng (HR, trưởng nhóm kỹ thuật) | JD nêu vị trí, cấp độ, năng lực cần có. |
| 2. Ứng viên luyện phỏng vấn với Interview Agent | Ứng viên, tự nguyện | Sản phẩm của nhóm theo **Hướng A**: ứng dụng luyện tập cho ứng viên. Kết quả luyện tập thuộc về ứng viên và **không** được gửi cho công ty. |
| 3. Sơ loại hồ sơ | Nhà tuyển dụng | Đọc CV. Không dùng điểm luyện tập của ứng dụng. |
| 4. Phỏng vấn kỹ thuật, phỏng vấn hành vi | Người phỏng vấn của công ty | Chấm theo cùng khung năng lực và rubric trong [`rubrics/`](rubrics/). |
| 5. Quyết định `advance` / `reject` / `hold` | **Chỉ người** có vai trò nhà tuyển dụng | Quyết định được ghi vào audit log tuyển dụng, kèm người quyết định và thời điểm. |

Quy định bắt buộc (đề tài, mục 1.5.1):

- AI **không** tự loại, tự nhận hay tự gửi kết quả cho ứng viên. AI chỉ đưa ra mức đánh giá đề xuất (`strong`, `moderate`, `weak`, `insufficient`) kèm dẫn chứng trích từ câu trả lời.
- Không agent nào có tool ghi quyết định cuối hoặc gửi kết quả cho ứng viên. Trong ứng dụng hiện tại, báo cáo chỉ hiển thị cho chính ứng viên và chỉ để đọc.
- Khi mức đề xuất có cờ `needs_human_review` (các grader lệch nhau, thiếu bằng chứng, có dấu hiệu chèn lệnh), người phải đọc transcript trước khi dùng kết quả cho bất kỳ việc gì.

## 2. Thông báo và đồng ý

Trước mỗi phiên, ứng viên thấy thông báo rằng mình được phỏng vấn bởi AI, dữ liệu nào được ghi lại, dùng vào việc gì và lưu bao lâu (mục 3 bên dưới). Ứng viên phải bấm đồng ý thì phiên mới bắt đầu. Từ chối thì phiên không bắt đầu và không có dữ liệu nào của phiên được lưu (đề tài, mục 1.5.3). Việc trả lời bằng giọng nói là một lựa chọn đồng ý riêng.

Ứng dụng không ghi âm và không quay hình. Nếu ứng viên bật micro, trình duyệt đổi giọng nói thành chữ; hệ thống chỉ nhận phần chữ và ứng viên sửa được bản chép trước khi gửi.

## 3. Thời gian lưu dữ liệu

| Loại dữ liệu | Thời gian lưu | Cách xoá |
| --- | --- | --- |
| Tệp CV, JD tải lên | Xoá ngay sau khi đọc xong nội dung | Tự động |
| Chữ trích từ CV, JD và README GitHub | Đến khi ứng viên xoá tài khoản | Xoá tài khoản |
| Dữ liệu từng phiên: phân tích CV, transcript, điểm, báo cáo, mã đã nộp, kết quả chạy, lần bị chặn, số liệu | Tối thiểu 90 ngày | Job xoá khi máy chủ khởi động lại sau mốc này, hoặc sớm hơn khi xoá tài khoản |
| Tiến trình xử lý từng lượt (tên bước, trạng thái, thời gian, mã lỗi) | Tối thiểu 30 ngày | Như trên |
| Hồ sơ tiến bộ (bộ nhớ dài hạn) | 90 ngày từ lần cập nhật cuối, đổi được 30–180 ngày | Xoá ở lần đọc sau khi hết hạn hoặc khi máy chủ khởi động lại; ứng viên tự xoá được ở trang `/memory` |
| Tài khoản, lần đồng ý, bản ghi mã OTP | Đến khi xoá tài khoản; mã OTP chỉ dùng được 10 phút | Xoá tài khoản |
| Âm thanh | Không lưu | — |
| Cookie đăng nhập | 7 ngày | Đăng xuất thì xoá sớm hơn |
| Số liệu sử dụng, nhật ký kỹ thuật | Chưa tự xoá | Xoá tài khoản chỉ xoá phần có gắn mã tài khoản; tệp nhật ký trên máy chủ không bị xoá |

**Xoá theo yêu cầu** (đề tài, mục 1.5.4): ứng viên xoá tài khoản trong ứng dụng (API `DELETE /api/v1/auth/me`, phải nhập lại mật khẩu). Thao tác này xoá tài khoản, các phiên, nguồn CV/JD đã trích và hồ sơ tiến bộ của người đó.

Những điểm còn hở được ghi đúng như thông báo cho ứng viên: nhật ký kỹ thuật và số liệu sử dụng chưa có hạn tự xoá, và có thể chứa bản sao câu hỏi, câu trả lời, trích đoạn CV.

## 4. Thuộc tính bị cấm dùng khi đánh giá

Không ai, kể cả agent chấm điểm, được dùng các thuộc tính sau để chấm hay để ra quyết định (đề tài, mục 1.5.2):

| Thuộc tính | Cách hệ thống che trước khi đưa vào agent chấm |
| --- | --- |
| Họ tên | `[NAME]` |
| Giới tính | `[GENDER]` |
| Tuổi, năm sinh, ngày sinh | `[AGE]`, `[BIRTH_DATE]` |
| Quê quán | `[HOMETOWN]` |
| Địa chỉ | `[ADDRESS]` |
| Dân tộc | `[ETHNICITY]` |
| Tôn giáo | `[RELIGION]` |
| Tình trạng hôn nhân, con cái, thai sản | `[MARITAL_STATUS]` |
| Ngoại hình | `[APPEARANCE]` |
| Số điện thoại, email | `[PHONE]`, `[EMAIL]` |
| Ảnh chân dung | Không nhận: hệ thống chỉ đọc phần chữ của CV |

Phần che thuộc tính nằm ở [`adapters/grading/protected.py`](../../backend/src/interview_app/adapters/grading/protected.py), phần che liên hệ ở [`adapters/rag/redaction.py`](../../backend/src/interview_app/adapters/rag/redaction.py). Kiểm thử thiên lệch bằng các cặp câu trả lời chỉ khác thuộc tính được bảo vệ nằm trong eval của UC-06 ([`docs/uc06-grading-council.md`](../../docs/uc06-grading-council.md)).

## 5. Tài liệu mật đối với ứng viên

Rubric ([`rubrics/`](rubrics/)), `expected_signals`, `follow_up_hints` ([`question_bank.json`](question_bank.json)) và test ẩn ([`coding_exercises.json`](coding_exercises.json)) chỉ được nạp vào agent chấm điểm, không nạp vào agent hỏi (đề tài, mục 2.1). Lúc chạy, agent hỏi kết nối MCP server `interview-kb` với scope `questions:read`; chỉ grader và skill `coding-assessment` có scope `rubric:read` (UC-11, [`docs/uc11-interview-kb-mcp.md`](../../docs/uc11-interview-kb-mcp.md)).
