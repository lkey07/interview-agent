# Bài lập trình trong phiên phỏng vấn (LeetCode-style Sandbox)

## Mục tiêu triển khai

> Xây một trải nghiệm lập trình Python theo bố cục và cách chấm của LeetCode ngay trong phiên phỏng vấn. Ngân hàng câu hỏi gồm **24 bài kinh điển từ LeetCode** chia đều 3 mức độ (**8 Dễ · 8 Trung bình · 8 Khó**). Mỗi bài có **3 test công khai + 25 test ẩn = 28 test**, được chạy cô lập bằng CPython 3.12 WebAssembly (Wasmtime). Mỗi phiên phỏng vấn tự động nhận bộ đề riêng biệt về **số lượng** và **độ khó** theo cấp độ, thời lượng, vai trò và mã phiên.

## Phân bổ câu hỏi theo từng phiên phỏng vấn

| Thời lượng phiên | Intern | Junior | Middle | Senior |
| --- | --- | --- | --- | --- |
| **≤ 30 phút** *(1 bài)* | 1 Dễ | 1 Dễ | 1 Trung bình | 1 Trung bình |
| **45 phút** *(2 bài)* | 2 Dễ | 1 Dễ + 1 Trung bình | 2 Trung bình | 1 Trung bình + 1 Khó |
| **60 phút** *(3 bài)* | 2 Dễ + 1 Trung bình | 1 Dễ + 2 Trung bình | 2 Trung bình + 1 Khó | 1 Trung bình + 2 Khó |

- Mỗi lượt phỏng vấn sử dụng `session_id` kết hợp **vai trò (role)** để chọn các bài **không trùng lặp** từ ngân hàng 24 bài, đảm bảo tải lại trang luôn giữ đúng bộ đề của phiên đó, đồng thời các lượt phỏng vấn khác nhau nhận bộ câu hỏi đa dạng.

## Ngân hàng 24 bài tập LeetCode (v3)

- **Dễ (8 bài)**: `1. Two Sum`, `20. Valid Parentheses`, `121. Best Time to Buy and Sell Stock`, `125. Valid Palindrome`, `169. Majority Element`, `217. Contains Duplicate`, `242. Valid Anagram`, `704. Binary Search`
- **Trung bình (8 bài)**: `3. Longest Substring Without Repeating Characters`, `11. Container With Most Water`, `49. Group Anagrams`, `56. Merge Intervals`, `238. Product of Array Except Self`, `322. Coin Change`, `560. Subarray Sum Equals K`, `739. Daily Temperatures`
- **Khó (8 bài)**: `4. Median of Two Sorted Arrays`, `32. Longest Valid Parentheses`, `41. First Missing Positive`, `42. Trapping Rain Water`, `76. Minimum Window Substring`, `84. Largest Rectangle in Histogram`, `239. Sliding Window Maximum`, `1235. Maximum Profit in Job Scheduling`

## Trải nghiệm ứng viên & Cách chấm (tham khảo LeetCode)

- Viết lời giải theo chuẩn `class Solution:` của LeetCode (Python 3.12).
- **Chạy thử (Run)**: chạy toàn bộ 3 test công khai (hoặc tối đa 8 test tùy chỉnh trong tab **Testcase**), hiển thị riêng **Input**, **Stdout** (`print`), **Output**, **Expected**, thời gian chạy (`ms`) và trạng thái từng case.
- **Nộp bài (Submit)**: chạy **3 test công khai + 25 test ẩn = 28 test**, tính số testcase đạt trên cả bộ kiểm thử, hiển thị chi tiết lỗi đầu tiên trên test công khai và trả về trạng thái: `Accepted`, `Wrong Answer`, `Compile Error`, `Runtime Error`, `Time Limit Exceeded`, `Memory Limit Exceeded`, `Output Limit Exceeded`.
- Bản nháp được tự động lưu trên trình duyệt theo phiên, phiên bản đề (`v3`) và từng bài.

## Chạy cùng dự án

Khởi động toàn bộ dịch vụ bằng `docker compose up -d --build`. Xem nhật ký worker chấm bài bằng `docker compose logs -f coding-worker`. Nếu chạy FastAPI và Next.js trực tiếp trên máy host, khởi động PostgreSQL và worker bằng `docker compose up -d --build db coding-worker`.

## Cô lập và kết quả

Worker kết nối PostgreSQL để nhận bài. Mã ứng viên chạy trong CPython WASI với bộ nhớ riêng 48 MiB và chỉ có quyền đọc thư viện chuẩn. Mỗi test dùng một tiến trình mới, giới hạn 10 giây và 8 tỷ đơn vị fuel. Worker giữ đáp án và đối chiếu bên ngoài guest. `runtime_ms` đo trực tiếp thời gian thực thi hàm của ứng viên bên trong guest (`time.perf_counter()`), tách khỏi overhead khởi chạy Python/Wasmtime (chỉ dùng wall-clock khi bị timeout). Lỗi khởi động được thử lại tối đa hai lần. Nếu chỉ có lỗi hệ thống, báo cáo miễn tính điểm bài đó.

Trước khi nộp chính thức, ứng viên có thể chạy test công khai và test tự tạo. Mỗi bài chỉ nộp một lần. Sau khi chấm, hệ thống lưu một câu hỏi về dòng mã cụ thể. Sau khi hết giờ, ứng viên có thể trả lời trong trang lập trình trước khi xem báo cáo. Phiên cũ có nhiều lượt nộp vẫn dùng điểm cao nhất.

## Kiểm thử nghiệm thu

Từ thư mục gốc, với image worker đã build, chạy bộ đối chiếu 10 bài × 3 lời giải trong container tạm. Điều chỉnh tên image theo project Compose của bạn.

```bash
tar -c sandbox/{judge,worker}.py evals/coding_acceptance.py evals/data/uc04_cases.json backend/src/interview_app/features/coding/{bank,review}.py |
  docker run --rm -i --network none --cpus 1 --memory 512m --pids-limit 64 --read-only \
    --cap-drop ALL --security-opt no-new-privileges --tmpfs /tmp:size=128m \
    -e PYTHONPATH=/tmp/sandbox:/tmp/backend/src nhom-14-coding-worker \
    sh -c 'cd /tmp && tar -x && python evals/coding_acceptance.py'
docker compose exec -T backend python - < evals/coding_session_acceptance.py
```

Bộ kiểm thử API tạo schema PostgreSQL ngẫu nhiên, kiểm tra lịch sử, giải thích, phân quyền, đồng hồ và báo cáo, rồi dọn schema vừa tạo. Contract cho agent nằm trong [coding-assessment](../skills/coding-assessment/SKILL.md).
