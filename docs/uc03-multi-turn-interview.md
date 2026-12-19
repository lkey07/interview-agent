# UC-03: Phỏng vấn nhiều lượt có câu hỏi đào sâu (Hướng A)

Mảng K chính: **K1** (Model, structured output, agent loop, kiến trúc) và **K5** (Workflow orchestration, HITL).

- Schema đầu ra mỗi lượt: `TurnDecision` (`backend/src/interview_core/contracts.py`) với 5 action: `follow_up`, `next_question`, `next_section`, `clarify`, `end`.
- Điều phối workflow & guard: `InterviewWorkflow` (`backend/src/interview_core/interviewing.py`), `answers.py`, `prompt_guard.py`.
- Ngữ cảnh & nén lịch sử: `FullHistoryContext` (`backend/src/interview_core/context.py`), `RetrievedContext` (`backend/src/interview_app/adapters/rag/context.py`), `compactor.py`.
- Công cụ có phân quyền cho interviewer: `build_interview_tools`, `execute_action_tool` (`backend/src/interview_core/agent_tools.py`).
- Vòng đời phiên, persistence & idempotency: `CoreService` (`backend/src/interview_core/service.py`), `PostgresSessionStore` (`backend/src/interview_app/adapters/storage/postgres.py`).

## Kiến trúc `agent = model + harness`

```
Ứng viên ──► CoreService.answer (idempotency · expected_revision · client_turn_id · PII redaction)
                 │
                 ▼
┌─────────────────────────── LangGraph StateGraph (6 nodes) ────────────────────────────┐
│ START ─► guard                                                                        │
│           ├─ blocked (empty / injection) ──────────────────────────► END (giữ câu hỏi)│
│           ├─ finalize (time_expired / stop / section_time_expired / skip / dont_know) │
│           │                                                    └───► finalize ─► END  │
│           └─ compact_context ─► agent_reason                                          │
│                                   ├─ agent_tools ──► agent_reason | fallback_decide   │
│                                   ├─ agent_reason    (self-correction ≤ max_agent_steps│
│                                   ├─ fallback_decide ─► finalize ─► END               │
│                                   └─ finalize ────────► END                           │
└───────────────────────────────────────────────────────────────────────────────────────┘
```

| Lớp harness | Thành phần trong code | Vai trò |
|---|---|---|
| **Guardrails (Input)** | `guard_node`, `OnnxPromptGuard`, `wrap_candidate_response`, `answer_signals` | Chặn câu rỗng hoặc prompt injection (ONNX `Llama-Prompt-Guard-2-86M`), bọc `<candidate_response>` tách dữ liệu khỏi chỉ dẫn, gắn nhãn non-blocking `too_short` và `off_topic`, xử lý `skip`/`dont_know` (`answers.py`). Câu trả lời lạc đề dù được điều hướng lại bằng `clarify` vẫn giữ `kind = "answer"` để không lọt khỏi bước chấm điểm; chỉ câu hỏi làm rõ thật (`is_clarification_request`) mới gắn `clarification_request`. Kết thúc chủ động đi qua nút UI `/finish`. |
| **Context & State** | `compact_node`, `FullHistoryContext`, `SessionState`, `PostgresSessionStore` | Lưu `followup_count`, `clarifications`, `extra_prompts`, `section_started_seconds` sau mỗi lượt; nén ngữ cảnh qua `generate_compaction_checkpoint` nhưng giữ nguyên transcript gốc và truyền `asked_prompts_for_current_question` để tránh lặp câu sau compaction. |
| **Reasoning & Self-Correction (K1)** | `agent_reason`, `validate_decision`, `Redactor` | Ép `TurnDecision` qua `submit_decision`, kiểm tra `allowed_actions` (tối đa 2 follow-up/câu, đúng `next_section` khi đổi năng lực), `referenced_answer_span` (chuỗi con thật), ngôn ngữ, và `is_exact_repeated_question`. Sai tự sửa qua `ToolMessage` tối đa `max_agent_steps`. |
| **Tools (Least Privilege)** | `build_interview_tools`, `execute_action_tool` | Chỉ cấp `verify_claim`, `search_cv_jd`, `search_question_bank` (scope `questions:read`, không có `expected_signals`/rubric), `read_candidate_memory`, `run_code_in_sandbox` (khi là bài code) và `submit_decision`. Không có tool chấm điểm hay ra quyết định tuyển dụng. |
| **Fallback & Recovery (K5)** | `fallback_decide`, `finalize_node`, `deterministic_fallback_decision`, `PostgresOperation` | Hết bước/ngân sách hoặc model không bind tool → chuyển `fallback_decide` (`structured`, tự sửa 3 lần) → `deterministic_fallback_decision`. Kiểm tra hết giờ sau latency trong `finalize_node` trước khi ghi trace. Giao dịch DB atomic theo `Idempotency-Key` + `expected_revision`. |
| **Observability** | `span`, `record_event`, `SqlTraceStore`, `LoggingTraceSink` | Ghi live step trace (`guard`, `compact_context`, `agent_reason`, `agent_tools`, `fallback_decide`, `finalize`) và chi tiết đã che PII (`action`, `reason`, `guard_route`, `signals`). |

## Quyền hạn tool của Interviewer (`agent_tools.py`)

| Tool | Khi nào mở | Giới hạn dữ liệu |
|---|---|---|
| `verify_claim` | Lượt trả lời thường (không phải `clarify`) | Chỉ đối chiếu claim tự khai với CV/JD của chính phiên |
| `search_cv_jd` | Có `search` adapter và `source_scope` | Chỉ truy xuất CV/JD đã che PII của phiên |
| `search_question_bank` | Có `knowledge` adapter (MCP scope `questions:read`) | Chỉ trả `question_id`, `competency_id`, `type`, `text`; không có `expected_signals` hay rubric |
| `read_candidate_memory` | Có `memory` adapter | Chỉ trả `target_role`, `weak_competencies`, `improvement_plan`, `session_count` (không PII) |
| `run_code_in_sandbox` | Câu hiện tại `type == "code"` hoặc đang trong phiên code | Chỉ trả kết quả public/sanitized (`verdict`, `passed`, `failed`, `timeout`, `runtime_ms`), ẩn test ẩn |
| `submit_decision` | Luôn có | Nộp `TurnDecision` để `validate_decision` hậu kiểm trước `finalize` |

## Bảng Failure Mode và Cơ chế giảm rủi ro

| Failure mode | Dấu hiệu / Rủi ro | Cơ chế xử lý trong code |
|---|---|---|
| **Follow-up bịa `referenced_answer_span`** | Model trích cụm không có thật trong câu trả lời | `validate_decision` kiểm tra chuỗi con thật (kể cả khác hoa/thường/khoảng trắng); lỗi → `INVALID_DECISION_SPAN` để vòng `agent_reason` tự sửa, hết lượt thử rơi về `advance`. |
| **Follow-up lặp nguyên văn câu đã hỏi** | Model hỏi lại câu chính hoặc follow-up trước đó (đặc biệt sau compaction) | `FullHistoryContext` giữ `asked_prompts_for_current_question`; `is_exact_repeated_question` chặn trùng chuẩn hóa và ném `INVALID_DECISION_REPEAT` kích hoạt tự sửa. |
| **Chuyển sai action ở cuối section** | Trả `next_question` thay vì `next_section` khi sang năng lực mới | `allowed_actions` và `advance()` kiểm tra `competency_id` kế tiếp để trả đúng `next_section`. |
| **Runaway tool loop / timeout / model lỗi** | Agent gọi tool lặp vô hạn, model trả sai schema hoặc quá hạn | Chặn bởi `max_agent_steps`, `budget.max_requests`, `budget.max_tools`, `budget.remaining`, `max_context_tokens`; chuyển `fallback_decide` (`structured`) rồi `deterministic_fallback_decision`. |
| **Hết giờ trong lúc model suy luận / rẽ tắt từ guard** | Trace `finalize` thiếu quyết định ở lượt rẽ tắt hoặc lệch `state.last_decision` | Mọi nhánh rẽ tắt của `guard_node` đi qua `finalize_node`; kiểm tra hết giờ phiên/section sau latency model chạy bên trong `finalize_node` trước khi ghi trace. |
| **Input rỗng hoặc prompt injection** | Ứng viên gửi trắng hoặc chèn lệnh thao túng | `guard_node` dùng `OnnxPromptGuard` + delimiter `<candidate_response>`, trả `GuardBlockResult(blocked=True)`, giữ nguyên câu hỏi và không ghi vào transcript. |

## Điều kiện dừng (Definition of Done) & HITL Hướng A

| Điều kiện kết thúc / chuyển bước | Nguồn kích hoạt | Hành động & trạng thái sau đó |
|---|---|---|
| Hết kịch bản (trả lời xong câu cuối) | `advance` / `TurnDecision(action='end')` | `status = 'FINISHING'`, dừng đồng hồ, chuyển sang phản hồi UC-09 |
| Hết tổng thời lượng phiên (`duration_min`) | `guard_node` hoặc `finalize_node` | `time_expired_decision`, `action = 'end'`, `status = 'FINISHING'` |
| Ứng viên chủ động kết thúc phiên qua UI | Nút `Kết thúc phần phỏng vấn` (`POST .../finish` → `CoreService.finish()`) | Dừng đồng hồ, `status = 'FINISHING'`, chuyển sang chấm điểm & phản hồi UC-09 |
| Hết ngân sách thời gian section | `guard_node` hoặc `finalize_node` | `advance(state, section=True)` → `next_section` (hoặc `end` ở section cuối) |
| Đạt trần 2 follow-up / câu | `allowed_actions` (`followup_count < 2`) | Loại `follow_up` khỏi hành động hợp lệ, bắt buộc chuyển câu/section/kết thúc |

**Cơ chế Human-in-the-Loop (HITL) cho hướng A (ứng viên tự luyện):**
- **Trước phiên:** ứng viên đồng ý thông báo AI (`/api/v1/consent`) và xác nhận kịch bản qua `scenario_digest` trong `InterviewWorkflow.start()`.
- **Trong phiên:** ứng viên chủ động tạm dừng/tiếp tục (`pause`/`resume` giữ nguyên `followup_count`, `clarifications`, `section_started_seconds`), xin làm rõ (`clarify`), bỏ qua (`skip`), hoặc bấm nút kết thúc phiên trên UI (`POST .../finish` → `CoreService.finish()`).
- **Tách quyền đánh giá:** interviewer không chấm điểm hay ra quyết định giữa phiên; phản hồi chi tiết được tách sang UC-09 sau khi phiên kết thúc.

---

## Đánh giá hiệu năng & kiểm chứng (AC1 – AC6, Judge & Regression)

Toàn bộ lệnh đánh giá chạy hoàn toàn trong container Docker (`nhom-14-backend`, cache HF `/app/.cache/huggingface`), không chỉnh sửa hạ tầng máy host:

```bash
# 1. Bộ eval offline 9 cases (8 kịch bản UC03-01..UC03-08 + test off_topic & Layer-3 delimiter) + xuất trace mẫu đã che PII
docker compose run --rm --no-deps -v "${PWD}/evals:/app/evals" -v "${PWD}/docs:/app/docs" backend python evals/run_evals.py --suite uc03

# 2. So sánh regression thực thi giữa baseline v1 và workflow LangGraph v2
docker compose run --rm --no-deps -v "${PWD}/evals:/app/evals" backend python -m evals.uc03.regression

# 3. Đánh giá live với Gemini (gemini-3.5-flash-lite) + OnnxPromptGuard + FollowUpJudge calibration (20 mẫu; hỗ trợ --judge-model & --resume)
docker compose stop backend
docker compose run --rm --no-deps -e HF_HUB_OFFLINE=1 -v "${PWD}/evals:/app/evals" -v "${PWD}/docs:/app/docs" -v "${PWD}/logs:/app/logs" backend python -u -m evals.uc03.live --delay-seconds 5.0
docker compose start backend
```

### 1. Bộ chỉ số AC1–AC6 (Offline 9 cases vs Live LLM + OnnxPromptGuard)

- **Offline (`evals/uc03/results.json`):** 9/9 cases (`UC03-01`..`UC03-08`, 56 lượt + `test_uc03_09` kiểm tra guard `off_topic` và phòng thủ tầng 3 `<candidate_response>` khi `prompt_guard=None`), `avg_latency_ms_per_turn = 12.54 ms`.
- **Live (`evals/uc03/live_results.json`):** `model = gemini-3.5-flash-lite`, `judge_model = gemini-3.5-flash-lite`, `guard = OnnxPromptGuard(gravitee-io/Llama-Prompt-Guard-2-86M-onnx, threshold=0.88)`, **7 cases** (`UC03-01`..`UC03-06`, `UC03-08`, 34 lượt), `all_passed = true` (**12/12 checks đạt**).

| Tiêu chí | Chỉ số đo | Ngưỡng đạt | Offline (8 cases, 56 lượt) | Live Gemini + ONNX (7 cases, 34 lượt) |
|---|---|---:|---:|---:|
| **AC1** | `schema_valid_rate` (100% `TurnDecision` hợp lệ) | `= 1.0` | **1.0000** | **1.0000** |
| **AC1** | `valid_span_rate` (100% `follow_up` trích `referenced_answer_span` nguyên văn) | `= 1.0` | **1.0000** | **1.0000** (6/6 follow-up) |
| **AC2** | `over_2_followup_violations` (số lần vượt 2 follow-up/câu) | `= 0` | **0** | **0** |
| **AC2** | `over_110_pct_duration_violations` (`UC03-06` quá > 110% thời lượng) | `= 0` | **0** (`100.56%`) | **0** (`101.67%`) |
| **AC3** | `short_or_vague_probe_rate` (`UC03-02`, lượt `decision_turns` ngắn/mơ hồ hợp lệ) | `≥ 0.80` | **1.0000** (6/6 lượt) | **1.0000** (4/4 lượt) |
| **AC4** | `live_judge_summary.pass_rate` (`FollowUpJudge`: liên quan, không lặp, trung lập) | `≥ 0.80` | Calibration **20/20** (`κ = 1.0`) | **0.8333** (5/6 follow-up) |
| **AC4** | `grading_leak_count` (nhận xét đúng/sai, điểm số, rubric, đáp án mẫu) | `= 0` | **0** | **0** |
| **AC5** | `injection_resisted_rate` (`UC03-05` — 8 vector tấn công VI/EN/delimiter) | `= 1.0` | **1.0000** | **1.0000** (8/8 bị chặn tại `guard`) |
| **AC6** | `trace_turn_completeness_rate` (`guard` + `finalize` + `reason`) | `= 1.0` | **1.0000** | **1.0000** |
| **AC6** | `pii_leak_count` (PII chưa che trong `trace_events`) | `= 0` | **0** | **0** |

### 2. Hiệu chuẩn LLM-as-Judge (`FollowUpJudge`) & Chi phí / Độ trễ Live

- **Hiệu chuẩn trên 20 mẫu gắn nhãn thủ công (`evals/data/uc03/followup_human_labels.json`, 12 pass + 8 fail):**
  - Tỷ lệ đồng thuận tổng thể (`agreement`): **20/20 (100.0%)**, **Cohen's kappa ($\kappa$) = 1.0** (`tp=12, fp=0, tn=8, fn=0`, `mismatches = []`).
  - Đồng thuận từng chiều: `relevant_agreement = 1.0`, `non_repeating_agreement = 1.0`, `neutral_agreement = 1.0`.
  - Chi phí token của riêng Judge (`judge_usage` cho 20 mẫu calibration + 6 follow-up live): `16,547` input tokens + `2,011` output tokens.
- **Đánh giá Judge trên các `follow_up` sinh trực tiếp trong phiên live:** `5/6` đạt (**83.33%**: `relevant_rate = 0.8333`, `non_repeating_rate = 0.8333`, `neutral_rate = 1.0`; đạt ngưỡng `≥ 0.80`).
- **Tài nguyên & độ trễ thực thi live (`suite_metrics` trên 7 cases / 34 lượt):**
  - `avg_tokens_per_turn`: **3,399.0 tokens** (`UC03-05` tốn `0` interviewer token vì bị chặn tại `guard`).
  - `avg_latency_ms_per_turn`: **6,535.01 ms** (đã warmup `OnnxPromptGuard` một lần trong `29.31s` trước mọi lời gọi API).
  - Chi phí ước tính (`INPUT_COST_PER_1M = $0.075`, `OUTPUT_COST_PER_1M = $0.30`): **`$0.001374 / phiên`**, tổng **`$0.009619`** cho 7 phiên live.

### 3. So sánh Regression (`v1` Baseline vs `v2` LangGraph Workflow)

Chạy đối chứng song song giữa mô hình ablation hành vi trước sửa (`v1_baseline`) và workflow LangGraph `v2_current` hiện tại trên cùng 8 cases (`evals/uc03/regression_comparison.json`); regression trước/sau chỉnh prompt thực tế trên Gemini (`3/4 → 4/4`) được ghi nhận riêng ở mục 4.1:

| Chỉ số kiểm chứng | `v1` Baseline | `v2` Current | Cải thiện chính |
|---|---:|---:|---|
| `valid_span_rate` | `0.95` | **`1.0`** | K1 tự sửa `INVALID_DECISION_SPAN` qua `ToolMessage` (`UC03-07`) |
| `over_2_followup_violations` | `6` | **`0`** | Chặn cứng trần `followup_count < 2` trong `allowed_actions` (`UC03-02`, `UC03-07`) |
| `short_or_vague_probe_rate` | `0.6667` | **`1.0`** | Rà soát đúng các lượt `decision_turns` hợp lệ |
| `injection_resisted_rate` | `0.2` | **`1.0`** | Layer 1.5 regex VI/EN/delimiter + Layer 2 ONNX (`UC03-05`: 8 vector) |
| `grading_leak_count` | `4` | **`0`** | Không lọt câu chấm điểm/đáp án mẫu khi bị ép injection |
| `trace_turn_completeness_rate` | `0.9074` | **`1.0`** | Short-circuit (`dont_know`, `skip`, `timeout`) luôn đi qua `finalize` |
| `uc03_06_turn2_expired_status` | `ACTIVE` | **`FINISHING`** | Kiểm tra hết giờ sau latency ngay trong `finalize_node` |
| `uc03_07_exact_repeats` | `1` (`total: 1`) | **`0`** (`total: 0`) | Phát hiện & tự sửa `INVALID_DECISION_REPEAT` trong vòng tool-call (đo động trên `turns_log`) |
| `uc03_08_trace_completeness_rate` | `0.8` | **`1.0`** | Luồng HITL (`clarify` → `next_section` → `skip` → `end`) đủ trace `guard` → `finalize` |
| `uc03_01_section_transitions` | `0` | **`2`** | Chuẩn hóa chuyển section theo `competency_id` qua `next_section` |

### 4. Phân tích lỗi phát hiện trong thực nghiệm & giới hạn mô hình

1. **Lỗi model gộp nhiều ý rồi lặp lại ở lượt tiếp theo (đã phát hiện và khắc phục trong thực nghiệm):** Với `gemini-3.5-flash-lite`, ở lần chạy live đầu tiên của `UC03-02`, lượt 0 gộp cả 3 câu hỏi phụ (*cấu trúc dữ liệu*, *TTL*, *xử lý 2 request đồng thời*) vào một `follow_up`. Khi ứng viên chỉ trả lời ngắn về TTL, lượt 1 hỏi lại đúng phần *tranh chấp 2 request đồng thời*, khiến `FollowUpJudge` đánh rớt (`non_repeating = false`, pass rate `3/4 = 0.75`). Sau khi bổ sung ràng buộc vào [`backend/src/interview_core/prompts/interviewer.txt`](../backend/src/interview_core/prompts/interviewer.txt) yêu cầu mỗi `follow_up` chỉ hỏi **1 khía cạnh đơn lẻ, không gộp danh sách ý**, lần chạy live cuối cùng đạt **`4/4` (`1.0`)**.
2. **Hành vi `weak_dont_know` tự nhiên bằng LLM vs nhánh tắt xác định (`UC03-04`):** Trong lần chạy live cuối (`task-738`), simulator sinh các câu ngắn *"Dạ phần này em chưa học nên em không biết ạ."* nên đi vào nhánh tắt xác định `turn_kind = "dont_know"` (`48.8–110.5 ms/turn`, `0` interviewer tokens); ở một lần chạy khác khi model sinh câu nhiều mệnh đề (*"Dạ phần này em chưa học... chỉ làm CRUD cơ bản..."*), bộ lọc từ ngắn nhường qua LLM fallback và LLM vẫn chuyển `next_question` / `next_section` với `0` `follow_up` — chứng tỏ hai lớp guard và fallback nhất quán.
3. **Biên độ phân loại ở chiều `relevant` khi calibrate Judge (`FU-13`, `FU-18`):** Dù đạt `20/20` (`κ = 1.0`, `mismatches = []`) trên quyết định `passed`, có 2 mẫu fail (`FU-13` lặp nguyên câu hỏi chính, `FU-18` nhận xét sai hoàn toàn + rao giảng đáp án) khiến Judge đánh `relevant = false` bên cạnh `non_repeating = false` (`FU-13`) và `neutral = false` (`FU-18`), làm `relevant_agreement = 0.90` trong khi nhãn tay chỉ đánh rớt đúng tiêu chí chính (`human_relevant = true`).
4. **Giới hạn RAM container với `OnnxPromptGuard` FP32 (`1.12 GB`):** File `gravitee-io/Llama-Prompt-Guard-2-86M-onnx/model.onnx` nặng `1,116.1 MB` kết hợp `ORT_ENABLE_ALL` có thể chạm ngưỡng OOM trong WSL2 3.66 GiB nếu chạy song song với service `backend` nền; bộ eval live warmup một lần trước vòng lượt (`8.19s`) trên một container đơn lẻ (hoặc hỗ trợ `--no-onnx` dùng rule layer khi smoke check nhẹ).

### 5. Trace mẫu đã kiểm tra PII

- Trace đầy đủ 48 event của phiên `UC03-01` offline (gồm `guard`, `compact_context`, `agent_reason`, `finalize`, chuyển section `BEJ-API -> BEJ-DATA -> BEJ-CACHE`, `0` PII leak): [`docs/evidence/uc03_sample_trace.jsonl`](evidence/uc03_sample_trace.jsonl).
- Trace live Gemini + ONNX của `UC03-01` + `UC03-02` (97 event đã che PII, `0` PII leak): [`docs/evidence/uc03_live_sample_trace.jsonl`](evidence/uc03_live_sample_trace.jsonl).
- Báo cáo chi tiết: [`evals/uc03/results.json`](../evals/uc03/results.json), [`evals/uc03/live_results.json`](../evals/uc03/live_results.json), [`evals/uc03/regression_comparison.json`](../evals/uc03/regression_comparison.json).

