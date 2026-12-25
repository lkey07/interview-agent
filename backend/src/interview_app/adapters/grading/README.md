# Chấm điểm

`GradingCouncil` (`council.py`) triển khai `GradingPort`. Core gọi nó ở bước `finish`, sau khi đóng phiên, trên bản ghi đã lưu và đã che thông tin cá nhân. Nếu không có model hoặc cả hội đồng không chấm được, báo cáo ghi rõ điều đó và không tạo điểm giả.

## Ba grader và một moderator

- Hai grader (hành vi, phản biện) chấm độc lập trước. Grader kỹ thuật chỉ chấm năng lực mà hai người lệch điểm, hoặc thay người bị lỗi.
- Năng lực lệch từ 2 điểm trở lên có một vòng giải trình kèm dẫn chứng. Nếu vẫn lệch thì gắn `needs_human_review`. Điểm cuối là trung vị của các grader hợp lệ, và được đưa cho core (`on_scores`) trước khi moderator viết lời tổng hợp.
- Grader trả kết quả sai khuôn hoặc trích dẫn bịa được yêu cầu sửa một lần, sau đó bị loại.
- Grader chỉ chấm; nhận xét cho ứng viên do moderator viết sau khi có điểm. Mục nào của moderator hỏng (sai ngôn ngữ, trích nhầm câu) hoặc thiếu thì thay bằng các ý mà grader ghi là đã có và còn thiếu.
- `COUNCIL_AGENT_MODELS` cho từng agent một model riêng, ví dụ `grader_critic=gemini-2.5-flash`.

## Luật do chương trình áp, không để model quyết

Nằm ở `rules.py` (văn bản rubric, gom câu trả lời) và `council.py` (sửa và kiểm tra bản chấm):

- Các lượt trả lời cùng một câu hỏi, kể cả câu hỏi sâu, được chấm chung. Câu bỏ qua hoặc chưa trả lời ghi `insufficient_evidence` và không tính vào điểm.
- "Em không biết" là bằng chứng: câu đó được 1 điểm ở cả ba tiêu chí, năng lực chứa nó tối đa 3 điểm.
- Câu có lỗi kiến thức được tối đa 3 điểm chính xác. Mức đủ ý bị giới hạn theo số ý chính mà grader trích được từ câu trả lời.
- Mọi trích dẫn phải có thật trong câu trả lời. Năng lực có nhiều câu hỏi thì điểm nằm quanh trung bình các câu đó.

Grader được đọc đáp án tham chiếu và rubric của từng năng lực (`data/knowledge`), qua MCP server `interview-kb` hoặc trực tiếp từ file; người phỏng vấn không có quyền này. Contract của skill: [skills/rubric-grading/SKILL.md](../../../../../skills/rubric-grading/SKILL.md).
