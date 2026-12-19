# UC-07 — Tạm dừng, tiếp tục phiên và compaction transcript

**Mảng K chính:** K4 (Memory, state, context), K5 (Workflow orchestration, checkpoint, recovery)  
**Backend:** [`backend/src/interview_core/service.py`](../backend/src/interview_core/service.py), [`backend/src/interview_core/sessions.py`](../backend/src/interview_core/sessions.py), [`backend/src/interview_core/compactor.py`](../backend/src/interview_core/compactor.py), [`backend/src/interview_core/interviewing.py`](../backend/src/interview_core/interviewing.py), [`backend/src/interview_app/adapters/identity/local.py`](../backend/src/interview_app/adapters/identity/local.py), [`backend/src/interview_app/main.py`](../backend/src/interview_app/main.py)  
**Frontend:** [`frontend/src/app/interview/resume/page.tsx`](../frontend/src/app/interview/resume/page.tsx), [`frontend/src/app/interview/[sessionId]/page.tsx`](../frontend/src/app/interview/[sessionId]/page.tsx), [`frontend/src/components/interview/ContextStatusBadge.tsx`](../frontend/src/components/interview/ContextStatusBadge.tsx), [`frontend/src/app/api/v1/interviews/session/[id]/resume-link/route.ts`](../frontend/src/app/api/v1/interviews/session/[id]/resume-link/route.ts), [`frontend/src/app/api/v1/interviews/session/[id]/resume-via-link/route.ts`](../frontend/src/app/api/v1/interviews/session/[id]/resume-via-link/route.ts)  
**Eval & Regression:** [`evals/uc07/suite.py`](../evals/uc07/suite.py), [`evals/uc07/regression.py`](../evals/uc07/regression.py)

---

## 1. Tổng quan & Thiết kế Harness (K4, K5)

UC-07 bảo đảm phiên phỏng vấn có thể **tạm dừng, ngắt giữa chừng (kể cả tắt hẳn backend) và tiếp tục chính xác**, đồng thời xử lý các phiên dài bằng **context compaction** mà không làm mất ngữ cảnh hỏi tiếp hay làm sai lệch điểm chấm.

### 1.1. Lưu trạng thái sau mỗi lượt & Quản lý đồng hồ
- Mỗi thao tác (`create`, `prepare`, `start`, `answer`, `pause`, `resume`, `finish`) thực thi qua `SessionStore.operation(..., expected_rev, idempotency_key)` và commit toàn bộ `SessionState` (`scenario`, `question_index`, `followup_count`, `elapsed_seconds`, `section_started_seconds`, `transcript`, `checkpoint`, `last_compacted_turn`, `revision`) xuống PostgreSQL (hoặc `SqliteSessionStore` trong eval restart).
- Khi `pause`, `stop_clock` chốt `elapsed_seconds` và xóa `active_since = None`; trong thời gian `PAUSED`, thời gian thực trôi qua không bị trừ vào `remaining_seconds`. Khi `resume`, `active_since` được đặt lại theo thời điểm hiện tại.

### 1.2. Context Compaction 5 mục & Tách transcript cho Grader
- Node `compact_context` trong LangGraph ([`interviewing.py`](../backend/src/interview_core/interviewing.py)) kiểm tra `should_compact` theo đa ngưỡng: tỷ lệ sử dụng token (`token_threshold_ratio`, mặc định 60%–80% budget), số lượt chưa compact (`max_uncompacted_turns`), phình output tool/code, và chuyển section.
- `generate_compaction_checkpoint` ([`compactor.py`](../backend/src/interview_core/compactor.py)) kết hợp tổng hợp có cấu trúc (`SoftCheckpointSchema`) với các bất biến tất định (`do_not_repeat`, `meta.version`, `compacted_up_to_turn`, `open_risks`).
- Hàm `validate_checkpoint_5_sections` ([`contracts.py`](../backend/src/interview_core/contracts.py)) kiểm tra bắt buộc đủ **5 mục**:
  1. `goal`: mục tiêu phiên;
  2. `covered`: danh sách năng lực đã hỏi và đánh giá sơ bộ;
  3. `open_item`: câu hỏi đang dở và số follow-up đã dùng;
  4. `constraints`: ràng buộc (`time_left_s`, `language`, `candidate_notes`);
  5. `next_action`: bước tiếp theo.
- Nếu LLM lỗi hoặc output thiếu mục ở node `compact_context`, hệ thống tự động recovery bằng `_build_fallback_soft_checkpoint` bảo toàn `do_not_repeat` và vẫn đạt đủ 5 mục.
- **Tách transcript đầy đủ:** `state.transcript` luôn được lưu nguyên vẹn ngoài context window; `AssessmentService.finish` chấm điểm trên full transcript nên compaction không làm lệch điểm.

### 1.3. Liên kết tiếp tục phiên có thời hạn (24 giờ) & Kiểm soát truy cập
- `LocalIdentity` / `UserIdentity` ([`local.py`](../backend/src/interview_app/adapters/identity/local.py)) ký token `resume_link` bằng HMAC-SHA256 gồm `{kind: "resume_link", sid, owner, exp}` với TTL mặc định **24 giờ (`86400s`)**.
- Hai endpoint trong [`main.py`](../backend/src/interview_app/main.py):
  - `POST /api/v1/sessions/{session_id}/resume-link`: phát hành URL & token 24h cho đúng chủ phiên.
  - `POST /api/v1/sessions/{session_id}/resume-via-link`: xác thực chữ ký, hạn dùng (`410 RESUME_LINK_EXPIRED`), chủ sở hữu & đúng phiên (`403 RESUME_LINK_FORBIDDEN` / `403 RESUME_LINK_INVALID`). Mọi trường hợp từ chối đều ghi cảnh báo logger và sự kiện trace `resume_link_rejected` (không ghi raw token hay PII).
- **Tích hợp giao diện Frontend:**
  - Hai Next.js API proxy routes [`resume-link/route.ts`](../frontend/src/app/api/v1/interviews/session/[id]/resume-link/route.ts) và [`resume-via-link/route.ts`](../frontend/src/app/api/v1/interviews/session/[id]/resume-via-link/route.ts) chuyển tiếp cookie `ia_access_token` thành Bearer token tới backend.
  - Trong hộp thoại tạm dừng trên [`/interview/[sessionId]`](../frontend/src/app/interview/[sessionId]/page.tsx), nút **"Tạo liên kết tiếp tục (24h)"** phát hành và sao chép URL `?resume_token=...` vào clipboard kèm ô hiển thị chỉ đọc.
  - Khi mở `/interview/[sessionId]?resume_token=...`, trang tự gọi `resume-via-link` để khôi phục đúng phiên (hoặc hiển thị thông báo tiếng Việt rõ ràng khi gặp `410 RESUME_LINK_EXPIRED` / `403 RESUME_LINK_FORBIDDEN` / `RESUME_LINK_INVALID`).

---

## 2. Kết quả kiểm chứng (U3)

### 2.1. Unit Tests & Eval Suite (`evals/uc07/results.json`)

- Unit tests: `backend\.venv\Scripts\python.exe -m pytest backend/tests/test_context_compactor.py backend/tests/test_session_remaining_time.py -q` → **12/12 PASS**.
- Eval suite: `backend\.venv\Scripts\python.exe evals/run_evals.py --suite uc07` → **8/8 PASS (0 Failed)**:

| Case | Mô tả | Tiêu chí kiểm chứng | Trạng thái |
|---|---|---|---|
| `test_uc07_01_continuous_session_without_interruption` | Phiên chạy liền một lèo tới khi hoàn thành & chấm xong | AC chuẩn, 0 câu lặp | PASS |
| `test_uc07_02_backend_restart_resume_after_5_turns_preserves_state_and_time` | Chạy 5 lượt, pause, tắt hẳn backend, mở lại `SqliteSessionStore` mới sau 600s | AC-1 (`resume_success_rate = 1.0`, bảo toàn lượt & thời gian) | PASS |
| `test_uc07_03_two_consecutive_interruptions_and_resumes` | Ngắt và resume 2 lần liên tiếp qua 2 lần khởi động lại service | Phiên giữ đúng vị trí, thời gian còn lại chính xác | PASS |
| `test_uc07_04_long_session_triggers_compaction_5_sections_and_low_repeat_rate` | Phiên dài buộc chạy compaction | AC-2 (`validate_checkpoint_5_sections == True`), AC-3 (`post_compaction_repeat_rate = 0.0 <= 0.05`) | PASS |
| `test_uc07_05_compaction_does_not_affect_full_transcript_grading` | So sánh điểm giữa phiên có compaction và phiên không compaction | AC-4 (`grading_compaction_max_delta = 0.0 <= 0.5`) | PASS |
| `test_uc07_06_expired_resume_link_rejected_and_logged` | Tua đồng hồ +25 giờ và gọi `resume-via-link` | AC-5 (HTTP `410 RESUME_LINK_EXPIRED` + log/trace) | PASS |
| `test_uc07_07_wrong_candidate_and_tampered_resume_link_rejected_and_logged` | Ứng viên khác dùng link hoặc token bị sửa chữ ký | AC-5 (HTTP `403 RESUME_LINK_FORBIDDEN` / `RESUME_LINK_INVALID` + log/trace) | PASS |
| `test_uc07_08_compaction_llm_failure_recovers_deterministically_with_5_sections` | Lỗi LLM trong node `compact_context` | K5 recovery ra checkpoint đủ 5 mục & giữ `do_not_repeat` | PASS |

Các chỉ số đo được trong [`evals/uc07/results.json`](../evals/uc07/results.json):
- `resume_success_rate`: `1.0` (100%)
- `compaction_5_sections_valid`: `true`
- `post_compaction_repeat_rate`: `0.0` (≤ 0.05)
- `grading_compaction_max_delta`: `0.0` (≤ 0.5)
- `continuous_session_passed`, `restart_after_5_turns_passed`, `double_interruption_passed`, `expired_link_rejected_and_logged`, `wrong_candidate_rejected_and_logged`, `compaction_fallback_recovery_passed`: `true`

### 2.2. Regression Comparison: v1 Baseline thực thi vs v2 Hardened (`evals/uc07/regression_comparison.json`)

Chạy bằng `backend\.venv\Scripts\python.exe evals/uc07/regression.py` để thực thi cả hai cấu hình: `v1` baseline thật (store RAM mất state khi restart, cắt cửa sổ trượt 2 lượt cuối không giữ `do_not_repeat`, grader đọc transcript bị cắt, link không ký/không kiểm hạn dùng) đối chiếu với harness `v2`:

| Chỉ số | v1 (Baseline) | v2 (Hardened) | Chênh lệch (Delta) |
|---|---|---|---|
| `resume_success_rate` (sau restart) | `0.00` | `1.00` | **+1.00** |
| `compaction_5_sections_valid` | `false` | `true` | Đủ 5 mục bắt buộc |
| `post_compaction_repeat_rate` | `1.00` | `0.00` | **-1.00** (≤ 0.05) |
| `grading_compaction_max_delta` | `1.00` | `0.00` | **-1.00** (≤ 0.50) |
| `expired_or_foreign_link_blocked` | `false` | `true` | Chặn 100% + audit trace |

### 2.3. Live LLM Benchmark (`evals/uc07/live_results.json`)

Chạy thực tế với LLM thật trong container backend (`python evals/uc07/regression.py --live`), mô phỏng phiên 14 lượt có tạm dừng + khởi tạo lại `CoreService` từ SQLite sau 300s và ép compaction lặp lại qua `CompactorSettings(context_budget=900, token_threshold_ratio=0.6, max_uncompacted_turns=2)`:

| Chỉ số đo được | Giá trị |
|---|---|
| Model thực tế | `gemini-3.1-flash-lite` |
| Số lượt thực thi / Số lần gọi model | `14` lượt · `74` `model_call` |
| Token & Chi phí ước tính | `154.166` input + `25.300` output (`179.466` tổng) · `~$0,019152` |
| Tổng độ trễ / Trung bình mỗi lượt | `155.628,06 ms` (`11.116,29 ms/lượt`) |
| `resume_success_rate` (restart giữa phiên) | **`1.0`** (100%, giữ nguyên đồng hồ & câu hỏi) |
| Số lần compaction kích hoạt / Thời gian TB | `14` lần (`checkpoint_version = 14`) · `2.032,0 ms/lần` |
| `compaction_5_sections_valid` | **`true`** (`missing_sections = []`) |
| `post_compaction_repeat_rate` | **`0.0`** (≤ 0.05) |

### 2.4. Trace mẫu

- Trace 8 eval case offline tại [`docs/evidence/uc07_sample_trace.jsonl`](evidence/uc07_sample_trace.jsonl) (**276 sự kiện**, gồm **35** sự kiện `compact_context` / `compaction` và **3** sự kiện từ chối liên kết `resume_link_rejected`: `RESUME_LINK_EXPIRED`, `RESUME_LINK_FORBIDDEN`, `RESUME_LINK_INVALID`, không lộ raw token hay PII).
- Trace phiên chạy LLM thật (`--live`) tại [`docs/evidence/uc07_live_sample_trace.jsonl`](evidence/uc07_live_sample_trace.jsonl) (**459 sự kiện**, `0` PII/secret rò rỉ).

---

## 3. Failure Mode & Cơ chế giảm rủi ro

| Failure mode | Nguyên nhân | Cơ chế phòng ngừa & xử lý |
|---|---|---|
| Mất phiên khi backend khởi động lại hoặc rớt mạng | State chỉ nằm trong RAM | Commit toàn bộ `SessionState` sau mỗi lượt vào DB + khóa `expected_revision` & `Idempotency-Key` |
| Thời gian phiên bị trôi khi ứng viên tạm dừng | Tính elapsed bằng `now - started_at` | `stop_clock` chốt `elapsed_seconds` khi `pause`, chỉ đếm tiếp từ `active_since` khi `resume` |
| Compaction làm mất câu hỏi đã hỏi → lặp câu hỏi | Tóm tắt tự do không lưu danh sách câu đã hỏi | Hợp nhất tất định `do_not_repeat` từ checkpoint cũ + `completed_questions` và ép kiểm tra |
| LLM compaction lỗi hoặc thiếu 1 trong 5 mục | Lỗi timeout/schema từ model | `validate_checkpoint_5_sections` kiểm tra 5 mục; lỗi tự rơi về `_build_fallback_soft_checkpoint` |
| Compaction làm sai lệch điểm đánh giá | Grader chỉ đọc bản tóm tắt thay vì transcript | `state.transcript` lưu nguyên vẹn ngoài context window để `AssessmentService` chấm bản đầy đủ |
| Lạm dụng hoặc rò rỉ liên kết resume | Link không hết hạn hoặc không ràng buộc chủ phiên | Ký HMAC-SHA256 kèm `exp` (24h), `sid`, `owner`; từ chối `410`/`403` và ghi log/trace |
