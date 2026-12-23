# Kiến trúc

Bốn phần chạy riêng, khai báo trong [`docker-compose.yml`](../docker-compose.yml):

| Phần | Việc |
|---|---|
| `frontend` | Giao diện Next.js. Trình duyệt chỉ gọi các đường dẫn `/api/v1` của nó; token đăng nhập nằm trong cookie mà JavaScript không đọc được |
| `backend` | FastAPI và LangGraph: soạn câu hỏi, phỏng vấn, chấm điểm, huấn luyện |
| `db` | PostgreSQL có pgvector: phiên phỏng vấn, tài liệu, ngân hàng câu hỏi, hàng đợi chạy code |
| `coding-worker` | Chạy code của ứng viên và của các AI bằng WASI, trong container không ra được Internet |

Ba phần tuỳ chọn: `interview-kb` ([máy chủ ngân hàng câu hỏi](interview-kb-mcp.md) tách riêng), `stt` và `tts` (giọng nói chạy trên máy mình).

## Hai gói của backend

- `interview_core` giữ quy trình phỏng vấn và mọi luật. Thứ nó cần từ bên ngoài được khai báo trong [`ports.py`](../backend/src/interview_core/ports.py): nơi lấy CV và JD, ngân hàng câu hỏi, người chấm, bộ nhớ, nơi chạy code.
- `interview_app` cài đặt các cổng đó, cùng với tài khoản, giọng nói và trang quản trị.

`build_app` trong [`runtime.py`](../backend/src/interview_app/runtime.py) tạo các phần thật; `create_application` trong [`main.py`](../backend/src/interview_app/main.py) nối chúng lại. Test gọi thẳng `create_application` với các phần giả. README, code, tài liệu tra cứu, bộ nhớ và huấn luyện viên được phép vắng mặt: buổi phỏng vấn vẫn chạy, chỉ kém phong phú hơn.

## Một buổi phỏng vấn

```text
PREPARING → READY → ACTIVE ⇄ PAUSED → FINISHING → COMPLETED
```

| Bước | Tài liệu |
|---|---|
| Đọc CV và JD | [cv-reading.md](cv-reading.md) |
| Soạn câu hỏi | [question-planning.md](question-planning.md) |
| Phỏng vấn | [interviewer.md](interviewer.md) |
| Chấm điểm | [grading.md](grading.md) |
| Ghi nhớ và luyện tập | [practice-and-memory.md](practice-and-memory.md) |

Mọi thứ của một buổi nằm trong một `SessionState` ([`contracts.py`](../backend/src/interview_core/contracts.py)), lưu thành JSON trong bảng `interview_sessions`. Khi đổi `SessionState`, các buổi đã lưu vẫn phải mở được.

Mỗi thao tác mang `expected_revision` và `Idempotency-Key`. Gửi lại cùng một yêu cầu thì nhận lại kết quả cũ, và hai tab mở cùng lúc không ghi đè nhau. Chi tiết ở [API](../backend/src/interview_core/API.md).

## Thời hạn, và khi model bận

| Thao tác | Thời hạn |
|---|---|
| Soạn câu hỏi | `PREPARE_TIMEOUT_S`, mặc định 240 giây. Giữ dưới 300 giây, vì frontend chỉ chờ tới đó |
| Một câu trả lời | 25 giây |
| Chấm điểm | 170 giây, trong đó 50 giây cho người kiểm sự thật |
| Thao tác khác | 120 giây |

`LLMClient` ([`llm.py`](../backend/src/interview_core/llm.py)) xử lý model bận như sau:

- Model báo quá tải (429, 503) hoặc treo quá hạn thì chuyển ngay sang model kế tiếp trong `LLM_FALLBACK_MODELS`. Model bận bị né 120 giây, gấp đôi sau mỗi lần bận liên tiếp, nhiều nhất 30 phút.
- Mọi model đều bận thì chờ đúng số giây nhà cung cấp báo nếu còn kịp; không kịp thì báo lỗi ngay. Hết lượt của ngày thì lỗi kèm giờ dùng lại được (`available_at`).
- Đang phỏng vấn thì buổi không dừng: AI hỏi câu kế tiếp đã soạn, còn câu trả lời vẫn được chấm cuối buổi.

## Dữ liệu được giữ bao lâu

| Dữ liệu | Giữ |
|---|---|
| Buổi phỏng vấn: câu trả lời, báo cáo, chữ của CV và JD đã che | 90 ngày |
| CV, JD và README không thuộc buổi nào | 1 ngày |
| Các lượt chạy trên trang theo dõi | 30 ngày |
| Bộ nhớ dài hạn | số ngày ứng viên chọn (mặc định 90), tính từ lần cập nhật cuối |

[`retention.py`](../backend/src/interview_app/retention.py) dọn mỗi ngày. Ứng viên đọc các số này trong `frontend/src/lib/data-notice.ts`, nên đổi thì đổi cả hai nơi. Xoá tài khoản là xoá hết các dữ liệu trên.

Trang theo dõi chỉ lưu tên bước, thời lượng, model, số token và lý do hỏng. Nó không lưu prompt, CV, JD hay câu trả lời, trừ câu trả lời bị bộ chặn từ chối, để quản trị viên xem bộ chặn có nhầm không.
