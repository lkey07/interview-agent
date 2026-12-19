# Truy xuất tri thức phỏng vấn trên pgvector

Runtime dùng `VectorKnowledgePort`. Mỗi câu hỏi và mỗi mô tả năng lực trong catalog riêng tư là một Document. Adapter tải khung qua filter role, level và phiên bản. Khi tìm câu, adapter dùng mô tả năng lực, cộng `focus` của năng lực đó nếu planner truyền (yêu cầu trong JD và bằng chứng trong CV), làm truy vấn và lọc theo role, competency, level, language và phiên bản. Type và difficulty được thêm vào filter khi caller truyền. Adapter so sánh ID, metadata và văn bản nhận được với catalog trước khi trả kết quả.

Catalog được đọc từ thư mục riêng tư do `INTERVIEW_QUESTION_CATALOG_DIR` chỉ định (Docker mặc định `/app/private/catalog`); xem [README của knowledge](../../features/knowledge/README.md). Cấu hình `INTERVIEW_KNOWLEDGE_COLLECTION` trong Compose và môi trường chạy trực tiếp. Giá trị mặc định là `interview_knowledge_v2`. Adapter tạo embedding cho các mục thiếu hoặc thay đổi khi truy xuất lần đầu và upsert theo ID ổn định. Phiên đã lưu tiếp tục dùng kịch bản đã lưu. Khi đổi nội dung các mục hiện có, tăng version trong hai file catalog cùng lúc. Khi thêm hoặc bỏ mục mà giữ nguyên các mục còn lại, có thể giữ version để dùng lại vector sẵn có. Truy xuất lọc theo các ID đang có trong catalog, kể cả khi collection còn lưu vector của các mục đã bỏ.

Nếu giới hạn embedding làm lần chuẩn bị đầu gặp lỗi, hệ thống trả `QUESTION_BANK_UNAVAILABLE` và cho thử lại. Các batch đã ghi được dùng lại. Có thể tạo index trước khi phục vụ phiên bằng lệnh sau trong container backend đã cấu hình. Nếu provider giới hạn theo phút, đợi quota hồi rồi chạy lại.

```sh
docker compose exec backend python -c "import asyncio; from interview_app.adapters.rag.question_bank import VectorKnowledgePort; from interview_app.utils.db_connect import create_db_engine, create_vector_store; import os; asyncio.run(VectorKnowledgePort(create_vector_store(create_db_engine(), os.getenv('INTERVIEW_KNOWLEDGE_COLLECTION', 'interview_knowledge_v2'))).ensure_index())"
```

Kiểm tra chuẩn bị một phiên hư cấu sau khi index. Nếu cần rollback, dùng lại image hoặc checkout trước thay đổi cùng cấu hình collection cũ tương ứng. Các collection cũ được giữ trong cơ sở dữ liệu.

Để kiểm thử chức năng không gọi API embedding, đặt `INTERVIEW_EMBEDDING_BACKEND=local-test` trước khi chạy Compose. Backend gắn hậu tố `_local_test_v1` cho cả collection catalog và collection CV/JD. Vector test dùng từ khóa đã băm và chỉ phù hợp kiểm tra luồng. Model chat vẫn dùng cấu hình `LLM_*`, vì vậy hãy dùng hồ sơ hư cấu khi test.

Đáp án chấm điểm (`expected_signals`) không nằm trong catalog, collection hay image. Grader đọc chúng từ file riêng tư do `INTERVIEW_QUESTION_GUIDANCE_PATH` chỉ định; xem [README của knowledge](../../features/knowledge/README.md).
