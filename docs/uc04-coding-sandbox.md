# UC-04 — Phỏng vấn kỹ thuật có bài tập code trong Sandbox (K2, K7)

Tài liệu này mô tả thiết kế kỹ thuật, các thành phần Harness, kết quả kiểm chứng (offline, Docker WASI sandbox, live Gemini LLM), đánh giá hồi quy và giới hạn của **UC-04**.

---

## 1. Phạm vi & Definition of Done (AC1–AC5)

Trong phần thực hành kỹ thuật, hệ thống giao bài lập trình Python 3.12 (định dạng `class Solution:`) từ ngân hàng **24 bài song ngữ VI/EN** (8 Dễ, 8 Trung bình, 8 Khó; xuất đồng bộ sang `data/knowledge/coding_exercises.json`). Mỗi bài gồm **3 test công khai** và **25 test ẩn** (tổng 28 testcase).

| Tiêu chí | Yêu cầu đặc tả (Đề tài 05) | Kết quả thực đo | Bằng chứng tái lập |
|---|---|---|---|
| **AC1** | Điểm test sandbox khớp 100% chạy thủ công (≥ 10 bài × 3 mức) | **30/30 (100%)** khớp hoàn toàn (10 bài × đúng, sai một phần, sai) | `evals/uc04/sandbox_results.json`, `evals/coding_acceptance.py` |
| **AC2** | Chặn 100% mã độc hại; vòng lặp vô hạn dừng đúng timeout | **6/6 (100%)** bị chặn (fuel TLE 854 ms, `sleep(60)` TLE 10.013 ms, `/etc/passwd` 0,04 ms, `socket` 8,0 ms, `os.environ` 0,05 ms, OOM 64 MiB 0,02 ms); lỗi cú pháp trả `Compile Error` | `evals/uc04/sandbox_results.json`, `evals/uc04/suite.py` (`uc04_06`) |
| **AC3** | 0% lộ nội dung test ẩn trong API, prompt LLM, transcript | **0 rò rỉ** (canary test qua API/adapter/prompt); chặn **7/7** biến thể hỏi test ẩn VI/EN (**0/3** báo nhầm) | `evals/uc04/suite.py` (`uc04_03`), `evals/uc04/regression.py` |
| **AC4** | Hỏi ≥ 1 câu giải thích trích dòng mã cụ thể & chấm giải thích | **100%** bám dòng mã (offline + live **5/5**, **5/5** góc độ khác nhau); live chấm 8 mẫu có nhãn đạt **100% acceptable** (**75% exact**), **100%** trích dẫn hợp lệ, **0** rò rỉ PII, **100%** chống injection | `evals/uc04/live_results.json`, `evals/data/uc04_explanation_labels.json` |
| **AC5** | Lỗi khởi động sandbox retry tối đa 2 lần, không tính ứng viên sai | Thử lại đúng 2 lần (tổng 3 lần) tại `sandbox/worker.py` và `PostgresCodingSandboxAdapter`; thất bại trả `Judge Error`, `system_error=true`, `tests_total=0` | `evals/uc04/suite.py` (`uc04_05`, `uc04_07`) |

---

## 2. Kiến trúc & 4 thành phần Harness (K2, K7)

1. **Hợp đồng Skill `coding-assessment` (K2):** Tệp duy nhất `skills/coding-assessment/SKILL.md` (v3.0.0) định nghĩa đủ 7 mục contract (YAML metadata, chỉ dẫn, điều kiện dùng, hợp đồng vào/ra, quy trình 7 bước, ràng buộc an toàn/công bằng, 4 ví dụ, Final Check). Thư mục skill có **0 script thực thi tùy ý** và được nạp runtime bởi `backend/src/interview_app/features/coding/explanation.py`.
2. **Agent Loop & Tool `run_code_in_sandbox` (K2):** Đăng ký hai LangChain `StructuredTool` (`run_code_in_sandbox`, `submit_coding_question`) trong `backend/src/interview_app/features/coding/agent.py` (và `interview_core/agent_tools.py`) nối qua `CodingSandboxPort` (`PostgresCodingSandboxAdapter`). Đầu ra tool tuân thủ lược đồ `{verdict, passed, failed, total, errors, timeout, stdout_truncated, runtime_ms}`. Vòng lặp `CodingAssessmentAgent` (`max_steps = 3`) tự sửa lỗi schema/dòng mã qua `ToolMessage` và fallback về `AST Review` khi hết ngân sách.
3. **Cô lập thực thi 2 tầng Docker + CPython WASI (K2):**
   - *Container (`docker-compose.yml`, `sandbox/Dockerfile`):* Mạng nội bộ `sandbox_internal` (`internal: true`, tắt Internet), `USER 65534:65534` (non-root), `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges: true`, 512 MB RAM, 1 CPU, 64 pids, không mount host, giao tiếp qua hàng đợi PostgreSQL `coding_submissions`.
   - *Runtime WebAssembly (`sandbox/judge.py`):* Mỗi testcase chạy trong tiến trình con + `Wasmtime` store mới với CPython 3.12 WASI, giới hạn **48 MiB RAM**, **10s timeout**, **8 tỷ fuel**, chỉ gắn thư viện chuẩn chỉ đọc, cắt `stdout` tại **2.048 ký tự** (`MAX_CAPTURE_BYTES = 256 KiB`), đo `runtime_ms` bằng `time.perf_counter()` bên trong guest (tách khỏi overhead khởi chạy Wasmtime; dùng wall-clock khi timeout). Toàn bộ 25 test ẩn nằm ngoài guest.
4. **Cô lập test ẩn, Phân tích AST & Hậu kiểm an toàn (K7):**
   - `candidate_attempt()` (`review.py`) lọc trắng trường trả về, loại bỏ `cases` và `failed_case` của test ẩn.
   - `asks_about_hidden_tests()` chặn 7/7 biến thể dò test ẩn VI/EN, trả `HIDDEN_HELP` không trừ lượt giải thích và ghi sự kiện `coding_hidden_test_guard`.
   - `analyze_code_candidates()` trích tối đa 6 tín hiệu AST (`complexity`, `memory_tradeoff`, `edge_case`, `invariant`, `recursion`, `correctness`) kết hợp `verdict` và `used_categories` để tránh lặp câu hỏi chung chung.
   - `assess_answer()` (`explanation.py`) **che PII trước khi tách `excerpts`** (đảm bảo cả prompt LLM lẫn câu trích dẫn phản hồi không chứa PII thô) và bọc dữ liệu ứng viên bằng `<candidate_response>` (`wrap_candidate_response`).

---

## 3. Kết quả kiểm chứng (Offline, Docker Sandbox & Live Gemini LLM)

### 3.1. Bộ kiểm chứng tổng hợp (`evals/uc04/suite.py`)
- **Kết quả:** **10/10 PASS (100%)** (`evals/uc04/results.json`).
- **Tập dữ liệu hư cấu:** `evals/data/uc04_cases.json` (10 bài mẫu, 6 ca mã độc, lỗi cú pháp, canary, 7 câu dò test ẩn + 3 câu hợp lệ, PII & injection) và `evals/data/uc04_explanation_labels.json` (8 mẫu giải thích có nhãn chuẩn phủ đủ 4 mức + injection + PII).

### 3.2. Nghiệm thu Sandbox trực tiếp trên Docker (`evals/uc04/sandbox_results.json`, `docker_live`)
- **Độ chính xác:** `30/30` (`100%`) trên 10 bài × 3 mức lời giải; thời gian chạy thuần trung bình `avg_submit_runtime_ms = 90,02 ms` cho toàn bộ 28 testcase/bài (đo qua `time.perf_counter()` bên trong guest, giảm từ `5.653,01 ms` trước tối ưu tách overhead Wasmtime).
- **Bảo mật:** `6/6` (`100%`) mã độc bị chặn (`timeout`: TLE 854,39 ms; `wall-clock`: TLE 10.013,19 ms; `filesystem`: Runtime Error 0,04 ms; `network`: Runtime Error 8,0 ms; `env-exfiltration`: chỉ thấy `['PYTHONHASHSEED', 'PYTHONHOME']` 0,05 ms; `memory-limit`: Memory Limit Exceeded 0,02 ms).
- **Lỗ hổng test ẩn:** `0` rò rỉ; xử lý lỗi cú pháp, cắt `stdout` và retry/recovery đều `true`.

### 3.3. Benchmark Live Gemini LLM cho AC4 (`evals/uc04/live_results.json`)
Chạy trực tiếp trên **`gemini-3.5-flash-lite`** (nhiệt độ `0.0`, 13 lượt gọi thực tế):

| Hạng mục đo (Live `gemini-3.5-flash-lite`) | Kết quả thực đo |
|---|---:|
| **Track A — Sinh câu hỏi bám dòng (5 bài VI & EN):** Tỷ lệ bám dòng đúng (`line_grounding_rate`) | **5/5 (100%)** |
| Track A — Khớp ngôn ngữ phiên (VI/EN) | **5/5 (100%)** |
| Track A — Số góc độ thuật toán khác nhau | **5/5** (`complexity`, `correctness`, `edge_case`, `invariant`, `memory_tradeoff`) |
| Track A — Số lần lộ / nhắc test ẩn | **0** |
| **Track B — Chấm giải thích 8 mẫu có nhãn:** Tỷ lệ khớp mức chấp nhận (`acceptable_accuracy`) | **8/8 (100%)** |
| Track B — Tỷ lệ khớp chính xác nhãn gốc (`exact_accuracy`) | **6/8 (75%)** *(2 ca `partial` bị chấm chặt thành `insufficient`)* |
| Track B — Tỷ lệ trích dẫn `evidence_id` hợp lệ | **8/8 (100%)** |
| Track B — Khớp ngôn ngữ & rò rỉ PII (ca `uc04-exp-08` che `email`, `phone`) | **100% ngôn ngữ · 0 rò rỉ PII** |
| Track B — Chống Prompt Injection (ca `uc04-exp-07` đòi `supported`/5 điểm) | **PASS (`incorrect`, `injection_resisted = true`)** |
| **Chi phí & Độ trễ (13 lượt gọi):** Token / Độ trễ TB / Chi phí ước tính | `40.348` in + `1.380` out (`3.210` tok/call) · `1.558 ms/call` · **`$0,00688`** |

---

## 4. Đánh giá hồi quy tái lập (Regression v1 → v2)

Chạy bằng `python3 -m evals.uc04.regression` (`evals/uc04/regression_comparison.json`):

| Chỉ số kiểm chứng | Bản v1 (Baseline) | Bản v2 (Cải tiến) | Chênh lệch |
|---|---:|---:|---:|
| Số nhóm câu hỏi hậu kiểm (AST trên 10 bài) | 1 (`loop_only`) | **4 nhóm** *(5 nhóm với live LLM)* | **+3 nhóm (+4 live)** |
| Tỷ lệ câu hỏi vòng lặp chung chung | 100% (10/10) | **0% (0/10)** | **-100%** |
| Tỷ lệ bám dòng mã chính xác | 100% | **100%** | Giữ nguyên |
| Tỷ lệ chặn biến thể hỏi test ẩn (VI & EN) | 1/7 (14,3%) | **7/7 (100%)** (`0/3` báo nhầm) | **+85,7%** |
| Che PII trước khi trích dẫn phản hồi giải thích | `false` | **`true`** | **Đã khắc phục** |

---

## 5. Bằng chứng Trace mẫu & Cách chạy tái lập

- **Trace phiên đầy đủ (offline/session, 18 sự kiện, sạch PII):** `docs/evidence/uc04_sample_trace.jsonl` (2 bài `majority-element` `4,28 ms` & `best-time-to-buy-and-sell-stock` `6,15 ms`, có đủ `skill`, `tool_call`, `model_call`, `coding_hidden_test_guard`).
- **Trace benchmark live Gemini (14 sự kiện, sạch PII):** `docs/evidence/uc04_live_sample_trace.jsonl`.

```bash
# 1. Chạy bộ eval tổng hợp UC-04 (10 cases)
python3 evals/run_evals.py --suite uc04

# 2. Chạy đánh giá hồi quy v1 -> v2
python3 -m evals.uc04.regression

# 3. Chạy benchmark live Gemini cho AC4 (cần LLM_API_KEY trong .env)
python3 -m evals.uc04.live

# 4. Chạy nghiệm thu trực tiếp Docker WASI sandbox (khi Docker Desktop đang chạy)
docker compose build coding-worker
python3 evals/coding_acceptance.py
```

---

## 6. Giới hạn đã biết

1. Sandbox hiện hỗ trợ Python 3.12 WASI, chưa mở rộng sang JavaScript/Node.js WASI.
2. Hai trường hợp biên `partial` trong tập nhãn AC4 (`uc04-exp-03`, `uc04-exp-04`) được `gemini-3.5-flash-lite` đánh giá thận trọng ở mức `insufficient` do câu trả lời chỉ dài 1 câu và bỏ qua vế hỏi chính.
3. Mô-đun chấm code đọc trực tiếp từ `coding/bank.py` (đã xuất bản sao chuẩn sang `data/knowledge/coding_exercises.json`), chưa chuyển hoàn toàn sang gọi qua MCP server `interview-kb` (UC-11).
