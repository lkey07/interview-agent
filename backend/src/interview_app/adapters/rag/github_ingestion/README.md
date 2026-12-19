# Nạp README từ GitHub (Giai đoạn 2, Luân)

Module nằm trong `interview_app.adapters.rag.github_ingestion`, cùng nhóm với các adapter nạp và truy xuất CV/JD. Phần nhận CV của backend sẽ gọi module này sau khi CV được đánh chỉ mục.

Tính năng này chỉ đọc các repository GitHub được dẫn link trong CV đã nạp và thuộc phạm vi một người dùng. Mỗi link trỏ đến một repository. README của repository được lấy qua GitHub API tại một commit cố định; hệ thống không duyệt thêm link, repository hoặc hình ảnh khác.

## Lưu trữ

`schema.sql` tạo ba bảng trong PostgreSQL dùng cùng pgvector: bản chụp README cố định cho mỗi bộ `(owner_id, cv_id, repo_url)`, các chunk làm dữ liệu nguồn và bảng liên kết phiên phỏng vấn với bản chụp README. Mỗi chunk lưu vị trí ký tự, khoảng dòng, loại dữ liệu và URL trỏ đến đúng dòng nguồn. `original_text` luôn là phần cắt chính xác từ README đã lưu. Chunk chứa bảng, Mermaid hoặc cây thư mục có thêm `embedding_text` được diễn giải theo quy tắc cố định; đoạn văn, danh sách và mã nguồn thông thường không có trường này.

Hệ thống hỗ trợ bảng Markdown và bảng HTML đơn giản. Với loại Mermaid chưa thể diễn giải chắc chắn, hệ thống dùng nội dung gốc để tạo embedding. Bản ghi vector chứa văn bản phục vụ tìm kiếm và các mã định danh; nội dung trích dẫn chuẩn nằm trong bản ghi chunk.

## Cách sử dụng

Gọi `ReadmeRepository.ensure_schema()` một lần khi triển khai hoặc khởi động, sau đó tạo `GitHubIngestionService(repository, vector_store)`. Khi CV đã được đánh chỉ mục bằng `IngestionPipeline.ingest_document(..., "cv", owner_id=..., source_id=cv_id)`, gọi `service.ingest_cv(owner_id, cv_id)`. Kết quả có trạng thái theo từng repository và thông báo rõ ràng nếu không truy cập được repository, thiếu README, vượt giới hạn GitHub API hoặc tạo embedding thất bại. Có thể đặt `GITHUB_TOKEN` để tăng giới hạn của API. Không có token thì GitHub API chỉ cho 60 request mỗi giờ, mà mỗi README cần 3 request. Khi API trả lỗi giới hạn (403/429) hoặc không kết nối được, module đọc README mà không qua API: lấy commit của nhánh mặc định từ ref advertisement của git (`github.com/<owner>/<repo>.git/info/refs`), rồi tải README tại đúng commit đó từ `raw.githubusercontent.com`. Hai địa chỉ này không bị tính vào giới hạn của API, và README vẫn được gắn với commit cố định. Bước tạo embedding cho README được thử lại tối đa 3 lần khi gặp lỗi tạm thời. Dùng `service.ingest_link(...)` để kiểm tra một link được truyền trực tiếp, kể cả link không hợp lệ.

Sau khi tạo phiên, gọi `await repository.bind_session(owner_id, session_id)` để liên kết các README đã nạp thành công từ `cv_id` của phiên. Repository đối chiếu người dùng sở hữu và mã CV với trạng thái phiên thực tế trong `SessionStore`. Khi truy xuất, `await repository.list_session_chunks(owner_id, session_id)` cũng thực hiện kiểm tra đó và tạo liên kết còn thiếu nếu cần. Hàm này kiểm tra từng chunk với README đã lưu, rồi trả về nội dung gốc và URL trỏ đến dòng tại commit cố định. Adapter RAG cần đối chiếu kết quả tìm kiếm vector theo `chunk_id` với các chunk thuộc phiên này, và chỉ trích dẫn `original_text`, không trích dẫn `embedding_text`.

Runtime HTTP gọi `ingest_cv` sau khi CV được đánh chỉ mục. Trạng thái phiên, README gốc và bản ghi vector cùng được lưu trong PostgreSQL.

## Dùng README để đặt câu hỏi

`ReadmeEvidence` (`evidence.py`) là adapter `ReadmePort` mà planner gọi khi chuẩn bị phiên, sau bước tra ngân hàng câu hỏi. Planner không nhận toàn bộ README mà chỉ nhận vài đoạn được chọn:

1. Luật lọc bỏ các đoạn không dùng để hỏi được: mục cài đặt, chạy, cách dùng, license, đóng góp, tác giả, mục lục, biến môi trường (tiếng Anh và tiếng Việt, xét ở mọi cấp heading trừ tiêu đề README); khối code chỉ gồm lệnh shell hoặc biến `.env`; dòng chỉ có badge, ảnh hoặc link; heading không có nội dung.
2. Với mỗi năng lực, adapter tìm vector trong các README của phiên bằng cùng chuỗi focus dùng để tra ngân hàng câu hỏi. Mỗi repo có kết quả phù hợp được giữ thêm đoạn giới thiệu làm ngữ cảnh. Mỗi năng lực lấy tối đa 2 đoạn (chọn đoạn tốt nhất của mọi năng lực trước khi lấy đoạn thứ hai), mỗi repo tối đa 4 đoạn, tổng tối đa 8 đoạn và 9.000 ký tự (`SelectionLimits`). Nếu tìm vector lỗi, adapter chỉ giữ tối đa 4 đoạn theo luật (đoạn giới thiệu, kiến trúc, tính năng…).

Mỗi đoạn được chuyển thành `EvidenceChunk` loại `readme` (version là commit SHA, `text` là `original_text`) kèm `label` dạng `GitHub README · <tên repo> · <mục>`. Label không chứa owner, vì đó thường là username GitHub của ứng viên. Heading được bỏ định dạng Markdown (`**`, liên kết, ảnh, thẻ HTML). Planner chỉ trích dẫn từ `text`. Trong `source_plan`, tối đa 2 slot phía CV của các năng lực có đoạn README phù hợp được chuyển thành `readme`. Nếu có đoạn README nhưng không khớp được năng lực nào (ví dụ bước tìm vector lỗi), vẫn giữ 1 slot README. Nếu kịch bản không có câu nào trích README, planner bị yêu cầu sửa lại (`SCENARIO_README_UNUSED`) khi còn budget; nếu hết budget thì chỉ ghi cảnh báo. Khi cân bằng nguồn, README được tính là CV. Khi ứng viên nêu tuyên bố về quy mô hoặc cách vận hành dự án (ví dụ "pipeline của em chạy một tỷ bản ghi mỗi ngày"), tuyên bố đó được đối chiếu với cả đoạn README. Đoạn README không được đưa vào bước dựng hồ sơ năng lực. Khi đang hỏi một câu dựa trên README, `RetrievedContext` giữ đoạn mà câu đó trích dẫn trong ngữ cảnh của follow-up.

README là phần bổ sung: lỗi đọc, tìm kiếm, kiểm tra hoặc hết thời gian (`README_TIMEOUT_S`) chỉ thêm cảnh báo `README_UNAVAILABLE`, kịch bản vẫn được tạo từ CV/JD. Planner không gọi README khi đã hết tool budget.

## Bàn giao tích hợp và kiểm thử

- Bên triển khai luồng nhận CV cần truyền `owner_id` và `cv_id` của CV đã đánh chỉ mục vào `service.ingest_cv(owner_id, cv_id)`. Sau khi tạo phiên, có thể gọi `bind_session`; `list_session_chunks` cũng tự tạo liên kết còn thiếu và chỉ trả về chunk thuộc đúng người dùng, CV và phiên.
- Để chạy, cần PostgreSQL có pgvector, `DATABASE_URL` và `GEMINI_EMBEDDING_API_KEY`. Cấu hình vector store dùng `gemini-embedding-001` theo mặc định; `GITHUB_TOKEN` là tùy chọn khi gọi GitHub API.
- Việc lập chỉ mục README là tác vụ bổ sung; lỗi GitHub hoặc README không chặn bước nạp CV/JD hay bước tạo kịch bản.
