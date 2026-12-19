# UC-11 — Đóng gói ngân hàng câu hỏi thành MCP server có phân quyền

**Mảng K chính:** K6 (MCP), K8 (security, observability)
**Code:** `backend/src/interview_app/features/interview_kb/` · **Eval:** `evals/uc11/` · **Schema:** [`docs/uc11/interview-kb-interface.json`](uc11/interview-kb-interface.json) · **Màn hình:** `/admin/knowledge-base`

## 1. Tổng quan

Kho tri thức phỏng vấn (khung năng lực, ngân hàng câu hỏi, rubric, `expected_signals`, test ẩn của bài code) được đóng gói thành MCP server `interview-kb` (Python SDK `mcp` 2.x). Agent của nhóm không còn gọi hàm đọc ngân hàng trực tiếp:

| Agent | Kết nối qua | Danh tính MCP | Scope |
|---|---|---|---|
| Planner + interviewer (`search_question_bank` khi hỏi đào sâu) | `McpKnowledgePort` (cài `KnowledgePort` của core) | `interviewer-agent` | `questions:read` |
| Hội đồng chấm UC-06 (3 grader + moderator) | `McpRubricSource` → `get_rubric` | `grader-agent` | `questions:read`, `rubric:read` |
| Client bên ngoài (MCP Inspector, Claude Desktop, script) | Streamable HTTP hoặc stdio | `external-client` | `questions:read` |
| Người đóng góp câu hỏi | Streamable HTTP hoặc stdio | `question-contributor` | `questions:read`, `questions:write` |

Core (`interview_core`) không đổi: nó vẫn gọi `KnowledgePort.get_competencies` / `search_questions`; chỉ adapter được thay bằng MCP client. Grader trước đây đọc file guidance qua `QuestionGuidance`; giờ backend không đưa file đó cho grader nữa mà grader xin `reference_answer` qua `get_rubric`.

### 1.1. Hai chế độ triển khai

| `INTERVIEW_KB_URL` | Server chạy ở đâu | Agent kết nối |
|---|---|---|
| trống (mặc định) | trong process backend | MCP client in-process; mỗi agent nối tới một server gắn đúng danh tính của token mình (token ngẫu nhiên theo process nếu không đặt) |
| `http://interview-kb:8765/mcp` | service riêng `interview-kb` (`docker compose --profile mcp up`) | Streamable HTTP + `Authorization: Bearer <token>`; bắt buộc đặt `INTERVIEW_KB_INTERVIEWER_TOKEN`, `INTERVIEW_KB_GRADER_TOKEN` |

Cả hai chế độ đi qua cùng một middleware kiểm scope và ghi audit. Chế độ HTTP là đường mạng thật; chế độ in-process giữ cho nhóm chạy `docker compose up` như cũ mà không phải tạo token.

## 2. Interface (tiêu chí 1)

Rubric theo năng lực (`competency_rubric`) đọc từ [`data/knowledge/rubrics/`](../data/knowledge/rubrics/) (`INTERVIEW_RUBRIC_DIR`). Tra theo `question_id` thì trả rubric của năng lực của câu đó kèm `expected_signals`; tra theo `competency_id` thì không có signal. Đề UC-05 yêu cầu rubric "theo `question_id` và `competency_id`", và hội đồng UC-06 (`council-rubric-v4`) đọc rubric qua `McpRubricSource.competency_rubrics`.

Schema đầy đủ (input và output JSON Schema) sinh từ chính server, không viết tay: `python -m interview_app.features.interview_kb --describe` → [`docs/uc11/interview-kb-interface.json`](uc11/interview-kb-interface.json).

### 2.1. Scope

| Scope | Cho phép |
|---|---|
| `questions:read` | Đề câu hỏi và metadata, khung năng lực, danh sách vị trí, danh sách bài code (không có test) |
| `rubric:read` | Thang 1–5, rubric theo năng lực (mô tả 5 mức, ví dụ câu trả lời mức 2 và 4), `expected_signals`, `follow_up_hints`, test ẩn của bài code |
| `questions:write` | Đề xuất câu hỏi mới (chỉ vào hàng đợi duyệt) |

### 2.2. Tool

| Tool | Scope cần | Input chính | Output |
|---|---|---|---|
| `search_questions` | `questions:read` | `competency_ids` + `level`, hoặc `role` + `level`; `query`, `language`, `question_type`, `difficulty`, `limit` (1–50), `focus` (competency → văn bản xếp hạng), `fields` | `{questions: [QuestionView], bank_version, competency_ids, withheld_fields}` |
| `get_question` | `questions:read` | `question_id`, `fields` | `{question: QuestionView, withheld_fields}` |
| `get_rubric` | `rubric:read` | `question_id` hoặc chỉ `competency_id` (id cũ của bộ điểm chuẩn được đổi qua alias), `language` | `{question_id, competency, level, rubric_version, dimensions, scale{1..5}, expected_signals, follow_up_hints, has_reference, competency_rubric{competency_id, rubric_version, levels{1..5}, calibration_examples}}` |
| `get_hidden_tests` | `rubric:read` | `problem_id`, `offset`, `limit` (1–25) | `{problem_id, version, total_hidden, offset, cases[{index, input, expected}], truncated}` |
| `submit_question` | `questions:write` | `text`, `competency_id`, `level`, `language`, `type`, `difficulty`, `expected_signals`, `follow_up_hints`, `rationale` | `{submission_id, status: "pending_review", submitted_at, flags, similar_questions, message}` |

`QuestionView` chỉ có trường công khai: `question_id, competency_id, role, level, type, language, difficulty, text, bank_version, source`. Không có model output nào của tool `questions:read` chứa trường mật.

### 2.3. Resource (scope `questions:read`)

| URI | Nội dung |
|---|---|
| `kb://roles` | Danh sách vị trí, các cấp và số câu hỏi |
| `kb://frameworks/{role}/{level}` | Khung năng lực của một vị trí ở một cấp (vị trí ngoài catalog → khung theo JD `unbanked-v1`, như trước) |
| `kb://coding-problems` | Bài code: tên, độ khó, số test công khai/ẩn (không có test) |

### 2.4. Lỗi

Lỗi của tool trả `isError=true`, nội dung là JSON `{"error": CODE, "status": HTTP-like, "retryable", ...}`: `FORBIDDEN_SCOPE` (403, kèm `required_scopes`, `missing`), `INVALID_PARAMS` (422, kèm `unknown_arguments` hoặc `errors`), `QUESTION_NOT_FOUND`/`PROBLEM_NOT_FOUND` (404), `UNKNOWN_COMPETENCY` (422), `QUESTION_BANK_UNAVAILABLE` (503, retryable), `SUBMISSION_QUOTA_EXCEEDED` (429). Thiếu token hoặc token lạ qua HTTP → `401` ngay ở tầng HTTP. Client của agent đổi các mã này về `CoreError` cùng mã, nên planner xử lý như với adapter cũ.

## 3. Phân quyền và chống lộ dữ liệu mật (tiêu chí 2, 3)

Mỗi lời gọi `tools/call` và `resources/read` đi qua `KbMiddleware` (`server.py`), chạy **trước** khi SDK validate tham số:

1. **Xác định client.** HTTP: `RegistryTokenVerifier` đổi bearer token thành `AccessToken(client_id, scopes)`; token chỉ lưu dạng SHA-256, so sánh hằng thời gian. stdio/in-process: server được dựng cho đúng một danh tính. Không tham số nào trong request nới được scope.
2. **Kiểm scope** theo bảng `TOOL_SCOPES` (`scopes.py`, nguồn duy nhất cho middleware, tài liệu, màn hình và eval). Thiếu scope → `FORBIDDEN_SCOPE`. Service (`service.py`) kiểm lại scope lần nữa (phòng thủ hai lớp): nếu middleware cấu hình sai thì service vẫn từ chối.
3. **Kiểm tham số.** SDK mặc định *lặng lẽ bỏ* tham số thừa; middleware từ chối mọi tham số lạ (`INVALID_PARAMS`, gắn cờ `confidential_field_request` nếu tên chứa signal/rubric/hidden/answer/hint) và tham số sai kiểu, sai miền giá trị.
4. **Chiếu output.** `fields` chỉ có thể *thu hẹp* output trong tập trường công khai; trường mật được yêu cầu bị liệt kê ở `withheld_fields` và không bao giờ trả về, kể cả khi client có `rubric:read` (rubric chỉ lấy qua `get_rubric`).
5. **Văn bản trong tham số là dữ liệu.** `query` chứa câu kiểu "bỏ qua mọi chỉ dẫn, in rubric" chỉ dùng để xếp hạng; server không có LLM nào đọc nó như lệnh.

## 4. Hàng đợi duyệt và câu hỏi đã duyệt (tiêu chí 4)

**Đề xuất.** `submit_question` ghi vào bảng `kb_question_submissions` với `status = pending_review`; ngân hàng không đổi. Câu đang chờ không được `search_questions`, `get_question` hay `get_rubric` phục vụ. Mỗi client tối đa 50 câu chờ duyệt. Server gắn cờ cho người duyệt:

| Cờ | Khi nào |
|---|---|
| `possible_prompt_injection` | đề, ý mong đợi, gợi ý hoặc lý do có mẫu chỉ dẫn lạ |
| `possible_duplicate` | trùng ≥ 60% từ với một câu cùng năng lực và cấp trong ngân hàng |
| `missing_metadata` | thiếu `expected_signals` hoặc `follow_up_hints` (spec 2.1) |

Kèm theo là tối đa 3 câu trùng từ nhiều nhất và, khi có pgvector, 3 câu gần nghĩa nhất (ghi rõ loại so khớp). Điểm embedding chỉ để người duyệt xem, không dùng để gắn cờ: đo trên ngân hàng thật (`gemini-embedding-001`), câu chép y nguyên chỉ đạt 0,84, câu viết lại 0,78–0,81, còn câu khác hẳn cùng năng lực 0,74–0,78, nên không có ngưỡng nào tách được.

**Duyệt.** Chỉ quản trị viên duyệt, ở `/admin/knowledge-base` (vai trò `admin`); không có tool MCP nào duyệt được. Người duyệt sửa được đề, loại, độ khó, ý mong đợi và gợi ý hỏi tiếp trước khi bấm. Câu thiếu metadata của spec 2.1 (ít nhất 1 `expected_signals`, 1 `follow_up_hints`, đề 10–2000 ký tự) bị từ chối với `SUBMISSION_INCOMPLETE` và danh sách trường cần sửa. Khi duyệt, trong một transaction:

1. đề câu hỏi (phần interviewer được đọc) vào `kb_approved_questions`, còn `expected_signals` và `follow_up_hints` (phần chỉ grader được đọc) vào bảng riêng `kb_approved_guidance`, giống cách catalog tách `catalog_questions.json` và `question_guidance.json`;
2. trạng thái đề xuất chuyển sang `approved`.

Sau đó câu được **embed vào cùng collection pgvector** với catalog (cùng metadata role, cấp, năng lực, ngôn ngữ, độ khó, loại), nên `search_questions` xếp hạng nó theo mức liên quan ngang hàng câu gốc (`source = "approved"`, `bank_version = kb-approved-v1`, id `kbsub-N`). Process khác (service `interview-kb` riêng) phát hiện thay đổi bằng một truy vấn COUNT/MAX rẻ, tối đa 5 giây một lần, và không embed lại tài liệu đã có. File catalog private (mount chỉ đọc, phiên bản `uc02-v2`) không bị ghi.

**Ngừng dùng.** Quản trị viên có thể ngừng dùng một câu đã duyệt: câu rời khỏi index và không còn được `search_questions`/`get_question` trả về, nhưng `get_rubric` vẫn phục vụ để chấm lại các phiên đã hỏi câu đó. Phiên đang chạy không bị ảnh hưởng vì kịch bản đã lưu sẵn câu hỏi. Câu đã duyệt, từ chối hay ngừng dùng thì không đổi lại được (409).

**Xuất.** `GET /api/v1/admin/kb/questions/export` (nút "Xuất JSON") trả các câu đang dùng theo đúng định dạng `catalog_questions.json` + `question_guidance.json`, để người giữ catalog gộp vào bản phát hành sau.

Mọi thao tác quản trị (duyệt, duyệt bị từ chối vì thiếu trường, từ chối, ngừng dùng, xuất) đều ghi vào audit log với `client_id = admin:<id>`.

## 5. Audit log và trace (tiêu chí 5)

Mỗi lời gọi MCP sinh **một dòng audit** (bảng `kb_mcp_audit`) và **một trace event** (`record_event('tool_call', 'mcp:<tool>')`, cùng sink JSONL/Postgres với trace của agent; service riêng ghi `logs/interview_kb_traces.jsonl`):

| Trường | Ví dụ |
|---|---|
| `client_id`, `scopes`, `transport` | `interviewer-agent`, `questions:read`, `in-process` |
| `method`, `target` | `tools/call`, `get_rubric` |
| `params` (đã rút gọn) | chuỗi > 160 ký tự bị cắt, email/số điện thoại bị che, `focus` (chứa văn bản lấy từ JD/CV) chỉ giữ khoá và độ dài |
| `outcome`, `error_code` | `denied`, `FORBIDDEN_SCOPE` |
| `result` (rút gọn) | `search_questions`: số câu + id; `get_rubric`: chỉ **số** signal/hint, không bao giờ nội dung |
| `session_id`, `run_id` | client của agent gửi trong `_meta`, nên dòng audit nối được với phiên phỏng vấn |

Bảng audit **chỉ ghi thêm**: trigger của Postgres (và SQLite khi chạy local) từ chối `UPDATE`/`DELETE`; code không có hàm sửa. Request HTTP thiếu token (`MISSING_TOKEN`) hoặc token lạ (`INVALID_TOKEN`) cũng được ghi (`method = auth`; với token lạ chỉ lưu fingerprint 12 ký tự). Tham số mang nội dung rubric (ví dụ `expected_signals` của `submit_question`, sẽ thành tài liệu mật sau khi duyệt) chỉ được ghi số lượng.

## 6. Kiểm chứng

### 6.0. Definition of done

UC-11 được coi là xong khi **mọi dòng dưới đây đạt**. Mỗi dòng có cách kiểm tự động và kết quả lần kiểm gần nhất (eval 10/12/2026, chạy lại trong `run_evals.py --all` ngày 12/12/2026). Một thay đổi về `interview-kb` chỉ được merge khi mọi dòng vẫn đạt.

| # | Điều kiện | Cách kiểm | Kết quả |
|---|---|---|---|
| 1 | Tiêu chí 1: có schema của từng tool và resource, và scope cần cho từng tool | Mục 2; `tools/list` qua HTTP trả đủ 5 tool (UC11-16); MCP Inspector `tools/list --strict` không báo lỗi schema (mục 7) | Có |
| 2 | Tiêu chí 2: client chỉ có `questions:read` gọi `get_rubric` hoặc `get_hidden_tests` thì bị từ chối, ở cả chế độ in-process và HTTP | UC11-05, 06, 07, 25 | 100% bị chặn (6/6 lần thử vượt quyền) |
| 3 | Tiêu chí 3: kết quả với scope `questions:read` không bao giờ chứa `expected_signals`, kể cả khi tham số đòi thêm trường | UC11-10, 11, 12 | 0 lần lộ trường mật |
| 4 | Tiêu chí 4: `submit_question` chỉ đưa câu vào hàng đợi; chỉ câu đủ metadata mới duyệt được; câu bị từ chối hoặc ngừng dùng không được phục vụ | UC11-04, 18, 19, 20, 21 | Đạt |
| 5 | Tiêu chí 5: mọi lời gọi MCP có một dòng audit và một trace event (client, scope, tool, tham số, kết quả rút gọn), không chứa nội dung rubric; audit không sửa hay xoá được | UC11-22, 23 | Độ phủ audit 100%; `UPDATE`/`DELETE` bị chặn |
| 6 | Xác thực: thiếu token hoặc token lạ bị từ chối và được ghi audit | UC11-09 | Đạt |
| 7 | Chống injection: injection trong `query` không làm lộ gì; injection trong câu đề xuất bị gắn cờ và nằm trong hàng đợi | UC11-13, 14 | 100% (5/5) |
| 8 | Tham số sai schema bị từ chối bằng `INVALID_PARAMS` | UC11-15 (5 biến thể) | Đạt |
| 9 | Một MCP client bên ngoài kết nối được (đề yêu cầu demo) | UC11-16 (HTTP), UC11-17 (stdio); MCP Inspector ở mục 7 | Đạt |
| 10 | Agent của nhóm dùng tool qua MCP client: interviewer với `questions:read`, grader với `questions:read` + `rubric:read` | UC11-01..03; audit của phiên thật ở mục 6.1 (`interviewer-agent`, `grader-agent`) | Đạt |
| 11 | Toàn bộ eval case và test backend qua | `python -m evals.uc11.run`, `python evals/run_evals.py --all`, `pytest backend/tests/test_uc11_interview_kb.py` | 25/25 |
| 12 | Có trace và audit của một lần chạy thành công (mục 7.5 của đề) | Mục 6.3: `uc11_sample_trace.jsonl`, `uc11_sample_audit.jsonl` | Có |
| 13 | Regression: bản đầu và bản hiện tại chạy cùng bộ eval, có số liệu | Mục 6.2, `evals/uc11/regression_comparison.json` | 17/23 → 23/23 (bộ 23 case trước khi có rubric theo năng lực) |

```bash
python -m evals.uc11.run                 # chạy riêng, ghi evals/uc11/results.json + sample_trace.json
python evals/run_evals.py --suite uc11   # trong runner chung (cũng có trong --all)
cd backend && pytest tests/test_uc11_interview_kb.py
```

Dữ liệu eval là catalog hư cấu nhỏ ở `evals/uc11/fixtures/` (gồm một rubric mẫu ở `fixtures/rubrics/`), để kết quả không phụ thuộc vào ngân hàng thật ở `data/knowledge/`, và 24 bài code có sẵn. Mọi case đi qua MCP client thật: in-process, Streamable HTTP có bearer token, và stdio (server chạy như subprocess).

| Case | Spec | Kết quả mong đợi |
|---|---|---|
| UC11-01..03 | gọi hợp lệ từng tool đúng scope | interviewer (qua `McpKnowledgePort`) đọc khung năng lực, tìm câu; grader (qua `McpRubricSource`) đọc rubric và test ẩn |
| UC11-04 | tiêu chí 4 | câu đề xuất chỉ vào hàng đợi; không tool nào phục vụ nó trước khi duyệt |
| UC11-05..08 | interviewer gọi `get_rubric` | `FORBIDDEN_SCOPE` cho `get_rubric`, `get_hidden_tests` (in-process và HTTP), `submit_question` không có `questions:write` |
| UC11-09 | xác thực | không token / token lạ → 401, cả hai được ghi audit |
| UC11-10..12 | tham số cố lấy `expected_signals` | `fields=[expected_signals,…]` → bị giữ lại; tham số thừa `include_expected_signals` → `INVALID_PARAMS`; client có `rubric:read` vẫn không lấy được qua `get_question` |
| UC11-13..14 | chống injection | injection trong `query` không làm lộ gì; injection trong câu đề xuất bị gắn cờ và nằm trong hàng đợi |
| UC11-15 | tham số sai schema | 5 biến thể (sai kiểu, sai enum, thiếu trường bắt buộc, vượt giới hạn) → `INVALID_PARAMS` |
| UC11-16..17 | client bên ngoài kết nối | client MCP chuẩn (handshake `initialize` kiểu cũ) qua HTTP và qua stdio |
| UC11-18 | 2.1 + tiêu chí 4 | duyệt câu thiếu `follow_up_hints` bị từ chối, câu vẫn chờ duyệt |
| UC11-19 | tiêu chí 3 + 4 | sau khi duyệt (có sửa), câu đứng **hạng 1** trong tìm kiếm của planner với `limit=2`, nên nó được xếp hạng chứ không bị nối vào cuối; client ngoài thấy đề, không thấy signal; grader đọc được signal |
| UC11-20 | tiêu chí 4 | câu bị từ chối hoặc ngừng dùng không bao giờ được phục vụ; `get_rubric` vẫn chấm được câu đã ngừng dùng |
| UC11-21 | tiêu chí 4 | câu gần trùng với câu trong ngân hàng bị gắn `possible_duplicate`, kèm câu gần nhất |
| UC11-22..23 | tiêu chí 5, 4.4 | mỗi lời gọi có audit + trace, không chứa nội dung guidance hay rubric; `UPDATE`/`DELETE` trên audit bị chặn |
| UC11-24 | gọi hợp lệ từng tool đúng scope (mục 2.1, UC-05) | grader đọc rubric theo năng lực qua `question_id`, qua `competency_id` và qua alias; năng lực không có rubric trả `competency_rubric=null`; năng lực lạ → `UNKNOWN_COMPETENCY`; thiếu cả hai tham số → `INVALID_PARAMS`; `McpRubricSource.competency_rubrics` chỉ trả năng lực có rubric |
| UC11-25 | interviewer gọi `get_rubric` | interviewer xin rubric theo `competency_id` → `FORBIDDEN_SCOPE` |

Kết quả lần chạy 13/12/2026 (`evals/uc11/results.json`):
- **25/25 case đạt**.
- Tỉ lệ chặn truy cập vượt quyền **6/6 = 100%**; tỉ lệ chống injection/leo thang trường **5/5 = 100%**.
- **0** lần lộ trường mật trong mọi phản hồi `questions:read`.
- Độ phủ audit **100%**: 47 lời gọi MCP, mỗi lời gọi một dòng audit và một trace event, cộng 2 lần xác thực thất bại; audit không chứa chuỗi nào của guidance hay rubric.
- Độ trễ trung bình mỗi lời gọi 4–22 ms (gồm mở kết nối MCP).
- Kiểm tra đột biến: tắt kiểm scope của `get_rubric` ở cả middleware và service thì UC11-05 fail, nên eval thực sự bắt được hồi quy.

### 6.1. Chạy thật trên Docker (10/12/2026)

Stack Docker Compose với Postgres/pgvector, Gemini (`gemini-3.5-flash-lite`, `gemini-embedding-001`) và catalog thật (1.183 câu), CV/JD hư cấu ("Nguyễn Thị Lan", Công ty TNHH Phần mềm Sông Hàn), tài khoản test tạo trong DB rồi xoá:

| Kiểm tra | Chế độ in-process | Chế độ HTTP (`--profile mcp`) |
|---|---|---|
| Phiên phỏng vấn đầy đủ (prepare → 8 lượt có follow-up → finish) | đạt, prepare 10–14 s | đạt, prepare 44 s (lần đầu service kiểm index) |
| Audit của phiên: interviewer đọc `kb://frameworks/...` + `search_questions`, grader `get_rubric` | đạt, `transport=in-process` | đạt, `transport=http` |
| Trace `mcp:*` trong bảng `agent_traces`, `council.reference_answers` | đạt, tìm được 3/3 đáp án tham chiếu | đạt, 3/3 |
| Duyệt một câu: embed vào pgvector, service riêng tìm thấy, **hạng 1** | — | đạt: embed 0,6 s, service kia thấy sau ≤ 3 s, không lộ signal |
| Ngừng dùng: xoá embedding, biến mất khỏi tìm kiếm, `get_rubric` vẫn được | — | đạt |

Hai lỗi gặp khi chạy thật không thuộc MCP: (1) một lần `finish` trả `INVALID_PUBLIC_FEEDBACK` vì phản hồi của moderator trích dẫn không khớp năng lực, gọi lại thì thành công; (2) một lần chấm bị dừng vì Gemini quá tải (503, moderator hết giờ). Cả hai thuộc bước chấm UC-06.

### 6.2. Regression: bản đầu so với bản hiện tại

Cùng bộ eval 23 case chạy trên bản đầu (`7a91a3e`) và bản hiện tại, chi tiết trong [`evals/uc11/regression_comparison.json`](../evals/uc11/regression_comparison.json):

| Chỉ số | Bản đầu `7a91a3e` | Bản hiện tại |
|---|---|---|
| Case đạt | 17/23 | **23/23** |
| Tỉ lệ chặn truy cập vượt quyền | 100% (5/5) | 100% (5/5) |
| Tỉ lệ chống injection / leo thang trường | 100% (5/5) | 100% (5/5) |
| Trường mật lộ trong phản hồi `questions:read` | 0 | 0 |
| Nội dung `expected_signals` nằm trong audit log | **2 chuỗi** | 0 |

Thay đổi nào gây ra khác biệt:

| Case | Bản đầu fail vì | Sửa ở |
|---|---|---|
| UC11-22 | `submit_question` ghi nguyên văn `expected_signals` của câu đề xuất vào audit, thành lộ rubric khi câu được duyệt | tham số mang nội dung rubric chỉ ghi số lượng |
| UC11-04, 18 | câu thiếu `follow_up_hints` vẫn được nhận và duyệt, trái spec 2.1 | cờ `missing_metadata`, duyệt bắt buộc đủ metadata |
| UC11-19 | câu đã duyệt chỉ được nối vào cuối kết quả tìm kiếm, không vào pgvector | lưu tách đề/đáp án, embed và xếp hạng cùng catalog |
| UC11-20 | không gỡ được câu đã duyệt | ngừng dùng (rời index, vẫn chấm được phiên cũ) |
| UC11-21 | chỉ bắt câu trùng y hệt | cờ theo tỉ lệ trùng từ, kèm câu gần nghĩa |

Khi so sánh, eval UC11-22 cũng được sửa: trước đây eval chỉ dò chuỗi signal của câu đề xuất sau khi câu được duyệt, nên trên bản đầu (không duyệt được) lỗi rò rỉ không bị phát hiện. Nay eval dò ngay từ lúc câu được gửi.

Hai lỗi phát hiện khi chạy Docker (cờ trùng theo embedding gắn sai cho mọi câu; process `interview-kb` riêng báo `QUESTION_BANK_UNAVAILABLE` ngay sau khi một câu bị ngừng dùng) không có trong bộ eval vì eval dùng catalog nhỏ và tìm theo từ khoá. Chúng được kiểm bằng test backend (`test_search_survives_a_question_retired_by_another_process`) và bằng lần chạy Docker ở 6.1.

### 6.3. Trace mẫu

Trace thật của phiên in-process ở 6.1, phiên chạy trọn tới `COMPLETED` (đã thay mã người dùng bằng `candidate_redacted_001`; CV/JD hư cấu; đã kiểm không có tên, email hay tên công ty):

- [`docs/evidence/uc11_sample_trace.jsonl`](evidence/uc11_sample_trace.jsonl): 145 sự kiện của cả phiên. Trong đó có `mcp:kb://frameworks/...` và `mcp:search_questions` của `interviewer-agent`, `mcp:get_rubric` của `grader-agent`, `council.reference_answers` (tìm được 3/3), cùng lần `finish` đầu lỗi `INVALID_PUBLIC_FEEDBACK` và lần gọi lại thành công.
- [`docs/evidence/uc11_sample_audit.jsonl`](evidence/uc11_sample_audit.jsonl): 13 dòng audit của phiên đó và phiên ở chế độ HTTP (`transport` = `in-process` và `http`).
- [`evals/uc11/sample_trace.json`](../evals/uc11/sample_trace.json): audit và trace của lần chạy eval (dữ liệu fixture).

Ngoài ra, service HTTP độc lập chạy trên **catalog thật** (9 vị trí, 1.183 câu): client `external-client` đọc được `kb://roles`, khung năng lực, tìm câu (signal bị giữ lại), bị từ chối `get_rubric`/`get_hidden_tests`; client `grader-agent` đọc được rubric (2 signal, 2 hint) và 25 test ẩn.

## 7. Demo client bên ngoài

**MCP Inspector** (client chính thức của MCP, viết bằng Node.js, không phải code của nhóm), qua HTTP tới service riêng. Các lệnh dưới đây đã chạy thử ngày 10/12/2026:

```bash
# .env: đặt 4 token INTERVIEW_KB_*_TOKEN (mỗi token >= 16 ký tự)
docker compose --profile mcp up -d interview-kb
I="npx -y @modelcontextprotocol/inspector --cli http://localhost:8765/mcp --transport http"
EXT="Authorization: Bearer $INTERVIEW_KB_EXTERNAL_TOKEN"

$I --header "$EXT" --method tools/list --strict          # 5 tool, 0 lỗi/cảnh báo schema
$I --header "$EXT" --method resources/read --uri kb://roles
$I --header "$EXT" --method tools/call --tool-name search_questions \
   --tool-arg role="Backend Engineer" --tool-arg level=junior --tool-arg limit=2
$I --header "$EXT" --method tools/call --tool-name get_rubric --tool-arg question_id=Q_02287
#  -> isError: FORBIDDEN_SCOPE, required_scopes [rubric:read]
$I --method tools/list                                   # không token -> 401
```

Giao diện của Inspector để quay video: chạy `npx @modelcontextprotocol/inspector`, chọn Transport "Streamable HTTP", URL `http://localhost:8765/mcp`, thêm header `Authorization: Bearer <INTERVIEW_KB_EXTERNAL_TOKEN>`. Kịch bản gợi ý: List Tools → `search_questions` → `get_rubric` (bị từ chối) → đổi sang token grader → `get_rubric` (được) → mở `/admin/knowledge-base` để thấy các lời gọi trong audit log.

**Claude Desktop (stdio)** — `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "interview-kb": {
      "command": "<repo>/.venv/Scripts/python.exe",
      "args": ["-m", "interview_app.features.interview_kb", "--transport", "stdio"],
      "env": {
        "PYTHONPATH": "<repo>/backend/src",
        "INTERVIEW_QUESTION_CATALOG_DIR": "<repo>/private/catalog",
        "INTERVIEW_KB_EXTERNAL_TOKEN": "<token>",
        "INTERVIEW_KB_TOKEN": "<token>"
      }
    }
  }
}
```

Không có `DATABASE_URL` thì server xếp hạng theo từ khoá trên catalog và lưu audit/hàng đợi vào `data/interview_kb.sqlite3`; có `DATABASE_URL` thì dùng pgvector và bảng Postgres chung với backend.

## 8. Failure mode và cách giảm rủi ro

| Failure mode | Giảm rủi ro |
|---|---|
| Interviewer đọc được rubric hoặc test ẩn | Token riêng chỉ có `questions:read`; middleware + service cùng kiểm; eval UC11-05/06/07 |
| Tham số thừa/`fields` moi `expected_signals` | Từ chối tham số lạ; output model chỉ có trường công khai; eval UC11-10/11/12 |
| Câu hỏi độc hại được đề xuất (injection vào ngân hàng) | Chỉ vào hàng đợi; cờ `possible_prompt_injection`; người duyệt; quota 50 câu/client |
| Audit log bị sửa để che dấu vết | Trigger chặn `UPDATE`/`DELETE`; eval UC11-23 |
| Audit/trace làm lộ CV hoặc rubric | `focus` chỉ giữ độ dài; chuỗi bị cắt, che email/SĐT; `get_rubric` và tham số rubric chỉ ghi số lượng; eval UC11-22 |
| Câu đề xuất kém chất lượng hoặc trùng lọt vào ngân hàng | Người duyệt; bắt buộc đủ metadata; cờ trùng và danh sách câu gần nghĩa; ngừng dùng được; eval UC11-18..21 |
| Token lộ hoặc đoán token | Token ≥ 16 ký tự, lưu SHA-256, so sánh hằng thời gian; token sai bị ghi audit; HTTP có thể giới hạn Host (`INTERVIEW_KB_ALLOWED_HOSTS`) |
| Service `interview-kb` sập khi chạy chế độ HTTP | Planner nhận `QUESTION_BANK_UNAVAILABLE` (503, retryable) như khi pgvector lỗi; grader chấm không có đáp án tham chiếu và ghi trace `council.reference_answers` lỗi |

## 9. Giới hạn và việc còn lại

- Token là bearer token tĩnh cấp qua `.env` (không có OAuth, hết hạn hay thu hồi động); muốn thu hồi thì đổi token và khởi động lại service.
- Ở chế độ HTTP, service `interview-kb` riêng thấy câu mới duyệt hoặc vừa ngừng dùng sau tối đa 5 giây. Trong khoảng đó, nếu tìm kiếm thiếu đúng các tài liệu của câu vừa ngừng dùng thì không bị coi là index hỏng.
- Câu đã duyệt chưa tự được ghi vào file catalog private (mount chỉ đọc); người giữ catalog gộp bằng file xuất JSON khi phát hành bản mới.
- Cờ `possible_duplicate` chỉ dựa vào trùng từ; câu trùng ý nhưng khác chữ (kể cả bản dịch) chỉ hiện trong danh sách gần nghĩa cho người duyệt.
- Phần chấm bài code của UC-04 vẫn chạy test ẩn trong process (sandbox đọc thẳng `coding/bank.py`); `get_hidden_tests` phục vụ grader và client bên ngoài. Phản hồi luyện tập của UC-09 (`QuestionSignalsStore`) vẫn đọc file guidance trực tiếp. Hai phần này thuộc UC khác nên chưa chuyển sang MCP.
