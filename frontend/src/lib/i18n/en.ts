/**
 * Every text of the candidate pages in English, keyed by the Vietnamese text in the code. A text that is missing here
 * is a type error where it is used. {0} is the first value; {0|day|days} picks the word that fits it.
 */
export const en = {
  // app/candidate/consent/page.tsx
  'Đang kiểm tra hệ thống…': 'Checking the system…',
  'Không thể kiểm tra trạng thái hệ thống. Vui lòng thử lại.':
    'Could not check the system status. Please try again.',
  'Hệ thống tạm thời chưa thể nhận hồ sơ và chuẩn bị phỏng vấn.':
    'The system cannot take documents or prepare interviews right now.',
  'Tính năng tải tài liệu tạm thời chưa sẵn sàng.':
    'Uploading documents is not available right now.',
  'Hệ thống tạm thời chưa thể chuẩn bị kịch bản phỏng vấn.':
    'The system cannot prepare the interview right now.',
  '{0} phút': '{0} minutes',
  'Không thể gửi tài liệu.': 'Could not send the documents.',
  'Không thể xác nhận tài liệu đã tải lên. Vui lòng thử lại.':
    'Could not confirm the uploaded documents. Please try again.',
  'Thêm CV và JD để cá nhân hóa phiên luyện.':
    'Add your CV and the job description to personalise the session.',
  'Không thể ghi nhận đồng ý.': 'Could not record your consent.',
  'Không thể tạo phiên.': 'Could not create the session.',
  'Có lỗi xảy ra.': 'Something went wrong.',
  'Đang ghi nhận đồng ý…': 'Recording your consent…',
  'Đang đọc tài liệu…': 'Reading the documents…',
  'Đang tạo phiên…': 'Creating the session…',
  'Hệ thống đã sẵn sàng.': 'The system is ready.',
  'Thử lại': 'Try again',
  'Tải CV và mô tả công việc': 'Upload your CV and the job description',
  'Đổi lựa chọn': 'Change choices',
  'Đổi lựa chọn sẽ bỏ tài liệu bạn đã chọn. Tiếp tục?':
    'Changing your choices removes the documents you picked. Continue?',
  'Dùng lại CV và mô tả công việc lần trước': 'Use the CV and job description from last time',
  'Từ buổi {0} ngày {1}. Không cần tải lại.':
    'From the {0} interview on {1}. No need to upload them again.',
  'Dùng lại và tiếp tục': 'Use them and continue',
  'Hoặc tải tài liệu khác:': 'Or upload other documents:',
  'Bạn chưa đăng nhập hoặc phiên đăng nhập đã hết hạn nên chưa tạo được phiên. Đăng nhập ở thẻ mới rồi quay lại đây bấm gửi, tài liệu bạn đã chọn vẫn còn.':
    'You are not signed in or your login has expired, so the session was not created. Sign in on a new tab, then come back here and send again. The documents you picked are still here.',
  'Đăng nhập ở thẻ mới': 'Sign in on a new tab',
  'Xem lại thông báo': 'Read the notice again',
  'Gửi tài liệu và tạo phiên': 'Send documents and create session',
  'Tài liệu chỉ được gửi đi khi bạn bấm nút này.':
    'Your documents are only sent when you press this button.',
  'Thêm CV và JD để tiếp tục.': 'Add your CV and the job description to continue.',
  // app/candidate/layout.tsx
  'Chuẩn bị phỏng vấn': 'Prepare the interview',
  // app/coach/layout.tsx
  'Luyện tập': 'Practice',
  // app/coach/page.tsx
  'Đã đến lúc phỏng vấn lại.': 'It is time for the next interview.',
  'Nên phỏng vấn lại vào khoảng {0}.': 'Your next interview should be around {0}.',
  'Không tải được lộ trình.': 'Could not load your plan.',
  'Lộ trình của bạn': 'Your plan',
  'Sau mỗi buổi phỏng vấn, huấn luyện viên AI chọn điểm yếu cần xử lý, giao bài luyện và hỏi lại ở buổi sau. Nếu chưa tiến bộ, bạn sẽ luyện theo cách khác.':
    'After every interview the AI coach picks the weak points to work on, gives you exercises and asks about them again next time. If you are not improving, you practise in a different way.',
  'Phỏng vấn lại': 'Interview again',
  'Huấn luyện viên đang xem lại buổi phỏng vấn mới nhất và soạn bài luyện…':
    'The coach is reviewing your latest interview and writing exercises…',
  'Đang tải lộ trình…': 'Loading your plan…',
  'Thường mất dưới hai phút. Bạn có thể rời trang này, việc soạn bài vẫn tiếp tục.':
    'This usually takes less than two minutes. You can leave this page; the work goes on.',
  'Chưa soạn được lộ trình từ buổi phỏng vấn mới nhất.':
    'The plan for your latest interview could not be written.',
  'Soạn lại': 'Write it again',
  'Chưa có lộ trình': 'No plan yet',
  'Hoàn thành một buổi phỏng vấn, huấn luyện viên sẽ dựa vào câu trả lời của bạn để lập lộ trình.':
    'Finish an interview and the coach will build a plan from your answers.',
  'Bắt đầu buổi đầu tiên': 'Start your first interview',
  'Không còn điểm yếu nào đang mở': 'No open weak points',
  'Thử một buổi phỏng vấn khó hơn hoặc một vị trí khác để tìm ra điều cần luyện tiếp.':
    'Try a harder interview or another role to find out what to practise next.',
  'Luyện sau': 'Later',
  'Đã xong': 'Done',
  // app/interview/resume/page.tsx
  'Lịch sử': 'History',
  'Đang chuẩn bị': 'Preparing',
  'Chưa bắt đầu': 'Not started',
  'Đang dở': 'In progress',
  'Đang chấm điểm': 'Being graded',
  'Hoàn thành': 'Finished',
  'Các buổi phỏng vấn': 'Your interviews',
  'Làm tiếp buổi đang dở hoặc xem lại kết quả các buổi trước.':
    'Continue an open interview or look at earlier results.',
  'Phỏng vấn mới': 'New interview',
  'Chưa tải được danh sách. Máy chủ có thể đang khởi động.':
    'The list could not be loaded. The server may be starting up.',
  'Chưa có buổi nào': 'No interviews yet',
  'Chọn vị trí, tải CV và mô tả công việc. Buổi đầu mất khoảng 30 phút.':
    'Pick a role, then upload your CV and the job description. The first interview takes about 30 minutes.',
  'Chưa có điểm': 'No score yet',
  'Điểm trung bình {0} trên 5': 'Average score {0} out of 5',
  '{0} · {1} · {2} phút · {3}': '{0} · {1} · {2} minutes · {3}',
  'Làm tiếp': 'Continue',
  'Xem kết quả': 'View result',
  // app/interview/[sessionId]/layout.tsx
  'Phỏng vấn': 'Interview',
  // app/interview/[sessionId]/page.tsx
  'Lượt {0}': 'Turn {0}',
  'Bây giờ': 'Now',
  'Kết quả': 'Result',
  'Bài lập trình': 'Coding',
  'Không thể tải kết quả.': 'Could not load the result.',
  'Đang chấm bài lập trình. Kết quả sẽ tự mở khi xong.':
    'Your coding tasks are being graded. The result opens when they are done.',
  'AI đang chấm phần phỏng vấn. Kết quả sẽ tự mở khi xong.':
    'The AI is grading the interview. The result opens when it is done.',
  'Liên kết tiếp tục phiên đã hết hạn (quá 24 giờ).': 'This link has expired (after 24 hours).',
  'Liên kết tiếp tục không hợp lệ hoặc không thuộc tài khoản của bạn.':
    'This link is not valid or does not belong to your account.',
  'Không thể tiếp tục phiên qua liên kết.': 'Could not continue the session from the link.',
  'Không thể tải phiên.': 'Could not load the session.',
  'Không thể xử lý phiên.': 'Could not process the session.',
  'Chưa chấm xong vì dịch vụ AI đang quá tải. Câu trả lời của bạn vẫn được lưu.':
    'Grading is not finished because the AI service is overloaded. Your answers are saved.',
  'Thử chấm lại': 'Try grading again',
  'Câu trả lời chứa nội dung không phù hợp với quy tắc phỏng vấn. Vui lòng nhập lại câu trả lời chuyên môn.':
    'Your answer contains something the interview rules do not allow. Please write a technical answer.',
  'Không thể gửi câu trả lời.': 'Could not send your answer.',
  'Không thể tạo liên kết tiếp tục.': 'Could not create the link.',
  'Thời gian lập trình còn lại': 'Coding time left',
  'Thời gian phỏng vấn còn lại': 'Interview time left',
  Còn: 'Time left',
  'Kết thúc phỏng vấn sớm?': 'End the interview early?',
  'Kết thúc và chấm điểm': 'End and grade',
  'Trả lời tiếp': 'Keep answering',
  'Bạn đang ở câu {0}/{1}. Các câu chưa trả lời sẽ không được chấm, và bạn không trả lời tiếp buổi này được nữa.':
    'You are at question {0} of {1}. Questions you have not answered will not be graded, and you cannot come back to this interview.',
  'Nếu chỉ cần nghỉ, hãy chọn Tạm dừng ở góc trên.':
    'If you only need a break, choose Pause at the top.',
  'Đang tạm dừng': 'Paused',
  'Đồng hồ đã dừng và câu trả lời của bạn đã được lưu. Bạn có thể rời đi rồi mở lại từ trang Lịch sử.':
    'The clock has stopped and your answers are saved. You can leave and reopen the interview from History.',
  'Đã sao chép liên kết tiếp tục (hiệu lực 24 giờ):': 'Link copied (valid for 24 hours):',
  'Liên kết tiếp tục phiên (hiệu lực 24 giờ):': 'Link to continue (valid for 24 hours):',
  'Liên kết tiếp tục phiên 24 giờ': 'Link to continue the session, valid for 24 hours',
  'Đang tiếp tục…': 'Continuing…',
  'Tiếp tục': 'Continue',
  'Rời đi, làm tiếp sau': 'Leave and continue later',
  'Đang tạo liên kết…': 'Creating the link…',
  'Lấy liên kết để làm tiếp trên máy khác': 'Get a link to continue on another device',
  'Tạm dừng và rời phòng phỏng vấn': 'Pause and leave the interview room',
  'Interview Agent, về trang chủ': 'Interview Agent, back to home',
  'Câu {0}/{1}': 'Question {0}/{1}',
  '· đã điều chỉnh theo câu trả lời': '· adjusted to your answers',
  'Tạm dừng': 'Pause',
  'Đang tải phiên phỏng vấn…': 'Loading the interview…',
  'Buổi phỏng vấn đã sẵn sàng': 'Your interview is ready',
  '{0} phút · {1} câu hỏi chính · {2}': '{0} minutes · {1} main {1|question|questions} · {2}',
  'Đồng hồ chạy khi bạn bấm bắt đầu. AI có thể thêm, bỏ hoặc đổi thứ tự câu hỏi tùy theo câu trả lời của bạn.':
    'The clock starts when you press start. The AI may add, drop or reorder questions depending on your answers.',
  'Hỏi nhiều hơn về phần bạn đang luyện:': 'More questions on what you are practising:',
  'AI đã đọc mã nguồn và có thể hỏi về code trong:':
    'The AI has read your source code and may ask about the code in:',
  'Câu hỏi phần này do AI tự soạn.': 'The AI wrote the questions for this part itself.',
  '{0} câu': '{0} {0|question|questions}',
  'Kịch bản chưa sẵn sàng.': 'The interview plan is not ready.',
  'Để sau': 'Later',
  'Đang bắt đầu…': 'Starting…',
  'Bắt đầu phỏng vấn': 'Start the interview',
  'Không gian phỏng vấn': 'Interview workspace',
  'Các phần của buổi phỏng vấn': 'Parts of the interview',
  'Bạn đã xong phần phỏng vấn.': 'You have finished the interview part.',
  'Kết thúc sớm': 'End early',
  // app/layout.tsx
  'Interview Agent | Luyện phỏng vấn kỹ thuật': 'Interview Agent | Technical interview practice',
  'Luyện phỏng vấn kỹ thuật dựa trên CV và mô tả công việc.':
    'Technical interview practice based on your CV and the job description.',
  // app/login/layout.tsx
  'Đăng nhập': 'Sign in',
  // app/login/page.tsx
  'Tài khoản chưa được xác thực email. Vui lòng nhập mã OTP 6 số hoặc gửi lại mã mới.':
    'This email is not verified yet. Enter the 6-digit code or ask for a new one.',
  'Đăng nhập thất bại.': 'Could not sign in.',
  'Không thể kết nối máy chủ. Vui lòng thử lại.': 'Could not reach the server. Please try again.',
  'Mật khẩu nhập lại chưa khớp.': 'The two passwords do not match.',
  'Đăng ký thất bại.': 'Could not create the account.',
  'Đã gửi mã xác thực 6 số đến email của bạn.': 'A 6-digit code has been sent to your email.',
  'Xác thực OTP thất bại.': 'The code could not be verified.',
  'Không thể gửi lại mã OTP.': 'Could not send the code again.',
  'Đã gửi lại mã OTP đến email của bạn.': 'A new code has been sent to your email.',
  'Không thể gửi yêu cầu đặt lại mật khẩu.': 'Could not request a password reset.',
  'Nếu email tồn tại trong hệ thống, mã OTP đặt lại mật khẩu đã được gửi.':
    'If this email has an account, a reset code has been sent to it.',
  'Đặt lại mật khẩu thất bại.': 'Could not reset the password.',
  'Đặt lại mật khẩu thành công. Bạn có thể đăng nhập bằng mật khẩu mới.':
    'Your password has been reset. You can sign in with the new one.',
  'Tạo tài khoản': 'Create an account',
  'Xác thực email': 'Verify your email',
  'Quên mật khẩu': 'Forgot password',
  'Ẩn mật khẩu': 'Hide password',
  'Hiện mật khẩu': 'Show password',
  'Đăng nhập để lưu kết quả luyện tập. Lựa chọn của bạn vẫn được giữ.':
    'Sign in to keep your practice results. Your choices are still saved.',
  'Chọn biểu mẫu tài khoản': 'Choose the account form',
  'Đăng ký': 'Sign up',
  'Mật khẩu': 'Password',
  'Ít nhất 8 ký tự': 'At least 8 characters',
  'Nhập mật khẩu': 'Enter your password',
  'Nhập lại mật khẩu': 'Repeat the password',
  'Quên mật khẩu?': 'Forgot your password?',
  'Nhập mã OTP 6 chữ số đã được gửi tới': 'Enter the 6-digit code sent to',
  'Mã OTP (6 chữ số)': 'Code (6 digits)',
  'Xác thực và đăng nhập': 'Verify and sign in',
  'Gửi lại mã sau {0}s': 'Send again in {0}s',
  'Gửi lại mã OTP': 'Send the code again',
  'Quay lại đăng nhập': 'Back to sign in',
  'Nhập email đã đăng ký. Chúng tôi sẽ gửi mã OTP 6 chữ số (hiệu lực 10 phút) để đặt lại mật khẩu.':
    'Enter your account email. We will send a 6-digit code, valid for 10 minutes, to reset your password.',
  'Gửi mã OTP': 'Send the code',
  'Nhập mã OTP đã gửi tới': 'Enter the code sent to',
  'và mật khẩu mới.': 'and a new password.',
  'Mật khẩu mới': 'New password',
  'Nhập lại mật khẩu mới': 'Repeat the new password',
  'Đặt lại mật khẩu': 'Reset password',
  // app/memory/layout.tsx
  'Tiến bộ': 'Progress',
  // app/memory/page.tsx
  'Tăng {0} điểm': '{0} points up',
  'Giảm {0} điểm': '{0} points down',
  'Chưa đổi': 'No change',
  'Không tải được tiến bộ của bạn.': 'Could not load your progress.',
  'Không lưu được thay đổi.': 'Could not save the changes.',
  'Đã lưu. Thông tin cá nhân trong ghi chú đã được tự động bỏ đi.':
    'Saved. Personal details in your note were removed automatically.',
  'Đã lưu thay đổi.': 'Changes saved.',
  'Không xoá được tiến bộ.': 'Could not delete your progress.',
  'Đã xoá tiến bộ. Buổi sau sẽ bắt đầu lại từ đầu.':
    'Progress deleted. The next interview starts from scratch.',
  'Không thể xoá tài khoản.': 'Could not delete the account.',
  'Tiến bộ của bạn': 'Your progress',
  'Điểm từng chủ đề qua các buổi phỏng vấn, và điều bạn muốn AI tập trung ở buổi sau.':
    'Your score per topic across interviews, and what you want the AI to focus on next time.',
  'Luyện điểm yếu': 'Practise weak points',
  'Đang tải tiến bộ của bạn…': 'Loading your progress…',
  'Bạn cần đăng nhập': 'You need to sign in',
  'Chưa có buổi phỏng vấn nào được chấm': 'No graded interview yet',
  'Đăng nhập để xem điểm và lộ trình của bạn.': 'Sign in to see your scores and your plan.',
  'Hoàn thành buổi đầu tiên, điểm từng chủ đề sẽ hiện ở đây.':
    'Finish your first interview and the score per topic appears here.',
  'Điểm trung bình buổi gần nhất': 'Average score of the latest interview',
  'Sau buổi thứ hai, bạn sẽ thấy mình tiến bộ bao nhiêu.':
    'After the second interview you will see how much you improved.',
  'so với buổi đầu': 'compared with the first interview',
  'Xem {0} buổi đã làm': '{0} {0|interview|interviews} done',
  'Cần luyện': 'Needs practice',
  'Buổi sau tập trung vào đâu': 'Focus of the next interview',
  'AI tự cập nhật sau mỗi buổi. Bạn có thể đổi theo ý mình.':
    'The AI updates this after every interview. You can change it.',
  'Vị trí mục tiêu': 'Target role',
  'Chọn vị trí…': 'Choose a role…',
  'Cấp độ': 'Level',
  'Chủ đề muốn được hỏi nhiều hơn': 'Topics you want more questions on',
  'Chọn vị trí để xem các chủ đề.': 'Choose a role to see its topics.',
  'AI sẽ tập trung vào gì': 'What the AI will focus on',
  'Lời nhắn của bạn cho buổi sau': 'Your message for the next interview',
  'Không bắt buộc. AI đọc lời nhắn này khi soạn câu hỏi.':
    'Optional. The AI reads it when it writes your questions.',
  'Ví dụ: hỏi thêm về index và transaction. Đừng ghi thông tin cá nhân.':
    'For example: ask more about indexes and transactions. Leave out personal details.',
  'Đang lưu…': 'Saving…',
  'Lưu thay đổi': 'Save changes',
  'Dữ liệu của bạn': 'Your data',
  ' Dữ liệu tự xoá vào {0}, và được gia hạn sau mỗi buổi.':
    ' The data is deleted on {0}; every interview extends this.',
  'Trang này lưu vị trí mục tiêu, điểm các buổi, chủ đề cần luyện, lộ trình luyện tập (có trích câu trả lời của bạn), các yêu cầu trích từ mô tả công việc và ngày phỏng vấn bạn đặt. Nó không lưu họ tên, số điện thoại hay nội dung CV.{0}':
    'This page stores your target role, interview scores, topics to practise, practice plan (with quotes from your answers), requirements quoted from job descriptions and the interview dates you set. It does not store your name, phone number or CV text.{0}',
  'Tự xoá nếu không luyện trong': 'Delete automatically after no practice for',
  '{0} ngày': '{0} days',
  Lưu: 'Save',
  'AI đã xử lý {0} token cho bạn, hôm nay {1}.':
    'The AI has processed {0} tokens for you, {1} today.',
  'Xoá tiến bộ': 'Delete progress',
  'Xoá điểm, chủ đề cần luyện và lộ trình. Các buổi phỏng vấn vẫn còn trong Lịch sử.':
    'Deletes scores, topics to practise and the plan. Your interviews stay in History.',
  'Đang xoá…': 'Deleting…',
  'Xoá toàn bộ tiến bộ?': 'Delete all progress?',
  'Xoá vĩnh viễn': 'Delete for good',
  'Giữ lại': 'Keep it',
  'Điểm qua các buổi, chủ đề cần luyện và cả lộ trình luyện tập sẽ mất. Không khôi phục được.':
    'Your scores over time, topics to practise and the whole practice plan will be lost. This cannot be undone.',
  'Xoá tài khoản': 'Delete account',
  'Xoá vĩnh viễn tài khoản cùng mọi buổi phỏng vấn, bài làm và tài liệu.':
    'Deletes the account with every interview, exercise and document for good.',
  'Không khôi phục được. Nhập mật khẩu hiện tại để xác nhận:':
    'This cannot be undone. Enter your current password to confirm:',
  Huỷ: 'Cancel',
  // app/not-found.tsx
  'Không tìm thấy trang này': 'Page not found',
  'Liên kết không tồn tại hoặc bạn không có quyền truy cập vào trang được yêu cầu.':
    'The link does not exist or you do not have access to the page.',
  'Quay về trang chủ': 'Back to home',
  // app/page.tsx
  'AI soạn câu hỏi theo đúng công việc bạn nhắm tới.':
    'The AI writes questions for the exact job you are aiming at.',
  'Xem trước các chủ đề': 'Preview the topics',
  'Biết sẽ được hỏi về gì, bao nhiêu câu, rồi mới bắt đầu.':
    'See what you will be asked about and how many questions there are before you start.',
  'Trả lời từng câu': 'Answer question by question',
  'Gõ hoặc nói. AI hỏi tiếp dựa trên câu trả lời của bạn.':
    'Type or speak. The AI follows up on what you say.',
  'Luyện đúng điểm yếu': 'Practise your weak points',
  'Xem điểm, câu trả lời mẫu và bài luyện. Buổi sau AI hỏi lại để kiểm tra.':
    'Get scores, model answers and exercises. Next time the AI checks again.',
  'Câu hỏi theo CV của bạn': 'Questions based on your CV',
  'Nhận xét có trích dẫn câu trả lời': 'Feedback that quotes your answers',
  'Bài luyện cho từng điểm yếu': 'Exercises for every weak point',
  'Ví dụ minh hoạ một lượt hỏi đáp': 'Example of a question and an answer',
  'Phòng phỏng vấn': 'Interview room',
  'Ví dụ minh hoạ': 'Example',
  'Một API đột nhiên chậm hẳn. Bạn kiểm tra gì đầu tiên?':
    'An API suddenly gets much slower. What do you check first?',
  'Em xem độ trễ theo từng chặng để biết nghẽn ở đâu.':
    'I look at the latency of each hop to find where it is stuck.',
  'Bắt đầu luyện phỏng vấn': 'Start practising',
  'Luyện tập cùng AI': 'Practise with AI',
  'Tự tin': 'Ace your',
  'phỏng vấn': 'technical',
  'kỹ thuật': 'interview',
  'Phỏng vấn thử với AI theo CV của bạn, biết mình sai ở đâu và luyện tới khi hết sai.':
    "Rehearse with an AI that has read your CV, find out where you go wrong, and practise until you don't.",
  'Cách hoạt động': 'How it works',
  'Cách luyện': 'How to practise',
  'Interview Agent · Luyện phỏng vấn kỹ thuật theo CV của bạn':
    'Interview Agent · Technical interview practice based on your CV',
  // components/AuthStatusNav.tsx
  'Ngân hàng câu hỏi': 'Question bank',
  'Câu hỏi': 'Questions',
  'Điều hướng chính': 'Main navigation',
  'Đăng xuất ({0})': 'Sign out ({0})',
  'Đăng xuất': 'Sign out',
  // components/candidate/AiInterviewNotice.tsx
  'Bạn sẽ được phỏng vấn bởi AI': 'You will be interviewed by an AI',
  'Đọc trước mỗi phiên · {0}': 'Read this before every session · {0}',
  'Không có người phỏng vấn thật. Mô hình AI đặt câu hỏi, hỏi tiếp theo câu trả lời của bạn và chấm điểm. Điểm số và nhận xét có thể sai, hãy xem đó là gợi ý để luyện tập.':
    'There is no human interviewer. An AI model asks questions, follows up on your answers and grades them. Scores and feedback can be wrong; treat them as hints for practice.',
  'Ghi lại': 'Recorded',
  'nội dung chữ và số liệu sử dụng, gắn với tài khoản email của bạn, {0}.':
    'text and usage data, linked to your email account; {0}.',
  'Dùng để': 'Used to',
  'soạn câu hỏi, phỏng vấn, chấm điểm, theo dõi tiến bộ và vận hành.':
    'write questions, run the interview, grade it, track progress and operate the service.',
  'Gửi tới': 'Sent to',
  'nhà cung cấp AI bên thứ ba.': 'third-party AI providers.',
  'Lưu bao lâu': 'Kept for',
  'tuỳ loại dữ liệu, phần lớn 90 ngày; một số chưa tự xoá.':
    'depends on the data, mostly 90 days; some of it is not deleted automatically.',
  'Điều khoản dữ liệu': 'Data terms',
  '1. Dữ liệu được ghi lại': '1. What is recorded',
  'Văn bản và số liệu:': 'Text and usage data:',
  '2. Dùng vào việc gì': '2. What it is used for',
  '3. Lưu bao lâu': '3. How long it is kept',
  'Đăng nhập rồi vào trang Tiến bộ, bạn xoá được hồ sơ tiến bộ, hoặc xoá tài khoản (cần mật khẩu). Xoá tài khoản sẽ xoá các phiên, bài lập trình, chữ trích từ tài liệu và dữ liệu trong cơ sở dữ liệu gắn với tài khoản; không xoá tệp nhật ký trên máy chủ, bản nháp trên thiết bị hay bản bên thứ ba đang giữ. Chưa xoá riêng được từng phiên hoặc tài liệu, và chưa rút riêng được đồng ý đã ghi.':
    'Once signed in, you can delete your progress or your whole account (password needed) on the Progress page. Deleting the account deletes interviews, coding tasks, text taken from your documents and all database records linked to the account. It does not delete log files on the server, drafts on your device or copies held by third parties. Single interviews or documents cannot be deleted separately yet, and recorded consent cannot be withdrawn separately.',
  '4. Ai xử lý và xem dữ liệu': '4. Who processes and sees the data',
  'Tài liệu đã gửi và đồng ý đã ghi ở lần này có thể vẫn được lưu, kể cả khi bạn từ chối.':
    'Documents already sent and consent already recorded this time may stay stored even if you decline.',
  'Nếu từ chối, không có dữ liệu nào của lần này được lưu. Dữ liệu từ trước vẫn giữ nguyên.':
    'If you decline, nothing from this visit is stored. Earlier data stays as it is.',
  'Từ chối': 'Decline',
  'Đồng ý và tiếp tục': 'Agree and continue',
  'Bạn đã từ chối': 'You declined',
  'Phiên phỏng vấn không được tạo. Tài liệu bạn đã gửi và đồng ý đã ghi trong lần này có thể vẫn được lưu; hiện chỉ xoá được bằng cách xoá tài khoản tại trang Tiến bộ.':
    'No interview was created. Documents you sent and consent recorded this time may still be stored; for now they can only be deleted by deleting your account on the Progress page.',
  'Phiên phỏng vấn không được tạo. Không có dữ liệu nào của lần này được gửi đi hay được lưu. Tài khoản và dữ liệu từ trước vẫn giữ nguyên.':
    'No interview was created. Nothing from this visit was sent or stored. Your account and earlier data stay as they are.',
  'Đọc lại thông báo': 'Read the notice again',
  'Về trang chủ': 'Back to home',
  // components/candidate/CandidateDocumentUpload.tsx
  'Chỉ nhận tệp PDF, DOCX hoặc TXT.': 'Only PDF, DOCX or TXT files are accepted.',
  'Tệp đang trống.': 'The file is empty.',
  'Tệp vượt quá 5 MB.': 'The file is larger than 5 MB.',
  'Đã chọn tệp {0}: {1}': '{0} file chosen: {1}',
  'đã gửi': 'sent',
  'chưa gửi đi': 'not sent yet',
  'Bỏ tệp {0}': 'Remove {0} file',
  'Thả tệp vào đây': 'Drop the file here',
  'Chọn tệp {0}': 'Choose {0} file',
  'Kéo thả hoặc bấm để chọn': 'Drag and drop, or click to choose',
  'PDF, DOCX, TXT · tối đa 5 MB': 'PDF, DOCX, TXT · up to 5 MB',
  'CV của bạn': 'Your CV',
  'Dùng để soạn câu hỏi và đối chiếu điều bạn kể khi phỏng vấn.':
    'Used to write questions and to check what you say in the interview.',
  'Mô tả công việc (JD)': 'Job description (JD)',
  'Cách thêm JD': 'How to add the JD',
  'Tải tệp': 'Upload file',
  'Nhập nội dung': 'Enter text',
  'Nội dung JD': 'JD text',
  'Dán mô tả công việc tại đây…': 'Paste the job description here…',
  // components/candidate/FlowSteps.tsx
  'Đồng ý': 'Consent',
  'Tài liệu': 'Documents',
  'Duyệt kịch bản': 'Plan',
  'Các bước của phiên': 'Steps of the session',
  '(đã xong)': '(done)',
  // components/coach/ExerciseCard.tsx
  'Chưa kiểm tra được bài làm.': 'Your work could not be checked.',
  'Viết mã': 'Write code',
  'Giải thích': 'Explanation',
  'Bài {0} · {1}': 'Exercise {0} · {1}',
  'Đã đạt': 'Passed',
  'khoảng {0} phút': 'about {0} minutes',
  'Xem phần kiểm tra sẽ chạy': 'Show the tests that will run',
  'Bài làm': 'Your work',
  'Viết bằng lời của bạn, vài câu là đủ.': 'In your own words; a few sentences are enough.',
  'Đang kiểm tra…': 'Checking…',
  'Chạy và kiểm tra': 'Run and check',
  'Kiểm tra': 'Check',
  'Còn {0} lượt': '{0} {0|try|tries} left',
  'Xem bài đã làm': 'Show what you submitted',
  'Chưa đạt': 'Not yet',
  'Phần kiểm tra không chạy tới cuối.': 'The tests did not run to the end.',
  'Xem lời giải mẫu': 'Show the model solution',
  // components/coach/FocusCard.tsx
  'Ôn lại nền tảng': 'Back to the basics',
  'Học từ ví dụ mẫu': 'Learn from a worked example',
  'So sánh hai khái niệm': 'Compare two ideas',
  'Tự tay viết và chạy thử': 'Write it and run it',
  'Xử lý tình huống': 'Handle a situation',
  'Giảng lại cho người khác': 'Explain it to someone else',
  'Đã khắc phục': 'Solved',
  'Có tiến bộ': 'Improved',
  'Chưa tiến bộ': 'Not improved yet',
  'Lỗi cũ quay lại': 'The old mistake is back',
  'Lúc phát hiện': 'When it was found',
  'Bạn nói: “{0}”': 'You said: “{0}”',
  'sau khi luyện theo cách “{0}”': 'after practising with “{0}”',
  'Câu hỏi lại: {0}': 'Asked again: {0}',
  'Đổi cách luyện': 'New way to practise',
  'Đọc trước': 'Read first',
  'Đã khép lại': 'Closed',
  // components/home/NextStep.tsx
  'Việc nên làm tiếp': 'What to do next',
  'Chào bạn trở lại': 'Welcome back',
  'Buổi phỏng vấn {0} đang dở': 'Your {0} interview is still open',
  'Bắt đầu ngày {0} · {1} phút. Câu trả lời của bạn đã được lưu.':
    'Started on {0} · {1} minutes. Your answers are saved.',
  'Luyện {0} điểm yếu từ buổi trước': 'Practise {0} weak {0|point|points} from last time',
  'Bạn đã xong {0}/{1} bài luyện. Buổi phỏng vấn sau sẽ hỏi lại đúng những điểm này.':
    'You have finished {0} of {1} exercises. The next interview will ask about exactly these points.',
  'Luyện tiếp': 'Keep practising',
  'Phỏng vấn lại để xem điểm yếu đã hết chưa':
    'Interview again to see whether the weak points are gone',
  'Bạn đã làm xong mọi bài luyện. Buổi mới sẽ mở đầu bằng câu hỏi về đúng những điểm đó. Chọn phiên luyện ở khung bên cạnh để bắt đầu.':
    'You have finished every exercise. The new interview opens with questions on exactly those points. Choose a session next to this to start.',
  'Buổi gần nhất · {0}': 'Latest interview · {0}',
  'Mọi yêu cầu của JD đã được chứng minh.': 'Every requirement of the job description is proven.',
  '{0} yêu cầu còn yếu, {1} chưa hỏi.':
    '{0} {0|requirement|requirements} still weak, {1} not asked yet.',
  'Xem bản đồ': 'See the map',
  'Mọi buổi phỏng vấn': 'All interviews',
  // components/home/StartForm.tsx
  'Tìm vai trò': 'Search roles',
  'Không tìm thấy vai trò nào': 'No role found',
  'Bắt đầu': 'Start',
  'Chọn phiên luyện': 'Choose a session',
  'Vai trò': 'Role',
  'Thời lượng': 'Duration',
  'Ngôn ngữ phỏng vấn': 'Interview language',
  'Tiếp theo: tải CV và mô tả công việc. Bạn xem trước chủ đề rồi mới bắt đầu.':
    'Next: upload your CV and the job description. You preview the topics before you start.',
  // components/interview/room/Question.tsx, Conversation.tsx
  'Máy này chưa có giọng đọc tiếng Việt nên câu hỏi không được đọc thành tiếng (đọc bằng giọng tiếng Anh sẽ sai). Bạn có thể cài giọng tiếng Việt trong cài đặt ngôn ngữ của hệ điều hành, hoặc dùng Microsoft Edge.':
    'This device has no Vietnamese voice, so questions are not read aloud (an English voice would mispronounce them). You can install a Vietnamese voice in your system language settings, or use Microsoft Edge.',
  'Xem trên GitHub ↗': 'Open on GitHub ↗',
  'Đoạn mã của câu hỏi': 'Code the question is about',
  'Chưa được cấp quyền dùng micro. Hãy cho phép micro trong cài đặt trình duyệt.':
    'Microphone access is not allowed. Allow the microphone in your browser settings.',
  'Không tìm thấy micro trên thiết bị này.': 'No microphone was found on this device.',
  'Trình duyệt chặn tự phát âm thanh. Hãy bấm "Nghe câu hỏi" để nghe.':
    'The browser blocked automatic audio. Press "Listen to the question" to hear it.',
  'Cuộc hội thoại': 'Conversation',
  'Người phỏng vấn AI': 'AI interviewer',
  'Đào sâu từ câu trả lời trước: “{0}”': 'Following up on your last answer: “{0}”',
  'Xem đoạn này trên GitHub ↗': 'Open this passage on GitHub ↗',
  'Nghe câu hỏi': 'Listen to the question',
  'Dừng đọc': 'Stop reading',
  Bạn: 'You',
  'trả lời bằng giọng nói': 'spoken answer',
  'Đang mở micro…': 'Opening the microphone…',
  'Câu trả lời': 'Your answer',
  'Nhập câu trả lời của bạn…': 'Type your answer…',
  'Enter để gửi · Shift + Enter để xuống dòng': 'Enter to send · Shift + Enter for a new line',
  'Gửi câu trả lời': 'Send answer',
  // components/interview/CodingPanel.tsx
  'Chính xác trên tất cả testcase': 'Correct on every test case',
  'Kết quả trả về không khớp đáp án mong đợi': 'The returned value does not match the expected one',
  'Lỗi cú pháp Python': 'Python syntax error',
  'Chương trình phát sinh lỗi khi thực thi': 'The program raised an error while running',
  'Vượt quá giới hạn thời gian thực thi': 'Time limit exceeded',
  'Vượt quá giới hạn bộ nhớ 48 MiB': '48 MiB memory limit exceeded',
  'Đầu ra vượt quá dung lượng cho phép': 'The output is too long',
  'Đầu vào testcase tùy chỉnh không hợp lệ': 'The custom test case input is not valid',
  'Lỗi nội bộ từ hệ thống chấm bài': 'Internal error of the grading system',
  Dễ: 'Easy',
  'Trung bình': 'Medium',
  Khó: 'Hard',
  'Hàng chấm đang bận. Vui lòng thử lại sau vài giây.':
    'The judge is busy. Please try again in a few seconds.',
  'Bài này đã được nộp chính thức.': 'This task has already been submitted.',
  'Câu trả lời đã được ghi nhận. Hãy tải lại trang để xem.':
    'Your answer is already recorded. Reload the page to see it.',
  'Không thể kết nối với dịch vụ chấm bài.': 'Could not reach the judge.',
  'Không thể tải bài tập.': 'Could not load the tasks.',
  'Đang kết nối lại với bộ chấm…': 'Reconnecting to the judge…',
  'Case {0}: tham số "{1}" không được để trống.': 'Case {0}: parameter "{1}" must not be empty.',
  'Case {0}: tham số "{1}" không đúng định dạng JSON (ví dụ mảng [1, 2], chuỗi "abc", số 5).':
    'Case {0}: parameter "{1}" is not valid JSON (for example an array [1, 2], a string "abc" or the number 5).',
  'Bạn chỉ được nộp bài này một lần. Nộp chính thức phiên bản mã hiện tại?':
    'You can submit this task only once. Submit the current code?',
  'Lỗi gửi bài.': 'Could not submit.',
  'Không gian lập trình LeetCode': 'Coding workspace',
  'Bài tập của phiên phỏng vấn': 'Tasks of this interview',
  'Đã giải': 'Solved',
  'Bài {0}': 'Task {0}',
  'Chạy thử trên các test công khai (Ctrl + Enter)': 'Run the public tests (Ctrl + Enter)',
  'Chạy thử': 'Run',
  'Nộp bài chấm toàn bộ 3 test công khai + 25 test ẩn (Ctrl + Shift + Enter)':
    'Submit against all 3 public and 25 hidden tests (Ctrl + Shift + Enter)',
  'Đã nộp chính thức': 'Submitted',
  'Nộp bài chính thức': 'Submit',
  'Đã nộp {0}/{1} bài': '{0}/{1} tasks submitted',
  'Xem kết quả tổng hợp': 'View overall result',
  'Đang chờ bộ chấm hoàn tất lượt nộp.': 'Waiting for the judge to finish your submissions.',
  'Bạn có thể gửi giải thích ngay tại bài đã nộp trước khi xem kết quả tổng hợp.':
    'You can explain a submitted task right here before viewing the overall result.',
  'Đã hết thời gian lập trình. {0}': 'Coding time is over. {0}',
  'Tải lại': 'Reload',
  'Đang tải bài tập…': 'Loading the tasks…',
  'Đề bài': 'Task',
  'Lịch sử nộp': 'Submissions',
  'Ví dụ công khai ({0})': 'Public examples ({0})',
  'Ví dụ {0}:': 'Example {0}:',
  'Giải thích:': 'Explanation:',
  'Ràng buộc (Constraints)': 'Constraints',
  'Gợi ý {0}': 'Hint {0}',
  'Chưa có lượt chạy thử hoặc nộp bài nào cho câu này.':
    'Nothing has been run or submitted for this task yet.',
  'Đang chấm…': 'Grading…',
  'Nộp bài': 'Submit',
  'Khôi phục khung code ban đầu': 'Restore the starting code',
  'Code mẫu': 'Starter code',
  'Ghi chú tự do': 'Free notes',
  'Trình soạn mã Python 3.12': 'Python 3.12 editor',
  'Đã tự động lưu trên trình duyệt': 'Saved automatically in your browser',
  'Lưu tạm trong phiên': 'Kept for this visit only',
  'Ctrl+Enter: Chạy thử · Ctrl+Shift+Enter: Nộp bài': 'Ctrl+Enter: Run · Ctrl+Shift+Enter: Submit',
  'Kết quả chấm': 'Test results',
  'Khôi phục 3 test mẫu': 'Restore the 3 example tests',
  'Xóa Case {0}': 'Delete case {0}',
  'Thêm testcase tùy chỉnh để chạy thử': 'Add your own test case',
  Thêm: 'Add',
  'Nhập testcase bằng JSON để chạy thử. Khi nộp bài, hệ thống chấm cả test công khai và test ẩn.':
    'Enter test cases as JSON to run them. A submission is graded on the public and hidden tests.',
  'Độ phức tạp & Tối ưu': 'Complexity & optimisation',
  'Đánh đổi Bộ nhớ & Thời gian': 'Space & time trade-offs',
  'Trường hợp biên & Tính đúng đắn': 'Edge cases & correctness',
  'Bất biến & Điều kiện dừng': 'Invariants & termination',
  'Đệ quy & Ngăn xếp gọi hàm': 'Recursion & call stack',
  'Mở rộng ràng buộc bài toán': 'Wider constraints',
  'Tính đúng đắn thuật toán': 'Correctness of the algorithm',
  'Cú pháp Python': 'Python syntax',
  'Giải thích thuyết phục': 'Convincing explanation',
  'Đúng một phần': 'Partly right',
  'Chưa khớp': 'Does not match',
  'Chưa đủ thông tin': 'Not enough information',
  'Trong câu trả lời của bạn:': 'In your answer:',
  'Gợi ý:': 'Hint:',
  'Đánh giá từ AI': 'AI assessment',
  'Phân tích lời giải': 'Review of the solution',
  'Câu giải thích chứa nội dung không phù hợp với quy tắc phỏng vấn. Vui lòng nhập lại.':
    'Your explanation contains something the interview rules do not allow. Please write it again.',
  'Chưa lưu được câu trả lời. Vui lòng thử lại.': 'Your answer was not saved. Please try again.',
  'Phỏng vấn nhanh về bài giải': 'Quick questions about your solution',
  'Đã trả lời giải thích': 'Explained',
  'Câu hỏi sau khi nộp bài': 'Question after submitting',
  'Mở câu hỏi': 'Open question',
  'Thu gọn': 'Collapse',
  'Trích đoạn bài nộp · Trọng tâm dòng {0}': 'From your submission · focus on line {0}',
  'Đoạn mã được hỏi': 'Code the question is about',
  'Câu hỏi từ AI Interviewer': 'Question from the AI interviewer',
  'Câu trả lời của bạn': 'Your answer',
  'Giải thích ngắn gọn, bám sát dòng code được đánh dấu (ví dụ: độ phức tạp thời gian/bộ nhớ, trường hợp biên, hoặc cách tối ưu)…':
    'Explain briefly and stay close to the marked line (for example time and space complexity, edge cases or a better way)…',
  'Mỗi bài chỉ gửi giải thích 1 lần · Nhấn': 'One explanation per task · Press',
  'để gửi nhanh.': 'to send quickly.',
  'AI đang đánh giá…': 'The AI is assessing…',
  'Làm bài tiếp theo: {0}': 'Next task: {0}',
  Nhấn: 'Press',
  'để kiểm tra trên các ví dụ công khai, hoặc': 'to check the public examples, or',
  'để chấm đầy đủ 28 testcase (3 công khai + 25 ẩn).':
    'to grade all 28 test cases (3 public + 25 hidden).',
  'Đang chấm bài trên 3 test công khai và 25 test ẩn…': 'Grading on 3 public and 25 hidden tests…',
  'Đang chạy thử mã Python trong sandbox WebAssembly…':
    'Running your Python code in the WebAssembly sandbox…',
  'Bộ chấm gặp sự cố. Lượt này được loại khỏi điểm lập trình.':
    'The judge had a problem. This attempt does not count towards your coding score.',
  'Hãy chạy thử để xem lỗi trên test công khai.': 'Run the code to see which public test fails.',
  ' ({0} công khai + {1} ẩn)': ' ({0} public + {1} hidden)',
  '{0} / {1} testcase đạt{2}': '{0} / {1} test cases passed{2}',
  'Lời giải của bạn đã vượt qua toàn bộ 3 testcase công khai và 25 testcase ẩn (bao gồm các trường hợp biên và hiệu năng).':
    'Your solution passed all 3 public and 25 hidden test cases, including edge cases and performance.',
  'Testcase lỗi đầu tiên · Test #{0} / {1}': 'First failing test case · Test #{0} / {1}',
  'Test công khai': 'Public test',
  'Bạn có thể thêm trường hợp biên vào bộ test chạy thử để kiểm tra lời giải.':
    'You can add edge cases to your own tests to check the solution.',
  '{0}/{1} test đạt': '{0}/{1} tests passed',
  'Chi tiết lỗi ({0})': 'Error details ({0})',
  // components/interview/EndPanels.tsx
  'Chưa chấm xong': 'Grading is not finished',
  'AI đang chấm câu trả lời của bạn': 'The AI is grading your answers',
  'Thường mất dưới một phút: AI kiểm chứng các ý kỹ thuật, nhiều giám khảo chấm độc lập rồi viết nhận xét. Kết quả sẽ tự hiện ở đây.':
    'This usually takes less than a minute: the AI verifies technical statements, several judges grade independently and then write feedback. The result appears here by itself.',
  'Trong lúc chờ, bạn có thể': 'While you wait, you can',
  'làm thêm bài lập trình': 'do the coding tasks',
  'Bài lập trình (không bắt buộc)': 'Coding tasks (optional)',
  'Viết Python và chạy thử ngay trên trang, nộp bài rồi giải thích vài dòng mã của bạn. Điểm phỏng vấn không phụ thuộc phần này.':
    'Write Python and run it right on the page, submit it and explain a few lines of your code. Your interview score does not depend on this part.',
  'Bạn có': 'You have',
  'Đồng hồ chỉ chạy khi bạn bấm “Bắt đầu làm bài”.':
    'The clock only starts when you press “Start the tasks”.',
  'Bỏ qua, xem kết quả': 'Skip and view the result',
  'Đang mở…': 'Opening…',
  'Bắt đầu làm bài': 'Start the tasks',
  // components/interview/FactChecks.tsx
  'Mã nguồn của bạn': 'Your source code',
  'Kết quả chạy thử': 'Output of a test run',
  'Đã kiểm chứng': 'Verified',
  Đúng: 'Correct',
  'Chưa đúng': 'Not correct',
  'Mở nguồn ↗': 'Open source ↗',
  // components/interview/GradingCouncilPanel.tsx
  'Kỹ thuật': 'Technical',
  'Hành vi': 'Behavioural',
  'Phản biện': 'Critic',
  'hợp lệ': 'valid',
  'output sai, đã loại': 'invalid output, left out',
  'không khả dụng': 'unavailable',
  'vẫn lệch ≥ 2 điểm sau vòng giải trình':
    'still 2 or more points apart after the justification round',
  'lệch ≥ 2 điểm': '2 or more points apart',
  'không đủ grader hợp lệ': 'not enough valid graders',
  'grader đánh giá khác nhau về việc đủ bằng chứng':
    'graders disagree on whether there is enough evidence',
  'Hội đồng chấm điểm': 'Grading panel',
  'Các grader chấm độc lập, không thấy điểm của nhau. Hai người chấm trước; người thứ ba chỉ chấm năng lực mà hai người cho điểm khác nhau. Năng lực lệch từ {0} điểm được mở một vòng giải trình; nếu vẫn lệch thì gắn cờ cần người xem xét. Điểm cuối là trung vị của các grader hợp lệ.':
    "The graders work independently and do not see each other's scores. Two grade first; the third only grades topics on which the two differ. A topic {0} or more points apart gets a round of justification; if they still differ, it is flagged for human review. The final score is the median of the valid graders.",
  ' · sửa {0} lần': ' · {0} {0|correction|corrections}',
  '{0} năng lực cần người xem xét vì các grader vẫn lệch nhiều.':
    '{0} {0|topic needs|topics need} human review because the graders still differ a lot.',
  'Điểm của từng grader theo năng lực': 'Scores of each grader per topic',
  'Năng lực': 'Topic',
  Lệch: 'Spread',
  Cuối: 'Final',
  'Cần người xem xét': 'Needs human review',
  'không cần': 'not needed',
  loại: 'left out',
  'Đã sửa sau giải trình': 'Changed after justification',
  'thiếu bằng chứng': 'not enough evidence',
  'giữ điểm': 'kept the score',
  'từ {0}': 'from {0}',
  '· lý do từng grader': "· each grader's reasons",
  'Lý do gắn cờ:': 'Why it was flagged:',
  'Độ tự tin {0}%': 'Confidence {0}%',
  'Lỗi kiến thức phát hiện': 'Mistakes found',
  'Ý đã nêu': 'Points you made',
  'Ý còn thiếu': 'Missing points',
  'Giải trình:': 'Justification:',
  'Trích từ câu trả lời bằng giọng nói (chép tự động)':
    'Quoted from a spoken answer (transcribed automatically)',
  'giọng nói': 'spoken',
  '{0} · {1}{2} · {3} lượt gọi model · {4} token vào · {5} token ra · {6} giây. Đây là phản hồi luyện tập, không phải quyết định tuyển dụng.':
    '{0} · {1}{2} · {3} model calls · {4} tokens in · {5} tokens out · {6} seconds. This is practice feedback, not a hiring decision.',
  // components/interview/InterviewReport.tsx
  'Thiếu hoặc sai cơ bản': 'Missing or basically wrong',
  'Yếu: thiếu nhiều ý hoặc có lỗi lớn': 'Weak: many points missing or a major mistake',
  'Cơ bản đúng nhưng chưa đủ ý hoặc giải thích còn ít':
    'Basically right, but points are missing or the explanation is thin',
  'Đúng, gần đủ ý, lập luận rõ': 'Right, nearly complete and clearly reasoned',
  'Chính xác, đủ ý cho cấp mục tiêu và giải thích tốt':
    'Accurate, complete for the target level and well explained',
  'Một số nhận xét chưa có đủ dẫn chứng để hiển thị.':
    'Some feedback did not have enough evidence to be shown.',
  'Điểm chỉ tính các câu có dẫn chứng đã được xác minh.':
    'The score only counts questions with verified evidence.',
  'Phần chấm điểm đang được xử lý.': 'Grading is in progress.',
  'Một số điểm chưa chắc chắn vì các giám khảo AI chấm lệch nhau.':
    'Some scores are uncertain because the AI judges disagreed.',
  'Chưa tạo được phản hồi chi tiết và kế hoạch cải thiện.':
    'Detailed feedback and the improvement plan could not be written.',
  'Chưa lưu được kết quả vào tiến bộ của bạn.': 'The result could not be saved to your progress.',
  'Chính xác': 'Accuracy',
  'Đủ ý': 'Completeness',
  'Chưa thể đánh giá câu trả lời này.': 'This answer could not be assessed.',
  'Chưa đủ dữ liệu: bạn đã bỏ qua câu hỏi.': 'Not enough data: you skipped the question.',
  'Chưa đủ dữ liệu: không có câu trả lời được lưu.': 'Not enough data: no answer was saved.',
  'Làm tốt': 'Done well',
  'Còn thiếu': 'Missing',
  'Trích từ câu trả lời': 'From your answer',
  'Câu trả lời mẫu (khung STAR)': 'Model answer (STAR)',
  'Câu trả lời mẫu': 'Model answer',
  'Bối cảnh': 'Situation',
  'Nhiệm vụ': 'Task',
  'Hành động': 'Action',
  'Chưa thể chấm': 'Could not be graded',
  'Chưa đủ dữ liệu để chấm': 'Not enough data to grade',
  'Điểm chưa chắc chắn': 'Uncertain score',
  'Các giám khảo AI chấm lệch nhau khá nhiều, hãy xem điểm này là tham khảo.':
    'The AI judges disagreed quite a bit, so treat this score as a rough guide.',
  'Điểm làm tốt': 'What went well',
  'Cần cải thiện': 'To improve',
  'Dẫn chứng khác': 'Other evidence',
  'Câu hỏi ({0})': 'Questions ({0})',
  'Báo cáo phiên': 'Session report',
  'Kết quả phỏng vấn': 'Interview result',
  'AI gặp lỗi khi chấm': 'The AI failed to grade',
  'Câu trả lời của bạn vẫn được lưu. Hãy chấm lại, thường mất dưới một phút.':
    'Your answers are saved. Grade again; it usually takes less than a minute.',
  'Bài lập trình: đạt {0}/{1} test': 'Coding tasks: {0}/{1} tests passed',
  'Chấm lại': 'Grade again',
  'Làm tốt nhất: {0}': 'Best at: {0}',
  'Nên sửa trước: {0}': 'Fix first: {0}',
  '{0} chủ đề chưa chấm được vì bạn chưa trả lời.':
    '{0} {0|topic was|topics were} not graded because you did not answer.',
  'Từng chủ đề': 'Topic by topic',
  'Bấm vào một chủ đề để xem nhận xét, trích câu trả lời của bạn và câu trả lời mẫu.':
    'Open a topic to see feedback, quotes from your answers and model answers.',
  'Nên làm gì tiếp': 'What to do next',
  'Hỏi thêm:': 'Follow-up:',
  'Lần trả lời lại {0}': 'Answer again {0}',
  'Bạn đã trả lời lại câu này {0} lần.': 'You answered this question again {0} {0|time|times}.',
  'Trả lời lại câu này': 'Answer this question again',
  'Lần này chỉ để luyện: điểm của buổi phỏng vấn giữ nguyên. Còn {0} lượt.':
    'This is practice only: the interview keeps its score. {0} {0|try|tries} left.',
  'Câu trả lời mới': 'New answer',
  'Gõ hoặc bấm Ghi âm để nói.': 'Type, or press Record to speak.',
  'Gõ câu trả lời mới.': 'Type your new answer.',
  'Không mở được micro. Bạn gõ câu trả lời nhé.':
    'The microphone could not be opened. Please type your answer.',
  'Chưa chép được giọng nói. Bạn thử lại hoặc gõ nhé.':
    'Your speech could not be written down. Try again or type it.',
  'Dừng ghi âm': 'Stop recording',
  'Ghi âm': 'Record',
  'AI đang chấm…': 'The AI is grading…',
  'Chấm câu trả lời này': 'Grade this answer',
  'đã trả lời lại {0} lần': 'answered again {0} {0|time|times}',
  'Bạn chưa trả lời câu này.': 'You did not answer this question.',
  'Từng câu hỏi': 'Question by question',
  'Xem lại câu trả lời, phần còn thiếu và câu trả lời mẫu, rồi thử trả lời lại.':
    'Read your answer, what was missing and a sample answer, then try it again.',
  'Điểm và nhận xét chung cho từng chủ đề.': 'Score and feedback per topic.',
  'Bạn đã trả lời lại câu này 3 lần. Hãy luyện thêm rồi làm một buổi phỏng vấn mới.':
    'You answered this question again 3 times. Practise a little more, then start a new interview.',
  'Câu trả lời có lời chỉ dẫn cho AI nên không được chấm. Hãy trả lời câu hỏi.':
    'The answer contains instructions for the AI, so it was not graded. Please answer the question.',
  'AI chưa chấm được câu trả lời này. Hãy thử lại sau ít phút.':
    'The AI could not grade this answer yet. Please try again in a few minutes.',
  '{0} lần hỏi lại trước đó': '{0} {0|earlier check|earlier checks}',
  'Mở bài luyện tập': 'Open your exercises',
  'Việc cụ thể cho từng chủ đề': 'Concrete steps per topic',
  '{0} thay đổi so với kịch bản ban đầu': '{0} {0|change|changes} to the original plan',
  'Buổi sau tập trung vào:': 'Focus of the next interview:',
  'Luyện tập: {0}': 'Practise: {0}',
  'Trọng tâm phiên sau: {0}': 'Focus of the next session: {0}',
  'Chưa có kết quả. Phần này không bắt buộc và không ảnh hưởng điểm phỏng vấn.':
    'No result yet. This part is optional and does not change your interview score.',
  'Mở bài lập trình': 'Open the coding tasks',
  'Phần lập trình': 'Coding part',
  'Không có bài lập trình trong phiên này.': 'This session has no coding tasks.',
  'Lỗi hệ thống · Miễn tính điểm': 'System error · not counted',
  'Chưa nộp · ': 'Not submitted · ',
  '{0}/{1} testcase đạt': '{0}/{1} test cases passed',
  'Xem giải thích và nhận xét': 'Show explanation and feedback',
  'Dòng {0} · {1}': 'Line {0} · {1}',
  'Nhận xét phần giải thích': 'Feedback on your explanation',
  'Chưa gửi phần giải thích.': 'No explanation was sent.',
  'AI đã chấm thế nào': 'How the AI graded',
  'Điểm của từng giám khảo AI, chỗ họ chấm lệch nhau và cách chốt điểm':
    'Scores of each AI judge, where they disagreed and how the final score was set',
  // components/interview/PlanChanges.tsx
  'Thêm câu hỏi': 'Question added',
  'Bỏ câu hỏi': 'Question dropped',
  'Hỏi sớm hơn': 'Asked earlier',
  'AI đã điều chỉnh buổi phỏng vấn theo câu trả lời của bạn':
    'The AI adjusted the interview to your answers',
  // components/interview/PreparingPanel.tsx
  'Chọn một dự án trong CV mà bạn hiểu rõ. Bạn đã chịu trách nhiệm phần nào và kết quả cụ thể là gì?':
    'Pick a project from your CV that you know well. What were you responsible for, and what was the concrete result?',
  'Nghĩ về một quyết định kỹ thuật khó. Bạn đã cân nhắc những phương án nào trước khi chọn?':
    'Think of a hard technical decision. Which options did you weigh before choosing?',
  'Nhớ lại một lỗi bạn từng xử lý. Dấu hiệu nào đã giúp bạn tìm ra nguyên nhân?':
    'Remember a bug you solved. Which sign led you to the cause?',
  'Chưa soạn được câu hỏi': 'The questions could not be written',
  'AI đang soạn câu hỏi cho riêng bạn': 'The AI is writing questions just for you',
  'CV và mô tả công việc vẫn còn, bạn chỉ cần thử lại.':
    'Your CV and job description are still here; just try again.',
  'AI đọc CV, mô tả công việc và mã nguồn GitHub (nếu CV có liên kết), rồi chọn chủ đề cần hỏi. Bạn được xem các chủ đề trước khi bắt đầu.':
    'The AI reads your CV, the job description and your GitHub code (if the CV links to it), then picks the topics. You can review them before you start.',
  'Thường mất 15–60 giây · đã chờ {0} giây': 'Usually 15–60 seconds · waited {0} seconds',
  'Lâu hơn thường lệ, AI vẫn đang làm · đã chờ {0} giây':
    'Longer than usual, the AI is still working · waited {0} seconds',
  'Khởi động trong lúc chờ': 'Warm up while you wait',
  'Gợi ý khác': 'Another one',
  // components/interview/SandboxDraftPanel.tsx
  'Sandbox soạn mã': 'Code sandbox',
  'Bản nháp mã': 'Code draft',
  'Ngôn ngữ': 'Language',
  'Đây là nơi soạn mã tham khảo. Sandbox chưa chạy mã và nội dung ở đây chưa được gửi cho AI. Nếu muốn AI xem lời giải, hãy gửi mã qua tab Chat.':
    'This is a place for draft code. The sandbox does not run it and nothing here is sent to the AI. To let the AI see your solution, send the code in the chat.',
  'Nhập bản nháp mã': 'Write draft code',
  'Viết mã của bạn tại đây…': 'Write your code here…',
  'Bản nháp được lưu trên trình duyệt này.': 'The draft is saved in this browser.',
  'Bản nháp chỉ giữ trong trang hiện tại.': 'The draft is only kept on this page.',
  // components/interview/TraceDisclosure.tsx
  'Các bước đã thực hiện': 'Steps taken',
  'Lần xử lý {0}': 'Attempt {0}',
  'Đang xử lý…': 'Processing…',
  'Đang chờ agent trả lời…': 'Waiting for the agent…',
  'Lượt xử lý gặp lỗi': 'This turn failed',
  'AI đã làm gì': 'What the AI did',
  '{0} · {1} bước{2}': '{0} · {1} {1|step|steps}{2}',
  // components/memory/PracticeSchedulerCard.tsx
  'Luyện phỏng vấn: {0}': 'Interview practice: {0}',
  'Luyện tập phỏng vấn': 'Interview practice',
  'Không thể tạo lịch nhắc luyện tập.': 'Could not create the reminder.',
  '1 buổi duy nhất': 'One session',
  'Lặp hàng ngày · {0} buổi': 'Daily · {0} sessions',
  'Lặp hàng tuần · {0} buổi': 'Weekly · {0} sessions',
  'Đặt lịch nhắc luyện tập': 'Schedule practice',
  'Thêm buổi luyện vào Google Calendar, Outlook hoặc lịch trên máy.':
    'Add a practice session to Google Calendar, Outlook or your own calendar.',
  'Đặt lịch': 'Schedule',
  'Tiêu đề lịch nhắc': 'Title of the reminder',
  'Bắt đầu lúc': 'Starts at',
  'Chu kỳ lặp': 'Repeat',
  'Không lặp (1 buổi)': 'Does not repeat (one session)',
  'Hàng ngày': 'Daily',
  'Hàng tuần': 'Weekly',
  'Số buổi lặp (2–12)': 'Number of sessions (2–12)',
  'Nhắc trước': 'Remind me',
  'Không nhắc trước': 'No reminder',
  '15 phút trước': '15 minutes before',
  '30 phút trước': '30 minutes before',
  '60 phút trước': '60 minutes before',
  'Chủ đề cần ôn': 'Topics to review',
  'Chưa chọn chủ đề nào.': 'No topic chosen yet.',
  'Bỏ chủ đề {0}': 'Remove topic {0}',
  'Thêm chủ đề, ví dụ: SQL và index': 'Add a topic, for example: SQL and indexes',
  'Thêm chủ đề cần ôn': 'Add a topic to review',
  'Nội dung ôn tập': 'What to review',
  'Ghi chú nội dung cần ôn (đừng nhập email hay số điện thoại)…':
    'Notes on what to review (leave out email addresses and phone numbers)…',
  'Xem trước lịch nhắc': 'Preview of the reminder',
  'Sự kiện:': 'Event:',
  'Thời gian:': 'Time:',
  '{0} · {1} phút · {2}': '{0} · {1} minutes · {2}',
  'Chủ đề:': 'Topics:',
  'Ghi chú:': 'Notes:',
  'Đang tạo lịch…': 'Creating the reminder…',
  'Tạo lịch nhắc': 'Create reminder',
  'Đã tạo lịch nhắc luyện tập hợp lệ': 'Reminder created',
  'Hệ thống đã tự động che thông tin nhạy cảm trước khi xuất lịch ({0}).':
    'Sensitive details were masked automatically before the export ({0}).',
  'Tải file {0}': 'Download {0}',
  'Thêm vào Google Calendar': 'Add to Google Calendar',
  'Thêm vào Outlook Web': 'Add to Outlook on the web',
  'Lưu ý: Liên kết Outlook Web chỉ tạo sẵn buổi đầu tiên; hãy tải file':
    'Note: the Outlook link only creates the first session; download the file',
  'nếu muốn nhập trọn chuỗi {0} buổi lặp vào Outlook.':
    'if you want to import all {0} sessions into Outlook.',
  // components/memory/ReadinessMap.tsx, lib/readiness.ts
  'Bạn đã sẵn sàng cho JD tới đâu': 'How ready you are for each job description',
  'Mỗi yêu cầu trong mô tả công việc: đã chứng minh (từ 4 điểm), còn yếu, hay chưa được hỏi. Các dòng cùng một chủ đề có chung một điểm.':
    'Each requirement of the job description: proven (4 points or more), still weak, or not asked yet. Lines of the same topic share one score.',
  'Ứng dụng chưa có chủ đề cho yêu cầu này, bạn cần tự ôn.':
    'The app has no topic for this requirement yet; study it on your own.',
  'Kiến thức theo mô tả công việc': 'Knowledge the job description asks for',
  'Vận dụng và xử lý tình huống': 'Applying it to real situations',
  'Đã chứng minh': 'Proven',
  'Còn yếu': 'Still weak',
  'Chưa hỏi': 'Not asked yet',
  '{0}/{1} yêu cầu đã chứng minh': '{0} of {1} {1|requirement|requirements} proven',
  '{0} đã chứng minh · {1} còn yếu · {2} chưa hỏi. Luyện lần cuối ngày {3}.':
    '{0} proven · {1} still weak · {2} not asked yet. Last practised on {3}.',
  'Ngày phỏng vấn thật': 'Date of the real interview',
  'Lưu ngày': 'Save date',
  'Không lưu được ngày phỏng vấn.': 'Could not save the interview date.',
  'Còn {0} ngày tới buổi phỏng vấn': '{0} {0|day|days} until the interview',
  'Phỏng vấn hôm nay': 'The interview is today',
  'Ngày phỏng vấn đã qua': 'The interview date has passed',
  // components/memory/ProgressChart.tsx
  'Biểu đồ điểm, cuộn ngang được': 'Score chart, scrolls sideways',
  'Điểm từng chủ đề qua các buổi phỏng vấn': 'Score per topic across interviews',
  'Buổi {0}': 'Interview {0}',
  // components/SiteHeader.tsx
  'Trang chủ': 'Home',
  'Interview Agent, trang chủ': 'Interview Agent, home',
  // components/ThemeToggle.tsx
  'Chuyển sang giao diện sáng': 'Switch to light theme',
  'Chuyển sang giao diện tối': 'Switch to dark theme',
  'Giao diện sáng': 'Light theme',
  'Giao diện tối': 'Dark theme',
  Sáng: 'Light',
  Tối: 'Dark',
  // lib/data-notice.ts
  'Tài khoản: email, mật khẩu (chỉ lưu dạng băm), trạng thái xác minh, số lần đăng nhập sai, thời điểm khoá tạm và mã OTP gửi qua email (dạng băm)':
    'Account: email, password (stored only as a hash), verification status, failed sign-ins, time of a temporary lock and the codes sent by email (hashed)',
  'Thời điểm bạn đồng ý gần nhất và việc bạn có cho phép trả lời bằng giọng nói':
    'When you last gave consent and whether you allowed spoken answers',
  'Nội dung chữ trong CV và mô tả công việc (JD)':
    'The text of your CV and the job description (JD)',
  'README và các đoạn mã được chọn để hỏi, từ kho GitHub công khai có liên kết trong CV':
    'READMEs and code passages chosen for questions, from public GitHub repositories linked in your CV',
  'Phân tích CV theo JD (năng lực có dẫn chứng, điểm còn thiếu hoặc cần làm rõ) và kịch bản câu hỏi':
    'Analysis of your CV against the JD (competencies with evidence, gaps and points to clarify) and the question plan',
  'Câu hỏi, câu trả lời (kèm việc câu trả lời được gõ hay nói, không lưu âm thanh) và thiết lập phiên (vai trò, cấp độ, thời lượng)':
    'Questions, answers (and whether each was typed or spoken; no audio is stored) and session settings (role, level, duration)',
  'Bài lập trình: mã bạn chạy thử hoặc nộp, phần giải thích và kết quả chạy, gồm đầu vào testcase (kể cả tự thêm) và đầu ra; mã chạy thử bị xoá sau khi chạy xong':
    'Coding tasks: code you ran or submitted, your explanations and the results, including test inputs (also your own) and outputs; code you only ran is deleted afterwards',
  'Điểm, nhận xét và hồ sơ tiến bộ qua các phiên': 'Scores, feedback and progress across sessions',
  'Lộ trình luyện tập: điểm yếu kèm trích đoạn câu trả lời của bạn, bài luyện, bài bạn làm và kết quả kiểm tra':
    'Practice plan: weak points with quotes from your answers, exercises, your work and the results of the checks',
  'Kết quả đối chiếu điều bạn kể về kinh nghiệm với CV, JD (khớp, mâu thuẫn hoặc chưa đủ căn cứ), kèm đoạn trích':
    'Results of comparing what you said about your experience with the CV and JD (matching, contradicting or not enough evidence), with quotes',
  'Đánh dấu tự động về câu trả lời, ví dụ bỏ qua, không biết hoặc nội dung bất thường':
    'Automatic labels on answers, such as skipped, "don\'t know" or unusual content',
  'Khi câu trả lời bị chặn ngay trên trình duyệt: một mã ngẫu nhiên và thời điểm, không kèm nội dung':
    'When an answer is blocked in the browser: a random ID and the time, without the content',
  'Số liệu sử dụng: lượt gọi mô hình AI, số token, thời gian xử lý và lỗi':
    'Usage data: AI model calls, tokens, processing time and errors',
  'Tiến trình xử lý từng lượt trả lời: tên các bước, trạng thái, thời gian và mã lỗi, gắn với mã tài khoản, không kèm nội dung':
    'The processing steps of each answer: step names, status, duration and error codes, linked to the account ID, without content',
  'Nhật ký kỹ thuật, có chứa mã tài khoản, câu hỏi, câu trả lời và có thể cả trích đoạn CV, JD':
    'Technical logs with account IDs, questions, answers and possibly passages from the CV and JD',
  'Quản lý tài khoản': 'Manage accounts',
  'Đăng nhập, xác minh email, đặt lại mật khẩu, khoá tạm khi nhập sai nhiều lần và gắn dữ liệu với bạn.':
    'Signing in, verifying email, resetting passwords, temporary locks after many failed attempts and linking data to you.',
  'Soạn câu hỏi': 'Write questions',
  'Dựa trên CV, JD, README và mã nguồn GitHub, vai trò, cấp độ bạn chọn và năng lực cần cải thiện từ phiên trước.':
    'Based on your CV, JD, GitHub READMEs and code, the role and level you chose and what to improve from earlier sessions.',
  'AI đặt câu hỏi và hỏi tiếp theo câu trả lời của bạn.':
    'The AI asks questions and follows up on your answers.',
  'Đối chiếu với CV, JD': 'Compare with the CV and JD',
  'AI so điều bạn kể về vai trò, quy mô, kinh nghiệm với CV, JD. Chỗ mâu thuẫn có thể được hỏi lại và kết quả được đưa cho bộ chấm.':
    'The AI compares what you say about roles, scale and experience with the CV and JD. Contradictions may be asked about, and the result is passed to the graders.',
  'Chấm và nhận xét': 'Grade and give feedback',
  'Cho điểm, chỉ ra điểm mạnh, điểm yếu và gợi ý luyện tập.':
    'Scores, strengths, weak points and practice suggestions.',
  'Theo dõi tiến bộ': 'Track progress',
  'Giữ điểm và năng lực cần cải thiện theo tài khoản, dùng lại cho phiên sau trên mọi thiết bị bạn đăng nhập.':
    'Keeps scores and competencies to improve per account and uses them in later sessions on every device you sign in on.',
  'Huấn luyện': 'Coaching',
  'AI đọc câu trả lời và điểm của các phiên để lập lộ trình, ra bài luyện, kiểm tra bài làm và chọn câu hỏi lại ở phiên sau.':
    'The AI reads answers and scores of your sessions to build a plan, write exercises, check your work and choose what to ask again.',
  'Chặn lạm dụng': 'Prevent abuse',
  'Chặn nội dung cố điều khiển AI hoặc bộ chấm và đếm số lần chặn.':
    'Blocks content that tries to control the AI or the graders and counts how often this happens.',
  'Vận hành và sửa lỗi': 'Operate and fix',
  'Nhật ký và số liệu sử dụng dùng để theo dõi hệ thống, tìm lỗi, hiện thống kê token và các bước xử lý từng lượt cho bạn.':
    'Logs and usage data are used to monitor the system, find errors and show you token counts and processing steps.',
  'Tệp CV, JD bạn tải lên': 'CV and JD files you upload',
  'Xoá ngay': 'Deleted at once',
  'sau khi đã đọc xong nội dung': 'after their text has been read',
  'Chữ trích từ CV, JD và README GitHub': 'Text taken from the CV, JD and GitHub READMEs',
  '90 ngày': '90 days',
  'xoá cùng buổi phỏng vấn dùng chúng, hoặc sớm hơn khi bạn xoá tài khoản; tải lên mà không phỏng vấn thì xoá sau 1–2 ngày':
    'deleted with the interview that uses it, or earlier when you delete your account; without an interview it is deleted after 1–2 days',
  'Dữ liệu từng phiên (phân tích CV, hội thoại, điểm, báo cáo, mã đã nộp, kết quả chạy, lần bị chặn, số liệu)':
    'Data of each session (CV analysis, conversation, scores, report, submitted code, results, blocked answers, usage data)',
  'tự xoá mỗi ngày một lần, hoặc sớm hơn khi bạn xoá tài khoản':
    'deleted once a day, or earlier when you delete your account',
  'Tiến trình xử lý từng lượt trả lời (tên bước, trạng thái, thời gian, mã lỗi)':
    'Processing steps of each answer (step name, status, duration, error code)',
  '30 ngày': '30 days',
  'Hồ sơ tiến bộ và lộ trình luyện tập': 'Progress and practice plan',
  'Hết hạn sau 90 ngày': 'Expires after 90 days',
  'tính từ lần cập nhật cuối, đổi được 30–180 ngày; quá hạn thì không dùng lại và bị xoá ở lần đọc sau đó hoặc khi máy chủ khởi động lại':
    'counted from the last update, adjustable from 30 to 180 days; after that it is no longer used and is deleted the next time it is read or when the server restarts',
  'Tài khoản, lần đồng ý và bản ghi mã OTP': 'Account, consent and records of codes',
  'Chưa tự xoá': 'Not deleted automatically',
  'giữ đến khi bạn xoá tài khoản; mã OTP chỉ dùng được trong 10 phút':
    'kept until you delete your account; a code only works for 10 minutes',
  'Nhật ký hoạt động của AI trong cơ sở dữ liệu, có bản sao câu hỏi, câu trả lời và có thể cả trích đoạn CV, JD':
    'Log of AI activity in the database, with copies of questions, answers and possibly passages from the CV and JD',
  'xoá tài khoản thì phần có gắn mã tài khoản bị xoá ngay':
    'the part linked to your account ID is deleted at once when you delete your account',
  'Tệp nhật ký trên máy chủ, có mã tài khoản, bản sao câu hỏi, câu trả lời và có thể cả trích đoạn CV, JD':
    'Log files on the server, with account IDs, copies of questions, answers and possibly passages from the CV and JD',
  'xoá tài khoản cũng không xoá tệp này': 'deleting your account does not delete these files',
  'Cookie đăng nhập (chứa mã tài khoản và email) trên trình duyệt này':
    'Login cookie (with account ID and email) in this browser',
  '7 ngày': '7 days',
  'đăng xuất thì xoá sớm hơn': 'deleted earlier when you sign out',
  'Câu trả lời đang gõ dở trên thiết bị của bạn': 'An unfinished answer on your device',
  'Đến khi bạn gửi': 'Until you send it',
  'hoặc khi bạn đóng thẻ trình duyệt': 'or until you close the browser tab',
  'Bản nháp mã trên thiết bị của bạn': 'Code drafts on your device',
  'Đến khi bạn xoá': 'Until you delete them',
  'dữ liệu trang trong trình duyệt; đăng xuất hay xoá tài khoản không xoá bản nháp':
    'site data in your browser; signing out or deleting your account does not delete drafts',
  'Nội dung CV, JD, README GitHub, các tệp mã nguồn AI mở ra đọc và câu trả lời, cùng vai trò, cấp độ, hồ sơ tiến bộ và bài luyện bạn làm, được gửi tới các nhà cung cấp mô hình AI bên thứ ba do hệ thống cấu hình (ví dụ Google Gemini); khi bạn gửi phần giải thích bài lập trình, phần đó và mã nộp cũng được gửi. Thời gian họ giữ dữ liệu theo điều khoản của họ.':
    'The text of your CV, JD and GitHub READMEs, source files the AI opens, your answers, role, level, progress and exercises are sent to the third-party AI providers this system is configured with (for example Google Gemini). When you explain a coding task, the explanation and the submitted code are sent too. How long they keep the data depends on their terms.',
  'Nếu CV có liên kết GitHub, hệ thống tải README và mã nguồn của kho công khai đó (tối đa 3 kho) để AI đọc và đặt câu hỏi; mã không được chạy, chỉ các đoạn dùng để hỏi được lưu cùng phiên. Nếu CV chỉ có liên kết trang cá nhân, hệ thống lấy các kho công khai gần đây của bạn. Mật khẩu và khoá truy cập trong mã được che khi nhận dạng được.':
    'If your CV links to GitHub, the system downloads the README and source code of those public repositories (3 at most) for the AI to read and ask about. The code is never run, and only the passages used for questions are stored with the session. If the CV only links to a profile, your most recent public repositories are used. Passwords and access keys in code are masked when they are recognised.',
  'Email của bạn và mã OTP được gửi qua máy chủ thư do hệ thống cấu hình; bên vận hành máy chủ thư có thể lưu lại theo điều khoản của họ.':
    'Your email address and codes are sent through the mail server this system is configured with; its operator may keep them under their own terms.',
  'Trong CV, JD và câu trả lời, email và số điện thoại được che tự động khi nhận dạng được. Tên, địa chỉ và thông tin khác có thể vẫn còn; README GitHub, mã nộp (cả trong bài luyện) và phần giải thích bài lập trình được lưu nguyên văn, không che; README còn được gửi nguyên văn tới nhà cung cấp AI để lập chỉ mục. Hãy xoá thông tin nhạy cảm trước khi tải lên.':
    'Email addresses and phone numbers in the CV, JD and answers are masked automatically when they are recognised. Names, addresses and other details may remain. GitHub READMEs, submitted code (also in exercises) and explanations of coding tasks are stored as they are, without masking, and READMEs are also sent as they are to the AI provider for indexing. Please remove sensitive details before uploading.',
  'Quản trị viên xem được bảng giám sát gộp mọi người dùng: trạng thái, mã lỗi, thời gian xử lý, số token, số lần bị chặn, cùng vai trò và cấp độ của phiên đang chờ duyệt. Bảng này không hiện email hay nội dung phỏng vấn.':
    'Administrators see a monitoring page over all users: status, error codes, processing time, tokens, number of blocked answers, and the role and level of sessions waiting for approval. It shows no email addresses or interview content.',
  'Người vận hành máy chủ và cơ sở dữ liệu có thể đọc dữ liệu đã lưu, gồm email và nội dung phỏng vấn.':
    'The operators of the server and database can read stored data, including email addresses and interview content.',
  // lib/speech.ts
  'dịch vụ Google Gemini': 'the Google Gemini service',
  'một dịch vụ giọng nói bên ngoài': 'an external speech service',
  ' chỉ thu âm khi bạn bật giọng nói và không lưu bản ghi âm, không quay hình;':
    ' audio is only recorded while speech is on and is never stored, no video;',
  ' không ghi âm, không quay hình;': ' no audio and no video is recorded;',
  'Âm thanh: ứng dụng không quay hình.': 'Audio: the app does not record video.',
  'Âm thanh: ứng dụng không ghi âm và không quay hình.':
    'Audio: the app records neither audio nor video.',
  'Nếu bạn bật giọng nói, mỗi đoạn bạn nói được gửi tới máy chủ của hệ thống và {0} để đổi thành chữ, rồi bỏ đi ngay; hệ thống không lưu bản ghi âm.':
    'If you turn on speech, each passage you say is sent to our server and {0} to be turned into text, then discarded at once; recordings are not stored.',
  'Nếu bạn bật giọng nói, mỗi đoạn bạn nói được gửi tới máy chủ của hệ thống và đổi thành chữ ngay trên máy chủ đó, không gửi ra dịch vụ bên ngoài, rồi bỏ đi ngay; hệ thống không lưu bản ghi âm.':
    'If you turn on speech, each passage you say is sent to our server and turned into text right there, without any external service, then discarded at once; recordings are not stored.',
  'Với ngôn ngữ máy chủ chưa hỗ trợ, trình duyệt đổi giọng nói thành chữ và có thể gửi âm thanh tới dịch vụ của hãng trình duyệt.':
    "For languages the server does not support, your browser turns speech into text and may send audio to its maker's service.",
  'Nếu bạn bật micro, trình duyệt đổi giọng nói thành chữ và có thể gửi âm thanh tới dịch vụ của hãng trình duyệt. Hệ thống chỉ nhận phần chữ.':
    "If you turn on the microphone, your browser turns speech into text and may send audio to its maker's service. We only receive the text.",
  'Câu hỏi được {0} đọc thành tiếng từ chữ của câu hỏi.':
    'Questions are read aloud by {0} from their text.',
  'Câu hỏi được đọc thành tiếng ngay trên máy chủ của hệ thống, từ chữ của câu hỏi.':
    'Questions are read aloud on our own server from their text.',
  'Khi câu hỏi được đọc thành tiếng, một số giọng đọc của trình duyệt có thể gửi chữ của câu hỏi tới dịch vụ của hãng.':
    "When questions are read aloud, some browser voices may send the text of the question to their maker's service.",
  'Hệ thống chỉ lưu phần chữ và việc câu trả lời được nói.':
    'We only store the text and the fact that the answer was spoken.',
  // lib/trace.ts
  'Đang xử lý câu trả lời…': 'Processing your answer…',
  'Xử lý câu trả lời': 'Processed your answer',
  'Đang kiểm tra câu trả lời…': 'Checking your answer…',
  'Kiểm tra câu trả lời': 'Checked your answer',
  'Đang nhận bản chép giọng nói…': 'Receiving the transcript…',
  'Chép giọng nói thành chữ': 'Turned speech into text',
  'Đang chuẩn bị ngữ cảnh hội thoại…': 'Preparing the conversation context…',
  'Chuẩn bị ngữ cảnh hội thoại': 'Prepared the conversation context',
  'Đang tóm tắt phần hội thoại cũ…': 'Summarising earlier turns…',
  'Tóm tắt phần hội thoại cũ': 'Summarised earlier turns',
  'Đang truy xuất ngữ cảnh…': 'Retrieving context…',
  'Truy xuất ngữ cảnh': 'Retrieved context',
  'Đang dựng lịch sử hội thoại…': 'Rebuilding the conversation…',
  'Dựng lịch sử hội thoại': 'Rebuilt the conversation',
  'Đang đối chiếu với CV/JD…': 'Comparing with the CV and JD…',
  'Đối chiếu với CV/JD': 'Compared with the CV and JD',
  'Đang tìm bằng chứng trong CV/JD…': 'Looking for evidence in the CV and JD…',
  'Tìm bằng chứng trong CV/JD': 'Looked for evidence in the CV and JD',
  'Đang chọn bước tiếp theo…': 'Choosing the next step…',
  'Chọn bước tiếp theo': 'Chose the next step',
  'Đang cân nhắc cách xử lý…': 'Considering how to respond…',
  'Cân nhắc cách xử lý': 'Considered how to respond',
  'Đang dùng công cụ hỗ trợ…': 'Using tools…',
  'Dùng công cụ hỗ trợ': 'Used tools',
  'Đang chọn bước tiếp theo (dự phòng)…': 'Choosing the next step (fallback)…',
  'Chọn bước tiếp theo (dự phòng)': 'Chose the next step (fallback)',
  'Đang chốt câu hỏi tiếp theo…': 'Finalising the next question…',
  'Chốt câu hỏi tiếp theo': 'Finalised the next question',
  'Đang suy luận…': 'Thinking…',
  'Suy luận': 'Thought it through',
  'Đang tìm trong CV/JD…': 'Searching the CV and JD…',
  'Tìm trong CV/JD': 'Searched the CV and JD',
  'Đang tìm trong ngân hàng câu hỏi…': 'Searching the question bank…',
  'Tìm trong ngân hàng câu hỏi': 'Searched the question bank',
  'Đang đọc mã nguồn GitHub…': 'Reading the GitHub code…',
  'Đọc mã nguồn GitHub': 'Read the GitHub code',
  'Đang kiểm chứng câu trả lời…': 'Verifying your answer…',
  'Kiểm chứng câu trả lời': 'Verified your answer',
  'Đang tra tài liệu kỹ thuật…': 'Looking up the documentation…',
  'Tra tài liệu kỹ thuật': 'Looked up the documentation',
  'Đang chạy thử Python…': 'Running Python…',
  'Chạy thử Python': 'Ran Python',
  'Đang chốt phần kiểm chứng…': 'Finishing the verification…',
  'Chốt phần kiểm chứng': 'Finished the verification',
  'Đang xem cấu trúc kho mã…': 'Looking at the repository…',
  'Xem cấu trúc kho mã': 'Looked at the repository',
  'Đang mở tệp mã nguồn…': 'Opening a source file…',
  'Mở tệp mã nguồn': 'Opened a source file',
  'Đang tìm trong mã nguồn…': 'Searching the code…',
  'Tìm trong mã nguồn': 'Searched the code',
  'Đang chọn đoạn mã đáng hỏi…': 'Choosing code worth asking about…',
  'Chọn đoạn mã đáng hỏi': 'Chose code worth asking about',
  'Đang điều chỉnh kế hoạch phỏng vấn…': 'Adjusting the interview plan…',
  'Điều chỉnh kế hoạch phỏng vấn': 'Adjusted the interview plan',
  'Đang đọc hồ sơ tiến bộ…': 'Reading your progress…',
  'Đọc hồ sơ tiến bộ': 'Read your progress',
  'Đang phân tích câu trả lời…': 'Analysing your answer…',
  'Phân tích câu trả lời': 'Analysed your answer',
  'Đang kiểm chứng nhận định…': 'Verifying a statement…',
  'Kiểm chứng nhận định': 'Verified a statement',
  'Đang tạo câu hỏi tiếp theo…': 'Writing the next question…',
  'Tạo câu hỏi tiếp theo': 'Wrote the next question',
  'Đang tóm tắt hội thoại…': 'Summarising the conversation…',
  'Tóm tắt hội thoại': 'Summarised the conversation',
  'Đang gọi công cụ…': 'Calling a tool…',
  'Gọi công cụ': 'Called a tool',
  'Đang gọi mô hình…': 'Calling the model…',
  'Gọi mô hình': 'Called the model',
  'Xử lý': 'Processed',
  'Công cụ': 'Tool',
  'Mô hình': 'Model',
  'Quy trình': 'Workflow',
  'Đang chạy': 'Running',
  'Hoàn tất': 'Done',
  Lỗi: 'Error',
  'Hết thời gian': 'Timed out',
  'Đã hủy': 'Cancelled',
  '{0} (lần {1}){2}': '{0} (attempt {1}){2}',
  'Số lần bạn tạo buổi, tải tài liệu và dùng giọng nói (chỉ mã tài khoản và thời điểm)':
    'How often you created sessions, uploaded documents and used speech (account ID and time only)',
  '1–2 ngày': '1–2 days',
  'để tính giới hạn lượt dùng; xoá tài khoản không xoá sớm hơn':
    'for the usage limits; deleting your account does not delete it earlier',
  // lib/interview-options.ts
  'Tiếng Việt': 'Vietnamese',
  English: 'English',
  // lib/wording.ts
  'Rất tốt': 'Very good',
  Tốt: 'Good',
  'Khá, còn vài chỗ cần bù': 'Fair, with a few gaps',
  'Cần luyện thêm': 'Needs more practice',
  'Cần ôn lại từ nền tảng': 'Go back to the basics',
  // components/AuthStatusNav.tsx
  'Giám sát': 'Monitoring',
  // components/interview/room, lib/voice
  'Bạn đã đồng ý với thông báo về dữ liệu.': 'You agreed to the data notice.',
  'Ở bước sau bạn chọn nói chuyện hoặc gõ chữ; micro chỉ bật khi bạn cho phép.':
    'In a later step you choose to talk or to type; the microphone stays off until you allow it.',
  'Chuyển sang nói chuyện?': 'Switch to talking?',
  'Đồng ý và bật micro': 'Agree and turn on the microphone',
  'Tiếp tục gõ chữ': 'Keep typing',
  'Nói chuyện': 'Talk',
  'Gõ chữ': 'Type',
  'AI đọc câu hỏi, bạn trả lời bằng giọng nói như một cuộc gọi.':
    'The AI asks aloud and you answer by speaking, as in a call.',
  'Trình duyệt này chưa dùng được. Hãy thử Chrome hoặc Edge, qua HTTPS.':
    'This does not work in this browser. Try Chrome or Edge, over HTTPS.',
  'Đọc câu hỏi trên màn hình và gõ câu trả lời.':
    'Read the questions on the screen and type your answers.',
  'Bạn muốn trả lời bằng cách nào?': 'How do you want to answer?',
  'Đổi được bất cứ lúc nào trong buổi.': 'You can change this at any time during the interview.',
  'Nói tiếp': 'Keep talking',
  'Bạn chưa ở trong cuộc gọi. Đồng hồ vẫn đang chạy.':
    'You are not in the call. The clock is still running.',
  'Vào lại cuộc gọi': 'Rejoin the call',
  'Trả lời luôn': 'Answer now',
  'Bạn có thể nói chen vào bất cứ lúc nào.': 'You can start speaking at any time.',
  'Bật lại micro khi bạn muốn trả lời.': 'Turn the microphone back on when you want to answer.',
  'Cứ từ từ suy nghĩ rồi nói. Lời bạn nói sẽ hiện ở đây.':
    'Take your time to think, then speak. Your words will appear here.',
  Xong: 'Done',
  'Tự gửi sau {0} giây, nói tiếp nếu chưa xong':
    'Sending in {0} {0|second|seconds}, keep talking if you are not done',
  'Tự gửi khi tôi ngừng nói': 'Send when I stop talking',
  'Hình của bạn, chỉ bạn thấy': 'Your picture, only you can see it',
  'Điều khiển cuộc gọi': 'Call controls',
  'Bật micro': 'Turn on microphone',
  'Tắt micro': 'Mute',
  'Bật camera': 'Turn on camera',
  'Tắt camera': 'Turn off camera',
  'Đã hỏi': 'So far',
  'Chờ câu trả lời của bạn': 'Waiting for your answer',
  'Đang hỏi': 'Asking',
  'Đang nghe bạn': 'Listening to you',
  'Chờ bạn xem lại và gửi': 'Waiting for you to check and send',
  'Đang suy nghĩ': 'Thinking',
  'Micro đang tắt': 'Microphone is off',
  'Các câu đã hỏi và câu trả lời của bạn sẽ nằm ở đây.':
    'Earlier questions and your answers will be here.',
  'Phần trả lời của bạn': 'Your part',
  Đóng: 'Close',
  'Không bắt buộc. Chỉ bạn thấy hình này; không ghi lại, không gửi đi.':
    'Optional. Only you see this picture; it is not recorded or sent anywhere.',
  'Nên đeo tai nghe hoặc ngồi nơi yên tĩnh để AI nghe rõ hơn.':
    'Headphones or a quiet place help the AI hear you better.',
  'Nội dung buổi này': 'In this interview',
  'Micro nghe rõ bạn.': 'The microphone hears you well.',
  'Hãy nói thử một câu.': 'Say something to test it.',
  'Không mở được camera. Bạn vẫn phỏng vấn được mà không cần camera.':
    'The camera could not be opened. The interview works without it.',
  'Xem chi tiết': 'Details',
  'Giọng của bạn được gửi tới {0} để đổi thành chữ. Hệ thống không lưu bản ghi âm.':
    'Your voice is sent to {0} to be turned into text. The system does not keep a recording.',
  'Giọng của bạn được đổi thành chữ trên máy chủ của hệ thống và không được lưu lại.':
    'Your voice is turned into text on the server of this system and is not kept.',
  'Trình duyệt đổi giọng của bạn thành chữ và có thể gửi âm thanh tới dịch vụ của hãng trình duyệt. Hệ thống chỉ nhận phần chữ.':
    'Your browser turns your voice into text and may send the audio to a service of its maker. The system only receives the text.',
  'Camera, nếu bạn bật, chỉ hiện trên máy của bạn và không được gửi đi.':
    'The camera, if you turn it on, is only shown on your own device and is not sent anywhere.',
  'Nếu bạn chọn nói chuyện, âm thanh từ micro đi thẳng từ trình duyệt của bạn tới dịch vụ Google Gemini để đổi thành chữ; hệ thống chỉ nhận phần chữ. Khi AI đang nói, micro vẫn mở để bạn có thể ngắt lời, nhưng âm thanh chỉ được gửi khi bạn lên tiếng. Câu hỏi cũng do Google Gemini đọc thành tiếng.':
    'If you choose to talk, the audio of your microphone goes straight from your browser to the Google Gemini service to be turned into text; the system only receives the text. While the AI speaks, the microphone stays open so that you can interrupt, but audio is only sent when you speak up. The questions are also read aloud by Google Gemini.',
  'Khi kết nối đó bị lỗi, hệ thống dùng cách dự phòng sau.':
    'When that connection fails, the system falls back to the following.',
  'Câu trả lời được gửi khi bạn ngừng nói; hãy tắt tự gửi nếu bạn muốn sửa bản chép trước.':
    'Your answer is sent when you stop speaking; turn automatic sending off if you want to correct the text first.',
  'Micro đang được ứng dụng khác dùng. Hãy đóng ứng dụng đó rồi thử lại.':
    'Another app is using the microphone. Close it and try again.',
  'Trình duyệt đang chặn âm thanh. Hãy bấm lại để vào cuộc gọi.':
    'The browser is blocking sound. Click again to join the call.',
  'Micro vừa bị ngắt. Hãy kiểm tra rồi vào lại cuộc gọi.':
    'The microphone was disconnected. Check it and rejoin the call.',
  'Không thể đọc câu hỏi thành tiếng. Bạn đọc câu hỏi trên màn hình nhé.':
    'The question could not be read aloud. Please read it on the screen.',
  'Không nhận dạng được giọng nói lúc này. Bạn gõ câu trả lời giúp nhé.':
    'Speech cannot be recognised right now. Please type your answer.',
  'Chưa nghe được câu trả lời nào. Bạn nói lại nhé.': 'No answer was heard. Please say it again.',
  'Máy này chưa có giọng đọc tiếng Anh nên câu hỏi không được đọc thành tiếng. Bạn có thể cài thêm trong cài đặt ngôn ngữ của hệ điều hành.':
    'This device has no English voice, so questions are not read aloud. You can install one in your system language settings.',
  // components/interview/SpeechDelivery.tsx
  'Ngừng lâu giữa chừng': 'Long pauses',
  'Im lặng lâu trước khi nói': 'Long silence before speaking',
  'Nói nhanh': 'Fast speech',
  'Nói chậm': 'Slow speech',
  'Nhiều tiếng đệm': 'Many fillers',
  'Trả lời quá ngắn': 'Too short',
  'Trả lời quá dài': 'Too long',
  '{0} phút {1} giây': '{0} min {1} s',
  '{0} giây': '{0} {0|second|seconds}',
  'Có {0} lần ngừng trên 3 giây, lâu nhất {1} giây. Khi cần nghĩ, hãy nói hướng bạn đang nghĩ thay vì im lặng.':
    'You paused for more than 3 seconds {0} {0|time|times}, the longest for {1} seconds. When you need to think, say where you are heading instead of going quiet.',
  'Bạn im lặng {0} giây rồi mới bắt đầu. Có thể nói “Để em nghĩ một chút”, rồi nêu ý chính trước.':
    'You were silent for {0} seconds before you began. You can say “Let me think for a moment”, then give the main point first.',
  'Bạn nói khá nhanh ({0} từ/phút). Chậm lại một chút và ngừng ngắn sau mỗi ý.':
    'You spoke quite fast ({0} words a minute). Slow down a little and pause briefly after each point.',
  'Bạn nói khá chậm ({0} từ/phút). Chuẩn bị sẵn các ý chính giúp bạn nói liền mạch hơn.':
    'You spoke quite slowly ({0} words a minute). Having your main points ready helps you speak more smoothly.',
  'Có ít nhất {0} tiếng đệm như “à, ừm”. Thay chúng bằng một nhịp ngừng ngắn.':
    'There were at least {0} fillers such as “um, uh”. Replace them with a short pause.',
  'Câu trả lời khá ngắn ({0}). Thêm lý do hoặc một ví dụ từ việc bạn đã làm.':
    'The answer was quite short ({0}). Add a reason or an example from your own work.',
  'Câu trả lời dài {0}. Nêu ý chính trong một, hai câu trước rồi mới đi vào chi tiết.':
    'The answer took {0}. Give the main point in one or two sentences before the details.',
  'Cách bạn nói': 'How you spoke',
  'Nói trong {0}': 'Spoke for {0}',
  '{0} từ/phút': '{0} words a minute',
  'Độ dài và nhịp nói ổn.': 'Length and pace were fine.',
  'Đo từ âm lượng micro và bản chép lời nói, nên chỉ là ước lượng.':
    'Measured from the loudness of the microphone and the transcript, so it is an estimate.',
  '{0} câu trả lời bằng giọng nói': '{0} spoken {0|answer|answers}',
  'trung bình {0} từ/phút': '{0} words a minute on average',
  '{0} lần ngừng trên 3 giây': '{0} {0|pause|pauses} over 3 seconds',
  'ít nhất {0} tiếng đệm': 'at least {0} {0|filler|fillers}',
  '{0}/{1} câu': '{0} of {1} {1|question|questions}',
  'Mở từng câu hỏi ở trên để xem lời khuyên.': 'Open each question above for advice.',
  'Độ dài và nhịp nói ổn ở mọi câu.': 'Length and pace were fine on every question.',
  'Bố cục STAR': 'STAR structure',
  'đã kể': 'told',
  'chưa kể': 'not told',
  'Câu chuyện còn thiếu phần {0}. Xem câu trả lời mẫu theo khung STAR bên dưới.':
    'Your story left out: {0}. See the STAR sample answer below.',
  // Practice mode
  'Thi thật': 'Real interview',
  'Chế độ': 'Mode',
  'Được xin gợi ý (mỗi gợi ý trừ 0,5 điểm của câu đó) và làm lại câu trả lời vừa gửi.':
    'You can ask for hints (each takes 0.5 from that question’s score) and redo the answer you just gave.',
  'Như phỏng vấn thật: không gợi ý, không làm lại.': 'Like a real interview: no hints, no redos.',
  'Gợi ý': 'Hints',
  'Đang nghĩ gợi ý…': 'Thinking of a hint…',
  'Xin gợi ý (còn {0}, trừ 0,5 điểm)': 'Get a hint ({0} left, costs 0.5 points)',
  'Câu này đã dùng hết gợi ý.': 'No hints left for this question.',
  'Làm lại câu trả lời vừa rồi': 'Redo your last answer',
  'Đã dùng {0} gợi ý: trừ {1} điểm': '{0} {0|hint|hints} used: {1} {1|point|points} off',
  'Đã dùng {0} gợi ý': '{0} {0|hint|hints} used',
  'Đã trừ {0} điểm vì dùng {1} gợi ý.': '{0} taken off the average for {1} {1|hint|hints}.',
  'Luyện tập {0}': 'Practice {0}',
  // Behavioural interviews
  'Loại phỏng vấn': 'Kind of interview',
  'Kể chuyện thật của bạn: làm việc nhóm, mâu thuẫn, thất bại, tự học…':
    'Tell real stories of your own: teamwork, conflict, failure, learning…',
  'Kiến thức và cách làm mà công việc cần, kèm bài lập trình không bắt buộc.':
    'The knowledge and skills the job needs, with an optional coding exercise.',
  'Đang nghe câu chuyện của bạn…': 'Following your story…',
  'Đọc câu chuyện': 'Read the story',
  'AI đọc CV và các kỹ năng mềm trong mô tả công việc, rồi chọn chủ đề cần hỏi. Bạn được xem các chủ đề trước khi bắt đầu.':
    'The AI reads your CV and the soft skills in the job description, then picks the topics to ask about. You see the topics before you start.',
  'Đồng hồ chạy khi bạn bấm bắt đầu. Mỗi câu hỏi về một chuyện có thật: bối cảnh, chính bạn đã làm gì và vì sao, kết quả và bài học. Thiếu bối cảnh, hành động hay kết quả thì AI sẽ hỏi thêm.':
    'The clock starts when you press start. Each question asks for something that really happened: the situation, what you did yourself and why, how it ended and what you learned. The AI asks when the situation, your action or the result is missing.',
  'Thường mất dưới một phút: nhiều giám khảo AI chấm từng câu chuyện rồi viết nhận xét. Kết quả sẽ tự hiện ở đây.':
    'This usually takes under a minute: several AI graders score each story and write feedback. The result appears here by itself.',
  'Chuyện cụ thể': 'Specific story',
  'Đủ các phần': 'All parts told',
  'Lý do, bài học': 'Reasons and lesson',
  'Chưa kể được chuyện nào có thật': 'No real story told',
  'Còn chung chung, thiếu nhiều phần': 'General, with several parts missing',
  'Có chuyện để kể nhưng còn thiếu một phần': 'A story, but one part is missing',
  'Chuyện cụ thể, gần đủ các phần': 'A specific story with nearly every part',
  'Chuyện cụ thể, đủ các phần, rõ lý do và bài học':
    'A specific, complete story with clear reasons and a lesson',
  'Luyện kỹ thuật với JD này': 'Practise technical questions for this job',
  'Luyện hành vi với JD này': 'Practise behavioural questions for this job',
  'Buổi hành vi không hỏi về yêu cầu này. Buổi kỹ thuật với JD này có thể hỏi.':
    'Behavioural interviews do not ask about this. A technical interview for this job may.',
  'Buổi kỹ thuật không hỏi về yêu cầu này. Nếu đây là kỹ năng mềm, buổi hành vi với JD này có thể hỏi.':
    'Technical interviews do not ask about this. If it is a soft skill, a behavioural interview for this job may.',
  'Sau buổi {0} thứ hai, bạn sẽ thấy mình tiến bộ bao nhiêu.':
    'After the second {0} interview you will see how much you improved.',
  'so với buổi {0} đầu tiên': 'compared with your first {0} interview',
  'Trong buổi hành vi': 'In behavioural interviews',
} as const;
