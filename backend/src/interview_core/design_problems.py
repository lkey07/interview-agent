"""The problems of a system design interview: what the candidate hears, and what the interviewer knows.

They are written here, not by a model, so that they are right. A statement leaves out some facts on purpose: a
good candidate asks. There is no single right design, so the parts below say what any design has to answer, never
which product to use.
"""

from dataclasses import dataclass

from .live_problems import Difficulty, Fact


@dataclass(frozen=True)
class Need:
    """A question that any design for the problem has to answer."""
    need_id: str
    # For the report and the model: what is settled once the candidate covered it.
    what: dict[str, str]
    # Asked when they did not get to it on their own.
    ask: dict[str, str]


@dataclass(frozen=True)
class Deep:
    """A part to go into, and what a good answer contains."""
    deep_id: str
    ask: dict[str, str]
    points: tuple[dict[str, str], ...]

    def point_ids(self) -> list[str]:
        return [f'{self.deep_id}-{number}' for number in range(1, len(self.points) + 1)]


@dataclass(frozen=True)
class DesignProblem:
    problem_id: str
    difficulty: Difficulty
    # Groups of roles (design_planning.role_group); empty: every role.
    groups: frozenset[str]
    title: dict[str, str]
    # Read aloud as the opening; the statement stays on the screen.
    spoken: dict[str, str]
    statement: dict[str, str]
    facts: tuple[Fact, ...]
    needs: tuple[Need, ...]
    deeps: tuple[Deep, ...]
    # "What if ...?"
    changes: tuple[dict[str, str], ...]
    # One reasonable design, for the report.
    good: dict[str, str]


def _t(vi: str, en: str) -> dict[str, str]:
    return {'vi': vi, 'en': en}


DESIGN_PROBLEMS = (
    DesignProblem(
        'short-links', 'easy', frozenset(),
        _t('Rút gọn liên kết', 'Short links'),
        _t('Bạn hãy thiết kế một dịch vụ rút gọn liên kết: người dùng dán một địa chỉ dài và nhận về một địa chỉ ngắn.',
           'Design a service that shortens links: a user pastes a long address and gets a short one back.'),
        _t('Người dùng dán một địa chỉ web dài và nhận về một địa chỉ ngắn. Ai mở địa chỉ ngắn sẽ được đưa tới địa chỉ '
           'ban đầu.',
           'A user pastes a long web address and gets a short one. Whoever opens the short address is taken to the '
           'original one.'),
        (Fact('traffic', 'how many links are made or opened, how reads compare with writes',
              _t('Mỗi ngày khoảng một trăm nghìn liên kết mới và mười triệu lượt mở.',
                 'About a hundred thousand new links and ten million opens a day.'), needed=True),
         Fact('lifetime', 'how long a link lives, whether it expires',
              _t('Liên kết sống mãi, trừ khi người tạo xoá.', 'Links live forever unless their owner deletes them.')),
         Fact('custom', 'whether users may choose the short name themselves',
              _t('Bản đầu chưa cần cho người dùng tự đặt tên.', 'The first version does not need names chosen by users.')),
         Fact('stats', 'whether opens are counted or statistics shown',
              _t('Có, người tạo muốn biết liên kết được mở bao nhiêu lần, chậm vài phút cũng được.',
                 'Yes, owners want to know how often a link was opened; a few minutes late is fine.'), needed=True),
         Fact('speed', 'how fast opening a link must be',
              _t('Mở liên kết phải nhanh, người dùng không được cảm thấy chờ.',
                 'Opening a link must be fast; users should not notice a wait.'))),
        (Need('create', _t('Tạo mã ngắn thế nào', 'How a short code is made'),
              _t('Mã ngắn được tạo ra thế nào?', 'How is the short code made?')),
         Need('store', _t('Lưu liên kết ở đâu', 'Where the links are kept'),
              _t('Bạn lưu các liên kết ở đâu, với những trường gì?', 'Where do you keep the links, and with which fields?')),
         Need('open', _t('Đường đi khi mở liên kết', 'What happens when a link is opened'),
              _t('Khi ai đó mở địa chỉ ngắn thì chuyện gì xảy ra, từng bước?',
                 'What happens, step by step, when someone opens the short address?')),
         Need('count', _t('Đếm lượt mở', 'Counting the opens'),
              _t('Bạn đếm số lượt mở ở chỗ nào?', 'Where do you count the opens?'))),
        (Deep('codes', _t('Làm sao để hai liên kết không bao giờ nhận cùng một mã ngắn?',
                          'How do you make sure two links never get the same short code?'),
              (_t('Mã sinh từ số tăng dần, hoặc sinh ngẫu nhiên rồi kiểm tra trùng',
                  'Codes from an increasing number, or random ones that are checked for collisions'),
               _t('Ràng buộc duy nhất trong cơ sở dữ liệu để chặn trùng khi hai yêu cầu đến cùng lúc',
                  'A unique constraint in the database stops duplicates when two requests come at once'),
               _t('Độ dài mã đủ cho số liên kết dự kiến', 'A code length that is enough for the expected number of links'))),
         Deep('reads', _t('Lượt mở nhiều gấp trăm lần lượt tạo. Bạn làm gì để mở liên kết thật nhanh?',
                          'Links are opened a hundred times more than they are made. How do you make opening fast?'),
              (_t('Bộ nhớ đệm cho các liên kết hay mở', 'A cache for links that are opened often'),
               _t('Tra theo khoá hoặc chỉ mục trên mã ngắn', 'A lookup by key or an index on the short code'),
               _t('Xoá liên kết thì phải xoá cả trong bộ nhớ đệm', 'Deleting a link also removes it from the cache'))),
         Deep('counting', _t('Đếm lượt mở mà không làm chậm người đang mở, bạn làm thế nào?',
                             'How do you count opens without slowing down the person who opens the link?'),
              (_t('Chuyển hướng trước, ghi lượt mở sau hoặc qua hàng đợi',
                  'Redirect first; record the open afterwards or through a queue'),
               _t('Gộp nhiều lượt rồi mới ghi vào cơ sở dữ liệu', 'Many opens are added up before they are written'),
               _t('Chấp nhận con số chậm vài phút hoặc lệch chút ít', 'The number may be some minutes late or slightly off')))),
        (_t('Nếu bộ nhớ đệm bị hỏng giữa giờ cao điểm thì chuyện gì xảy ra với hệ thống của bạn?',
            'What happens to your system when the cache fails at the busiest hour?'),
         _t('Nếu có người dùng dịch vụ để phát tán liên kết lừa đảo thì bạn làm gì?',
            'What would you do when people use the service to spread phishing links?')),
        _t('Một dịch vụ web nhận yêu cầu tạo, sinh mã từ số tăng dần hoặc ngẫu nhiên có kiểm tra trùng, lưu mã và địa chỉ '
           'gốc vào cơ sở dữ liệu với mã là khoá. Khi mở, tra bộ nhớ đệm trước, không có thì tra cơ sở dữ liệu, rồi chuyển '
           'hướng ngay. Lượt mở được đẩy vào hàng đợi và cộng dồn định kỳ.',
           'A web service makes a code from an increasing number or at random with a collision check, and stores code and '
           'address in a database keyed by the code. Opening looks in a cache first, then in the database, and redirects at '
           'once. Opens go to a queue and are added up from time to time.')),
    DesignProblem(
        'photo-upload', 'easy', frozenset(),
        _t('Đăng và xem ảnh', 'Posting and viewing photos'),
        _t('Bạn hãy thiết kế phần đăng ảnh của một mạng xã hội nhỏ: người dùng tải ảnh từ điện thoại lên, bạn bè mở ra xem.',
           'Design photo posting for a small social network: users upload photos from their phone and friends look at them.'),
        _t('Người dùng tải ảnh từ điện thoại lên. Bạn bè của họ xem được ảnh đó trong một danh sách và mở từng ảnh ra xem lớn.',
           'Users upload photos from their phone. Their friends see the photos in a list and can open each one in full size.'),
        (Fact('traffic', 'how many users, uploads or views there are',
              _t('Khoảng một trăm nghìn người dùng mỗi ngày, hai trăm nghìn ảnh mới, vài triệu lượt xem.',
                 'About a hundred thousand daily users, two hundred thousand new photos and some million views.'), needed=True),
         Fact('size', 'how large photos are, which limits or formats there are',
              _t('Mỗi ảnh vài megabyte, tối đa mười.', 'A photo has a few megabytes, ten at most.'), needed=True),
         Fact('private', 'who may see a photo',
              _t('Chỉ bạn bè của người đăng được xem.', 'Only friends of the person who posted it.'), needed=True),
         Fact('delay', 'how soon a photo must be visible',
              _t('Ảnh hiện ra sau vài giây là được.', 'It may take a few seconds until the photo appears.')),
         Fact('delete', 'whether photos can be deleted',
              _t('Người đăng xoá được ảnh của mình.', 'People can delete their own photos.'))),
        (Need('upload', _t('Đường đi của ảnh khi tải lên', 'The way of a photo when it is uploaded'),
              _t('Khi người dùng bấm đăng, tấm ảnh đi qua những đâu?', 'When a user presses post, which way does the photo take?')),
         Need('files', _t('Lưu tệp ảnh ở đâu', 'Where the image files are kept'),
              _t('Bạn lưu tệp ảnh ở đâu?', 'Where do you keep the image files?')),
         Need('data', _t('Lưu thông tin về ảnh', 'What is kept about a photo'),
              _t('Ngoài tệp ảnh, bạn cần lưu những thông tin gì và ở đâu?',
                 'Besides the file, what do you store about a photo, and where?')),
         Need('view', _t('Hiện danh sách ảnh', 'Showing the list'),
              _t('Khi bạn bè mở danh sách, ứng dụng lấy ảnh về thế nào?', 'How does the app get the photos when a friend opens the list?'))),
        (Deep('sizes', _t('Danh sách có hai mươi ảnh, mỗi ảnh vài megabyte. Bạn làm gì để điện thoại mở nhanh?',
                          'The list shows twenty photos of a few megabytes each. How do you make it open fast on a phone?'),
              (_t('Tạo sẵn ảnh thu nhỏ, danh sách chỉ tải ảnh nhỏ', 'Smaller versions are made ahead; the list loads only those'),
               _t('Tải dần khi cuộn hoặc chia trang', 'Photos load while scrolling, or page by page'),
               _t('Ảnh được phục vụ từ CDN hoặc bộ nhớ đệm gần người dùng', 'A CDN or a cache near the user serves the photos'))),
         Deep('work', _t('Việc tạo ảnh thu nhỏ chạy ở đâu và khi nào?', 'Where and when are the smaller versions made?'),
              (_t('Chạy nền sau khi tải lên, không bắt người đăng chờ', 'In the background after the upload, so nobody waits for it'),
               _t('Dùng hàng đợi để giữ việc khi có quá nhiều ảnh cùng lúc', 'A queue holds the work when many photos come at once'),
               _t('Lỗi giữa chừng thì chạy lại được mà không hỏng ảnh gốc', 'A failed job can run again without harming the original'))),
         Deep('access', _t('Làm sao để người lạ có đường dẫn cũng không xem được ảnh?',
                           'How do you stop a stranger who has the link from seeing a photo?'),
              (_t('Máy chủ kiểm tra quan hệ bạn bè trước khi đưa ảnh', 'The server checks that they are friends before giving the photo'),
               _t('Đường dẫn có chữ ký và hết hạn', 'Links are signed and expire'),
               _t('Kho ảnh không mở công khai', 'The store of the files is not public')))),
        (_t('Mạng của người dùng yếu, đang tải ảnh thì đứt. Hệ thống của bạn xử lý thế nào?',
            'The connection breaks in the middle of an upload. What does your system do?'),
         _t('Sau một năm, kho ảnh lớn gấp hai mươi lần. Phần nào của thiết kế gặp vấn đề trước?',
            'After a year there are twenty times more photos. Which part of the design gets into trouble first?')),
        _t('Điện thoại xin máy chủ một đường dẫn tải lên rồi gửi thẳng tệp vào kho lưu tệp; cơ sở dữ liệu chỉ giữ thông tin '
           'về ảnh. Một việc chạy nền tạo ảnh thu nhỏ. Danh sách lấy thông tin theo trang, kiểm tra quan hệ bạn bè, rồi trả '
           'đường dẫn có hạn để tải ảnh nhỏ qua CDN.',
           'The phone asks the server for an upload link and sends the file straight to file storage; the database only keeps '
           'data about the photo. A background job makes smaller versions. The list is read page by page after checking that '
           'they are friends, and returns links that expire, served through a CDN.')),
    DesignProblem(
        'daily-report', 'easy', frozenset({'data', 'ai'}),
        _t('Báo cáo doanh số mỗi sáng', 'A sales report every morning'),
        _t('Một chuỗi cửa hàng muốn mỗi sáng có báo cáo doanh số của ngày hôm trước. Bạn hãy thiết kế hệ thống làm việc đó.',
           'A chain of shops wants a report every morning with the sales of the day before. Design a system for that.'),
        _t('Mỗi cửa hàng có máy bán hàng riêng ghi lại các hoá đơn. Mỗi sáng, quản lý cần mở được báo cáo doanh số hôm trước '
           'theo cửa hàng và theo nhóm hàng.',
           'Every shop has its own tills that record receipts. Each morning managers need a report of the sales of the day '
           'before, by shop and by product group.'),
        (Fact('volume', 'how many shops or receipts there are',
              _t('Hai trăm cửa hàng, tổng cộng khoảng nửa triệu hoá đơn mỗi ngày.',
                 'Two hundred shops with about half a million receipts a day in total.'), needed=True),
         Fact('source', 'how the data can be read from the shops, in which form',
              _t('Mỗi cửa hàng gửi được một tệp CSV vào cuối ngày.', 'Each shop can send a CSV file at the end of the day.'),
              needed=True),
         Fact('deadline', 'when the report must be ready',
              _t('Báo cáo phải có trước bảy giờ sáng.', 'The report must be there before seven in the morning.'), needed=True),
         Fact('late', 'whether files can be late, missing or wrong',
              _t('Có, đôi khi vài cửa hàng gửi muộn hoặc gửi lại tệp đã sửa.',
                 'Yes, sometimes a few shops send late or send a corrected file again.')),
         Fact('history', 'how far back people look',
              _t('Quản lý hay so với cùng kỳ năm trước.', 'Managers like to compare with the same time last year.'))),
        (Need('ingest', _t('Nhận dữ liệu từ cửa hàng', 'Getting the data from the shops'),
              _t('Tệp của các cửa hàng được nhận và giữ ở đâu?', 'Where do the files of the shops arrive, and where are they kept?')),
         Need('transform', _t('Làm sạch và tính toán', 'Cleaning and calculating'),
              _t('Từ tệp thô tới con số trong báo cáo thì qua những bước nào?',
                 'Which steps lead from the raw files to the numbers in the report?')),
         Need('model', _t('Bảng dữ liệu cho báo cáo', 'The tables behind the report'),
              _t('Bạn tổ chức các bảng dữ liệu thế nào?', 'How do you lay out the tables?')),
         Need('schedule', _t('Lịch chạy', 'When it runs'),
              _t('Cái gì khởi động việc tính báo cáo, và lúc nào?', 'What starts the calculation, and when?'))),
        (Deep('rerun', _t('Một cửa hàng gửi lại tệp đã sửa. Làm sao để doanh số không bị cộng hai lần?',
                          'A shop sends a corrected file again. How do you keep its sales from being counted twice?'),
              (_t('Chạy lại thì thay dữ liệu của ngày và cửa hàng đó, không cộng thêm',
                  'A rerun replaces the data of that day and shop instead of adding to it'),
               _t('Có khoá để nhận ra hoá đơn trùng', 'A key makes repeated receipts visible'),
               _t('Giữ tệp gốc để tính lại được', 'The original files are kept, so everything can be calculated again'))),
         Deep('quality', _t('Làm sao bạn biết con số trong báo cáo là đúng?', 'How do you know that the numbers in the report are right?'),
              (_t('Kiểm tra đủ tệp của mọi cửa hàng', 'It checks that every shop has sent its file'),
               _t('Kiểm tra giá trị bất thường: trống, âm, lệch xa ngày thường',
                  'It checks for odd values: empty, negative, far from a usual day'),
               _t('Có vấn đề thì báo người phụ trách và ghi rõ trên báo cáo',
                  'Problems are sent to somebody in charge and shown in the report'))),
         Deep('speed', _t('Quản lý so doanh số cả năm mà mở báo cáo chậm. Bạn làm gì?',
                          'Managers compare a whole year and the report opens slowly. What do you do?'),
              (_t('Tính sẵn bảng tổng hợp theo ngày', 'Daily totals are calculated ahead'),
               _t('Chia bảng theo ngày để chỉ đọc phần cần', 'Tables are partitioned by day, so only the needed part is read'),
               _t('Dùng cơ sở dữ liệu hợp cho phân tích, tách khỏi hệ thống bán hàng',
                  'A database made for analysis, apart from the one the tills use')))),
        (_t('Sáu giờ sáng, bước tính toán bị lỗi giữa chừng. Chuyện gì xảy ra tiếp theo?',
            'At six in the morning the calculation fails halfway. What happens next?'),
         _t('Giờ quản lý muốn thấy doanh số trong ngày, chậm nhất mười lăm phút. Bạn đổi những gì?',
            'Now managers want to see the sales of the same day, at most fifteen minutes old. What do you change?')),
        _t('Cửa hàng gửi tệp vào một kho tệp thô và giữ nguyên. Một lịch chạy ban đêm kiểm tra đủ tệp, làm sạch, bỏ trùng '
           'theo mã hoá đơn, rồi ghi đè dữ liệu của từng ngày và cửa hàng vào kho phân tích. Bảng tổng hợp theo ngày được '
           'tính sẵn cho báo cáo; thiếu tệp hay số lạ thì báo người phụ trách.',
           'Shops send files to raw storage, where they stay as they are. A nightly schedule checks that all files are there, '
           'cleans them, drops repeated receipts and overwrites the data of each day and shop in an analytical store. Daily '
           'totals are ready for the report; missing files or odd numbers alert somebody.')),
    DesignProblem(
        'order-notifications', 'medium', frozenset({'backend', 'devops'}),
        _t('Thông báo đơn hàng', 'Order notifications'),
        _t('Bạn hãy thiết kế hệ thống gửi thông báo cho một sàn bán hàng: đơn hàng đổi trạng thái thì khách nhận được tin.',
           'Design the notification system of an online shop: customers get a message whenever their order changes.'),
        _t('Khi đơn hàng được xác nhận, giao cho vận chuyển hoặc giao xong, khách nhận thông báo. Nhiều bộ phận khác của sàn '
           'cũng sẽ muốn gửi thông báo qua hệ thống này.',
           'Customers are notified when an order is confirmed, handed to the carrier and delivered. Other teams of the shop '
           'will want to send notifications through this system too.'),
        (Fact('channels', 'which channels are used, such as push, email or SMS',
              _t('Ba kênh: thông báo trên ứng dụng, email và tin nhắn SMS, gửi qua nhà cung cấp bên ngoài.',
                 'Three channels: push in the app, email and SMS, all sent through outside providers.'), needed=True),
         Fact('volume', 'how many messages there are, and at peak times',
              _t('Khoảng năm triệu tin mỗi ngày; ngày khuyến mãi gấp mười lần.',
                 'About five million messages a day, ten times that on sale days.'), needed=True),
         Fact('delay', 'how fast a message must arrive',
              _t('Trong vòng một phút là tốt; chậm hơn cũng không mất đơn.',
                 'Within a minute is good; later does no harm to the order.')),
         Fact('duplicates', 'whether a message may be lost or arrive twice',
              _t('Không được mất tin. Lặp thì khó chịu, nhất là SMS vì tốn tiền.',
                 'No message may be lost. Repeats are annoying, above all SMS, which costs money.'), needed=True),
         Fact('choices', 'whether customers can switch notifications off',
              _t('Khách chọn được kênh nào họ muốn nhận.', 'Customers choose the channels they want.'))),
        (Need('intake', _t('Nhận yêu cầu gửi', 'How a request to send comes in'),
              _t('Khi đơn hàng đổi trạng thái, hệ thống của bạn biết bằng cách nào?',
                 'When an order changes, how does your system learn about it?')),
         Need('queue', _t('Giữ tin khi quá tải', 'Holding messages under load'),
              _t('Lượng tin tăng gấp mười trong vài phút thì chúng nằm ở đâu?',
                 'When ten times more messages come within minutes, where do they wait?')),
         Need('send', _t('Gửi qua từng kênh', 'Sending through each channel'),
              _t('Phần nào thực sự gọi nhà cung cấp email hay SMS?', 'Which part actually calls the email or SMS provider?')),
         Need('data', _t('Lưu lựa chọn của khách và trạng thái tin', 'Keeping choices and the state of messages'),
              _t('Bạn lưu gì về mỗi tin và về lựa chọn của khách?',
                 'What do you store about each message and about the choices of customers?'))),
        (Deep('retry', _t('Nhà cung cấp SMS báo lỗi hoặc không trả lời. Bạn xử lý thế nào?',
                          'The SMS provider returns an error or does not answer. What do you do?'),
              (_t('Thử lại với khoảng chờ tăng dần, có giới hạn số lần', 'Retries with growing waits, and a limit'),
               _t('Tin hỏng nhiều lần được để riêng để xem lại', 'Messages that keep failing are set aside for inspection'),
               _t('Phân biệt lỗi tạm thời với lỗi vĩnh viễn như số sai', 'Temporary errors are told from permanent ones such as a wrong number'))),
         Deep('once', _t('Làm sao để khách không nhận cùng một tin hai lần?', 'How do you keep a customer from getting the same message twice?'),
              (_t('Mỗi tin có mã riêng, kiểm tra trước khi gửi', 'Each message has its own key that is checked before sending'),
               _t('Hàng đợi có thể giao một tin nhiều lần nên bên gửi phải chịu được lặp',
                  'A queue may deliver a message more than once, so the sender must cope with repeats'),
               _t('Lỗi ngay sau khi gửi thì không chắc đã gửi chưa: phải chọn chịu mất hay chịu lặp',
                  'After a failure right after sending nobody knows whether it went out: one has to choose between loss and repeats'))),
         Deep('fair', _t('Một chiến dịch quảng cáo đẩy vào ba triệu tin. Làm sao để tin giao hàng không bị chậm?',
                         'A campaign puts in three million messages. How do you keep the delivery messages from waiting?'),
              (_t('Tách hàng đợi hoặc mức ưu tiên cho tin quan trọng', 'Separate queues or priorities for what matters'),
               _t('Giới hạn tốc độ theo từng bên gửi và từng nhà cung cấp', 'Rate limits per sender and per provider'),
               _t('Tăng số tiến trình gửi theo độ dài hàng đợi', 'More senders run when the queue grows')))),
        (_t('Nhà cung cấp email ngừng hoạt động ba tiếng. Hệ thống của bạn trông thế nào trong ba tiếng đó và ngay sau đó?',
            'The email provider is down for three hours. What does your system look like during that time and right after?'),
         _t('Bạn sẽ theo dõi những con số nào để biết hệ thống đang ổn?', 'Which numbers would you watch to know that the system is well?')),
        _t('Các bộ phận gửi sự kiện vào một dịch vụ thông báo. Dịch vụ xem lựa chọn của khách, tạo tin có mã riêng và đẩy vào '
           'hàng đợi riêng cho từng kênh, tin quan trọng có ưu tiên. Tiến trình gửi gọi nhà cung cấp, thử lại có giới hạn, ghi '
           'trạng thái và kiểm tra mã để không gửi lặp. Tin hỏng hẳn được để riêng.',
           'Teams send events to a notification service. It reads the choices of the customer, creates messages with their own '
           'key and puts them into a queue per channel, with priority for what matters. Senders call the providers, retry with '
           'a limit, record the state and check the key against repeats. Hopeless messages are set aside.')),
    DesignProblem(
        'support-chat', 'medium', frozenset({'backend', 'frontend'}),
        _t('Trò chuyện với nhân viên hỗ trợ', 'Chat with support'),
        _t('Bạn hãy thiết kế khung trò chuyện trên một trang bán hàng, nơi khách nhắn tin trực tiếp với nhân viên hỗ trợ.',
           'Design the chat of an online shop in which customers write with support staff.'),
        _t('Khách mở khung trò chuyện trên trang web và nhắn tin. Một nhân viên nhận cuộc trò chuyện và trả lời. Cả hai thấy tin '
           'của nhau gần như ngay lập tức.',
           'Customers open a chat on the website and write. A member of staff picks up the conversation and answers. Both see '
           'the messages of the other almost at once.'),
        (Fact('volume', 'how many conversations or messages there are at once',
              _t('Lúc cao điểm có khoảng năm nghìn cuộc trò chuyện cùng lúc, ba trăm nhân viên.',
                 'At peak times about five thousand conversations at once, with three hundred staff.'), needed=True),
         Fact('history', 'whether the history is kept, or continued on another device',
              _t('Có, khách mở lại trên máy khác vẫn thấy tin cũ, giữ một năm.',
                 'Yes, customers find old messages on another device too; they are kept for a year.'), needed=True),
         Fact('order', 'whether messages may be lost or out of order',
              _t('Không được mất tin và phải đúng thứ tự trong một cuộc trò chuyện.',
                 'No message may be lost, and the order within a conversation must hold.'), needed=True),
         Fact('files', 'whether pictures or files can be sent',
              _t('Bản đầu chỉ có chữ.', 'The first version is text only.')),
         Fact('guests', 'whether customers have to log in',
              _t('Khách chưa đăng nhập cũng nhắn được.', 'Customers can write without logging in.'))),
        (Need('connection', _t('Cách tin tới ngay lập tức', 'How messages arrive at once'),
              _t('Tin của nhân viên hiện ra trên màn hình của khách bằng cách nào?',
                 'How does a message from the staff get onto the screen of the customer?')),
         Need('store', _t('Lưu tin nhắn', 'Keeping the messages'),
              _t('Tin nhắn được lưu ở đâu, và lưu lúc nào?', 'Where are messages stored, and at which moment?')),
         Need('assign', _t('Chia cuộc trò chuyện cho nhân viên', 'Giving conversations to staff'),
              _t('Một cuộc trò chuyện mới tới tay nhân viên nào, theo cách gì?',
                 'Which member of staff gets a new conversation, and how?')),
         Need('client', _t('Khung trò chuyện trên trình duyệt', 'The chat in the browser'),
              _t('Khung trò chuyện trên trình duyệt giữ những trạng thái gì?', 'What state does the chat in the browser keep?'))),
        (Deep('reconnect', _t('Khách mất mạng ba mươi giây rồi có lại. Làm sao để không thiếu tin nào?',
                              'A customer is offline for thirty seconds. How do you make sure no message is missing afterwards?'),
              (_t('Kết nối lại rồi lấy các tin sau tin cuối đã nhận', 'After reconnecting it asks for everything after the last message it has'),
               _t('Tin gửi lúc mất mạng được giữ lại và gửi lại', 'Messages written while offline are kept and sent again'),
               _t('Mỗi tin có mã để gửi lại không thành hai tin', 'Each message has an id, so sending again does not make two'))),
         Deep('servers', _t('Khách và nhân viên nối vào hai máy chủ khác nhau. Tin đi từ người này sang người kia thế nào?',
                            'The customer and the staff member are connected to two different servers. How does a message get across?'),
              (_t('Một kênh trung gian giữa các máy chủ, như pub/sub', 'A channel between the servers, such as pub/sub'),
               _t('Ghi tin vào cơ sở dữ liệu trước khi báo đã gửi', 'A message is stored before it counts as sent'),
               _t('Máy chủ hỏng thì khách nối sang máy khác', 'When a server fails its customers connect to another one'))),
         Deep('order', _t('Bạn giữ đúng thứ tự tin trong một cuộc trò chuyện bằng cách nào?',
                          'How do you keep the messages of a conversation in order?'),
              (_t('Máy chủ đánh số thứ tự theo từng cuộc trò chuyện', 'The server numbers the messages of each conversation'),
               _t('Không dựa vào đồng hồ của máy khách', 'The clocks of the clients are not trusted'),
               _t('Màn hình hiện tin đang gửi rồi xếp lại theo số của máy chủ',
                  'The screen shows a message as pending and then places it by the number of the server')))),
        (_t('Một máy chủ đang giữ hai nghìn kết nối bị khởi động lại. Chuyện gì xảy ra trong phút tiếp theo?',
            'A server with two thousand connections restarts. What happens in the next minute?'),
         _t('Giờ muốn cho AI trả lời trước, bí thì chuyển sang nhân viên. Bạn đặt phần đó vào đâu?',
            'Now an AI should answer first and hand over to staff when it is stuck. Where do you put that?')),
        _t('Trình duyệt giữ một kết nối WebSocket tới máy chủ trò chuyện. Tin được ghi vào cơ sở dữ liệu với số thứ tự theo '
           'cuộc trò chuyện, rồi phát qua kênh pub/sub tới máy chủ đang giữ người kia. Mất mạng thì nối lại và lấy các tin sau '
           'số cuối cùng. Một phần riêng chia cuộc trò chuyện mới cho nhân viên đang rảnh.',
           'The browser keeps a WebSocket to a chat server. A message is stored with its number in the conversation and then '
           'goes through pub/sub to the server that holds the other person. After a break the client reconnects and asks for '
           'everything after its last number. A separate part gives new conversations to staff who are free.')),
    DesignProblem(
        'search-box', 'medium', frozenset({'frontend', 'backend'}),
        _t('Ô tìm kiếm có gợi ý', 'A search box with suggestions'),
        _t('Bạn hãy thiết kế ô tìm kiếm của một trang bán hàng: gõ vài chữ là thấy ngay các gợi ý sản phẩm.',
           'Design the search box of an online shop: after a few letters it shows suggested products.'),
        _t('Người dùng gõ vào ô tìm kiếm và thấy danh sách gợi ý đổi theo từng chữ. Chọn một gợi ý thì mở trang sản phẩm đó.',
           'Users type into the search box and see suggestions that change with every letter. Choosing one opens the page of '
           'that product.'),
        (Fact('volume', 'how many products or searches there are',
              _t('Hai triệu sản phẩm, lúc cao điểm khoảng hai nghìn lượt gõ mỗi giây.',
                 'Two million products and about two thousand keystrokes a second at peak times.'), needed=True),
         Fact('speed', 'how fast suggestions must appear',
              _t('Dưới hai trăm mili giây thì người dùng thấy là ngay lập tức.',
                 'Under two hundred milliseconds feels immediate.'), needed=True),
         Fact('typing', 'whether typing errors or Vietnamese without accents must work',
              _t('Có, gõ không dấu hay sai một chữ vẫn phải ra.', 'Yes, missing accents or one wrong letter must still find it.'),
              needed=True),
         Fact('devices', 'which devices or accessibility needs count',
              _t('Phần lớn dùng điện thoại; phải dùng được bằng bàn phím và trình đọc màn hình.',
                 'Most use phones; it must also work with a keyboard and a screen reader.')),
         Fact('fresh', 'how soon new products or prices must show',
              _t('Sản phẩm mới hiện sau vài phút là được.', 'New products may take some minutes to appear.'))),
        (Need('component', _t('Ô tìm kiếm và trạng thái của nó', 'The search box and its state'),
              _t('Ô tìm kiếm trên trình duyệt giữ những trạng thái nào?', 'Which state does the search box in the browser keep?')),
         Need('requests', _t('Khi nào gọi máy chủ', 'When the server is called'),
              _t('Người dùng gõ mười chữ thì có bao nhiêu lần gọi máy chủ?',
                 'When a user types ten letters, how many calls does the server get?')),
         Need('api', _t('Dữ liệu máy chủ trả về', 'What the server returns'),
              _t('Máy chủ nhận gì và trả về gì cho mỗi lần gợi ý?', 'What does the server receive and return for a suggestion?')),
         Need('index', _t('Tìm trong hai triệu sản phẩm', 'Searching two million products'),
              _t('Phía sau máy chủ, bạn tìm trong từng ấy sản phẩm bằng gì?', 'Behind the server, what searches that many products?'))),
        (Deep('races', _t('Kết quả của chữ “áo” về sau kết quả của chữ “áo khoác”. Màn hình sẽ hiện gì?',
                          'The result for "coa" arrives after the result for "coat". What does the screen show?'),
              (_t('Bỏ kết quả cũ, chỉ hiện kết quả của chữ đang có trong ô', 'Old results are dropped; only those for the current text show'),
               _t('Huỷ lần gọi trước khi gọi lần mới', 'The earlier request is cancelled when a new one starts'),
               _t('Chờ người dùng ngừng gõ một chút rồi mới gọi', 'It waits until the user stops typing for a moment'))),
         Deep('cache', _t('Bạn dùng bộ nhớ đệm ở những chỗ nào, và khi nào dữ liệu trong đó hết đúng?',
                          'Where do you cache, and when does what is in the cache stop being right?'),
              (_t('Đệm trên trình duyệt cho chữ đã gõ rồi', 'A cache in the browser for text that was typed before'),
               _t('Đệm ở máy chủ cho các chữ hay gõ', 'A cache on the server for frequent text'),
               _t('Đặt hạn cho dữ liệu đệm hợp với việc sản phẩm đổi sau vài phút',
                  'Entries expire in line with products changing every few minutes'))),
         Deep('states', _t('Ngoài lúc có kết quả, ô tìm kiếm còn phải hiện những tình huống nào?',
                           'Besides showing results, which other situations must the search box handle?'),
              (_t('Đang tải, không có kết quả, và lỗi mạng', 'Loading, no results, and a network error'),
               _t('Dùng phím mũi tên, Enter, Escape để chọn và đóng', 'Arrow keys, Enter and Escape choose and close'),
               _t('Báo số gợi ý cho trình đọc màn hình', 'A screen reader is told how many suggestions there are')))),
        (_t('Dịch vụ tìm kiếm phía sau bị chậm tới ba giây. Người dùng thấy gì?',
            'The search service behind it takes three seconds. What do users see?'),
         _t('Muốn gợi ý hợp với từng người dùng hơn thì bạn đổi gì, và mất gì?',
            'To fit suggestions to each user, what would you change, and what would it cost?')),
        _t('Ô tìm kiếm chờ khoảng hai trăm mili giây sau khi ngừng gõ, huỷ lần gọi cũ và chỉ hiện kết quả của chữ hiện tại. '
           'Trình duyệt và máy chủ đều có bộ nhớ đệm hết hạn sau vài phút. Máy chủ hỏi một chỉ mục tìm kiếm riêng, đã bỏ dấu '
           'và chịu được gõ sai, được cập nhật từ cơ sở dữ liệu sản phẩm. Có đủ trạng thái đang tải, trống, lỗi và dùng được '
           'bằng bàn phím.',
           'The box waits a moment after typing stops, cancels the earlier request and only shows results for the current text. '
           'Browser and server both cache for a few minutes. The server asks a separate search index that ignores accents and '
           'tolerates typing errors and is updated from the product database. Loading, empty and error states exist and the '
           'keyboard works.')),
    DesignProblem(
        'document-assistant', 'medium', frozenset({'ai'}),
        _t('Trợ lý hỏi đáp tài liệu nội bộ', 'An assistant for company documents'),
        _t('Bạn hãy thiết kế một trợ lý AI trả lời câu hỏi của nhân viên dựa trên tài liệu nội bộ của công ty.',
           'Design an AI assistant that answers questions of employees from the documents of their company.'),
        _t('Nhân viên hỏi bằng lời thường, ví dụ “nghỉ phép năm được mấy ngày”. Trợ lý trả lời dựa trên tài liệu của công ty '
           'và chỉ ra câu trả lời lấy từ đâu.',
           'Employees ask in plain words, such as "how many days of leave do I have". The assistant answers from the documents '
           'of the company and shows where the answer comes from.'),
        (Fact('volume', 'how many documents, users or questions there are',
              _t('Năm mươi nghìn tài liệu, hai nghìn nhân viên, khoảng mười nghìn câu hỏi mỗi ngày.',
                 'Fifty thousand documents, two thousand employees, about ten thousand questions a day.'), needed=True),
         Fact('access', 'whether everybody may read every document',
              _t('Không, mỗi người chỉ được thấy tài liệu của phòng mình và tài liệu chung.',
                 'No, people may only see shared documents and those of their own department.'), needed=True),
         Fact('changes', 'how often documents change',
              _t('Mỗi ngày có vài trăm tài liệu mới hoặc được sửa; câu trả lời phải theo bản mới trong vòng một giờ.',
                 'Some hundred documents are new or changed every day; answers must follow within an hour.'), needed=True),
         Fact('formats', 'which file formats or languages there are',
              _t('Chủ yếu là PDF và Word, tiếng Việt lẫn tiếng Anh, có cả bản quét.',
                 'Mostly PDF and Word, in Vietnamese and English, some of them scanned.')),
         Fact('speed', 'how fast an answer must come, or what it may cost',
              _t('Chữ đầu tiên nên hiện trong khoảng hai giây.', 'The first words should show within about two seconds.'))),
        (Need('ingest', _t('Đưa tài liệu vào hệ thống', 'Getting the documents in'),
              _t('Một tệp PDF mới đi qua những bước nào trước khi hỏi được?',
                 'Which steps does a new PDF go through before it can be asked about?')),
         Need('retrieve', _t('Tìm đoạn liên quan', 'Finding the right passages'),
              _t('Có câu hỏi rồi, bạn tìm đúng đoạn tài liệu bằng cách nào?', 'Given a question, how do you find the right passages?')),
         Need('answer', _t('Viết câu trả lời', 'Writing the answer'),
              _t('Mô hình ngôn ngữ nhận những gì để viết câu trả lời?', 'What does the language model get in order to write the answer?')),
         Need('rights', _t('Quyền xem tài liệu', 'Who may see what'),
              _t('Quyền xem của từng người được kiểm tra ở chỗ nào?', 'Where are the rights of each person checked?'))),
        (Deep('wrong', _t('Trợ lý trả lời rất tự tin nhưng sai. Bạn làm gì để bớt chuyện đó?',
                          'The assistant gives a confident but wrong answer. What do you do to make that rarer?'),
              (_t('Chỉ trả lời từ đoạn tìm được, kèm trích dẫn kiểm tra được', 'It answers only from retrieved passages, with citations one can check'),
               _t('Không tìm thấy đoạn phù hợp thì nói là không biết', 'It says it does not know when no passage fits'),
               _t('Tìm lỗi ở khâu tìm kiếm trước, vì sai đoạn thì viết đúng cũng sai',
                  'It looks at retrieval first, since a wrong passage makes any answer wrong'))),
         Deep('measure', _t('Làm sao bạn biết bản sửa hôm nay làm trợ lý tốt lên chứ không tệ đi?',
                            'How do you know that a change made the assistant better and not worse?'),
              (_t('Một bộ câu hỏi có đáp án chuẩn, chạy lại sau mỗi lần sửa', 'A set of questions with known answers that is run after every change'),
               _t('Đo riêng khâu tìm kiếm và khâu trả lời', 'Retrieval and answers are measured apart'),
               _t('Thu phản hồi thật của người dùng để bổ sung bộ câu hỏi', 'Feedback from real users adds to the set'))),
         Deep('chunks', _t('Bạn chia tài liệu thành các đoạn thế nào, và chia sai thì hậu quả là gì?',
                           'How do you split documents into passages, and what goes wrong with a bad split?'),
              (_t('Chia theo mục hoặc đoạn văn, giữ tiêu đề đi kèm', 'By section or paragraph, with the heading kept'),
               _t('Đoạn quá ngắn mất ngữ cảnh, quá dài thì loãng', 'Too short loses context, too long blurs the meaning'),
               _t('Bảng và bản quét cần cách đọc riêng', 'Tables and scans need their own reading')))),
        (_t('Một nhân viên chuyển phòng, và một tài liệu vừa bị thu hồi. Bao lâu thì câu trả lời đổi theo, và vì sao?',
            'An employee changes department and a document is withdrawn. How soon do answers follow, and why?'),
         _t('Chi phí gọi mô hình tăng gấp năm lần. Bạn cắt ở đâu trước?', 'The cost of the model grows five times. Where do you cut first?')),
        _t('Tài liệu mới được đọc chữ, chia theo mục, tính vector và lưu cùng quyền xem. Khi có câu hỏi, hệ thống lọc theo '
           'quyền ngay lúc tìm, kết hợp tìm theo nghĩa và theo từ khoá, xếp hạng lại rồi đưa vài đoạn tốt nhất cho mô hình '
           'viết câu trả lời có trích dẫn. Không đủ căn cứ thì nói không biết. Một bộ câu hỏi chuẩn đo riêng khâu tìm và khâu '
           'trả lời.',
           'New documents are read, split by section, embedded and stored with their access rights. A question is searched by '
           'meaning and by keywords with the rights applied in the search itself, results are reranked and the best passages go '
           'to the model, which answers with citations or says it does not know. A fixed set of questions measures retrieval '
           'and answers apart.')),
    DesignProblem(
        'comment-moderation', 'medium', frozenset({'ai'}),
        _t('Lọc bình luận xấu', 'Filtering harmful comments'),
        _t('Bạn hãy thiết kế hệ thống tự phát hiện bình luận xúc phạm và lừa đảo trên một trang tin tức.',
           'Design a system that finds insulting and fraudulent comments on a news site.'),
        _t('Người đọc viết bình luận dưới bài báo. Hệ thống phải phát hiện bình luận xúc phạm hoặc lừa đảo và xử lý chúng.',
           'Readers comment on articles. The system has to find comments that insult or defraud and deal with them.'),
        (Fact('volume', 'how many comments there are',
              _t('Khoảng ba trăm nghìn bình luận mỗi ngày, chừng ba phần trăm là xấu.',
                 'About three hundred thousand comments a day, some three percent of them harmful.'), needed=True),
         Fact('timing', 'whether a comment is checked before or after it shows',
              _t('Bình luận hiện ra trong vài giây, nên phải kiểm tra kịp trước khi hiện.',
                 'Comments show within seconds, so they must be checked before that.'), needed=True),
         Fact('people', 'whether people can check cases, or how many moderators there are',
              _t('Có mười người kiểm duyệt, mỗi người xem được khoảng năm trăm bình luận một ngày.',
                 'There are ten moderators who can each look at about five hundred comments a day.'), needed=True),
         Fact('data', 'which labelled data exists',
              _t('Có hai mươi nghìn bình luận đã được người kiểm duyệt gắn nhãn.',
                 'Twenty thousand comments have been labelled by moderators.')),
         Fact('errors', 'which mistake is worse, blocking a good comment or missing a bad one',
              _t('Lọt bình luận lừa đảo là tệ nhất; chặn nhầm thì người viết khiếu nại được.',
                 'Missing fraud is the worst; people can appeal when a good comment is blocked.'))),
        (Need('path', _t('Đường đi của một bình luận', 'The way of a comment'),
              _t('Từ lúc bấm gửi tới lúc hiện ra, một bình luận đi qua những bước nào?',
                 'Which steps does a comment go through from sending to showing?')),
         Need('model', _t('Mô hình phân loại', 'The model that classifies'),
              _t('Bạn dùng mô hình gì để phân loại, và vì sao bắt đầu với nó?',
                 'Which kind of model classifies the comments, and why start with it?')),
         Need('review', _t('Chỗ cho người kiểm duyệt', 'Where people come in'),
              _t('Bình luận nào thì tới tay người kiểm duyệt?', 'Which comments go to the moderators?')),
         Need('learn', _t('Dữ liệu để học tiếp', 'Data to learn from'),
              _t('Mô hình học tiếp từ dữ liệu nào sau khi chạy thật?', 'From which data does the model keep learning once it runs?'))),
        (Deep('metric', _t('Chỉ ba phần trăm bình luận là xấu. Bạn dùng con số nào để biết mô hình tốt?',
                           'Only three percent of the comments are harmful. Which numbers tell you that the model is good?'),
              (_t('Độ chính xác chung vô nghĩa khi dữ liệu lệch', 'Plain accuracy means little with such rare cases'),
               _t('Dùng precision và recall, tách theo từng loại', 'Precision and recall, for each kind on its own'),
               _t('Ngưỡng chọn theo sức xem của người kiểm duyệt và mức hại của từng lỗi',
                  'The threshold follows what moderators can handle and how bad each mistake is'))),
         Deep('drift', _t('Sau ba tháng, người xấu đổi cách viết để qua mặt. Bạn nhận ra và xử lý thế nào?',
                          'After three months people write differently to get around it. How do you notice and react?'),
              (_t('Theo dõi tỉ lệ chặn, tỉ lệ khiếu nại đúng và lấy mẫu ngẫu nhiên để người xem',
                  'It watches the share blocked, appeals that were right, and random samples checked by people'),
               _t('Huấn luyện lại định kỳ với ca mới do người gắn nhãn', 'It is retrained with new cases labelled by people'),
               _t('Luật nhanh để chặn mẫu mới trong lúc chờ mô hình', 'Quick rules stop a new pattern while the model catches up'))),
         Deep('release', _t('Bạn có mô hình mới. Đưa nó vào chạy thật thế nào cho an toàn?',
                            'You have a new model. How do you put it into use safely?'),
              (_t('Chạy song song, chỉ ghi kết quả để so với bản cũ', 'It runs beside the old one and only records its results'),
               _t('Mở dần cho một phần lưu lượng', 'It gets a small share of the traffic first'),
               _t('Quay lại bản cũ được ngay', 'Going back to the old model is quick')))),
        (_t('Dịch vụ chạy mô hình ngừng hoạt động mười phút. Bình luận mới thì sao?',
            'The service that runs the model is down for ten minutes. What happens to new comments?'),
         _t('Trang mở thêm tiếng Anh và tiếng Thái. Bạn đổi những gì?', 'The site adds English and Thai. What do you change?')),
        _t('Bình luận qua vài luật nhanh rồi tới một mô hình phân loại nhẹ. Điểm rất cao thì chặn, rất thấp thì hiện, ở giữa '
           'thì xếp hàng cho người kiểm duyệt, số lượng vừa sức họ. Quyết định của người và khiếu nại thành nhãn mới để huấn '
           'luyện lại. Theo dõi precision, recall theo từng loại và mẫu ngẫu nhiên; mô hình mới chạy song song trước khi thay.',
           'A comment passes some quick rules and a light classifier. A very high score blocks it, a very low one shows it, and '
           'those between wait for moderators, as many as they can handle. Their decisions and appeals become new labels. '
           'Precision and recall per kind and random samples are watched; a new model first runs beside the old one.')),
    DesignProblem(
        'click-events', 'medium', frozenset({'data', 'devops'}),
        _t('Thu thập lượt bấm của người dùng', 'Collecting clicks'),
        _t('Bạn hãy thiết kế đường ống dữ liệu thu thập lượt bấm và lượt xem của một ứng dụng bán hàng để phân tích.',
           'Design a data pipeline that collects clicks and page views of a shopping app for analysis.'),
        _t('Ứng dụng ghi lại mỗi lần người dùng xem một trang hoặc bấm một nút. Nhóm phân tích cần dữ liệu đó để biết người dùng '
           'rời đi ở bước nào.',
           'The app records every page view and every tap. Analysts need the data to see at which step users leave.'),
        (Fact('volume', 'how many events there are, and at peak times',
              _t('Khoảng năm trăm triệu sự kiện mỗi ngày, lúc cao điểm hai mươi nghìn sự kiện mỗi giây.',
                 'About five hundred million events a day, twenty thousand a second at peak times.'), needed=True),
         Fact('delay', 'how fresh the data must be',
              _t('Bảng theo dõi trong ngày chậm tối đa năm phút; phân tích sâu thì hôm sau có cũng được.',
                 'The live dashboard may be five minutes behind; deeper analysis can wait until the next day.'), needed=True),
         Fact('loss', 'whether events may be lost or repeated',
              _t('Mất một phần nghìn thì chấp nhận được, nhưng không được đếm lặp.',
                 'Losing one in a thousand is acceptable, but nothing may be counted twice.'), needed=True),
         Fact('offline', 'whether events can arrive late',
              _t('Có, điện thoại mất mạng thì gửi sau, có khi trễ cả ngày.',
                 'Yes, phones without a connection send later, sometimes a day later.')),
         Fact('privacy', 'whether the data is personal, or how long it is kept',
              _t('Có mã người dùng; dữ liệu thô chỉ được giữ chín mươi ngày.',
                 'It carries user ids; raw data may only be kept for ninety days.'))),
        (Need('collect', _t('Nhận sự kiện từ ứng dụng', 'Getting events from the app'),
              _t('Sự kiện đi từ điện thoại tới máy chủ của bạn thế nào?', 'How do events get from the phone to your servers?')),
         Need('buffer', _t('Đệm giữa nơi nhận và nơi xử lý', 'A buffer between receiving and processing'),
              _t('Phần xử lý bị chậm thì các sự kiện đang tới nằm ở đâu?', 'When processing is slow, where do incoming events wait?')),
         Need('store', _t('Kho dữ liệu thô và kho phân tích', 'Raw and analytical storage'),
              _t('Dữ liệu cuối cùng nằm ở đâu, dưới dạng nào?', 'Where does the data end up, and in which form?')),
         Need('serve', _t('Hai cách dùng: trong ngày và phân tích sâu', 'Two uses: live and in depth'),
              _t('Bảng theo dõi trong ngày lấy số từ đâu?', 'Where does the live dashboard get its numbers from?'))),
        (Deep('twice', _t('Điện thoại gửi lại một gói sự kiện vì tưởng chưa tới. Làm sao để không đếm lặp?',
                          'A phone sends a batch again because it thinks it did not arrive. How do you avoid counting it twice?'),
              (_t('Mỗi sự kiện có mã sinh từ điện thoại', 'Every event has an id made on the phone'),
               _t('Bỏ trùng theo mã trong một khoảng thời gian', 'Repeats are dropped by id within a time window'),
               _t('Ghi vào kho sao cho chạy lại không thêm dòng', 'Writing again does not add rows'))),
         Deep('late', _t('Sự kiện của hôm qua tới vào hôm nay. Con số hôm qua có đổi không, và đổi thế nào?',
                         'Events of yesterday arrive today. Do the numbers of yesterday change, and how?'),
              (_t('Phân biệt giờ xảy ra với giờ nhận', 'The time it happened is kept apart from the time it arrived'),
               _t('Chờ trễ tới một mức rồi chốt, hoặc tính lại ngày cũ', 'It waits up to a limit, or calculates the old day again'),
               _t('Người dùng số liệu biết con số nào còn có thể đổi', 'People who use the numbers know which may still change'))),
         Deep('schema', _t('Nhóm ứng dụng đổi tên một trường mà không báo. Hệ thống của bạn sẽ ra sao?',
                           'The app team renames a field without telling anybody. What happens to your system?'),
              (_t('Quy ước cấu trúc sự kiện có phiên bản và được kiểm tra khi nhận', 'Events follow a versioned schema that is checked on arrival'),
               _t('Sự kiện sai được để riêng, không làm dừng đường ống', 'Bad events are set aside and do not stop the pipeline'),
               _t('Có cảnh báo khi số lượng hoặc tỉ lệ trống lệch bất thường', 'Odd counts or shares of empty values raise an alert')))),
        (_t('Đêm khuyến mãi, lượng sự kiện tăng gấp mười trong một giờ. Phần nào quá tải trước, và bạn làm gì?',
            'On a sale night events grow tenfold within an hour. What is overloaded first, and what do you do?'),
         _t('Một người dùng yêu cầu xoá hết dữ liệu của họ. Bạn làm được không, bằng cách nào?',
            'A user asks for all of their data to be deleted. Can you do it, and how?')),
        _t('Ứng dụng gom sự kiện có mã riêng và gửi theo gói tới một điểm nhận nhẹ, nơi kiểm tra cấu trúc rồi đẩy vào hàng '
           'đợi dạng nhật ký như Kafka. Một nhánh cộng dồn theo phút cho bảng theo dõi, một nhánh ghi tệp thô chia theo ngày '
           'xảy ra. Mỗi đêm dữ liệu được bỏ trùng, tính lại cả ngày bị trễ và đưa vào kho phân tích. Dữ liệu thô tự xoá sau '
           'chín mươi ngày.',
           'The app sends events with their own ids in batches to a light endpoint that checks the schema and appends them to a '
           'log such as Kafka. One branch adds up minutes for the dashboard, the other writes raw files by the day it happened. '
           'At night repeats are dropped, late days are calculated again and the result goes to the analytical store. Raw data '
           'expires after ninety days.')),
    DesignProblem(
        'central-logs', 'medium', frozenset({'devops', 'data'}),
        _t('Gom nhật ký và cảnh báo', 'Central logs and alerts'),
        _t('Bạn hãy thiết kế hệ thống gom nhật ký của nhiều dịch vụ về một chỗ, tìm được nhanh và báo khi có sự cố.',
           'Design a system that gathers the logs of many services in one place, makes them searchable and alerts on trouble.'),
        _t('Công ty có nhiều dịch vụ chạy trên nhiều máy. Khi có lỗi, kỹ sư đang phải vào từng máy để đọc nhật ký. Họ cần một '
           'chỗ để tìm và được báo khi có sự cố.',
           'The company runs many services on many machines. When something fails, engineers go to each machine to read its logs. '
           'They need one place to search, and alerts when there is trouble.'),
        (Fact('volume', 'how many services, machines or how much log data there is',
              _t('Tám mươi dịch vụ trên bốn trăm máy, khoảng hai terabyte nhật ký mỗi ngày.',
                 'Eighty services on four hundred machines with about two terabytes of logs a day.'), needed=True),
         Fact('keep', 'how long logs are kept',
              _t('Tìm nhanh trong mười bốn ngày gần nhất; giữ một năm để kiểm toán.',
                 'Fast search over the last fourteen days, and a year of storage for audits.'), needed=True),
         Fact('delay', 'how soon logs must be searchable or alerts must come',
              _t('Tìm được sau khoảng một phút; cảnh báo trong vòng hai phút.',
                 'Searchable after about a minute; alerts within two minutes.'), needed=True),
         Fact('secrets', 'whether logs contain personal data or secrets',
              _t('Có khi lẫn email và mã truy cập, không được để lộ.',
                 'Sometimes emails and access tokens slip in; they must not leak.')),
         Fact('format', 'whether the services log in one format',
              _t('Không, mỗi nhóm ghi một kiểu.', 'No, every team writes them in its own way.'))),
        (Need('ship', _t('Lấy nhật ký ra khỏi máy', 'Getting logs off the machines'),
              _t('Nhật ký rời khỏi từng máy bằng cách nào?', 'How do the logs leave each machine?')),
         Need('buffer', _t('Đệm và xử lý ở giữa', 'Buffering and processing in between'),
              _t('Giữa các máy và nơi lưu có gì không, và để làm gì?', 'What stands between the machines and the storage, and why?')),
         Need('store', _t('Lưu để tìm nhanh và lưu lâu dài', 'Storage for fast search and for long keeping'),
              _t('Bạn lưu hai terabyte mỗi ngày ở đâu?', 'Where do you keep two terabytes a day?')),
         Need('alert', _t('Phát hiện sự cố và báo', 'Noticing trouble and telling people'),
              _t('Cái gì quyết định rằng đang có sự cố, và báo cho ai?', 'What decides that there is trouble, and who is told?'))),
        (Deep('noise', _t('Kỹ sư nhận hai trăm cảnh báo mỗi đêm và bắt đầu lờ đi. Bạn sửa thế nào?',
                          'Engineers get two hundred alerts a night and start to ignore them. How do you fix that?'),
              (_t('Báo theo điều người dùng cảm thấy, như tỉ lệ lỗi hay độ trễ, thay vì từng dòng lỗi',
                  'Alerts follow what users feel, such as error rate or latency, not single lines'),
               _t('Gộp các cảnh báo cùng nguyên nhân', 'Alerts with the same cause are grouped'),
               _t('Chỉ gọi dậy khi cần người làm ngay, còn lại để sáng', 'Only what needs a person now wakes somebody up'))),
         Deep('cost', _t('Tiền lưu nhật ký tăng gấp đôi sau nửa năm. Bạn cắt ở đâu mà ít mất nhất?',
                         'The cost of the logs doubles in half a year. Where do you cut with the least loss?'),
              (_t('Chuyển nhật ký cũ sang kho rẻ, nén lại', 'Old logs move to cheap storage, compressed'),
               _t('Bỏ hoặc lấy mẫu các dòng ít giá trị như debug', 'Lines of little value, such as debug, are dropped or sampled'),
               _t('Chỉ lập chỉ mục các trường hay tìm', 'Only fields that are searched often are indexed'))),
         Deep('trace', _t('Một yêu cầu của khách đi qua sáu dịch vụ. Làm sao tìm được mọi dòng nhật ký của nó?',
                          'One request of a customer passes six services. How do you find all of its log lines?'),
              (_t('Mã chung cho mỗi yêu cầu, truyền qua mọi dịch vụ', 'One id per request that is passed through all services'),
               _t('Nhật ký có cấu trúc với các trường giống nhau', 'Structured logs that share their fields'),
               _t('Thư viện hoặc mẫu chung để các nhóm không phải tự làm', 'A shared library or template, so teams need not build it')))),
        (_t('Chính hệ thống nhật ký bị quá tải đúng lúc có sự cố lớn. Chuyện gì xảy ra với các dịch vụ khác?',
            'The log system is overloaded during a big outage. What happens to the other services?'),
         _t('Phát hiện mã truy cập lọt vào nhật ký suốt một tuần. Bạn làm gì?',
            'Access tokens turn out to have been in the logs for a week. What do you do?')),
        _t('Mỗi máy có một tiến trình nhỏ đọc nhật ký và gửi đi, giữ tạm trên đĩa khi đường truyền nghẽn. Hàng đợi ở giữa chịu '
           'lúc tăng vọt; phần xử lý đưa về một dạng chung và che thông tin nhạy cảm. Mười bốn ngày gần nhất nằm trong kho tìm '
           'kiếm, phần còn lại nén vào kho rẻ. Cảnh báo dựa trên tỉ lệ lỗi và độ trễ, được gộp trước khi gọi người trực.',
           'A small agent on every machine reads the logs, ships them and keeps them on disk when the way is blocked. A queue '
           'takes the peaks; processing brings them into one form and masks secrets. Fourteen days sit in a search store, the '
           'rest is compressed in cheap storage. Alerts follow error rate and latency and are grouped before anyone is called.')),
    DesignProblem(
        'flash-sale', 'hard', frozenset({'backend', 'devops'}),
        _t('Bán hàng giờ vàng', 'A flash sale'),
        _t('Bạn hãy thiết kế phần đặt hàng cho đợt bán giờ vàng: hàng nghìn người cùng tranh mua vài món giảm giá sâu.',
           'Design the ordering of a flash sale: thousands of people compete for a few heavily discounted items.'),
        _t('Đúng mười hai giờ trưa, một số sản phẩm được bán với giá rất thấp, số lượng có hạn. Người dùng bấm mua, giữ được '
           'hàng thì thanh toán.',
           'At noon some products are sold very cheaply in limited numbers. Users press buy, and pay when an item is reserved '
           'for them.'),
        (Fact('volume', 'how many people, requests or items there are',
              _t('Khoảng hai trăm nghìn người bấm trong mười giây đầu, cho năm nghìn món.',
                 'About two hundred thousand people press in the first ten seconds, for five thousand items.'), needed=True),
         Fact('oversell', 'whether more may be sold than there is',
              _t('Tuyệt đối không bán quá số lượng.', 'Never sell more than there is.'), needed=True),
         Fact('limit', 'how many items one person may buy',
              _t('Mỗi người một món của mỗi sản phẩm.', 'One item of each product per person.'), needed=True),
         Fact('payment', 'how long somebody has to pay, what happens otherwise',
              _t('Có mười phút để thanh toán, quá giờ thì trả hàng lại để bán tiếp.',
                 'They have ten minutes to pay; after that the item goes back on sale.'), needed=True),
         Fact('rest', 'whether the rest of the shop must keep working',
              _t('Có, phần còn lại của trang phải chạy bình thường.', 'Yes, the rest of the shop must run as usual.'))),
        (Need('gate', _t('Chặn bớt ở cửa vào', 'Holding back the rush'),
              _t('Hai trăm nghìn lượt bấm trong mười giây chạm vào phần nào đầu tiên?',
                 'What do two hundred thousand requests in ten seconds hit first?')),
         Need('stock', _t('Trừ số lượng còn lại', 'Taking from the stock'),
              _t('Số lượng còn lại được giữ ở đâu và trừ thế nào?', 'Where is the remaining stock kept, and how is it reduced?')),
         Need('reserve', _t('Giữ hàng và hết hạn giữ', 'Reservations and their end'),
              _t('Người đã giữ được hàng mà không trả tiền thì sao?', 'What happens when somebody reserves an item and does not pay?')),
         Need('order', _t('Tạo đơn và thanh toán', 'Orders and payment'),
              _t('Từ lúc giữ được hàng tới lúc có đơn đã trả tiền, có những bước nào?',
                 'Which steps lead from the reservation to a paid order?'))),
        (Deep('atomic', _t('Còn đúng một món, hai người bấm cùng lúc. Vì sao thiết kế của bạn không bán cho cả hai?',
                           'One item is left and two people press at once. Why does your design not sell it to both?'),
              (_t('Kiểm tra và trừ là một thao tác nguyên tử', 'Checking and reducing are one atomic operation'),
               _t('Nói được giá của cách khoá dòng khi quá nhiều người tranh một dòng',
                  'They know what locking a row costs when very many compete for it'),
               _t('Có đối chiếu giữa bộ đếm nhanh và cơ sở dữ liệu', 'The fast counter is reconciled with the database'))),
         Deep('load', _t('Phần lớn người bấm sẽ không mua được. Làm sao để họ không làm sập hệ thống?',
                         'Most of these people will not get anything. How do you keep them from bringing the system down?'),
              (_t('Loại sớm: hết hàng thì trả lời ngay từ lớp ngoài', 'Early rejection: once sold out, the outer layer answers at once'),
               _t('Hàng chờ hoặc giới hạn tốc độ trước phần đặt hàng', 'A waiting line or rate limit in front of the ordering'),
               _t('Tách hẳn tài nguyên với phần còn lại của trang', 'Its resources are separate from the rest of the shop'))),
         Deep('retry', _t('Người dùng sốt ruột bấm mua năm lần, và mạng làm thanh toán bị gửi lại. Bạn xử lý thế nào?',
                          'An impatient user presses buy five times, and the network repeats a payment. What do you do?'),
              (_t('Khoá chống lặp theo người dùng và sản phẩm', 'A key per user and product stops repeats'),
               _t('Thanh toán có mã giao dịch, gửi lại không trừ tiền lần nữa', 'Payments carry an id, so a repeat does not charge again'),
               _t('Trạng thái đơn chỉ đi theo các bước cho phép', 'An order only moves through allowed states')))),
        (_t('Kho đếm nhanh bị khởi động lại ở giây thứ năm và mất dữ liệu. Bạn làm gì?',
            'The fast counter restarts in the fifth second and loses its data. What do you do?'),
         _t('Có người dùng chương trình tự động để gom hàng. Bạn chặn ở đâu?', 'Some people use bots to grab the items. Where do you stop them?')),
        _t('Trang sản phẩm được phục vụ từ bộ nhớ đệm; lượt mua qua giới hạn tốc độ và một hàng chờ. Số lượng nằm trong một bộ '
           'đếm nhanh, kiểm tra và trừ bằng một thao tác nguyên tử kèm khoá mỗi người một món. Giữ được hàng thì tạo đơn chờ '
           'thanh toán có hạn mười phút; quá hạn thì trả lại số lượng. Đơn ghi vào cơ sở dữ liệu là nguồn đúng để đối chiếu, và '
           'thanh toán có mã chống lặp.',
           'Product pages come from a cache; purchases pass a rate limit and a waiting line. Stock is a fast counter that is '
           'checked and reduced in one atomic step, with a key for one item per person. A reservation creates an unpaid order '
           'that expires after ten minutes and gives the item back. Orders in the database are the truth to reconcile with, and '
           'payments carry an id against repeats.')),
    DesignProblem(
        'recommendations', 'hard', frozenset({'ai', 'data'}),
        _t('Gợi ý sản phẩm', 'Product recommendations'),
        _t('Bạn hãy thiết kế hệ thống gợi ý sản phẩm trên trang chủ của một ứng dụng bán hàng.',
           'Design the product recommendations on the home page of a shopping app.'),
        _t('Khi mở ứng dụng, người dùng thấy một danh sách sản phẩm hợp với mình. Mục tiêu là họ tìm được thứ muốn mua.',
           'When users open the app they see products that fit them. The goal is that they find something to buy.'),
        (Fact('volume', 'how many users and products there are',
              _t('Mười triệu người dùng, ba triệu sản phẩm, lúc cao điểm năm nghìn lượt mở mỗi giây.',
                 'Ten million users, three million products, five thousand opens a second at peak times.'), needed=True),
         Fact('data', 'which data about users exists',
              _t('Có lượt xem, thêm vào giỏ và mua hàng của hai năm.', 'Two years of views, carts and purchases.'), needed=True),
         Fact('speed', 'how fast the list must appear',
              _t('Danh sách phải có trong hai trăm mili giây.', 'The list must be there within two hundred milliseconds.'),
              needed=True),
         Fact('goal', 'how success is measured',
              _t('Công ty nhìn vào số đơn hàng từ mục gợi ý, không chỉ lượt bấm.',
                 'The company looks at orders that come from the list, not only at clicks.'), needed=True),
         Fact('fresh', 'whether it must react to what the user just did',
              _t('Nên phản ánh những gì họ vừa xem trong phiên này.', 'It should reflect what they looked at in this visit.'))),
        (Need('candidates', _t('Chọn vài trăm ứng viên từ ba triệu', 'From three million to a few hundred'),
              _t('Từ ba triệu sản phẩm, bạn lấy ra vài trăm món đáng xét bằng cách nào?',
                 'How do you get from three million products to a few hundred worth looking at?')),
         Need('rank', _t('Xếp hạng', 'Ranking'),
              _t('Bạn xếp hạng các món đó dựa vào những gì?', 'What do you rank them by?')),
         Need('features', _t('Dữ liệu đưa vào mô hình', 'The data the model uses'),
              _t('Dữ liệu về người dùng và sản phẩm được chuẩn bị và lấy ra ở đâu?',
                 'Where is the data about users and products prepared and read from?')),
         Need('train', _t('Huấn luyện và đưa vào chạy', 'Training and release'),
              _t('Mô hình được huấn luyện lại và đưa vào chạy thế nào?', 'How is the model trained again and put into use?'))),
        (Deep('cold', _t('Người dùng mới và sản phẩm mới chưa có dữ liệu gì. Bạn gợi ý thế nào?',
                         'New users and new products have no data. What do you recommend?'),
              (_t('Người mới: hàng bán chạy theo khu vực hoặc nhóm, rồi học nhanh từ vài lượt bấm đầu',
                  'New users: what sells well in their area or group, then quick learning from the first taps'),
               _t('Sản phẩm mới: dựa vào nội dung như mô tả, ảnh, nhóm hàng', 'New products: their content, such as text, pictures and group'),
               _t('Dành một phần chỗ để thử món mới', 'Some places are kept to try out new items'))),
         Deep('offline', _t('Điểm đo trên dữ liệu cũ tăng nhưng đơn hàng không tăng. Vì sao, và bạn làm gì?',
                            'The score on past data goes up but orders do not. Why, and what do you do?'),
              (_t('Dữ liệu cũ chỉ có phản ứng với những gì từng được hiện', 'Past data only holds reactions to what was shown'),
               _t('Quyết định bằng thử nghiệm A/B trên đơn hàng', 'An A/B test on orders decides'),
               _t('Chia dữ liệu theo thời gian để không lộ tương lai', 'Data is split by time, so the future does not leak in'))),
         Deep('skew', _t('Mô hình tốt lúc huấn luyện nhưng tệ khi chạy thật. Bạn tìm nguyên nhân ở đâu?',
                         'The model is good in training and poor in use. Where do you look?'),
              (_t('Dữ liệu tính lúc huấn luyện khác lúc chạy thật', 'Features are calculated differently in training and in use'),
               _t('Dùng chung một nơi tính và ghi lại giá trị đã dùng khi chạy', 'One shared calculation, and a record of the values used'),
               _t('Theo dõi phân bố dữ liệu vào và điểm ra', 'Inputs and scores are watched for changes')))),
        (_t('Dịch vụ xếp hạng không trả lời kịp trong hai trăm mili giây. Trang chủ hiện gì?',
            'The ranking service does not answer within two hundred milliseconds. What does the home page show?'),
         _t('Người dùng than là chỉ thấy mãi một loại hàng. Bạn đổi gì?', 'Users complain that they always see the same kind of thing. What do you change?')),
        _t('Hai bước: lấy vài trăm ứng viên từ nhiều nguồn (sản phẩm hay mua cùng, vector gần nhau, hàng bán chạy), rồi một mô '
           'hình xếp hạng theo khả năng mua. Dữ liệu dài hạn tính sẵn hằng ngày, việc vừa xem cập nhật gần như tức thời; cùng '
           'một cách tính cho huấn luyện và chạy thật. Không kịp giờ thì hiện danh sách tính sẵn. Bản mới được quyết định bằng '
           'thử nghiệm A/B trên đơn hàng.',
           'Two stages: a few hundred candidates from several sources (bought together, near vectors, best sellers), then a '
           'model that ranks by the chance of a purchase. Long-term features are ready every day, recent views update almost at '
           'once, and training and use share the same calculation. When time runs out a prepared list shows. An A/B test on '
           'orders decides about new versions.')),
    DesignProblem(
        'offline-notes', 'hard', frozenset({'frontend', 'backend'}),
        _t('Ghi chép dùng được khi mất mạng', 'Notes that work offline'),
        _t('Bạn hãy thiết kế ứng dụng ghi chép trên web, dùng được cả khi mất mạng và đồng bộ giữa nhiều thiết bị.',
           'Design a note-taking web app that works without a connection and syncs between devices.'),
        _t('Người dùng viết ghi chép trên máy tính và điện thoại. Mất mạng vẫn viết được; có mạng lại thì mọi thiết bị thấy cùng '
           'một nội dung.',
           'Users write notes on their computer and phone. They can write without a connection, and once it is back all devices '
           'show the same content.'),
        (Fact('sharing', 'whether several people edit one note',
              _t('Có, hai ba người có thể sửa chung một ghi chép.', 'Yes, two or three people may edit the same note.'), needed=True),
         Fact('size', 'how many notes and how large they are',
              _t('Một người có vài nghìn ghi chép, phần lớn dưới mười kilobyte, có thể kèm ảnh.',
                 'Some thousand notes per person, mostly under ten kilobytes, some with pictures.'), needed=True),
         Fact('loss', 'whether anything typed may be lost',
              _t('Không được mất chữ nào người dùng đã gõ.', 'Nothing a user typed may be lost.'), needed=True),
         Fact('delay', 'how soon other devices must see a change',
              _t('Có mạng thì vài giây là được.', 'A few seconds are fine when there is a connection.')),
         Fact('offline', 'how long devices stay offline',
              _t('Có khi vài ngày.', 'Sometimes for days.'))),
        (Need('local', _t('Lưu trên thiết bị', 'Keeping notes on the device'),
              _t('Khi mất mạng, ghi chép được lưu ở đâu trên thiết bị?', 'Where on the device do notes live without a connection?')),
         Need('sync', _t('Đồng bộ với máy chủ', 'Syncing with the server'),
              _t('Có mạng lại thì thiết bị và máy chủ trao đổi những gì?', 'What do device and server exchange once the connection is back?')),
         Need('conflict', _t('Hai nơi sửa cùng một ghi chép', 'Two edits of the same note'),
              _t('Hai thiết bị cùng sửa một ghi chép lúc mất mạng thì kết quả là gì?',
                 'Two devices edit the same note while offline. What is the result?')),
         Need('screen', _t('Người dùng biết gì về việc đồng bộ', 'What users see of the syncing'),
              _t('Người dùng nhìn vào đâu để biết ghi chép đã được lưu an toàn?', 'How does a user see that a note is safely stored?'))),
        (Deep('merge', _t('Bạn gộp hai bản sửa của cùng một đoạn văn thế nào để không mất chữ của ai?',
                          'How do you merge two edits of the same paragraph without losing anyone\'s words?'),
              (_t('Bản sửa sau cùng thắng thì mất chữ, nên không đủ', 'Last write wins loses words, so it is not enough'),
               _t('Dùng CRDT hoặc OT, hoặc giữ cả hai bản cho người dùng chọn', 'CRDT or OT, or keeping both versions for the user to choose'),
               _t('Nói được giá phải trả của cách đã chọn', 'They can say what the chosen way costs'))),
         Deep('queue', _t('Thiết bị có hai trăm thay đổi chờ gửi, đang gửi thì đứt mạng. Chuyện gì xảy ra?',
                          'A device has two hundred changes to send and the connection breaks halfway. What happens?'),
              (_t('Thay đổi được ghi xuống thiết bị trước rồi mới gửi', 'Changes are written on the device before they are sent'),
               _t('Mỗi thay đổi có mã, gửi lại không áp dụng hai lần', 'Each change has an id, so a repeat is not applied twice'),
               _t('Biết đã đồng bộ tới đâu để gửi tiếp từ đó', 'It knows how far it got and goes on from there'))),
         Deep('speed', _t('Danh sách có ba nghìn ghi chép mà mở ứng dụng vẫn phải nhanh. Bạn làm gì?',
                          'There are three thousand notes and the app must still open fast. What do you do?'),
              (_t('Hiện từ dữ liệu trên máy trước rồi mới hỏi máy chủ', 'It shows what is on the device first and asks the server afterwards'),
               _t('Chỉ vẽ những dòng đang thấy', 'Only the rows in view are drawn'),
               _t('Chỉ tải phần thay đổi, và tải ảnh khi cần', 'Only changes are loaded, and pictures when needed')))),
        (_t('Bản mới đổi cấu trúc dữ liệu trên thiết bị, trong khi có máy còn thay đổi chưa gửi. Bạn nâng cấp thế nào?',
            'A new version changes the data on the device while some devices still have unsent changes. How do you upgrade?'),
         _t('Trình duyệt tự xoá dữ liệu lưu trên máy vì hết chỗ. Hậu quả là gì, và bạn giảm rủi ro thế nào?',
            'The browser deletes the stored data because space runs out. What is the result, and how do you lower the risk?')),
        _t('Ghi chép nằm trong IndexedDB và màn hình luôn đọc từ đó; ứng dụng mở được khi mất mạng nhờ service worker. Mỗi '
           'thay đổi được ghi xuống máy với mã riêng, xếp hàng và gửi khi có mạng. Máy chủ áp dụng không lặp, đánh số phiên bản '
           'và trả về các thay đổi sau số cuối cùng của thiết bị. Nội dung dùng CRDT để gộp. Màn hình ghi rõ “đã lưu trên máy” '
           'và “đã đồng bộ”.',
           'Notes live in IndexedDB and the screen always reads from there; a service worker lets the app open offline. Every '
           'change is written on the device with its own id, queued and sent when there is a connection. The server applies it '
           'once, numbers versions and returns the changes after the last one the device has. Text merges with a CRDT. The '
           'screen says "saved on this device" and "synced".')),
)

PROBLEM_BY_ID = {problem.problem_id: problem for problem in DESIGN_PROBLEMS}


@dataclass(frozen=True)
class DesignSide:
    side_id: str
    titles: dict[str, str]


# What a system design interview is graded on; the same for every role, like the topics of stories.
DESIGN_SIDES = (
    DesignSide('DSN-REQUIREMENTS', _t('Làm rõ yêu cầu', 'Making the requirements clear')),
    DesignSide('DSN-ARCHITECTURE', _t('Thiết kế tổng thể', 'The overall design')),
    DesignSide('DSN-DEPTH', _t('Đi sâu và đánh đổi', 'Depth and trade-offs')),
    DesignSide('DSN-COMMUNICATION', _t('Trình bày', 'Communication')),
)
ARCHITECTURE = DESIGN_SIDES[1].side_id


def is_design_side(competency_id: str | None) -> bool:
    return bool(competency_id) and competency_id.startswith('DSN-')
