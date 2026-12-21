from datetime import UTC, datetime, timedelta


class CoreError(Exception):
    def __init__(self, code, *, status=422, retryable=False, run_id=None, detail=None):
        super().__init__(code)
        self.code, self.status, self.retryable, self.run_id = code, status, retryable, run_id
        self.detail = detail

    def public(self):
        messages = {
            'ACCOUNT_LIMIT_REACHED': 'Bạn đã dùng hết lượt luyện trong 24 giờ qua. Các buổi đang làm vẫn tiếp tục được.',
            'APP_LIMIT_REACHED': 'Hệ thống đã hết lượt AI dành cho 24 giờ qua. Các buổi đang làm vẫn tiếp tục được.',
            'ADMIN_REQUIRED': 'Cần quyền quản trị để xem dashboard.',
            'SPEECH_CONSENT_REQUIRED': 'Bạn chưa đồng ý trả lời bằng giọng nói cho phiên này. Hãy trả lời bằng văn bản.',
            'SPEECH_UNAVAILABLE': 'Dịch vụ giọng nói tạm thời không khả dụng. Bạn có thể trả lời bằng văn bản.',
            'SPEECH_TIMEOUT': 'Dịch vụ giọng nói phản hồi quá lâu. Hãy thử lại hoặc trả lời bằng văn bản.',
            'SPEECH_RATE_LIMITED': 'Dịch vụ giọng nói đang quá tải hoặc đã hết lượt dùng. Câu hỏi vẫn hiển thị trên màn hình; bạn có thể trả lời bằng văn bản.',
            'SPEECH_LANGUAGE_UNSUPPORTED': 'Dịch vụ giọng nói chưa hỗ trợ ngôn ngữ của phiên này.',
            'INVALID_AUDIO': 'Không đọc được bản ghi âm. Hãy thử nói lại.',
            'AUDIO_TOO_LARGE': 'Bản ghi âm quá dài. Hãy chia câu trả lời thành các đoạn ngắn hơn.',
            'INVALID_SPEECH_TEXT': 'Không có nội dung để đọc.',
            'SPEECH_TEXT_TOO_LONG': 'Nội dung quá dài để đọc thành tiếng.',
            'HINT_LIMIT_REACHED': 'Câu này đã dùng hết gợi ý.',
            'RETRY_LIMIT_REACHED': 'Bạn đã trả lời lại câu này 3 lần. Hãy luyện thêm rồi làm một buổi phỏng vấn mới.',
            'ANSWER_BLOCKED': 'Câu trả lời có lời chỉ dẫn cho AI nên không được chấm. Hãy trả lời câu hỏi.',
            'GRADING_UNAVAILABLE': 'AI chưa chấm được câu trả lời này. Hãy thử lại sau ít phút.',
            'COACH_WORKING': 'Huấn luyện viên đang cập nhật lộ trình. Hãy thử lại sau ít phút.',
            'EXERCISE_NOT_FOUND': 'Bài luyện này không còn trong lộ trình. Hãy tải lại trang.',
            'EXERCISE_CLOSED': 'Bài luyện này đã xong hoặc đã hết lượt làm.',
            'SANDBOX_BUSY': 'Máy chạy mã đang bận nên bài chưa được chấm và không bị tính lượt. Hãy thử lại.',
            'CODING_NOT_STARTED': 'Hãy mở phần lập trình để bắt đầu tính giờ.',
            'CODING_PAUSED': 'Phần lập trình đang tạm ngừng.',
            'CODING_TIME_EXPIRED': 'Đã hết thời gian lập trình.',
            'GEMINI_CONFIG_REQUIRED': 'Dịch vụ tạo câu hỏi chưa được cấu hình (LLM_API_KEY).',
            'SCENARIO_NOT_GROUNDED': 'Không tạo được bộ câu hỏi có dẫn chiếu CV/JD. Hãy thử lại.',
            'MODEL_UNAVAILABLE': 'Dịch vụ tạo câu hỏi tạm thời không khả dụng. Hãy thử lại.',
            'INVALID_MODEL_OUTPUT': 'Model trả về dữ liệu sai định dạng nhiều lần. Hãy thử lại.',
            'INVALID_PROFILE_COMPETENCY': 'Không lập được hồ sơ năng lực hợp lệ từ CV/JD trong phạm vi bộ năng lực hiện tại. Hãy thử lại.',
            'INVALID_PROFILE_TARGET': 'Hồ sơ năng lực không khớp vai trò hoặc cấp độ đã chọn. Hãy thử lại.',
            'INVALID_PROFILE_EVIDENCE': 'Đã nhận đủ CV/JD, nhưng model chưa dẫn chiếu đúng đoạn văn bản đã trích xuất. Hãy thử lại; nếu lỗi lặp lại, kiểm tra tệp có văn bản chọn và sao chép được.',
            'SCENARIO_COMPETENCY_LIMIT': 'Phiên hỗ trợ tối đa 12 câu hỏi và cần ít nhất một câu cho mỗi năng lực bắt buộc.',
            'INVALID_SCENARIO_WEIGHT': 'Trọng số năng lực hoặc số câu phân theo trọng số không hợp lệ.',
            'INVALID_SCENARIO_ALLOCATION': 'Số câu hoặc thời lượng từng phần chưa khớp phân bổ đã chốt.',
            'INVALID_QUESTION_BANK': 'Ngân hàng trả về câu hỏi sai định dạng hoặc trùng mã.',
            'QUESTION_BANK_METADATA_MISMATCH': 'Kết quả ngân hàng nằm ngoài năng lực, cấp độ hoặc ngôn ngữ đã yêu cầu.',
            'INVALID_QUESTION_SOURCE': 'Câu hỏi có nguồn ngân hàng hoặc trích dẫn CV/JD không hợp lệ.',
            'QUESTION_TYPE_MISMATCH': 'Loại câu hỏi không khớp với câu gốc trong ngân hàng.',
            'INVALID_QUESTION_VARIANT': 'Nội dung câu hỏi không khớp với cách dùng nguồn ngân hàng đã khai báo.',
            'INVALID_SCENARIO_REVIEW': 'Kịch bản chưa qua kiểm tra nội dung câu hỏi. Hãy thử lại.',
            'TOOL_BUDGET_EXCEEDED': 'Phiên đã hết lượt gọi công cụ trước khi hoàn tất kiểm tra nguồn.',
            'MODEL_BUDGET_EXCEEDED': 'Phiên đã hết lượt gọi model trước khi hoàn tất.',
            'FRAMEWORK_UNAVAILABLE': 'Chưa có khung năng lực cho vai trò hoặc cấp độ đã chọn.',
            'CONTEXT_BUDGET_EXCEEDED': 'Dữ liệu đưa vào model vượt ngân sách context của ứng dụng. Hãy giảm dữ liệu đầu vào hoặc tăng LLM_INPUT_TOKENS phù hợp với model.',
            'QUESTION_BANK_UNAVAILABLE': 'Chưa có ngân hàng câu hỏi cho cấp độ hoặc ngôn ngữ đã chọn.',
            'UNKNOWN_COMPETENCY': 'Mã năng lực không có trong khung năng lực hiện tại.',
            'INVALID_QUESTION_LIMIT': 'Số câu hỏi cần lấy phải lớn hơn 0.',
            'INVALID_FEEDBACK_SIGNAL': 'Phản hồi thiếu ý không khớp với danh sách expected_signals của câu hỏi.',
            'INVALID_FEEDBACK_EVIDENCE': 'Phản hồi điểm làm tốt chưa có trích dẫn nguyên văn hợp lệ từ câu trả lời.',
            'INVALID_BEHAVIORAL_STAR': 'Câu trả lời mẫu cho câu hỏi hành vi phải đủ 4 thành phần STAR.',
            'MEMORY_PII_DETECTED': 'Bộ nhớ dài hạn không được lưu thông tin cá nhân (PII) hoặc thuộc tính được bảo vệ.',
            'MEMORY_CV_CONTENT_FORBIDDEN': 'Bộ nhớ dài hạn không được lưu nguyên văn CV.',
            'UNAUTHORIZED': 'Phiên đăng nhập không hợp lệ hoặc đã hết hạn. Vui lòng đăng nhập lại.',
            'INVALID_EMAIL': 'Địa chỉ email không hợp lệ.',
            'WEAK_PASSWORD': 'Mật khẩu phải có từ 8 đến 128 ký tự.',
            'INVALID_OTP_FORMAT': 'Mã OTP phải gồm đúng 6 chữ số.',
            'EMAIL_ALREADY_REGISTERED': 'Email này đã được đăng ký tài khoản.',
            'INVALID_CREDENTIALS': 'Email hoặc mật khẩu không đúng.',
            'EMAIL_NOT_VERIFIED': 'Tài khoản chưa được xác thực email. Vui lòng nhập mã OTP đã gửi.',
            'ACCOUNT_LOCKED': 'Tài khoản tạm thời bị khóa do nhập sai mật khẩu quá nhiều lần. Vui lòng thử lại sau 15 phút.',
            'INVALID_OTP': 'Mã OTP không đúng.',
            'OTP_EXPIRED': 'Mã OTP đã hết hạn hoặc không tồn tại. Vui lòng gửi lại mã mới.',
            'OTP_MAX_ATTEMPTS': 'Bạn đã nhập sai mã OTP quá 5 lần. Mã đã bị hủy, vui lòng gửi lại mã mới.',
            'OTP_COOLDOWN': 'Vui lòng đợi trước khi yêu cầu gửi lại mã OTP.',
            'OTP_RATE_LIMITED': 'Bạn đã yêu cầu gửi mã OTP quá nhiều lần trong giờ qua. Vui lòng thử lại sau.',
            'ACCOUNT_ALREADY_VERIFIED': 'Tài khoản này đã được xác thực trước đó.',
            'EMAIL_DELIVERY_FAILED': 'Không thể gửi email xác thực lúc này. Vui lòng thử lại sau.',
        }
        if self.code == 'QUESTION_BANK_UNAVAILABLE' and self.status >= 500:
            messages[self.code] = 'Ngân hàng câu hỏi tạm thời không khả dụng. Hãy kiểm tra PostgreSQL, pgvector và dịch vụ embedding.'
        message = messages.get(self.code, self.code.replace('_', ' ').capitalize())
        if self.code in ('ACCOUNT_LIMIT_REACHED', 'APP_LIMIT_REACHED') and self.detail:
            free_at = datetime.fromtimestamp(self.detail['available_at'], UTC) + timedelta(hours=7)  # Vietnam
            message += f" Có lượt mới lúc {free_at:%H:%M} ngày {free_at.day}/{free_at.month}."
        limit = {'available_at': self.detail['available_at']} if isinstance(self.detail, dict) and 'available_at' in self.detail else {}
        return {
            **limit,
            'code': self.code,
            'message': message,
            'retryable': self.retryable,
            'run_id': self.run_id,
        }
