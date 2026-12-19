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
| `grader` | Tự đăng ký `BasicGrader` khi có `model`, trừ khi truyền adapter chấm điểm riêng. |

Khi truyền `model` mà không truyền `grader` vào `create_application`, backend tự đăng ký `BasicGrader`. Grader chạy trong bước kết thúc phiên, chấm ba tiêu chí theo câu hỏi và tổng hợp điểm cùng dẫn chứng theo năng lực. Có thể truyền adapter `grader` riêng để thay rubric hoặc bộ chấm.

Gateway chuyển token HttpOnly thành `Authorization`, giữ `Idempotency-Key`, `expected_revision` và mã trạng thái của core. `GET /api/v1/capabilities` phản ánh adapter đã đăng ký, không thay thế health check của PostgreSQL hoặc Gemini. Core yêu cầu mọi POST phiên có `Idempotency-Key`; khi gặp revision conflict, client đọc lại phiên rồi gửi lại thao tác với revision mới.

## Mở rộng theo tiến độ nhóm

Một module mới được lắp vào `build_app()` trong `backend/src/interview_app/runtime.py` bằng cách truyền adapter tương ứng cho `create_application(...)`. Adapter phải giữ hợp đồng trong `interview_core/ports.py`; không cần sửa route Gateway nếu API công khai không đổi. Các module chưa đăng ký không được mô phỏng bằng dữ liệu giả. Khi tích hợp grader riêng, truyền `grader=...` để thay `BasicGrader` mặc định.

Ngân hàng câu hỏi có thể bổ sung qua adapter `KnowledgePort`. Bản hiện tại nhận ngân hàng Backend Junior đã có; với vai trò/cấp độ khác, planner dùng khung năng lực theo JD và dẫn chiếu về đoạn CV/JD thực. Số câu chính là 1 câu cho mỗi 5 phút, tính cả follow-up (30/45/60 phút: 6/9/12 câu, tối đa 12). Số câu hỏi hiển thị từ `scenario_preview`, không lấy từ hằng số ở frontend.

Kịch bản gồm hai phần, và mọi câu đều dựa trên một câu trong ngân hàng:

1. **Câu ngân hàng giữ nguyên**: khoảng 40% số câu (2/4/5 câu với 30/45/60 phút), chọn theo năng lực của vai trò, không phụ thuộc CV. Code tự chọn và dựng các câu này, không qua planner (`interview_core/openers.py`). Câu cùng ngôn ngữ phiên được dùng nguyên văn, ưu tiên trước. Câu khác ngôn ngữ được dịch trong một lượt LLM nhỏ riêng, kiểm tra bản dịch phải có dấu nếu là tiếng Việt; câu dịch hỏng thì slot đó chuyển thành câu cá nhân hoá và phiên có cảnh báo `OPENING_TRANSLATION_FAILED`. Planner chỉ viết phần cá nhân hoá và nhận các câu mở đầu (`opening_questions`) để tránh hỏi trùng. Bước review không từ chối kịch bản vì câu mở đầu, do planner không sửa được chúng. Các câu này không có trích dẫn, và màn hình hiển thị mã câu bank (`bank_question_id` trong session view). Slot được chia lần lượt cho từng năng lực, ưu tiên năng lực trọng số cao. Mỗi năng lực không nhận nhiều slot hơn số câu bank nó có, và nếu được thì còn giữ ít nhất một câu cá nhân hoá (`plan_bank_openers`, `SectionAllocation.bank_question_count`).
2. **Câu cá nhân hoá**: LLM viết lại một câu bank cùng năng lực, loại câu và mục tiêu đánh giá, gắn với nội dung CV, JD hoặc README, và bắt buộc trích dẫn đoạn đó. Câu cá nhân hoá vẫn có `based_on` trỏ về câu bank nên vẫn được chấm theo đáp án tham chiếu của câu bank. Kế hoạch cân bằng CV/JD (`source_plan`) chỉ áp dụng cho phần này. Trích dẫn GitHub có nhãn tên repo và mục README, kèm link tới đúng các dòng README tại commit cố định.

Phần ngân hàng được hỏi trước, phần cá nhân hoá sau (`Scenario.question_order = 'bank_first'`; kịch bản cũ giữ thứ tự theo section). Vì vậy câu hỏi của một năng lực có thể bị tách thành hai đoạn rời nhau. Mỗi đoạn nhận phần time budget của section tương ứng với số câu của nó. Nếu kịch bản sai số câu ở mỗi phần, bước kiểm tra trả về `INVALID_SCENARIO_PHASES` để planner sửa lại.

Bước tạo kịch bản có thời hạn riêng `PREPARE_TIMEOUT_S` (mặc định 240 s; các thao tác khác vẫn 120 s; giữ dưới 300 s vì proxy của frontend chờ tối đa 300 s). Mỗi lần kịch bản bị từ chối, trace ghi event `scenario_validation` kèm `summary`: các câu bị lỗi và kiểm tra nào thất bại (ví dụ lý do review chê). Khi Gemini quá tải (503/429), hoặc một request treo tới timeout trong khi còn model dự phòng, client chuyển ngay sang model kế tiếp trong `LLM_FALLBACK_MODELS`. Model vừa quá tải bị né 120 s, thời gian này nhân đôi sau mỗi lần quá tải liên tiếp (tối đa 30 phút). Trong lúc model chính đang bị né, request bắt đầu từ model vừa trả lời thành công gần nhất.

README GitHub được lập chỉ mục khi CV có link repository hợp lệ và GitHub có thể truy cập. Khi chuẩn bị phiên, planner nhận vài đoạn README được chọn theo năng lực qua `ReadmePort` (xem `interview_app/adapters/rag/github_ingestion/README.md`) và có thể dùng chúng làm dẫn chiếu cho tối đa 2 câu hỏi phía CV. Trích dẫn loại này hiển thị nhãn `README`. Thiếu hoặc lỗi README không chặn việc tạo kịch bản.

## Cấu hình và vận hành

Sao chép `.env.example` thành `.env` nếu chưa có, đặt `LLM_API_KEY`, `LLM_MODEL`, `GEMINI_EMBEDDING_API_KEY` và khóa `LOCAL_TOKEN_SECRET` ổn định, rồi chạy `docker compose up --build -d db backend`. Compose truyền `DATABASE_URL` trỏ tới service `db`; khi chạy Python trực tiếp cần đặt URL PostgreSQL từ `backend/.env.example` và khởi động `uvicorn interview_app.runtime:app --app-dir backend/src`. Không đưa khóa thật hoặc tệp `.env` vào commit.

Collection mặc định `interview_sources_gemini` tách vector Gemini khỏi embedding của cấu hình cũ. Khi đổi model embedding có kích thước khác, dùng collection mới và nạp lại tài liệu. Khởi động lại backend sau khi đổi khóa hoặc biến môi trường. `LOCAL_TOKEN_SECRET` phải nhất quán qua các lần khởi động để token consent vẫn hợp lệ.

Adapter lưu phiên nhận cả schema thời gian dạng `timestamp` đã có và schema dạng epoch; khi cần, nó bổ sung cột thời gian cho bảng biên nhận. Không cần xóa bảng phiên chỉ vì khác kiểu cột thời gian.

Chuỗi kiểm tra tích hợp là consent → nạp CV/JD → tạo phiên → chuẩn bị → duyệt kịch bản → hỏi đáp nhiều lượt → kết thúc → báo cáo. Kiểm tra thêm việc khôi phục phiên sau khi khởi động lại backend, tính idempotency của thao tác và việc một chủ phiên không đọc được nguồn của người khác. Điểm số và thực thi mã nằm ngoài phạm vi runtime hiện tại.
