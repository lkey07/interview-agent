---
name: scenario-planning
version: uc02-v1
used_by: [UC-02]
implementation: backend/src/interview_core/planning.py, backend/src/interview_core/prompts/planner.txt, backend/src/interview_core/prompts/scenario_review.txt
---

# Skill: scenario-planning

## Mô tả

Lập kịch bản phỏng vấn (`Scenario`) từ hồ sơ năng lực (`CompetencyProfile`), bộ nhớ dài hạn (nếu có) và ngân hàng câu hỏi RAG (`search_questions`), đảm bảo cân bằng trọng số, ưu tiên `gaps_to_probe`, khớp thời lượng và không chứa tài liệu chấm điểm mật.

## Khi nào dùng

- Ở pha `plan` của `PreparationWorkflow`, ngay sau khi `CompetencyProfile` hợp lệ và ngân hàng câu hỏi đã được truy xuất theo bộ lọc metadata (`competency_id`, `level`, `language`).
- Không dùng để hỏi trực tiếp ứng viên hay chấm điểm sau phiên.

## Đầu vào

| Trường | Ý nghĩa |
|---|---|
| `config` | Vị trí, cấp độ mục tiêu, ngôn ngữ (`vi` / `en`), thời lượng phiên (`duration_min`) |
| `profile` | `CompetencyProfile` đã che PII với `required_competencies`, `evidence_in_cv`, `gaps_to_probe` |
| `allocation` | Số lượng câu hỏi và `time_budget_min` từng section do `allocate_scenario()` tính |
| `questions` | Tập câu hỏi neo công khai từ ngân hàng (chỉ đề và metadata, **không** có `expected_signals` hay `rubric`) |
| `chunks` | Các đoạn CV / JD / GitHub README đã che PII làm căn cứ cá nhân hóa |
| `source_plan` | Kế hoạch luân phiên nguồn (`cv` / `jd` / `readme`) cho các câu cá nhân hóa |
| `missing_competency_ids` | Danh sách năng lực không có câu hỏi trong ngân hàng |

## Đầu ra (`Scenario`)

- `role`, `level`, `duration_min`: khớp `config`.
- `sections[]`: mỗi phần gồm `competency_id`, `title`, `time_budget_min` và `questions[]`.
- Mỗi câu hỏi `{question_id, competency_id, type, source, based_on, source_refs, text}`:
  - Câu mở đầu từ ngân hàng: `source = <question_id>` trong ngân hàng (hoặc `generated` với `based_on` nếu dịch sang ngôn ngữ phiên), `source_refs = []`.
  - Câu cá nhân hóa: `source = "generated"`, `based_on` trỏ tới câu neo hợp lệ (hoặc `null` nếu thuộc `missing_competency_ids`), kèm ít nhất 1 `source_ref` có thật.

## Các bước

1. Phân bổ số câu và ngân sách thời gian từng năng lực theo trọng số, `gaps_to_probe` (hệ số ưu tiên mềm) và `weak_competencies` từ bộ nhớ dài hạn (nếu khớp vai trò).
2. Truy xuất câu hỏi từ `VectorKnowledgePort` / `interview-kb` MCP (`questions:read`) theo bộ lọc `competency_id`, `level`, `language` và `focus` trích từ JD/CV; mở rộng sang ngôn ngữ còn lại khi số câu neo thiếu.
3. Chọn các câu opener từ ngân hàng (dịch sang ngôn ngữ phiên nếu cần) và gọi LLM planner sinh các câu cá nhân hóa cho các slot còn lại.
4. Chuẩn hóa trích dẫn và chạy `validate_scenario` + `ScenarioReview` (tối đa 3 vòng tự sửa): kiểm tra đúng năng lực, cấp độ, không hỏi thuộc tính được bảo vệ, không trùng ý, không ghép dự án CV không liên quan; nếu opener dịch lỗi thì hạ về planner sinh lại.

## Ràng buộc

- Tuyệt đối không nạp hoặc xuất `expected_signals`, `follow_up_hints`, `rubric` trong kịch bản hay prompt của planner.
- Không hỏi câu liên quan tới thuộc tính được bảo vệ (họ tên, giới tính, tuổi/năm sinh, quê quán, tình trạng hôn nhân...).
- Không bịa `question_id` ngân hàng: năng lực thiếu câu hỏi phải gắn `QUESTION_BANK_MISSING:<id>` và chỉ dùng `source="generated", based_on=null`.
- Tổng `time_budget_min` lệch không quá `±10%` so với `duration_min`.

## Ví dụ

- Đầu vào: `Backend Engineer`, `junior`, `vi`, `30 phút`, trọng số `(0.4 BEJ-API, 0.3 BEJ-DATA, 0.3 BEJ-QUALITY)`, `gaps_to_probe=["BEJ-DATA"]`.
- Đầu ra: 3 section tổng 6 câu, tổng thời gian `30.0 phút` (mỗi section 2 câu, 10 phút), gồm câu mở đầu ngân hàng và câu cá nhân hóa có trích dẫn CV/JD hợp lệ.

## Final check

- 100% câu hỏi có `source` và `based_on` hợp lệ theo ngân hàng (hoặc `based_on=null` với năng lực thiếu).
- Mọi năng lực trong `required_competencies` có `>= 1` câu; năng lực trọng số cao có số câu `>=` năng lực trọng số thấp.
- 0 thuộc tính được bảo vệ, 0 trường mật (`expected_signals`, `rubric`), 0 câu trùng ý.
