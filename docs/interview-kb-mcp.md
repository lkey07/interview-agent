# Máy chủ MCP `interview-kb`

Ngân hàng câu hỏi, đáp án, thang chấm và tài liệu kỹ thuật chính thức nằm sau một máy chủ MCP ([`features/interview_kb`](../backend/src/interview_app/features/interview_kb/)). Lý do: AI phỏng vấn không được biết đáp án. Ứng viên có dụ được AI làm trái lệnh thì nó cũng không có gì để lộ, vì token của nó không đọc được đáp án.

## Ai được làm gì

| Công cụ | Quyền cần có | Trả về |
|---|---|---|
| `search_questions`, `get_question` | `questions:read` | Câu hỏi và thông tin công khai của câu |
| `get_rubric` | `rubric:read` | Ý phải có trong câu trả lời tốt, gợi ý hỏi tiếp, thang chấm |
| `submit_question` | `questions:write` | Mã đề xuất; câu nằm chờ quản trị viên duyệt |
| `list_docs`, `search_docs` | `docs:read` | Tên các bộ tài liệu; đoạn tài liệu kèm đường dẫn |

Hai tài nguyên `kb://roles` và `kb://frameworks/{role}/{level}` cần `questions:read`.

| Người dùng | Token trong `.env` | Quyền |
|---|---|---|
| AI phỏng vấn | `INTERVIEW_KB_INTERVIEWER_TOKEN` | `questions:read` |
| Người chấm | `INTERVIEW_KB_GRADER_TOKEN` | `questions:read`, `rubric:read` |
| AI kiểm tra kiến thức, AI luyện tập | `INTERVIEW_KB_DOCS_TOKEN` | `docs:read` |
| Phần mềm bên ngoài | `INTERVIEW_KB_EXTERNAL_TOKEN` | `questions:read`, `docs:read` |
| Người góp câu hỏi | `INTERVIEW_KB_CONTRIBUTOR_TOKEN` | `questions:read`, `questions:write` |

AI kiểm tra kiến thức và AI luyện tập đọc thẳng câu trả lời của ứng viên, nên token của chúng chỉ mở được tài liệu công khai. Chạy mã Python không nằm ở đây: để ngỏ việc chạy mã cho phần mềm bên ngoài là thêm một rủi ro mà chưa ai cần.

Thêm người dùng khác bằng `INTERVIEW_KB_CLIENTS_FILE`. Bảng quyền nằm ở [`scopes.py`](../backend/src/interview_app/features/interview_kb/scopes.py). Xem đầy đủ tham số và kết quả của từng công cụ:

```bash
python -m interview_app.features.interview_kb --describe
```

## Các lớp bảo vệ

- Quyền được kiểm hai lần: ở lớp nhận yêu cầu (`server.py`) và trong `service.py`. Quên một nơi thì nơi kia vẫn chặn.
- Tham số lạ bị từ chối thay vì lặng lẽ bỏ qua, nên thử xin `include_expected_signals` cũng để lại dấu vết.
- Đáp án chỉ có trong kết quả của `get_rubric`. Hai công cụ đọc câu hỏi không trả đáp án, kể cả cho người có `rubric:read`.
- Mỗi lời gọi ghi một dòng nhật ký: ai gọi, gọi gì, được hay bị từ chối. Database chặn việc sửa và xoá nhật ký. Nhật ký không chứa đáp án hay chữ lấy từ CV và JD.
- Token chỉ được giữ ở dạng băm. Muốn thu hồi thì đổi token trong `.env` rồi khởi động lại.

## Góp câu hỏi

Câu từ `submit_question` nằm ở hàng chờ, không công cụ nào đọc được. Máy chủ đánh dấu câu nghi có lệnh cho AI, câu gần trùng và câu thiếu đáp án. Quản trị viên sửa, duyệt hoặc từ chối ở `/admin/knowledge-base`; không công cụ MCP nào duyệt được.

Câu đã duyệt vào kho tìm kiếm ngay và ngang hàng với câu gốc. Khi ngừng dùng, câu rời kho tìm kiếm nhưng người chấm vẫn đọc được đáp án để chấm các buổi cũ. "Xuất JSON" cho ra các câu theo khuôn của `question_bank.json` để gộp vào ngân hàng.

## Chạy

**Mặc định** máy chủ nằm trong backend. Các AI vẫn đi qua MCP, mỗi bên một danh tính, nên không cần cấu hình gì.

**Tách riêng**, để phần mềm khác cũng dùng được: đặt năm token (từ 16 ký tự), rồi

```bash
docker compose --profile mcp up -d interview-kb    # http://localhost:8765/mcp
```

Muốn cả backend đi qua máy chủ này thì đặt thêm `INTERVIEW_KB_URL=http://interview-kb:8765/mcp`.

**Trên máy cá nhân** với Claude Desktop hoặc MCP Inspector, qua stdio:

```json
{
  "mcpServers": {
    "interview-kb": {
      "command": "python",
      "args": ["-m", "interview_app.features.interview_kb", "--transport", "stdio"],
      "env": {
        "INTERVIEW_KB_EXTERNAL_TOKEN": "<token>",
        "INTERVIEW_KB_TOKEN": "<cùng token đó>"
      }
    }
  }
}
```

`python` là môi trường đã cài `pip install -e "./backend[rag]"`. Không có `DATABASE_URL` thì tìm câu hỏi theo từ khoá, không có tài liệu kỹ thuật và ghi vào `data/interview_kb.sqlite3`; có thì dùng pgvector.
