// Nội dung thông báo hiển thị trước mỗi phiên. Mỗi câu ở đây mô tả hành vi hiện có của hệ thống:
// khi đổi cách lưu, xoá hoặc gửi dữ liệu ở backend thì sửa file này cùng lúc.
import type { Message } from '@/lib/i18n';

export const recordedText: Message[] = [
  'Tài khoản: email, mật khẩu (chỉ lưu dạng băm), trạng thái xác minh, số lần đăng nhập sai, thời điểm khoá tạm và mã OTP gửi qua email (dạng băm)',
  'Thời điểm bạn đồng ý gần nhất và việc bạn có cho phép trả lời bằng giọng nói',
  'Nội dung chữ trong CV và mô tả công việc (JD)',
  'README và các đoạn mã được chọn để hỏi, từ kho GitHub công khai có liên kết trong CV',
  'Phân tích CV theo JD (năng lực có dẫn chứng, điểm còn thiếu hoặc cần làm rõ) và kịch bản câu hỏi',
  'Câu hỏi, câu trả lời và thiết lập phiên (vai trò, cấp độ, thời lượng). Với câu trả lời bằng giọng nói còn có thời gian bạn nghĩ, nói và ngừng; âm thanh không được lưu',
  'Buổi live code: mọi điều bạn nói (kể cả khi nghĩ thành lời lúc viết code), code, kết quả chạy gần nhất, kết quả test ẩn, gợi ý đã dùng và thời gian từng bước',
  'Buổi thiết kế hệ thống: thông tin bạn đã hỏi, sơ đồ AI vẽ theo lời bạn, các ý bạn đã nêu và thời gian từng bước',
  'Điểm, nhận xét và hồ sơ tiến bộ qua các phiên, gồm yêu cầu của từng JD, ngày phỏng vấn, ghi chú bạn nhập và vài câu tóm tắt điều bạn kể về công việc của mình (bạn sửa, xoá được)',
  'Lộ trình luyện tập: điểm yếu kèm trích đoạn câu trả lời của bạn, bài luyện, bài bạn làm và kết quả kiểm tra',
  'Nhận định của AI về từng chủ đề trong lúc hỏi, và kết quả kiểm tra những điều bạn nói về kỹ thuật',
  'Đánh dấu tự động về câu trả lời, ví dụ bỏ qua, không biết hoặc hỏi lại đề bài',
  'Câu trả lời bị bộ lọc chặn vì giống lệnh điều khiển AI: nội dung, lý do và điểm của bộ lọc',
  'Số liệu vận hành của mỗi lượt xử lý, gắn với mã tài khoản: các bước, lượt gọi mô hình AI, số token, thời gian và mã lỗi',
  'Nhật ký kỹ thuật: mã phiên, mã lượt trả lời, mã câu hỏi, tên bước, thời gian và mã lỗi, không có email hay câu trả lời. Riêng dòng báo lỗi có thể kèm một đoạn nội dung ngắn',
];

export const purposes: { title: Message; text: Message }[] = [
  {
    title: 'Quản lý tài khoản',
    text: 'Đăng nhập, xác minh email, đặt lại mật khẩu, khoá tạm khi nhập sai nhiều lần và gắn dữ liệu với bạn.',
  },
  {
    title: 'Soạn câu hỏi',
    text: 'Dựa trên CV, JD, README và mã nguồn GitHub, vai trò, cấp độ bạn chọn và năng lực cần cải thiện từ phiên trước.',
  },
  {
    title: 'Phỏng vấn',
    text: 'AI đặt câu hỏi và hỏi tiếp theo câu trả lời của bạn.',
  },
  {
    title: 'Kiểm tra điều bạn nói về kỹ thuật',
    text: 'AI tra tài liệu chính thức hoặc chạy một đoạn mã thử để biết điều bạn nói đúng hay sai. Kết quả được đưa cho bộ chấm và ghi vào báo cáo.',
  },
  {
    title: 'Chấm và nhận xét',
    text: 'Cho điểm, chỉ ra điểm mạnh, điểm yếu và gợi ý luyện tập.',
  },
  {
    title: 'Theo dõi tiến bộ',
    text: 'Giữ điểm và năng lực cần cải thiện theo tài khoản, dùng lại cho phiên sau trên mọi thiết bị bạn đăng nhập.',
  },
  {
    title: 'Huấn luyện',
    text: 'AI đọc câu trả lời và điểm của các phiên để lập lộ trình, ra bài luyện, kiểm tra bài làm và chọn câu hỏi lại ở phiên sau.',
  },
  {
    title: 'Chặn lạm dụng',
    text: 'Chặn câu trả lời cố điều khiển AI hoặc bộ chấm. Câu bị chặn được giữ lại một thời gian để tìm chỗ bộ lọc chặn nhầm.',
  },
  {
    title: 'Vận hành và sửa lỗi',
    text: 'Nhật ký và số liệu vận hành dùng để theo dõi hệ thống, tìm lỗi và hiện các bước xử lý từng lượt trả lời cho bạn.',
  },
];

export type RetentionRow = {
  data: Message;
  period: Message;
  detail?: Message;
};

export const retention: RetentionRow[] = [
  {
    data: 'Tệp CV, JD bạn tải lên',
    period: 'Xoá ngay',
    detail: 'sau khi đã đọc xong nội dung',
  },
  {
    data: 'Chữ trích từ CV, JD và README GitHub',
    period: '90 ngày',
    detail:
      'xoá cùng buổi phỏng vấn dùng chúng, hoặc sớm hơn khi bạn xoá tài khoản; tải lên mà không phỏng vấn thì xoá sau 1–2 ngày',
  },
  {
    data: 'Dữ liệu từng phiên (phân tích CV, hội thoại, điểm, báo cáo, code, kết quả chạy)',
    period: '90 ngày',
    detail: 'tự xoá mỗi ngày một lần, hoặc sớm hơn khi bạn xoá tài khoản',
  },
  {
    data: 'Số liệu vận hành, các bước xử lý từng lượt và câu trả lời bị bộ lọc chặn',
    period: '30 ngày',
    detail: 'tự xoá mỗi ngày một lần, hoặc sớm hơn khi bạn xoá tài khoản',
  },
  {
    data: 'Hồ sơ tiến bộ và lộ trình luyện tập',
    period: 'Hết hạn sau 90 ngày',
    detail:
      'tính từ lần cập nhật cuối, đổi được 30–180 ngày; quá hạn thì không dùng lại và được xoá trong khoảng một giờ',
  },
  {
    data: 'Tài khoản, lần đồng ý và bản ghi mã OTP',
    period: 'Chưa tự xoá',
    detail: 'giữ đến khi bạn xoá tài khoản; mã OTP chỉ dùng được trong 10 phút',
  },
  {
    data: 'Nhật ký kỹ thuật (mã phiên, mã câu hỏi, tên bước, thời gian, mã lỗi)',
    period: 'Chưa tự xoá',
    detail: 'xoá tài khoản cũng không xoá nhật ký này',
  },
  {
    data: 'Số lần bạn tạo buổi, tải tài liệu và dùng giọng nói (chỉ mã tài khoản và thời điểm)',
    period: '1–2 ngày',
    detail: 'để tính giới hạn lượt dùng; xoá tài khoản không xoá sớm hơn',
  },
  {
    data: 'Cookie đăng nhập (chứa mã tài khoản và email) trên trình duyệt này',
    period: '7 ngày',
    detail: 'đăng xuất thì xoá sớm hơn',
  },
  {
    data: 'Câu trả lời và code đang viết dở trên trình duyệt này',
    period: 'Đến khi bạn đóng thẻ trình duyệt',
    detail: 'câu trả lời thì xoá ngay khi bạn gửi',
  },
];

export const processing: Message[] = [
  'Nội dung CV, JD, README GitHub, các tệp mã nguồn AI mở ra đọc, câu trả lời, code bạn viết trong buổi live code và bài luyện, cùng vai trò, cấp độ và hồ sơ tiến bộ, được gửi tới các nhà cung cấp mô hình AI bên thứ ba do hệ thống cấu hình (ví dụ Google Gemini). Thời gian họ giữ dữ liệu theo điều khoản của họ.',
  'Nếu CV có liên kết GitHub, hệ thống tải README và mã nguồn của kho công khai đó (tối đa 3 kho) để AI đọc và đặt câu hỏi; mã không được chạy, chỉ các đoạn dùng để hỏi được lưu cùng phiên. Nếu CV chỉ có liên kết trang cá nhân, hệ thống lấy các kho công khai gần đây của bạn. Mật khẩu và khoá truy cập trong mã được che khi nhận dạng được.',
  'Email của bạn và mã OTP được gửi qua máy chủ thư do hệ thống cấu hình; bên vận hành máy chủ thư có thể lưu lại theo điều khoản của họ.',
  'Trong CV, JD và câu trả lời, email và số điện thoại được che tự động khi nhận dạng được. Tên, địa chỉ và thông tin khác có thể vẫn còn. README GitHub và code bạn viết được lưu nguyên văn, không che; README còn được gửi nguyên văn tới nhà cung cấp AI để lập chỉ mục. Hãy xoá thông tin nhạy cảm trước khi tải lên.',
  'Quản trị viên xem được trang theo dõi gộp mọi người dùng: việc đã chạy, thời gian, số token, mã lỗi và mã phiên, không có email. Nội dung duy nhất hiện ở đó là câu trả lời bị bộ lọc chặn.',
  'Người vận hành máy chủ và cơ sở dữ liệu có thể đọc dữ liệu đã lưu, gồm email và nội dung phỏng vấn.',
];
