# Soạn câu hỏi cho buổi kỹ thuật

Mỗi buổi có ba loại câu, mỗi loại khoảng một phần ba:

| Loại | Hỏi về | Ai viết |
|---|---|---|
| Việc đã làm | một dòng trong CV, hoặc một đoạn code trong GitHub của ứng viên | AI viết |
| Tình huống của công việc này | một yêu cầu trong JD | AI viết |
| Kiến thức chung | chủ đề của vai trò | ngân hàng câu hỏi, giữ nguyên chữ |

Phần mềm quyết định hỏi về cái gì và bao nhiêu câu. AI chỉ đọc tài liệu và viết lời.

## Các bước

1. **Đọc CV và JD** (`read_documents` trong `interview_core/planning.py`, `prompts/profile.txt`). AI trả về ba danh sách kèm câu trích nguyên văn: chủ đề mà JD cần, những dòng JD không chủ đề nào phủ tới, và mọi việc ứng viên đã làm. `build_profile` tự tìm vị trí từng câu trích. Câu trích sai thì AI sửa tối đa hai lần; sau đó phần đúng vẫn được dùng.
2. **Chia câu** (`allocate_questions`, `job_line_count`, `share_bank_questions`). Cứ 5 phút một câu chính, tối đa 12. Chủ đề có trọng số cao hoặc lần trước còn yếu được nhiều câu hơn. Dòng JD không thuộc chủ đề nào chiếm khoảng một phần ba, hoặc một nửa khi vai trò có ít chủ đề (`job_lines.py`). Việc chính của công việc hỏi trước; phần "ưu tiên", "là lợi thế" để buổi sau.
3. **Giao đề** (`question_slots`). Mỗi câu về việc đã làm nhận đúng một dòng CV, dòng chưa hỏi đi trước, nên buổi phỏng vấn không xoay quanh một dự án.
4. **Viết và kiểm** (`question_writing.py`). Một lượt AI viết mọi câu cùng các ý mà câu trả lời tốt phải có. Phần mềm kiểm ngôn ngữ, độ dài, câu trích và nội dung cấm; một lượt AI khác tìm câu gán cho ứng viên việc họ không làm, sai kỹ thuật, trùng nhau hoặc hỏi nhiều ý. Câu hỏng được viết lại tối đa hai lần, vẫn hỏng thì thay bằng câu trong ngân hàng.
5. **Xếp buổi** (`ordered_sections`). Hỏi lần lượt từng chủ đề. Trong một chủ đề, việc đã làm và câu trong ngân hàng xen kẽ nhau, tình huống của công việc ở cuối.

Ý của câu trả lời tốt nằm trong `SessionState.answer_points`. Chỉ người chấm thấy chúng.

README trong GitHub chỉ giúp AI hiểu CV. Không đọc được README hay code thì buổi phỏng vấn vẫn được soạn từ CV và JD.

## Khi luyện lại cùng một JD

Mỗi dòng JD đã hỏi có mã riêng, giữ nguyên qua các buổi dù lần sau AI cắt câu khác đi (`same_line`). Vì vậy điểm của nó cộng dồn như một chủ đề, và bản đồ sẵn sàng biết dòng nào đã chứng minh, còn yếu hay chưa hỏi. Buổi sau hỏi dòng còn yếu trước, rồi tới dòng chưa hỏi.

## Đo chất lượng

```bash
python evals/questions/live.py     # 12 cặp CV/JD hư cấu, model thật
python -m evals.uc01.live          # bước đọc CV, 20 CV có nhãn
python evals/retrieval/live.py     # tìm câu trong ngân hàng, embedding thật
```

`evals/questions` soạn mỗi cặp một buổi 45 phút (9 câu) rồi đếm bao nhiêu việc trong CV và bao nhiêu yêu cầu của JD được nhắc tới. Mười cặp đầu có thể so với cách soạn cũ:

| | Cách cũ | Bây giờ |
|---|---|---|
| Việc trong CV được hỏi tới | 56% | 75% |
| Yêu cầu của JD được hỏi tới | 54% | 74% |

Phép đo chỉ tìm từ khoá, nên không nói được câu hỏi hay hay dở. Vẫn phải đọc câu hỏi: `--out` ghi chúng ra file.
