# Giao diện và API Gateway

Ứng dụng Next.js cung cấp giao diện luyện phỏng vấn và API Gateway tại `src/app/api/v1/interviews/`. Gateway giữ token consent trong cookie HttpOnly, chuyển yêu cầu tới FastAPI và trả lại mã trạng thái của backend.

## Chạy

Sau khi khởi động PostgreSQL và backend theo [README gốc](../README.md):

```bash
npm ci
cp .env.example .env.local
npm run dev
```

Mở `http://localhost:3000`. `BACKEND_API_URL` là địa chỉ FastAPI; `BACKEND_CORE_URL` là địa chỉ core được mount tại `/core`. Hai biến này được đọc phía server Next.js. Nếu đổi cổng backend, cập nhật cả hai URL. Không commit `.env.local`.

## Luồng hiện tại

1. Chọn một trong bảy vai trò (mặc định AI Engineer), cấp độ Intern/Junior/Middle/Senior và thời lượng 30/45/60 phút.
2. Xác nhận consent, tải CV và JD; backend lưu đoạn đã xử lý vào pgvector rồi Gateway tạo phiên.
3. Backend chuẩn bị kịch bản. Giao diện tự gọi bước chuẩn bị và hiển thị chủ đề, số câu hỏi chính để ứng viên duyệt.
4. Ứng viên xác nhận và bắt đầu, trả lời nhiều lượt, có thể tạm dừng/tiếp tục trong phần hỏi đáp. Câu trả lời xuất hiện ngay trong chat khi gửi; đồng hồ lấy thời gian còn lại từ backend và dừng khi phiên tạm dừng. Khi kết thúc hỏi đáp, chọn **Chuyển sang bài lập trình** để chạy thử Python và nộp bài. Mỗi bài có một lượt nộp chính thức sau khi chạy thử. Báo cáo mở khi mọi bài đã chấm hoặc hết giờ và các lượt nộp đã chấm xong. Phần giải thích vẫn mở sau hạn nộp. Bản nháp lưu theo từng bài trong trình duyệt.

Số câu hỏi chính đến từ kịch bản thực tế, không cố định trong UI. Ngân hàng câu hỏi hiện có áp dụng cho Backend Junior; những cấu hình khác dùng câu hỏi Gemini tạo từ JD/CV. Trang `/login` mới là giao diện; chưa có API tài khoản. Nhập và phát giọng nói phụ thuộc trình duyệt. Chấm điểm và thực thi mã chưa được tích hợp.

## Hai ngôn ngữ

Chữ trên giao diện viết bằng tiếng Việt ngay trong code: `t('Tiếp tục')`. Bản tiếng Anh nằm trong `src/lib/i18n/en.ts`; thiếu bản dịch thì `npm run typecheck` báo lỗi. Trang quản trị chỉ có tiếng Việt.

## Kiểm tra

```bash
npm run typecheck
npm run format:check
npm run build
npm run test:e2e   # cần: npx playwright install chromium
```
