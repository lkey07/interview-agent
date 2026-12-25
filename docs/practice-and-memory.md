# Bộ nhớ dài hạn và huấn luyện viên

## Bộ nhớ nhớ gì

Sau mỗi buổi được chấm, `merge_session_into_memory` ([`memory_guard.py`](../backend/src/interview_core/memory_guard.py)) cập nhật một `CandidateMemory`:

- điểm từng chủ đề của mỗi buổi;
- chủ đề còn yếu (điểm từ 3 trở xuống; lần sau được hơn 3 thì hết yếu);
- kế hoạch cải thiện, và ghi chú của ứng viên cho AI;
- tối đa 5 JD đã luyện, mỗi JD gồm các yêu cầu và ngày phỏng vấn thật nếu ứng viên có nhập;
- tối đa 20 câu ngắn về việc ứng viên kể mình đã làm ([`told.py`](../backend/src/interview_core/told.py)), mỗi buổi kỹ thuật hoặc hành vi thêm nhiều nhất 4 câu. Câu nào không khớp với lời thật trong câu trả lời, hoặc còn thông tin cá nhân, thì bỏ.

Bộ nhớ không chứa CV, nguyên văn câu trả lời hay thông tin cá nhân. Trước mỗi lần ghi, chữ được lọc theo mẫu; bản ghi nào vẫn còn thông tin cá nhân thì bị từ chối. Ứng viên xem, sửa, xoá bộ nhớ và chọn giữ bao lâu ở trang `/memory`.

## Buổi sau dùng bộ nhớ thế nào

- Chủ đề còn yếu được khoảng 60% số câu, khi vẫn luyện cùng một vị trí.
- Dòng JD còn yếu được hỏi trước, rồi tới dòng chưa hỏi ([question-planning.md](question-planning.md)).
- Điều đã kể được đưa cho AI soạn câu hỏi: buổi kỹ thuật có một câu hỏi tiếp từ điều kể ở buổi trước nếu cùng chủ đề (mã chọn, AI chỉ viết câu hỏi), buổi hành vi thì hỏi sang chuyện khác. Người chấm không thấy phần này.
- Câu đã hỏi ở các buổi trước không hỏi lại, trừ khi chủ đề đó hết câu.
- Bản đồ sẵn sàng cho biết từng yêu cầu của JD đã chứng minh, còn yếu hay chưa hỏi. Điểm từ buổi nào cũng tính, kể cả buổi luyện cho JD khác.

Đổi vị trí thì chủ đề yếu của vị trí cũ không theo sang; kỹ năng mềm và viết code thì vẫn theo.

## Huấn luyện viên

Agent này ([`coaching.py`](../backend/src/interview_core/coaching.py)) chạy nền sau mỗi buổi kỹ thuật và theo một điểm yếu cho tới khi hết:

1. Đọc câu trả lời, điểm và nhận xét, rồi gọi tên một ý sai cụ thể ("nghĩ rằng index cũng làm ghi nhanh hơn", không phải "yếu cơ sở dữ liệu"). Mỗi lúc theo tối đa hai điểm yếu.
2. Chọn một trong sáu cách luyện (`APPROACHES`), viết bài tập kèm link tài liệu chính thức, và soạn sẵn một câu hỏi để kiểm tra lại.
3. Buổi sau hỏi câu đó. **Người chấm cho điểm, huấn luyện viên không được tự chấm.** Từ 4 điểm là hết yếu, tăng từ 0,5 điểm là có tiến bộ, còn lại là chưa ăn thua.
4. Đã luyện mà chưa ăn thua thì phải đổi cách. Mã không cho dùng lại cách cũ.

Mã kiểm trước khi một bài tập tới tay ứng viên:

- Điểm yếu mới phải kèm câu trích nguyên văn từ câu trả lời.
- Bài viết code: lời giải mẫu phải qua hết test trong sandbox, còn code cho sẵn thì không được qua.
- Bài giải thích: lời giải mẫu phải qua đúng bước kiểm mà ứng viên sẽ qua.
- Đề bài và câu kiểm tra lại không được để lộ đáp án, không được trùng câu cũ.

Chưa đạt thì bản đó được giữ làm nháp. Agent chỉ gửi phần cần sửa (`correct_weak_point`), phần đã đạt không bị viết lại hay kiểm lại. Trang theo dõi hệ thống ghi luật nào đã từ chối.

Backend tắt giữa chừng thì lần xem được làm lại khi ứng viên mở trang `/coach`.

## Nhắc lịch luyện

`schedule_practice` ([`schedule.py`](../backend/src/interview_app/features/feedback/schedule.py)) tạo tệp `.ics` và link Google Calendar hoặc Outlook. Ứng dụng không truy cập lịch của ai và không lưu lịch hẹn.
