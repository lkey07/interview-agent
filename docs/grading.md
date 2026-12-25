# Chấm điểm và báo cáo

Khi buổi phỏng vấn kết thúc, `finish` ([`service.py`](../backend/src/interview_core/service.py)) đóng buổi trước, rồi mới chấm. Trong lúc chấm, trang vẫn đọc được buổi phỏng vấn. Chấm hỏng giữa chừng thì gọi lại được, câu trả lời không mất.

`AssessmentService` ([`assessment.py`](../backend/src/interview_core/assessment.py)) làm lần lượt:

1. **Kiểm sự thật** ([`fact_checking.py`](../backend/src/interview_core/fact_checking.py)). Một agent chọn tối đa 6 điều ứng viên khẳng định rồi kiểm bằng tài liệu chính thức, code trong GitHub của ứng viên và Python chạy trong sandbox. Những chữ đã bị nghi là sai trong lúc phỏng vấn được chọn trước. Kết luận nào không kèm câu trích nguyên văn từ nguồn thì bỏ. Báo cáo dẫn link tới nguồn.
2. **Kiểm phần bị bỏ sót** ([`answer_parts.py`](../backend/src/interview_core/answer_parts.py)). Câu hỏi có nhiều ý thì một lượt AI nhỏ chỉ tìm xem ý nào chưa được trả lời. Người chấm hay bỏ qua việc này, nên nó được tách riêng.
3. **Hội đồng chấm** ([cách chấm và các luật](../backend/src/interview_app/adapters/grading/README.md)). Hai người chấm độc lập, người thứ ba chỉ chấm chỗ hai người lệch nhau. Họ nhận kết quả của hai bước trên, ý mà câu trả lời tốt phải có và thang chấm của từng chủ đề. Chỗ bị nghi sai mà bước 1 không tìm được bằng chứng cũng được đưa cho họ, ghi rõ là chưa ai kiểm: họ tự quyết định, và riêng nghi ngờ thì không trừ điểm. Nhờ vậy số câu sai bị trừ điểm chính xác tăng từ 26 lên 29 trong 31, còn 14 câu đúng vẫn giữ điểm.
4. **Kiểm bản chấm** (`validate_grades`). Mọi trích dẫn phải có thật và thuộc đúng câu hỏi; mọi câu đã trả lời phải có điểm. Sai thì không nhận bản chấm đó.
5. **Nhận xét từng câu** ([`features/feedback/skill.py`](../backend/src/interview_app/features/feedback/skill.py), theo [skill interview-feedback](../skills/interview-feedback/SKILL.md)): điểm tốt kèm trích dẫn, ý còn thiếu, câu trả lời mẫu và kế hoạch cải thiện. Phần này chỉ cần điểm, nên được viết ngay khi điểm đã chốt, cùng lúc với lời tổng hợp của hội đồng. Sai mẫu thì viết lại tối đa hai lần; sau đó chỉ giữ phần đúng.
6. **Ghi vào bộ nhớ**, rồi gọi huấn luyện viên chạy nền ([practice-and-memory.md](practice-and-memory.md)).

Buổi hành vi thay bước 1 và 2 bằng việc xem câu chuyện đã kể đủ hoàn cảnh, hành động và kết quả chưa. Câu giới thiệu bản thân có thang riêng (`INTRO_RUBRIC`). Buổi viết code có cách chấm riêng ([`live_grading.py`](../backend/src/interview_core/live_grading.py)): số test qua, số gợi ý đã xin và việc tự kiểm code đặt trần cho điểm. Buổi thiết kế hệ thống chấm một lượt theo bốn mặt ([`design_grading.py`](../backend/src/interview_core/design_grading.py)). Mã đặt trần cho điểm khi ứng viên không hỏi gì trước, khi phải nhắc mới nói ra các phần chính và khi có chỗ nói sai; chỗ nói sai phải trích đúng lời ứng viên.

## Không có điểm giả

- Người chấm không chạy được thì báo cáo ghi rõ là chưa chấm được và có nút chấm lại.
- Câu bỏ qua ghi "chưa đủ dữ liệu", không tính vào điểm. "Em không biết" được chấm, vì đó là bằng chứng.
- Hai người chấm lệch nhau nhiều thì báo cáo ghi điểm chưa chắc chắn.
- Kiểm sự thật, kiểm phần bỏ sót và nhận xét từng câu là phần thêm: hỏng thì điểm vẫn có, chỉ thiếu phần đó.

## Trả lời lại và chế độ luyện

Trong báo cáo, ứng viên trả lời lại một câu và câu đó được chấm riêng (`grade_again`); điểm cũ của buổi không đổi. Ở chế độ luyện, mỗi gợi ý trừ 0,5 điểm của câu đó ([`practice.py`](../backend/src/interview_core/practice.py)).

## Đo

[`evals/grading`](../evals/grading/live.py) so điểm của hội đồng với 45 câu trả lời đã được hai người chấm, và kiểm xem điều sai trong mười buổi phỏng vấn mẫu có kéo điểm chính xác xuống không.
