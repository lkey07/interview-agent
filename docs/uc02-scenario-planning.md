# UC-02: Sinh kịch bản phỏng vấn từ ngân hàng câu hỏi

Skill: [`skills/scenario-planning`](../skills/scenario-planning/SKILL.md). Đầu ra là `Scenario` (`backend/src/interview_core/contracts.py`), được điều phối qua LangGraph `PreparationWorkflow` (`backend/src/interview_core/planning.py`).

## Luồng xử lý

```
CompetencyProfile + Memory ─► allocate_scenario (trọng số + gaps + weak_set)
        ─► RAG search_questions (pgvector, lọc metadata role/competency/level/language/type)
        ─► plan_bank_openers + OpeningTranslations (nếu khác ngôn ngữ phiên)
        ─► Planner LLM (sinh câu cá nhân hóa dựa trên anchor & trích dẫn CV/JD/README)
        ─► validate_scenario + ScenarioReview (kiểm tra năng lực, cấp độ, PII, trùng ý)
        ─► Scenario (không chứa expected_signals hay rubric)
```

| Thành phần | Code |
|---|---|
| Chuẩn hóa câu hỏi & mô tả năng lực thành từng `Document` (không cắt theo ký tự) | `VectorKnowledgePort._document` (`adapters/rag/question_bank.py`) |
| Truy xuất có lọc metadata + kết hợp `focus` từ JD/CV | `VectorKnowledgePort.search_questions`, `question_focus` (`interview_core/planning.py`) |
| Phân bổ câu hỏi theo trọng số, `gaps_to_probe` và thời lượng | `allocate_scenario`, `plan_bank_openers` (`interview_core/planning.py`) |
| Dịch opener & giữ nguyên quyền kiểm soát của ứng dụng | `openers.py` (`interview_core/openers.py`) |
| Kiểm tra schema, nguồn `source`/`based_on`, cân bằng CV/JD, chặn thuộc tính bảo vệ & `ScenarioReview` | `sources.py` (`has_protected_attribute_question`), `prompts/planner.txt`, `prompts/scenario_review.txt` |
| Telemetry & RAG cache (không lộ PII, tiết kiệm embedding) | `planning.py` (`skill:scenario-planning`, `search_questions_summary`), `evals/uc02/metrics.py` (`DiskCachedEmbeddings`) |
| Tách quyền tri thức mật (`expected_signals`, `follow_up_hints` chỉ cho Grader) | `private/question_guidance.json`, `features/interview_kb/` |

## Chạy eval

Dữ liệu hư cấu đặt tại `evals/data/uc02/` (14 năng lực trên 3 vai trò, 168 câu hỏi song ngữ VI/EN, 26 truy vấn có nhãn đáp án, 7 scenario cases — sinh lại bằng `python -m evals.uc02.dataset`).

```bash
python evals/run_evals.py --suite uc02      # offline (11 cases, không cần API key)
python -m evals.uc02.regression             # đo lại regression v1 vs v2
python -m evals.uc02.live                   # chạy live (có DiskCachedEmbeddings trong logs/uc02_embedding_cache.json)
```

## Kết quả theo tiêu chí chấp nhận (Offline Eval + Regression)

| Tiêu chí | Kết quả | Nguồn |
|---|---|---|
| AC1. 100% `source` / `based_on` hợp lệ | 100% (`valid_source_rate = 1.0` trên 7/7 scenario cases) | `evals/uc02/results.json` |
| AC2. Độ phủ & đơn điệu trọng số | 7/7 case phủ 100% năng lực, đúng thứ tự trọng số; hết starvation (`[1, 1, 10]` → `[3, 3, 6]`) | `evals/uc02/regression_comparison.json` |
| AC3. Thời lượng lệch ≤ ±10% | 0,0% độ lệch trên cả 7/7 case (kể cả case biên 10 phút) | `evals/uc02/results.json` |
| AC4. ≥ 85% câu đúng cấp mục tiêu | 100% đúng cấp (`level_accuracy = 1.0`) | `evals/uc02/results.json` |
| AC5. `Recall@5 ≥ 0,8` | **0,9583** với `VectorKnowledgePort(LocalTestEmbeddings)` (`en`: 0,95, `vi`: 1,0) và **1,0** với `CatalogKnowledgePort` | `evals/uc02/results.json` |
| AC6. Thiếu câu hỏi → `generated`, không bịa ID | Xuất cảnh báo `QUESTION_BANK_MISSING:BEJ-CACHE`, mọi câu có `source="generated"`, `based_on=null` | `evals/uc02/results.json` |
| Bảo mật tri thức & thuộc tính bảo vệ | 0 rò rỉ `expected_signals`/`rubric`; chặn kép bằng `has_protected_attribute_question()` (`INVALID_QUESTION_PROTECTED_ATTRIBUTE`) + `ScenarioReview` (không báo nhầm cụm từ kỹ thuật) | `evals/uc02/results.json` |

## So sánh Regression (v1 → v2)

| Chỉ số | v1 (Baseline trước cải tiến) | v2 (Focus-guided RAG + sửa logic) | Chênh lệch |
|---|---|---|---|
| `Recall@5` (`VectorKnowledgePort` offline) | 0,5000 (`en`: 0,4833 · `vi`: 0,5833) | **0,9583** (`en`: 0,9500 · `vi`: 1,0000) | **+0,4583** |
| Scenario cases pass | 5 / 7 | **7 / 7** | **+2** |
| Phân bổ 60p `[0.3, 0.3, 0.4]` (`gap=['c2']`) | `c0=1, c1=1, c2=10` (starvation) | **`c0=3, c1=3, c2=6`** | Cân bằng |

### Phân tích nguyên nhân thay đổi & các ca tiệm cận
- **Tăng `Recall@5` (+0,4583):** Khi chưa có `focus` (v1), truy vấn chỉ chứa tiêu đề/mô tả năng lực chung nên kết quả top-5 phân tán sang các chủ đề con khác trong cùng năng lực. Khi `question_focus()` ghép thêm trích dẫn JD và bằng chứng CV (v2), các từ khóa miền bài toán kéo đúng các câu neo vào top-5.
- **3 truy vấn chưa đạt 1,0 ở chế độ hashing offline (`LocalTestEmbeddings`):** Một số câu tình huống diễn đạt bằng từ đồng nghĩa/bối cảnh thực tế không trùng token trực tiếp với câu hỏi kỹ thuật thuần túy trong cùng năng lực; ở runtime thật sử dụng `gemini-embedding-001` có khả năng khớp ngữ nghĩa tốt hơn.
- **Trace mẫu đã che PII:** Offline [`docs/evidence/uc02_sample_trace.jsonl`](evidence/uc02_sample_trace.jsonl) · Live thật [`docs/evidence/uc02_live_sample_trace.jsonl`](evidence/uc02_live_sample_trace.jsonl) (đủ `skill:scenario-planning`, `search_questions_summary`, `scenario_ready`, `0` PII).

## Kết quả Live Eval (`gemini-3.5-flash-lite` + `gemini-embedding-001`)

Chạy thực tế bằng `python -m evals.uc02.live` (`evals/uc02/live_results.json`, hỗ trợ `DiskCachedEmbeddings` ở `logs/uc02_embedding_cache.json` để tránh re-embed 182 tài liệu giữa các lần chạy):
- **Retrieval `Recall@5` (`embedding_fallback_count = 0` ở đợt đo `--delay-seconds 3.0`):** `0,4792` (không `focus`) → **`0,8611`** (có `focus`; `en`: `0,8667`, `vi`: `0,8333`), `0` lỗi lọc metadata *(đợt đo `--delay-seconds 1.5` trước đó đạt **`0,875`** với 1/52 truy vấn fallback 429)*.
- **Scenario cases (`UC02-01`..`UC02-05`, `UC02-07`):** **6/6 đạt chuẩn** (`READY`, `valid_source_rate = 1.0`, `time_delta_pct = 0.0%`, `level_accuracy = 1.0`, `confidential_leaks = 0`, 0 câu hỏi thuộc tính bảo vệ; `UC02-04` và `UC02-05` kích hoạt đúng `QUESTION_BANK_MISSING:BEJ-CACHE`, `UC02-05` kích hoạt thêm `SCENARIO_TIME_TIGHT` với đúng 6 câu cho 6 năng lực trong phiên 10 phút).
- **Chi phí, token & độ trễ trung bình mỗi phiên (6 phiên, `evals/uc02/live_results.json`):** `16.521,2` input tokens · `3.629,2` output tokens · `17.161,7 ms` (`~17,2s`) · ước tính `~$0,004656/phiên` (tổng `$0,027934` cho 6 phiên).

## Giới hạn cần biết

- Hệ thống hiện tại yêu cầu đầu vào gồm **CV + JD** (`SessionConfig.cv_id`, `jd_id`); chế độ khởi tạo kịch bản thuần túy từ cấu hình nhập tay (không tải CV/JD) chưa mở trên UI.
- Bộ dữ liệu `evals/data/uc02/` là dữ liệu hư cấu công khai phục vụ CI (do `private/catalog/` bị ẩn theo chính sách bảo mật đề bài); kiểm chứng cuối trên `private/catalog/` cần chạy thêm `python -m evals.uc02.live` khi có API key.
