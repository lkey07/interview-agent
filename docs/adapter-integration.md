# Tích hợp backend và adapter

`interview_app.runtime:app` là điểm khởi động của bản tích hợp. Runtime tạo một kết nối PostgreSQL dùng cho trạng thái phiên, biên nhận idempotency, dữ liệu nguồn CV/JD và README; pgvector lưu embedding. Gemini tạo embedding và đầu ra có cấu trúc. `interview_app.main.create_application(...)` là điểm lắp ghép adapter, còn hợp đồng nghiệp vụ nằm tại `interview_core/ports.py`.

## Ranh giới trách nhiệm

| Adapter | Vai trò trong luồng hiện tại |
| --- | --- |
| `intake` | Kiểm tra kích thước/định dạng, nạp CV/JD, trả ID nguồn thuộc chủ phiên. |
| `source` | Nạp lại các đoạn CV/JD theo ID và `owner_id`, xác nhận phiên bản nguồn. |
| `search` và `context` | Tìm đoạn phù hợp trong phạm vi CV/JD của phiên, cung cấp dẫn chứng cho planner và lượt hỏi. |
| `knowledge` | Dùng ngân hàng câu hỏi Backend Junior khi phù hợp; với cấu hình khác chỉ cung cấp khung năng lực theo JD và để model tạo câu hỏi. |
| `model` | Gọi Gemini để lập hồ sơ, chuẩn bị kịch bản và điều hành các lượt hỏi. |
| `store` | Ghi state và kết quả idempotency vào PostgreSQL sau mỗi thao tác. |
| `identity`, `privacy`, `clock` | Cấp token consent cho môi trường phát triển, cách ly chủ phiên và đo thời gian. |
| `grader` | Tự dựng `GradingCouncil` khi có `model`, trừ khi truyền adapter chấm điểm riêng. |

Khi truyền `model` mà không truyền `grader` vào `create_application`, backend tự dựng `GradingCouncil`. Hội đồng chạy trong bước kết thúc phiên: ba grader chấm độc lập ba tiêu chí theo câu hỏi, moderator tổng hợp điểm cùng dẫn chứng theo năng lực. Có thể truyền adapter `grader` riêng để thay rubric hoặc bộ chấm.

Gateway chuyển token HttpOnly thành `Authorization`, giữ `Idempotency-Key`, `expected_revision` và mã trạng thái của core. `GET /api/v1/capabilities` phản ánh adapter đã đăng ký, không thay thế health check của PostgreSQL hoặc Gemini. Core yêu cầu mọi POST phiên có `Idempotency-Key`; khi gặp revision conflict, client đọc lại phiên rồi gửi lại thao tác với revision mới.

## Mở rộng theo tiến độ nhóm

Một module mới được lắp vào `build_app()` trong `backend/src/interview_app/runtime.py` bằng cách truyền adapter tương ứng cho `create_application(...)`. Adapter phải giữ hợp đồng trong `interview_core/ports.py`; không cần sửa route Gateway nếu API công khai không đổi. Các module chưa đăng ký không được mô phỏng bằng dữ liệu giả. Khi tích hợp grader riêng, truyền `grader=...` để thay hội đồng mặc định.

Ngân hàng câu hỏi có thể bổ sung qua adapter `KnowledgePort`. Vai trò hoặc cấp độ không có trong ngân hàng dùng khung hai chủ đề lấy từ JD (`unbanked_framework`). Số câu hỏi hiển thị từ `scenario_preview`, không lấy từ hằng số ở frontend. Cách soạn câu hỏi: [question-planning.md](question-planning.md).

Bước tạo kịch bản có thời hạn riêng `PREPARE_TIMEOUT_S` (mặc định 240 s; một lượt trả lời có 25 s, các thao tác khác 120 s; giữ dưới 300 s vì proxy của frontend chờ tối đa 300 s). Mỗi câu hỏi phải viết lại được ghi vào trace (`question_rejected`) kèm lý do. Khi Gemini quá tải (503/429), hoặc một request treo tới timeout trong khi còn model dự phòng, client chuyển ngay sang model kế tiếp trong `LLM_FALLBACK_MODELS`. Model vừa quá tải bị né 120 s, thời gian này nhân đôi sau mỗi lần quá tải liên tiếp (tối đa 30 phút). Trong lúc model chính đang bị né, request bắt đầu từ model vừa trả lời thành công gần nhất. Khi mọi model đều bận, client đợi đúng số giây nhà cung cấp báo (`retryDelay`), hoặc báo `MODEL_UNAVAILABLE` ngay nếu đợi cũng không kịp; hết hạn mức ngày thì lỗi kèm `available_at`.

README GitHub được lập chỉ mục khi CV có link repository hợp lệ và GitHub có thể truy cập. Khi chuẩn bị phiên, vài đoạn README hợp với các chủ đề được chọn qua `ReadmePort` (xem `interview_app/adapters/rag/github_ingestion/README.md`) để AI hiểu CV hơn. Thiếu hoặc lỗi README không chặn việc soạn câu hỏi.

## Cấu hình và vận hành

Sao chép `.env.example` thành `.env` nếu chưa có, đặt `LLM_API_KEY`, `LLM_MODEL`, `GEMINI_EMBEDDING_API_KEY` và khóa `LOCAL_TOKEN_SECRET` ổn định, rồi chạy `docker compose up --build -d db backend`. Compose truyền `DATABASE_URL` trỏ tới service `db`; khi chạy Python trực tiếp cần đặt URL PostgreSQL từ `backend/.env.example` và khởi động `uvicorn interview_app.runtime:app --app-dir backend/src`. Không đưa khóa thật hoặc tệp `.env` vào commit.

Collection mặc định `interview_sources_gemini` tách vector Gemini khỏi embedding của cấu hình cũ. Khi đổi model embedding có kích thước khác, dùng collection mới và nạp lại tài liệu. Khởi động lại backend sau khi đổi khóa hoặc biến môi trường. `LOCAL_TOKEN_SECRET` phải nhất quán qua các lần khởi động để token consent vẫn hợp lệ.

Adapter lưu phiên nhận cả schema thời gian dạng `timestamp` đã có và schema dạng epoch; khi cần, nó bổ sung cột thời gian cho bảng biên nhận. Không cần xóa bảng phiên chỉ vì khác kiểu cột thời gian.

Chuỗi kiểm tra tích hợp là consent → nạp CV/JD → tạo phiên → chuẩn bị → duyệt kịch bản → hỏi đáp nhiều lượt → kết thúc → báo cáo. Kiểm tra thêm việc khôi phục phiên sau khi khởi động lại backend, tính idempotency của thao tác và việc một chủ phiên không đọc được nguồn của người khác. Điểm số và thực thi mã nằm ngoài phạm vi runtime hiện tại.
