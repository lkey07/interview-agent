# API Interview Core

## Cài đặt

Thực hiện từ thư mục gốc của repo với Python 3.12 trở lên.

```bash
python -m pip install -e ./backend
```

Nếu ứng dụng gọi Gemini qua `interview_core.llm.LLMClient`, cài thêm phần phụ thuộc bằng `python -m pip install -e "./backend[gemini]"`.

## Tích hợp backend

Khởi tạo `CoreService(settings, dependencies)` từ `CoreSettings` và `CoreDependencies`. Ứng dụng backend cung cấp `store`, `privacy`, `clock` và các adapter cần thiết cho luồng phỏng vấn.

- `SourcePort.load_sources` nạp CV/JD đã xử lý theo ID và quyền của chủ phiên.
- `KnowledgePort` cung cấp khung năng lực và câu hỏi khi có ngân hàng phù hợp. Nếu không có ngân hàng, adapter tích hợp cung cấp khung năng lực để model tự lập câu hỏi có dẫn chiếu CV/JD. `ProfileSearchPort.search` tìm dẫn chứng trong phạm vi nguồn của phiên.
- `GradingPort` chấm hoặc trả trạng thái tác vụ chấm. Dùng `operation_id` để tránh tạo trùng tác vụ.
- `SessionStore` lưu trạng thái, revision và kết quả idempotency trong cùng một thao tác nguyên tử.

Xem [các interface adapter](./ports.py) và [schema dữ liệu](./contracts.py).

Để phục vụ qua HTTP, gọi `interview_core.api.create_app(settings, service, identity_provider)`. Các đường dẫn dưới đây tính từ nơi ứng dụng backend mount core; trong repo này, tiền tố mặc định là `/core`. Ứng dụng backend chịu trách nhiệm cấp token, xác nhận consent và cung cấp ID tài liệu từ adapter nguồn.

## Luồng HTTP

| Method | Đường dẫn | Kết quả |
| --- | --- | --- |
| GET | `/health` | 200, trạng thái ứng dụng core; không kiểm tra khả dụng của các adapter ngoài |
| POST | `/v1/sessions` | 201, phiên ở `PREPARING` với revision 0 |
| POST | `/v1/sessions/{session_id}/prepare` | 200 khi xử lý xong bước hiện tại, 202 nếu nguồn còn chờ |
| POST | `/v1/sessions/{session_id}/start` | 200, xác nhận kịch bản bằng `expected_revision`, chuyển `READY` sang `ACTIVE` và trả câu hỏi đầu. Có thể gửi thêm `scenario_digest` từ bản tóm tắt để kiểm tra đúng bản kịch bản. |
| POST | `/v1/sessions/{session_id}/turns` | 200, trả phản hồi tiếp theo hoặc chuyển `FINISHING` |
| POST | `/v1/sessions/{session_id}/pause` | 200, chuyển `ACTIVE` sang `PAUSED` |
| POST | `/v1/sessions/{session_id}/resume` | 200, chuyển `PAUSED` sang `ACTIVE` |
| POST | `/v1/sessions/{session_id}/finish` | 200 nếu hoàn tất, 202 nếu đang chấm |
| GET | `/v1/sessions/{session_id}` | 200, trạng thái và revision hiện tại. Khi `READY`, `scenario_preview` có thời lượng dự kiến, chủ đề theo thứ tự, số câu chính mỗi chủ đề và digest của kịch bản. |
| GET | `/v1/sessions/{session_id}/report` | 200 nếu có báo cáo, 202 nếu chưa có |
| GET | `/v1/sessions/{session_id}/traces?turn_id=&after=&limit=` | Sự kiện trace của một lượt, đọc theo cursor (`after` = `next_cursor` lần trước). Cần token như các route phiên khác (401 nếu thiếu hoặc hết hiệu lực). Chỉ chủ phiên được đọc; phiên không tồn tại hoặc của người khác đều trả 404, kể cả với tài khoản quản trị. Phản hồi có `Cache-Control: private, no-store`. Tham số: `turn_id` 1-128 ký tự, `after` từ 0, `limit` 1-500 (mặc định 200). Trace được giữ ít nhất 30 ngày (dọn khi server khởi động) và bị xóa khi xóa tài khoản. Chỉ trả metadata hiển thị: tên bước, loại (`tool`/`model`/`workflow`), trạng thái (`running`/`ok`/`error`/`timeout`/`cancelled`), thời lượng, mã lỗi; không có prompt, CV/JD, câu trả lời hay lỗi thô. `turn_id` là `client_turn_id` của POST `/turns`. |
| GET | `/v1/observability?days=&offset=` | Chỉ quản trị viên. Số liệu của trang Theo dõi hệ thống trong `days` (1, 7 hoặc 30) ngày; `offset` là số phút đồng hồ người xem đi trước UTC. |
| GET | `/v1/observability/runs?days=&offset=&show=&action=&session=&page=` | Chỉ quản trị viên. Các lượt AI làm việc, mới nhất trước; `show` là `all`, `problems` hoặc `blocked`. |
| GET | `/v1/observability/runs/{run_id}` | Chỉ quản trị viên. Các bước của một lượt: tên, thời lượng, mô hình, token, lý do hỏng; không có prompt, CV/JD hay câu trả lời, trừ câu trả lời bị chặn. |

Báo cáo cuối phiên gồm điểm theo năng lực và `question_evaluations` theo từng câu. Mỗi câu có điểm chính xác, đủ ý, giải thích, nhận xét và bằng chứng được trích nguyên văn từ câu trả lời đã lưu. Câu bỏ qua hoặc chưa có câu trả lời có trạng thái `insufficient_evidence`; câu trả lời "không biết" được chấm (điểm 1), không tính là bỏ qua. `feedback` có mục `kind` là `strength` hoặc `improvement` và dẫn chứng tương ứng.

Khi `READY`, backend có thể lấy `scenario_preview` từ phản hồi `/prepare` hoặc GET phiên. Core lấy nhãn chủ đề từ `title` tùy chọn trong framework năng lực, với `description` làm dự phòng. Gửi `expected_revision` cùng digest của bản tóm tắt để xác nhận. Core trả `409` khi revision hoặc digest đã thay đổi.

Các route phiên cần `Authorization: Bearer <token>`. Mọi POST gửi JSON và `Idempotency-Key` dài từ 1 đến 128 ký tự, có ít nhất một ký tự không phải khoảng trắng. Nếu mất phản hồi, thử lại với cùng khóa và body; thao tác mới dùng khóa mới.

Gửi body sau để tạo phiên, với ID nguồn và tham chiếu consent do backend cung cấp.

```json
{
  "cv_id": "<cv_id>",
  "jd_id": "<jd_id>",
  "role": "Backend Developer",
  "level": "junior",
  "language": "vi",
  "duration_min": 20,
  "consent_ref": "<consent_ref>"
}
```

Số câu hỏi chính được xác định khi chuẩn bị kịch bản theo thời lượng và nội dung nguồn. Client lấy số câu thực tế từ `scenario_preview.sections` khi phiên chuyển sang `READY`; trường `question_count` cũ vẫn được nhận để tương thích nhưng không khóa số câu trong kịch bản.

Các thao tác prepare, start, pause, resume và finish nhận body dạng `{"expected_revision": 0}`. Lấy revision từ phản hồi mới nhất. Chỉ start khi phiên là `READY` và chỉ gửi câu trả lời khi phiên là `ACTIVE`.

```json
{
  "answer": "Em đã dùng Redis để cache truy vấn.",
  "client_turn_id": "turn-001",
  "answer_to_question_id": "question-001",
  "expected_revision": 2
}
```

Phản hồi phiên cung cấp `session_id`, `revision`, `status`, `question_id`, `utterance` và `warnings`. Dùng `question_id` hiện tại cho `answer_to_question_id` và tạo `client_turn_id` mới cho mỗi lượt trả lời.

Sau `prepare`, kiểm tra `status` và `warnings`; HTTP 200 không tự bảo đảm phiên đã ở trạng thái `READY`. Khi `turns` trả `FINISHING`, gọi `finish` để xử lý báo cáo. Nếu `prepare` hoặc `finish` còn chờ, tiếp tục bằng khóa idempotency mới và `revision` mới nhất. GET chỉ đọc trạng thái hoặc báo cáo.

## Lỗi

API trả các trường `code`, `message`, `retryable` và `run_id`. Client nên dựa vào `code` để xử lý lỗi. Khi gặp xung đột `revision` hoặc trạng thái, đọc lại phiên trước khi gửi thao tác mới.
