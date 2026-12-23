# Đọc GitHub của ứng viên

Khi nhận CV, `DocumentIntake` gọi `GitHubIngestionService.ingest_cv` với các link lấy từ tệp CV. Ứng dụng đọc những repository được dẫn link. CV chỉ có link hồ sơ thì đọc các repository gần đây của hồ sơ đó. Nội dung luôn gắn với một commit cố định, và ứng dụng không chạy bất cứ thứ gì trong repository.

GitHub lỗi thì buổi phỏng vấn vẫn được soạn từ CV và JD.

## README

README chỉ giúp AI hiểu CV. Câu hỏi về việc đã làm vẫn bám một dòng của CV, vì README có thể tả công sức của cả nhóm hoặc của người khác.

- **Tải về** (`fetch.py`): qua GitHub API. Không có `GITHUB_TOKEN`, API chỉ cho 60 lượt mỗi giờ, mà mỗi README cần 3 lượt. Hết lượt thì đọc thẳng từ `github.com` và `raw.githubusercontent.com`, hai nơi không tính vào giới hạn này.
- **Cắt đoạn** (`markdown.py`): mỗi đoạn nhớ dòng của nó để dẫn link đúng chỗ. Bảng, sơ đồ Mermaid và cây thư mục có thêm bản diễn giải để tìm kiếm (`embedding_text`); khi trích dẫn chỉ dùng chữ gốc (`original_text`).
- **Chọn đoạn** (`evidence.py`): bỏ mục cài đặt, giấy phép, huy hiệu, lệnh shell... rồi tìm theo từng chủ đề của buổi phỏng vấn. Nhiều nhất 8 đoạn và 9.000 ký tự, mỗi repository tối đa 4 đoạn.

README được lưu trong PostgreSQL theo người dùng và CV. Mỗi lần đọc lại đều kiểm chủ sở hữu và so đoạn với bản gốc.

## Code

`GitHubCodeReader` (`code.py`) tải tối đa 3 repository dưới dạng một tệp zip và giữ trong bộ nhớ, không giải nén ra đĩa. Thư viện, code sinh tự động và tệp quá lớn bị bỏ. Mật khẩu và khoá lỡ đưa lên GitHub được che trước khi AI đọc.

Agent đọc code ([`investigation.py`](../../../../interview_core/investigation.py)) tự mở tệp và chọn tối đa 4 đoạn đáng hỏi. Ứng dụng kiểm rằng từng đoạn có thật.
