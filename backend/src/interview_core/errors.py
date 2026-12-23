from datetime import UTC, datetime, timedelta

# No model answered in time. What is only an extra goes on without it.
MODEL_AWAY = ('MODEL_UNAVAILABLE', 'DEADLINE_EXCEEDED', 'DEPENDENCY_UNAVAILABLE')

# The errors a person can meet; frontend/src/lib/i18n/messages.ts says the same in English. Without a text here
# the page says in its own words what did not work.
MESSAGES = {
    'ACCOUNT_ALREADY_VERIFIED': 'Tài khoản này đã được xác thực trước đó.',
    'ACCOUNT_LIMIT_REACHED': 'Bạn đã dùng hết lượt luyện trong 24 giờ qua. Các buổi đang làm vẫn tiếp tục được.',
    'ACCOUNT_LOCKED': 'Tài khoản tạm thời bị khóa do nhập sai mật khẩu quá nhiều lần. Vui lòng thử lại sau 15 phút.',
    'ADAPTER_UNAVAILABLE': 'Phần này của hệ thống hiện chưa dùng được.',
    'ADMIN_REQUIRED': 'Chỉ quản trị viên mở được trang này.',
    'ANSWER_BLOCKED': 'Câu trả lời có lời chỉ dẫn cho AI nên không được chấm. Hãy trả lời câu hỏi.',
    'APP_LIMIT_REACHED': 'Hệ thống đã hết lượt AI dành cho 24 giờ qua. Các buổi đang làm vẫn tiếp tục được.',
    'AUDIO_TOO_LARGE': 'Bản ghi âm quá dài. Hãy chia câu trả lời thành các đoạn ngắn hơn.',
    'COACH_WORKING': 'Huấn luyện viên đang cập nhật lộ trình. Hãy thử lại sau ít phút.',
    'CONSENT_REQUIRED': 'Bạn cần đồng ý với thông báo trước khi bắt đầu.',
    'CONTEXT_BUDGET_EXCEEDED': 'CV và JD quá dài đối với AI. Hãy rút gọn rồi thử lại.',
    'DEADLINE_EXCEEDED': 'Việc này mất quá nhiều thời gian. Hãy thử lại.',
    'DEPENDENCY_TIMEOUT': 'Việc này mất quá nhiều thời gian. Hãy thử lại.',
    'DEPENDENCY_UNAVAILABLE': 'Một dịch vụ chưa phản hồi. Hãy thử lại sau ít phút.',
    'DOCUMENT_INGESTION_FAILED': 'Chưa lưu được CV và JD. Hãy thử lại.',
    'DOCUMENT_TEXT_UNAVAILABLE': 'Không đọc được chữ trong tệp. Hãy dùng tệp chọn và sao chép được chữ, không đặt mật khẩu.',
    'EMAIL_ALREADY_REGISTERED': 'Email này đã được đăng ký tài khoản.',
    'EMAIL_DELIVERY_FAILED': 'Không thể gửi email xác thực lúc này. Vui lòng thử lại sau.',
    'EMAIL_NOT_VERIFIED': 'Tài khoản chưa được xác thực email. Vui lòng nhập mã OTP đã gửi.',
    'EXERCISE_CLOSED': 'Bài luyện này đã xong hoặc đã hết lượt làm.',
    'EXERCISE_NOT_FOUND': 'Bài luyện này không còn trong lộ trình. Hãy tải lại trang.',
    'GEMINI_CONFIG_REQUIRED': 'Dịch vụ AI chưa được cấu hình (LLM_API_KEY).',
    'GRADING_UNAVAILABLE': 'AI chưa chấm được câu trả lời này. Hãy thử lại sau ít phút.',
    'HINT_LIMIT_REACHED': 'Câu này đã dùng hết gợi ý.',
    'INTERNAL_ERROR': 'Máy chủ gặp lỗi. Hãy thử lại.',
    'INVALID_AUDIO': 'Không đọc được bản ghi âm. Hãy thử nói lại.',
    'INVALID_CREDENTIALS': 'Email hoặc mật khẩu không đúng.',
    'INVALID_DOCUMENT_SIZE': 'Tệp trống hoặc lớn hơn 5 MB.',
    'INVALID_EMAIL': 'Địa chỉ email không hợp lệ.',
    'INVALID_MODEL_OUTPUT': 'AI nhiều lần trả về nội dung không dùng được. Hãy thử lại.',
    'INVALID_OTP': 'Mã OTP không đúng.',
    'INVALID_OTP_FORMAT': 'Mã OTP phải gồm đúng 6 chữ số.',
    'INVALID_PROFILE_EVIDENCE': 'AI chưa dẫn được đúng đoạn trong CV và JD của bạn. Hãy thử lại; nếu vẫn lỗi, hãy kiểm tra xem '
                                'chữ trong tệp có chọn và sao chép được không.',
    'INVALID_SPEECH_TEXT': 'Không có nội dung để đọc.',
    'INVALID_TRANSITION': 'Buổi phỏng vấn đang ở bước khác nên chưa làm được việc này. Hãy tải lại trang.',
    'JD_REQUIRED': 'Bạn cần thêm mô tả công việc.',
    'MEMORY_PII_DETECTED': 'Ghi chú không được có thông tin cá nhân.',
    'MODEL_UNAVAILABLE': 'AI đang quá tải hoặc đã hết lượt dùng. Hãy thử lại sau.',
    'OTP_COOLDOWN': 'Vui lòng đợi trước khi yêu cầu gửi lại mã OTP.',
    'OTP_EXPIRED': 'Mã OTP đã hết hạn hoặc không tồn tại. Vui lòng gửi lại mã mới.',
    'OTP_MAX_ATTEMPTS': 'Bạn đã nhập sai mã OTP quá 5 lần. Mã đã bị hủy, vui lòng gửi lại mã mới.',
    'OTP_RATE_LIMITED': 'Bạn đã yêu cầu gửi mã OTP quá nhiều lần trong giờ qua. Vui lòng thử lại sau.',
    'QUESTION_BANK_UNAVAILABLE': 'Ngân hàng câu hỏi hiện chưa dùng được. Hãy thử lại sau.',
    'QUESTION_CONFLICT': 'Buổi phỏng vấn đã sang câu khác. Hãy tải lại trang.',
    'RETRY_LIMIT_REACHED': 'Bạn đã trả lời lại câu này 3 lần. Hãy luyện thêm rồi làm một buổi phỏng vấn mới.',
    'REVISION_CONFLICT': 'Buổi phỏng vấn vừa thay đổi ở một cửa sổ khác. Hãy tải lại trang.',
    'SANDBOX_BUSY': 'Máy chạy mã đang bận nên bài chưa được chấm và không bị tính lượt. Hãy thử lại.',
    'SESSION_NOT_FOUND': 'Buổi phỏng vấn này không tồn tại hoặc thuộc tài khoản khác.',
    'SOURCE_CONTEXT_TOO_LARGE': 'CV và JD quá dài đối với AI. Hãy rút gọn rồi tải lên lại.',
    'SOURCE_UNAVAILABLE': 'Không còn CV hoặc JD đã tải lên. Hãy tải lên lại.',
    'SPEECH_CONSENT_REQUIRED': 'Bạn chưa đồng ý trả lời bằng giọng nói cho phiên này. Hãy trả lời bằng văn bản.',
    'SPEECH_LANGUAGE_UNSUPPORTED': 'Dịch vụ giọng nói chưa hỗ trợ ngôn ngữ của phiên này.',
    'SPEECH_RATE_LIMITED': 'Dịch vụ giọng nói đang quá tải hoặc đã hết lượt dùng. Câu hỏi vẫn hiển thị trên màn hình; bạn có thể '
                           'trả lời bằng văn bản.',
    'SPEECH_TEXT_TOO_LONG': 'Nội dung quá dài để đọc thành tiếng.',
    'SPEECH_TIMEOUT': 'Dịch vụ giọng nói phản hồi quá lâu. Hãy thử lại hoặc trả lời bằng văn bản.',
    'SPEECH_UNAVAILABLE': 'Dịch vụ giọng nói tạm thời không khả dụng. Bạn có thể trả lời bằng văn bản.',
    'TURN_ALREADY_RECORDED': 'Câu trả lời này đã được ghi nhận. Hãy tải lại trang.',
    'UNAUTHORIZED': 'Phiên đăng nhập không hợp lệ hoặc đã hết hạn. Vui lòng đăng nhập lại.',
    'UNSUPPORTED_DOCUMENT_TYPE': 'Chỉ nhận tệp PDF, DOCX hoặc TXT.',
    'WEAK_PASSWORD': 'Mật khẩu phải có từ 8 đến 128 ký tự.',
}


class CoreError(Exception):
    def __init__(self, code, *, status=422, retryable=False, run_id=None, detail=None):
        super().__init__(code)
        self.code, self.status, self.retryable, self.run_id = code, status, retryable, run_id
        self.detail = detail

    def public(self):
        message = MESSAGES.get(self.code)
        limit = {'available_at': self.detail['available_at']} if isinstance(self.detail, dict) and 'available_at' in self.detail else {}
        if message and limit:
            free_at = datetime.fromtimestamp(limit['available_at'], UTC) + timedelta(hours=7)  # Vietnam
            message += f" Có lượt mới lúc {free_at:%H:%M} ngày {free_at.day}/{free_at.month}."
        return {
            **limit,
            'code': self.code,
            'message': message,
            'retryable': self.retryable,
            'run_id': self.run_id,
        }
