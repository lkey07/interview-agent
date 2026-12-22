# Máy chạy mã cô lập

Chạy Python cho buổi Live code, agent kiểm chứng kiến thức và agent luyện tập. Backend ghi việc vào bảng `coding_submissions` trong PostgreSQL; worker lấy ra chạy rồi ghi kết quả lại.

## Chạy cùng dự án

Khởi động toàn bộ dịch vụ bằng `docker compose up -d --build`. Xem nhật ký worker bằng `docker compose logs -f coding-worker`. Nếu chạy FastAPI và Next.js trực tiếp trên máy host, khởi động PostgreSQL và worker bằng `docker compose up -d --build db coding-worker`.

## Cô lập

Mã chạy trong CPython 3.12 WASI (Wasmtime) với bộ nhớ riêng 48 MiB và chỉ có quyền đọc thư viện chuẩn. Mỗi lần chạy dùng một tiến trình mới, giới hạn 10 giây và 8 tỷ đơn vị fuel. Lỗi khởi động được thử lại tối đa hai lần.

Có hai chế độ: `script` chạy một đoạn mã và trả lại những gì nó in ra; `submit` chạy lời giải của một bài Live code trên bộ test ẩn trong `bank.py` và trả lại kết quả từng test.
