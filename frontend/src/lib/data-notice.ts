// Nội dung thông báo hiển thị trước mỗi phiên. Mỗi câu ở đây mô tả hành vi hiện có của hệ thống:
// khi đổi cách lưu, xoá hoặc gửi dữ liệu ở backend thì sửa file này cùng lúc.
import type { Message } from '@/lib/i18n';

export const recordedText: Message[] = [
  'Tài khoản: email, mật khẩu (chỉ lưu dạng băm), trạng thái xác minh, số lần đăng nhập sai, thời điểm khoá tạm và mã OTP gửi qua email (dạng băm)',
  'Thời điểm bạn đồng ý gần nhất và việc bạn có cho phép trả lời bằng giọng nói',
  'Nội dung chữ trong CV và mô tả công việc (JD)',
  'README và các đoạn mã được chọn để hỏi, từ kho GitHub công khai có liên kết trong CV',
  'Phân tích CV theo JD (năng lực có dẫn chứng, điểm còn thiếu hoặc cần làm rõ) và kịch bản câu hỏi',
  'Câu hỏi, câu trả lời (kèm việc câu trả lời được gõ hay nói, không lưu âm thanh) và thiết lập phiên (vai trò, cấp độ, thời lượng)',
  'Bài lập trình: mã bạn chạy thử hoặc nộp, phần giải thích và kết quả chạy, gồm đầu vào testcase (kể cả tự thêm) và đầu ra; mã chạy thử bị xoá sau khi chạy xong',
  'Điểm, nhận xét và hồ sơ tiến bộ qua các phiên',
  'Lộ trình luyện tập: điểm yếu kèm trích đoạn câu trả lời của bạn, bài luyện, bài bạn làm và kết quả kiểm tra',
  'Kết quả đối chiếu điều bạn kể về kinh nghiệm với CV, JD (khớp, mâu thuẫn hoặc chưa đủ căn cứ), kèm đoạn trích',
  'Đánh dấu tự động về câu trả lời, ví dụ bỏ qua, không biết hoặc nội dung bất thường',
  'Khi câu trả lời bị chặn ngay trên trình duyệt: một mã ngẫu nhiên và thời điểm, không kèm nội dung',
  'Số liệu sử dụng: lượt gọi mô hình AI, số token, thời gian xử lý và lỗi',
  'Tiến trình xử lý từng lượt trả lời: tên các bước, trạng thái, thời gian và mã lỗi, gắn với mã tài khoản, không kèm nội dung',
  'Nhật ký kỹ thuật, có chứa mã tài khoản, câu hỏi, câu trả lời và có thể cả trích đoạn CV, JD',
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
    title: 'Đối chiếu với CV, JD',
    text: 'AI so điều bạn kể về vai trò, quy mô, kinh nghiệm với CV, JD. Chỗ mâu thuẫn có thể được hỏi lại và kết quả được đưa cho bộ chấm.',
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
    text: 'Chặn nội dung cố điều khiển AI hoặc bộ chấm và đếm số lần chặn.',
  },
  {
    title: 'Vận hành và sửa lỗi',
    text: 'Nhật ký và số liệu sử dụng dùng để theo dõi hệ thống, tìm lỗi, hiện thống kê token và các bước xử lý từng lượt cho bạn.',
  },
];

export type RetentionRow = {
  data: Message;
  period: Message;
  detail?: Message;
  /** true khi hệ thống chưa tự xoá. */
  unlimited?: boolean;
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
    data: 'Dữ liệu từng phiên (phân tích CV, hội thoại, điểm, báo cáo, mã đã nộp, kết quả chạy, lần bị chặn, số liệu)',
    period: '90 ngày',
    detail: 'tự xoá mỗi ngày một lần, hoặc sớm hơn khi bạn xoá tài khoản',
  },
  {
    data: 'Tiến trình xử lý từng lượt trả lời (tên bước, trạng thái, thời gian, mã lỗi)',
    period: '30 ngày',
    detail: 'tự xoá mỗi ngày một lần, hoặc sớm hơn khi bạn xoá tài khoản',
  },
  {
    data: 'Hồ sơ tiến bộ và lộ trình luyện tập',
    period: 'Hết hạn sau 90 ngày',
    detail:
      'tính từ lần cập nhật cuối, đổi được 30–180 ngày; quá hạn thì không dùng lại và bị xoá ở lần đọc sau đó hoặc khi máy chủ khởi động lại',
  },
  {
    data: 'Tài khoản, lần đồng ý và bản ghi mã OTP',
    period: 'Chưa tự xoá',
    detail: 'giữ đến khi bạn xoá tài khoản; mã OTP chỉ dùng được trong 10 phút',
    unlimited: true,
  },
  {
    data: 'Nhật ký hoạt động của AI trong cơ sở dữ liệu, có bản sao câu hỏi, câu trả lời và có thể cả trích đoạn CV, JD',
    period: '30 ngày',
    detail: 'xoá tài khoản thì phần có gắn mã tài khoản bị xoá ngay',
  },
  {
    data: 'Tệp nhật ký trên máy chủ, có mã tài khoản, bản sao câu hỏi, câu trả lời và có thể cả trích đoạn CV, JD',
    period: 'Chưa tự xoá',
    detail: 'xoá tài khoản cũng không xoá tệp này',
    unlimited: true,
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
    data: 'Câu trả lời đang gõ dở trên thiết bị của bạn',
    period: 'Đến khi bạn gửi',
    detail: 'hoặc khi bạn đóng thẻ trình duyệt',
  },
  {
    data: 'Bản nháp mã trên thiết bị của bạn',
    period: 'Đến khi bạn xoá',
    detail: 'dữ liệu trang trong trình duyệt; đăng xuất hay xoá tài khoản không xoá bản nháp',
  },
];

export const processing: Message[] = [
  'Nội dung CV, JD, README GitHub, các tệp mã nguồn AI mở ra đọc và câu trả lời, cùng vai trò, cấp độ, hồ sơ tiến bộ và bài luyện bạn làm, được gửi tới các nhà cung cấp mô hình AI bên thứ ba do hệ thống cấu hình (ví dụ Google Gemini); khi bạn gửi phần giải thích bài lập trình, phần đó và mã nộp cũng được gửi. Thời gian họ giữ dữ liệu theo điều khoản của họ.',
  'Nếu CV có liên kết GitHub, hệ thống tải README và mã nguồn của kho công khai đó (tối đa 3 kho) để AI đọc và đặt câu hỏi; mã không được chạy, chỉ các đoạn dùng để hỏi được lưu cùng phiên. Nếu CV chỉ có liên kết trang cá nhân, hệ thống lấy các kho công khai gần đây của bạn. Mật khẩu và khoá truy cập trong mã được che khi nhận dạng được.',
  'Email của bạn và mã OTP được gửi qua máy chủ thư do hệ thống cấu hình; bên vận hành máy chủ thư có thể lưu lại theo điều khoản của họ.',
  'Trong CV, JD và câu trả lời, email và số điện thoại được che tự động khi nhận dạng được. Tên, địa chỉ và thông tin khác có thể vẫn còn; README GitHub, mã nộp (cả trong bài luyện) và phần giải thích bài lập trình được lưu nguyên văn, không che; README còn được gửi nguyên văn tới nhà cung cấp AI để lập chỉ mục. Hãy xoá thông tin nhạy cảm trước khi tải lên.',
  'Quản trị viên xem được bảng giám sát gộp mọi người dùng: trạng thái, mã lỗi, thời gian xử lý, số token, số lần bị chặn, cùng vai trò và cấp độ của phiên đang chờ duyệt. Bảng này không hiện email hay nội dung phỏng vấn.',
  'Người vận hành máy chủ và cơ sở dữ liệu có thể đọc dữ liệu đã lưu, gồm email và nội dung phỏng vấn.',
];
