# Truy xuất tri thức phỏng vấn trên pgvector

Runtime dùng `VectorKnowledgePort`. Mỗi câu hỏi và mỗi mô tả năng lực trong catalog là một Document. Adapter tải khung qua filter role, level và phiên bản. Khi tìm câu, adapter dùng mô tả năng lực, cộng `focus` của năng lực đó nếu có (yêu cầu trong JD và việc đã làm trong CV), làm truy vấn và lọc theo role, competency, level, language và phiên bản. Type và difficulty được thêm vào filter khi caller truyền. Adapter so sánh ID, metadata và văn bản nhận được với catalog trước khi trả kết quả.

Catalog được đọc từ `data/knowledge/`; xem [README của knowledge](../../features/knowledge/README.md). Cấu hình `INTERVIEW_KNOWLEDGE_COLLECTION` trong Compose và môi trường chạy trực tiếp. Giá trị mặc định là `interview_knowledge_v2`. Adapter tạo embedding cho các mục thiếu hoặc thay đổi khi truy xuất lần đầu và upsert theo ID ổn định. Phiên đã lưu tiếp tục dùng kịch bản đã lưu. Khi sửa, thêm hoặc bỏ mục thì giữ nguyên version: vector của các mục không đổi được dùng lại. Đổi version là tạo lại toàn bộ. Truy xuất lọc theo các ID đang có trong catalog, kể cả khi collection còn lưu vector của các mục đã bỏ.

Nếu giới hạn embedding làm lần chuẩn bị đầu gặp lỗi, hệ thống trả `QUESTION_BANK_UNAVAILABLE` và cho thử lại. Các batch đã ghi được dùng lại. Có thể tạo index trước khi phục vụ phiên bằng lệnh sau trong container backend đã cấu hình. Nếu provider giới hạn theo phút, đợi quota hồi rồi chạy lại.

```sh
docker compose exec backend python -c "import asyncio; from interview_app.adapters.rag.question_bank import VectorKnowledgePort; from interview_app.utils.db_connect import create_db_engine, create_vector_store; import os; asyncio.run(VectorKnowledgePort(create_vector_store(create_db_engine(), os.getenv('INTERVIEW_KNOWLEDGE_COLLECTION', 'interview_knowledge_v2'))).ensure_index())"
```

Kiểm tra chuẩn bị một phiên hư cấu sau khi index. Nếu cần rollback, dùng lại image hoặc checkout trước thay đổi cùng cấu hình collection cũ tương ứng. Các collection cũ được giữ trong cơ sở dữ liệu.

Để kiểm thử chức năng không gọi API embedding, đặt `INTERVIEW_EMBEDDING_BACKEND=local-test` trước khi chạy Compose. Backend gắn hậu tố `_local_test_v1` cho cả collection catalog và collection CV/JD. Vector test dùng từ khóa đã băm và chỉ phù hợp kiểm tra luồng. Model chat vẫn dùng cấu hình `LLM_*`, vì vậy hãy dùng hồ sơ hư cấu khi test.

Đáp án chấm điểm (`expected_signals`) và gợi ý hỏi tiếp không vào catalog hay collection. Chỉ grader đọc chúng, từ `question_bank.json`; xem [README của knowledge](../../features/knowledge/README.md).
