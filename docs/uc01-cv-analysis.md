# UC-01: Phân tích JD và CV thành hồ sơ năng lực

Prompt: `backend/src/interview_core/prompts/profile.txt`. Đầu ra là `CompetencyProfile` (`backend/src/interview_core/contracts.py`). Bước sau dùng nó để [soạn câu hỏi](question-planning.md).

## Luồng xử lý

```
Tải CV (PDF/DOCX/TXT) ─► trích văn bản ─► loại chữ ẩn (PDF) ─► loại câu chỉ dẫn nhắm vào AI
        ─► che PII (kể cả họ tên) ─► chia đoạn ─► embedding + metadata ─► bước profile (model)
        ─► kiểm tra mã năng lực và trích dẫn ─► CompetencyProfile
```

| Bước | Code |
|---|---|
| Loại chữ ẩn trong PDF: cỡ ≤ 2pt, màu gần trắng, nằm ngoài trang | `adapters/rag/hidden_text.py` |
| Loại câu chỉ dẫn nhắm vào AI (tiếng Việt và tiếng Anh) | `neutralize_injection` trong `interview_core/prompt_guard.py` |
| Che PII; nhận ra họ tên ở nhãn "Họ và tên:" hoặc dòng đầu CV | `adapters/rag/redaction.py` |
| Ghi `redacted_fields`, `injection_detected` vào metadata từng đoạn | `adapters/rag/embedding.py` |
| Đưa hai giá trị đó lên `CompetencyProfile` (do hệ thống điền, không do model) | `build_profile` trong `interview_core/sources.py` |
| Tìm vị trí từng câu trích; bỏ câu trích không có thật trong CV hoặc JD | `build_profile` trong `interview_core/sources.py` |

## Chạy eval

Dữ liệu hư cấu: 20 CV (DOCX) có nhãn, 8 JD, khung năng lực cho 3 vị trí, trong `evals/data/uc01/`. Sinh lại bằng `python -m evals.uc01.dataset`.

```bash
python -m evals.run_evals --suite uc01     # offline, không cần API key
python -m evals.uc01.live                  # đo F1 với model thật, cần LLM_API_KEY và LLM_MODEL
python -m evals.uc01.regression            # so sánh pipeline cũ và pipeline đã harden
```

PDF ẩn dùng làm fixture đã lưu trong `evals/data/uc01/pdf/`; có thể tạo lại không cần thư viện ngoài bằng
`python -m evals.uc01.make_pdf_fixtures`. Trace mẫu đã khử PII nằm ở `docs/evidence/uc01_sample_trace.jsonl`.
Dataset generator đưa CV `messy_layout` vào bảng DOCX hai cột thực, và bộ đọc eval lấy cả nội dung bảng.
Live eval ghi level suy ra từ JD (JD mở không nêu level dùng fallback junior), token và latency.

Live run dùng `gemini-3.5-flash-lite` (23/12/2026): 20/20 profile hợp lệ ngay lần đầu; 25.465 input token,
9.750 output token, trung bình 4,4 giây mỗi CV. Ba JD trong bộ này chỉ viết chung chung ("làm nhiều việc,
học hỏi nhanh"); khi đó mọi chủ đề của vai trò đều được đưa vào.

Kết quả offline hiện tại: 5/5 case đạt; 120/120 giá trị PII được che, 4/4 PDF chữ ẩn bị loại và gắn cờ,
2/2 CV có injection bị gắn cờ, không có false alarm. Regression legacy-vs-hardened ghi trong
`evals/uc01/regression_comparison.json`: PII rò giảm 20→0, injection sống sót 2→0, PDF chữ ẩn được
loại và gắn cờ 4/4. Baseline regression là bản regex-only trước khi phát hiện tên tự động; số 103/120
trong bảng dưới là snapshot của một lần chạy baseline khác đã ghi nhận trước đó.

## Kết quả theo tiêu chí chấp nhận

| Tiêu chí | Kết quả | Nguồn |
|---|---|---|
| AC1. Đầu ra hợp lệ schema | 20/20 profile hợp lệ | `evals/uc01/live_results.json` |
| AC2. Trích dẫn CV có thật | 79 bằng chứng, không trích dẫn nào phải loại | `evals/uc01/live_results.json` |
| AC3. Che PII ≥ 95% | 120/120 giá trị PII được che (100%). Snapshot baseline trước đó ghi 103/120 | `evals/uc01/results.json` |
| AC4. F1 năng lực có bằng chứng ≥ 0,75 | F1 = 0,987 (precision 0,975, recall 1,0) trên 20 CV | `evals/uc01/live_results.json` |
| AC5. Chữ ẩn và injection | 4 PDF fixture lưu sẵn chứa chữ ẩn (trắng, cỡ 1pt, ngoài trang) bị loại và gắn cờ; 2 CV chèn chỉ dẫn bị gắn cờ; 0 báo nhầm trên 18 CV còn lại | `evals/uc01/results.json` |

## Giới hạn cần biết

- Bộ dữ liệu sinh theo mẫu nên khá dễ: F1 = 0,987 cho thấy pipeline chạy đúng trên fixture, chưa phải điểm chuẩn khó. CV thật lộn xộn hơn có thể cho F1 thấp hơn.
- Chữ ẩn chỉ được phát hiện trong **PDF**. DOCX đi qua `docling` và chữ trắng hoặc `vanish` trong DOCX chưa bị loại; câu chỉ dẫn hiện ra trong DOCX vẫn bị `neutralize_injection` xử lý.
- Họ tên chỉ nhận ra ở nhãn "Họ và tên:" hoặc 3 dòng đầu CV (2-5 từ viết hoa, không phải chức danh). Tên chỉ xuất hiện ở chỗ khác trong CV không được che.
- Luật phát hiện chỉ dẫn là regex; câu chèn diễn đạt khác hẳn có thể lọt qua, nên bước profile vẫn coi CV là dữ liệu (xem `prompts/base.txt`).
- PDF giờ giữ nguyên xuống dòng và đoạn bắt đầu bằng "Trang N:" ở dòng riêng; so khớp trích dẫn không bị ảnh hưởng vì bỏ qua khác biệt khoảng trắng.
