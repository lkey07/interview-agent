"""The problems of a live-coding interview: what the candidate reads and hears, and what the interviewer knows.

They are written here, not by a model, so that they are right and have tests. A statement leaves out some facts
on purpose: a good candidate asks. The hidden tests of each problem are in ``interview_app.features.coding.bank``,
under the same ids; the edge cases below are groups of those tests.
"""

from dataclasses import dataclass
from typing import Literal

Difficulty = Literal['easy', 'medium', 'hard']


@dataclass(frozen=True)
class Fact:
    """Something the statement leaves out. ``about`` tells the model when a question is about it."""
    fact_id: str
    about: str
    answer: dict[str, str]
    # Code written without it is wrong, so the interviewer tells it before the coding starts.
    needed: bool = False


@dataclass(frozen=True)
class Approach:
    approach_id: str
    about: str
    cost: str
    good: bool = False


@dataclass(frozen=True)
class Edge:
    edge_id: str
    about: str
    # "What does your code do when ...?"
    ask: dict[str, str]


@dataclass(frozen=True)
class LiveProblem:
    problem_id: str
    difficulty: Difficulty
    title: dict[str, str]
    # Read aloud; the statement and the example stay on the screen.
    spoken: dict[str, str]
    statement: dict[str, str]
    function: str
    parameters: str
    # The call shown as the example, and what it returns.
    example: str
    result: str
    facts: tuple[Fact, ...]
    approaches: tuple[Approach, ...]
    # A leading question, the main idea, then the approach itself. Never code.
    hints: tuple[dict[str, str], dict[str, str], dict[str, str]]
    edges: tuple[Edge, ...]
    follow_ups: tuple[dict[str, str], ...]
    # The better way, for the report.
    better: dict[str, str]

    def starter(self, language: str) -> str:
        """What the editor opens with. It runs, and shows the example next to the expected answer."""
        todo, expected = (('Viết code của bạn ở đây', 'Kết quả đúng') if language == 'vi'
                          else ('Write your code here', 'Expected'))
        return (f'def {self.function}({self.parameters}):\n    # {todo}\n    pass\n\n\n'
                f'print({self.function}({self.example}))\n# {expected}: {self.result}\n')

    @property
    def simple(self) -> Approach:
        return next(item for item in self.approaches if not item.good)

    @property
    def best(self) -> Approach:
        return next(item for item in self.approaches if item.good)


def _t(vi: str, en: str) -> dict[str, str]:
    return {'vi': vi, 'en': en}


LIVE_PROBLEMS = (
    LiveProblem(
        'repeat-payments', 'easy',
        _t('Giao dịch gửi lặp', 'Repeated payments'),
        _t('Hệ thống thanh toán nhận một danh sách mã giao dịch theo thứ tự. Đôi khi một mã bị gửi lại ngay sau đó. '
           'Bạn hãy tìm những mã bị gửi lặp như vậy.',
           'A payment system receives a list of payment codes in order. Sometimes a code is sent again shortly after. '
           'Find the codes that were sent again like that.'),
        _t('Cho `payments` là danh sách mã giao dịch theo thứ tự nhận được, và một số `gap`. Một mã xuất hiện lại và '
           'cách lần ngay trước của nó không quá `gap` vị trí thì là gửi lặp. Trả về danh sách các mã bị gửi lặp.',
           '`payments` is a list of payment codes in the order they arrived, and `gap` is a number. A code that appears '
           'again at most `gap` positions after its previous occurrence was sent repeatedly. Return the list of codes '
           'that were sent repeatedly.'),
        'repeated_payments', 'payments, gap', '["A", "B", "A", "C", "B", "A"], 2', '["A"]',
        (Fact('once', 'whether a code that repeats several times is listed once or several times',
              _t('Mỗi mã chỉ liệt kê một lần thôi.', 'List each code only once.'), needed=True),
         Fact('order', 'the order of the returned codes',
              _t('Kết quả xếp theo thứ tự phát hiện: mã nào bị phát hiện gửi lặp trước thì đứng trước.',
                 'Return them in the order the repeats are detected, earliest first.'), needed=True),
         Fact('size', 'how long the list is or how large gap gets',
              _t('Danh sách có thể có vài trăm nghìn mã, và gap cũng có thể rất lớn.',
                 'The list can have hundreds of thousands of codes, and gap can be very large too.')),
         Fact('empty', 'whether the list can be empty',
              _t('Có thể rỗng, khi đó trả về danh sách rỗng.', 'It can be empty; return an empty list then.'))),
        (Approach('look-back', 'for every position, look back at the previous gap positions for the same code',
                  'time n times gap, almost no extra memory'),
         Approach('last-position', 'one pass with a hash map (dict) from each code to its last position',
                  'time n, memory n (a sliding set of the last gap codes: memory gap)', good=True)),
        (_t('Khi gặp một mã, bạn cần biết điều gì về mã đó để kết luận ngay là gửi lặp?',
            'When you meet a code, what do you need to know about it to tell at once that it is a repeat?'),
         _t('Chỉ cần nhớ vị trí gần nhất của mỗi mã, không cần nhìn lại cả đoạn phía trước.',
            'It is enough to remember the latest position of each code, without looking back at everything before it.'),
         _t('Đi một lượt qua danh sách, dùng một bảng băm lưu vị trí gần nhất của từng mã. Gặp lại mã đó thì trừ hai vị trí '
            'và so với gap, rồi cập nhật vị trí mới.',
            'Go through the list once with a hash map from each code to its latest position. When a code comes again, '
            'compare the distance with gap, then update the position.')),
        (Edge('empty', 'the list is empty',
              _t('Nếu danh sách rỗng thì code của bạn trả về gì?', 'What does your code return for an empty list?')),
         Edge('many-times', 'one code is repeated many times',
              _t('Nếu một mã bị gửi lặp ba, bốn lần thì kết quả ra sao?',
                 'What happens when one code is repeated three or four times?')),
         Edge('far-then-near', 'a code comes back far away first, then again close by',
              _t('Nếu một mã quay lại lần đầu ở rất xa, rồi lần sau lại ở gần, thì code của bạn có bắt được không?',
                 'If a code first comes back far away and then again close by, does your code catch it?'))),
        (_t('Nếu giao dịch đến liên tục không ngừng thì bạn giữ bộ nhớ thế nào cho khỏi phình ra?',
            'If payments keep arriving forever, how would you keep the memory from growing?'),
         _t('Nếu thay vì vị trí, ta tính theo thời gian, ví dụ lặp trong vòng năm phút, thì bạn đổi gì?',
            'If repeats were defined by time instead of position, say within five minutes, what would you change?')),
        _t('Đi một lượt, dùng bảng băm lưu vị trí gần nhất của từng mã: thời gian O(n), bộ nhớ O(n).',
           'One pass with a hash map from each code to its latest position: O(n) time, O(n) memory.')),
    LiveProblem(
        'busiest-hours', 'easy',
        _t('Khung giờ đông khách nhất', 'Busiest hours'),
        _t('Một cửa hàng đếm số khách vào trong từng giờ. Bạn hãy tìm một khung nhiều giờ liên tiếp có đông khách nhất, '
           'và cho biết khung đó bắt đầu từ giờ thứ mấy.',
           'A shop counts its visitors every hour. Find the stretch of consecutive hours with the most visitors, and tell '
           'which hour it starts at.'),
        _t('Cho `visits` là số khách của từng giờ và `hours` là độ dài khung giờ. Trả về vị trí bắt đầu (tính từ 0) của '
           '`hours` giờ liên tiếp có tổng số khách lớn nhất.',
           '`visits` is the number of visitors in each hour and `hours` is the length of the stretch. Return the start '
           'position (from 0) of the `hours` consecutive hours with the largest total.'),
        'busiest_start', 'visits, hours', '[3, 1, 4, 1, 5, 9, 2], 3', '4',
        (Fact('tie', 'which stretch to return when several have the same total',
              _t('Nếu bằng nhau thì lấy khung bắt đầu sớm nhất.', 'If there is a tie, take the earliest one.'), needed=True),
         Fact('too-long', 'what if hours is larger than the number of hours counted',
              _t('Nếu khung dài hơn dữ liệu đang có thì trả về âm một.',
                 'If the stretch is longer than the data, return minus one.'), needed=True),
         Fact('size', 'how much data there is or how large hours gets',
              _t('Có thể tới hàng trăm nghìn giờ, và khung giờ cũng có thể rất dài.',
                 'Up to hundreds of thousands of hours, and the stretch can be very long too.')),
         Fact('values', 'whether counts can be zero or negative',
              _t('Số khách có thể bằng không, nhưng không bao giờ âm.', 'A count can be zero, never negative.'))),
        (Approach('sum-each', 'sum up every stretch from the beginning', 'time n times hours, no extra memory'),
         Approach('sliding-window', 'slide a window: add the hour that enters and subtract the one that leaves '
                  '(or prefix sums)', 'time n, constant memory (prefix sums: memory n)', good=True)),
        (_t('Hai khung giờ nằm cạnh nhau thì khác nhau ở những giờ nào?',
            'Take two stretches next to each other: which hours are different between them?'),
         _t('Khi dời khung sang một giờ, chỉ có một giờ đi vào và một giờ đi ra, nên không cần cộng lại từ đầu.',
            'Moving the stretch by one hour, one hour enters and one leaves, so there is no need to sum it all again.'),
         _t('Tính tổng của khung đầu tiên, rồi dời dần sang phải: cộng giờ mới vào, trừ giờ vừa ra, và nhớ tổng lớn nhất '
            'cùng vị trí của nó.',
            'Sum the first stretch, then slide right: add the hour that enters, subtract the one that leaves, and keep the '
            'largest total with its position.')),
        (Edge('tie', 'two stretches have the same total',
              _t('Nếu hai khung có cùng tổng số khách thì code của bạn chọn khung nào?',
                 'If two stretches have the same total, which one does your code pick?')),
         Edge('too-long', 'hours is larger than the length of the data',
              _t('Nếu khung giờ dài hơn dữ liệu đang có thì sao?', 'What if the stretch is longer than the data?')),
         Edge('whole-day', 'hours equals the length of the data',
              _t('Nếu khung giờ dài đúng bằng cả dữ liệu thì code trả về gì?',
                 'What does your code return when the stretch is exactly as long as the data?'))),
        (_t('Nếu số khách đến liên tục theo thời gian thực thì bạn theo dõi khung đông nhất thế nào?',
            'If the counts arrived live, how would you keep track of the busiest stretch?'),
         _t('Nếu có hàng nghìn câu hỏi với nhiều độ dài khung khác nhau trên cùng dữ liệu thì bạn chuẩn bị gì trước?',
            'With thousands of queries of different lengths on the same data, what would you prepare in advance?')),
        _t('Cửa sổ trượt: cộng giờ mới vào, trừ giờ vừa ra: thời gian O(n), bộ nhớ O(1).',
           'A sliding window: add the hour that enters, subtract the one that leaves: O(n) time, O(1) memory.')),
    LiveProblem(
        'price-on-date', 'easy',
        _t('Giá theo ngày đặt hàng', 'Price on the order date'),
        _t('Một món hàng đổi giá vào vài ngày trong năm. Có bảng ngày đổi giá, và danh sách ngày của các đơn hàng. '
           'Bạn hãy tìm giá áp dụng cho từng đơn.',
           'A product changes its price on some days. There is a table of price changes and a list of order days. '
           'Find the price that applies to each order.'),
        _t('Cho `changes` là danh sách `[ngày, giá mới]` và `days` là ngày của từng đơn hàng (ngày là số nguyên). Trả về '
           'danh sách giá áp dụng cho từng đơn.',
           '`changes` is a list of `[day, new price]` and `days` holds the day of each order (days are whole numbers). '
           'Return the list of prices that apply to the orders.'),
        'prices_on', 'changes, days', '[[1, 100], [5, 120], [10, 90]], [7, 3, 12]', '[120, 100, 90]',
        (Fact('sorted', 'whether the price changes are sorted by day, or whether a day can appear twice',
              _t('Bảng đổi giá đã xếp theo ngày tăng dần, và mỗi ngày chỉ đổi giá một lần.',
                 'The changes are sorted by day, and there is at most one change a day.')),
         Fact('same-day', 'which price applies to an order on the very day of a change',
              _t('Đơn đặt đúng ngày đổi giá thì tính theo giá mới.', 'An order on the day of a change gets the new price.'),
              needed=True),
         Fact('before-first', 'an order before the first price change',
              _t('Đơn đặt trước lần đổi giá đầu tiên thì trả về âm một.',
                 'For an order before the first change, return minus one.'), needed=True),
         Fact('orders', 'whether the order days are sorted, and the order of the results',
              _t('Ngày của các đơn thì lộn xộn, và kết quả giữ đúng thứ tự các đơn.',
                 'The order days come in any order, and the results keep that order.')),
         Fact('size', 'how many changes and orders there are',
              _t('Cả hai danh sách đều có thể dài hàng chục nghìn phần tử.',
                 'Both lists can have tens of thousands of entries.'))),
        (Approach('scan', 'for every order scan the whole table of changes', 'time orders times changes, no extra memory'),
         Approach('binary-search', 'binary search the table of changes for each order (or sort the orders and walk both '
                  'lists together)', 'time orders times log of changes, little extra memory', good=True)),
        (_t('Bảng đổi giá đã xếp theo ngày. Bạn tận dụng điều đó thế nào?',
            'The changes are sorted by day. How can you use that?'),
         _t('Với mỗi đơn, bạn cần lần đổi giá cuối cùng không muộn hơn ngày đó, và có thể bỏ đi một nửa bảng sau mỗi lần so sánh.',
            'For each order you need the last change that is not later than its day, and each comparison can rule out half '
            'of the table.'),
         _t('Với mỗi đơn, tìm kiếm nhị phân trên cột ngày để ra lần đổi giá cuối cùng có ngày nhỏ hơn hoặc bằng ngày đặt. '
            'Không có thì trả về âm một.',
            'For each order, binary search the days for the last change on or before the order day. If there is none, '
            'return minus one.')),
        (Edge('same-day', 'an order on the day of a change',
              _t('Nếu đơn đặt đúng vào ngày đổi giá thì code của bạn lấy giá nào?',
                 'If an order falls on the day of a change, which price does your code take?')),
         Edge('before-first', 'an order before the first change',
              _t('Nếu đơn đặt trước lần đổi giá đầu tiên thì sao?', 'What about an order before the first change?')),
         Edge('no-changes', 'the table of changes is empty',
              _t('Nếu bảng đổi giá rỗng thì code của bạn chạy thế nào?', 'How does your code behave with no changes at all?'))),
        (_t('Nếu bảng giá thay đổi liên tục trong lúc đang tra thì bạn lưu nó thế nào?',
            'If new price changes kept arriving while you answer queries, how would you store them?'),
         _t('Nếu có hàng triệu món hàng, mỗi món một bảng giá riêng, thì bạn tổ chức dữ liệu ra sao?',
            'With millions of products, each with its own table, how would you organise the data?')),
        _t('Tìm kiếm nhị phân lần đổi giá cuối cùng không muộn hơn ngày đặt: thời gian O(m log n).',
           'Binary search for the last change on or before the order day: O(m log n) time.')),
    LiveProblem(
        'closing-tags', 'easy',
        _t('Thẻ đóng sai', 'Wrong closing tag'),
        _t('Một mẫu email có các thẻ mở và thẻ đóng lồng vào nhau. Bạn hãy tìm chỗ sai đầu tiên, tức là nơi một thẻ đóng '
           'không khớp với thẻ đang mở.',
           'An email template has opening and closing tags nested in each other. Find the first mistake: a closing tag that '
           'does not match the tag that is open.'),
        _t('Cho `tags` là danh sách thẻ theo thứ tự: `"b"` là mở thẻ b, `"/b"` là đóng thẻ b. Thẻ mở sau phải đóng trước. '
           'Trả về vị trí (tính từ 0) của thẻ sai đầu tiên, hoặc `-1` nếu không có lỗi.',
           '`tags` lists the tags in order: `"b"` opens tag b, `"/b"` closes it. A tag opened later must be closed first. '
           'Return the position (from 0) of the first wrong tag, or `-1` if there is no mistake.'),
        'first_wrong_tag', 'tags', '["b", "i", "/b", "/i"]', '2',
        (Fact('unclosed', 'a tag that is never closed by the end',
              _t('Nếu hết danh sách mà vẫn còn thẻ chưa đóng thì cũng là lỗi: trả về độ dài của danh sách.',
                 'If a tag is still open at the end, that is a mistake too: return the length of the list.'), needed=True),
         Fact('nested-same', 'whether the same tag can be opened inside itself',
              _t('Có, cùng một thẻ có thể lồng trong chính nó.', 'Yes, a tag can be nested inside the same tag.')),
         Fact('empty', 'whether the list can be empty',
              _t('Có thể rỗng, và khi đó không có lỗi nào.', 'It can be empty, and then there is no mistake.')),
         Fact('size', 'how long the list is or how deep the nesting goes',
              _t('Có thể tới hàng chục nghìn thẻ, và lồng nhau rất sâu.', 'Tens of thousands of tags, nested very deeply.'))),
        (Approach('search-back', 'for every closing tag search back for the nearest tag still open, or remove matching pairs '
                  'again and again', 'time n squared, memory n'),
         Approach('stack', 'a stack of open tags; each closing tag must match the top', 'time n, memory n', good=True)),
        (_t('Khi gặp một thẻ đóng, nó phải khớp với thẻ nào trong số các thẻ đang mở?',
            'When you meet a closing tag, which of the open tags does it have to match?'),
         _t('Luôn là thẻ mở gần nhất chưa đóng. Bạn cần một cấu trúc lấy ra được phần tử vào sau cùng.',
            'Always the latest one still open. You need a structure that gives back the last item put in.'),
         _t('Dùng ngăn xếp: gặp thẻ mở thì đẩy vào, gặp thẻ đóng thì lấy thẻ trên cùng ra so. Không khớp hoặc ngăn xếp rỗng '
            'thì đó là chỗ sai; hết danh sách mà ngăn xếp còn thẻ thì cũng là sai.',
            'Use a stack: push opening tags; for a closing tag pop the top and compare. A mismatch or an empty stack is the '
            'mistake, and so is anything left on the stack at the end.')),
        (Edge('unclosed', 'a tag is never closed',
              _t('Nếu có thẻ mở mà đến cuối vẫn chưa đóng thì code của bạn trả về gì?',
                 'What does your code return when a tag is never closed?')),
         Edge('close-first', 'a closing tag comes when nothing is open',
              _t('Nếu gặp thẻ đóng trong khi không có thẻ nào đang mở thì sao?',
                 'What if a closing tag comes while nothing is open?')),
         Edge('empty', 'the list is empty',
              _t('Nếu danh sách rỗng thì code của bạn trả về gì?', 'What does your code return for an empty list?'))),
        (_t('Nếu muốn báo hết mọi lỗi chứ không chỉ lỗi đầu tiên thì bạn xử lý tiếp thế nào sau khi gặp một lỗi?',
            'If you had to report every mistake, not only the first, how would you go on after one?'),
         _t('Nếu mẫu email dài đến mức không đọc hết vào bộ nhớ được thì cách này còn dùng được không?',
            'If the template were too long to load into memory, would this still work?')),
        _t('Ngăn xếp các thẻ đang mở, mỗi thẻ đóng so với thẻ trên cùng: thời gian O(n), bộ nhớ O(n).',
           'A stack of open tags, each closing tag compared with the top: O(n) time, O(n) memory.')),
    LiveProblem(
        'rate-limit', 'medium',
        _t('Giới hạn lượt gọi API', 'API rate limit'),
        _t('Mỗi người dùng chỉ được gọi một dịch vụ một số lần nhất định trong một khoảng thời gian. Cho danh sách các lần gọi, '
           'bạn hãy cho biết lần nào được nhận và lần nào bị từ chối.',
           'Each user may call a service only a certain number of times within a period. Given the list of calls, tell which '
           'ones are accepted and which are rejected.'),
        _t('Cho `calls` là danh sách `[giây, người dùng]`. Mỗi người chỉ được gọi tối đa `limit` lần trong `window` giây. '
           'Trả về danh sách `True` (được nhận) hoặc `False` (bị từ chối) cho từng lần gọi.',
           '`calls` is a list of `[second, user]`. Each user may make at most `limit` calls within `window` seconds. Return '
           '`True` (accepted) or `False` (rejected) for every call.'),
        'accepted_calls', 'calls, limit, window', '[[1, "an"], [3, "an"], [5, "an"], [11, "an"], [12, "an"]], 2, 10',
        '[True, True, False, True, False]',
        (Fact('rejected', 'whether rejected calls count towards the limit',
              _t('Lần bị từ chối thì không tính vào giới hạn.', 'A rejected call does not count towards the limit.'), needed=True),
         Fact('boundary', 'whether a call exactly window seconds earlier still counts',
              _t('Lần gọi cách đúng bằng khoảng thời gian đó thì không còn tính nữa.',
                 'A call exactly that many seconds ago no longer counts.'), needed=True),
         Fact('sorted', 'whether the calls are sorted by time, or several come in the same second',
              _t('Danh sách đã xếp theo thời gian, và có thể có nhiều lần gọi trong cùng một giây.',
                 'The calls are sorted by time, and several can come in the same second.')),
         Fact('size', 'how many calls or users there are',
              _t('Có thể tới hàng chục nghìn lần gọi, và giới hạn cũng có thể lớn.',
                 'Tens of thousands of calls, and the limit can be large too.'))),
        (Approach('recount', 'for every call count again the accepted calls of that user in the period',
                  'time n squared (or n times limit), memory n'),
         Approach('queue-per-user', 'a queue of accepted times per user; drop the expired ones from the front, then compare '
                  'its length with the limit', 'time n, memory n', good=True)),
        (_t('Với mỗi lần gọi, những lần gọi cũ nào chắc chắn không bao giờ cần xét lại nữa?',
            'For each call, which earlier calls will certainly never matter again?'),
         _t('Các lần đã quá thời gian luôn nằm ở đầu, vì danh sách xếp theo thời gian. Bạn chỉ cần bỏ dần từ đầu.',
            'Expired calls are always at the front, because the list is sorted by time. You only ever drop from the front.'),
         _t('Mỗi người dùng một hàng đợi các lần được nhận. Có lần gọi mới thì bỏ khỏi đầu hàng những lần đã quá thời gian, '
            'rồi so độ dài hàng đợi với giới hạn; còn chỗ thì nhận và thêm vào cuối.',
            'Keep a queue of accepted times per user. For a new call drop the expired ones from the front, then compare the '
            'length with the limit; if there is room, accept it and add it at the end.')),
        (Edge('two-users', 'several users call at the same time',
              _t('Nếu hai người dùng gọi xen kẽ nhau thì code của bạn tính riêng thế nào?',
                 'If two users call in turns, how does your code keep them apart?')),
         Edge('same-second', 'several calls in the same second',
              _t('Nếu một người gọi ba lần trong cùng một giây thì sao?', 'What if one user calls three times in the same second?')),
         Edge('rejected', 'a user keeps calling after being rejected',
              _t('Nếu một người bị từ chối mà vẫn gọi tiếp thì các lần đó ảnh hưởng thế nào tới lần sau?',
                 'If a user keeps calling after being rejected, how do those calls affect the later ones?'))),
        (_t('Nếu có hàng triệu người dùng thì bộ nhớ của cách này ra sao, và bạn giảm nó thế nào?',
            'With millions of users, how much memory does this take, and how would you cut it?'),
         _t('Nếu có nhiều máy chủ cùng nhận lượt gọi thì bạn đếm chung thế nào?',
            'If several servers receive the calls, how would you count them together?')),
        _t('Mỗi người dùng một hàng đợi các lần được nhận, bỏ dần lần đã quá thời gian: thời gian O(n), bộ nhớ O(n).',
           'A queue of accepted times per user, dropping expired ones from the front: O(n) time, O(n) memory.')),
    LiveProblem(
        'server-load', 'medium',
        _t('Tải cao nhất của máy chủ', 'Peak server load'),
        _t('Một máy chủ chạy nhiều công việc, mỗi việc có lúc bắt đầu, lúc kết thúc và chiếm một lượng xử lý. '
           'Bạn hãy tìm mức tải cao nhất mà máy chủ từng phải chịu.',
           'A server runs many jobs. Each has a start, an end and uses some processing power. Find the highest load the '
           'server ever has to carry.'),
        _t('Cho `jobs` là danh sách `[bắt đầu, kết thúc, tải]`. Các công việc chạy cùng lúc thì cộng tải lại. Trả về mức '
           'tải cao nhất.',
           '`jobs` is a list of `[start, end, load]`. The loads of jobs that run at the same time add up. Return the '
           'highest load.'),
        'peak_load', 'jobs', '[[1, 5, 30], [3, 8, 50], [9, 12, 60]]', '80',
        (Fact('touching', 'a job that starts exactly when another one ends',
              _t('Việc này kết thúc đúng lúc việc kia bắt đầu thì không tính là chạy cùng lúc.',
                 'A job that ends exactly when another starts does not overlap with it.'), needed=True),
         Fact('sorted', 'whether the jobs are sorted',
              _t('Danh sách không xếp theo thứ tự nào cả.', 'The jobs come in no particular order.')),
         Fact('empty', 'whether there can be no jobs',
              _t('Có thể không có việc nào, khi đó tải là không.', 'There can be no jobs; the load is zero then.')),
         Fact('size', 'how many jobs there are and how large the times get',
              _t('Có thể tới hàng chục nghìn việc, và thời gian là những số rất lớn.',
                 'Tens of thousands of jobs, and the times can be very large numbers.'))),
        (Approach('check-each', 'for every job (or every moment) add up all jobs running then', 'time n squared, no extra memory'),
         Approach('sweep', 'turn jobs into start and end events, sort them and sweep, adding and subtracting the load (or a heap '
                  'of end times)', 'time n log n, memory n', good=True)),
        (_t('Mức tải chỉ có thể thay đổi vào những lúc nào?', 'At which moments can the load change at all?'),
         _t('Tải chỉ đổi khi có việc bắt đầu hoặc kết thúc. Bạn thử tách mỗi việc thành hai sự kiện.',
            'It only changes when a job starts or ends. Try splitting each job into two events.'),
         _t('Đổi mỗi việc thành hai sự kiện: cộng tải lúc bắt đầu, trừ tải lúc kết thúc. Xếp các sự kiện theo thời gian, '
            'cùng lúc thì trừ trước cộng sau, rồi đi một lượt và nhớ mức cao nhất.',
            'Turn each job into two events: add its load at the start, subtract it at the end. Sort them by time, '
            'subtractions first at the same moment, then sweep once and remember the highest value.')),
        (Edge('touching', 'one job ends exactly when another starts',
              _t('Nếu một việc kết thúc đúng lúc việc khác bắt đầu thì code của bạn tính sao?',
                 'How does your code count a job that ends exactly when another starts?')),
         Edge('empty', 'there are no jobs',
              _t('Nếu không có việc nào thì code của bạn trả về gì?', 'What does your code return with no jobs?')),
         Edge('same-start', 'several jobs start at the same time',
              _t('Nếu nhiều việc bắt đầu cùng một lúc thì kết quả có đúng không?',
                 'Is the result right when several jobs start at the same moment?'))),
        (_t('Nếu muốn biết thêm lúc nào máy chủ chịu tải cao nhất thì bạn sửa gì?',
            'What would you change to also tell when the peak happens?'),
         _t('Nếu mỗi máy chủ chỉ chịu được một mức tải thì làm sao biết cần ít nhất mấy máy?',
            'If each server could only carry a fixed load, how would you find how many servers are needed?')),
        _t('Tách mỗi việc thành sự kiện bắt đầu và kết thúc, sắp xếp rồi quét một lượt: thời gian O(n log n), bộ nhớ O(n).',
           'Split jobs into start and end events, sort them and sweep once: O(n log n) time, O(n) memory.')),
    LiveProblem(
        'team-workload', 'medium',
        _t('Khối lượng việc của cả nhóm', 'Workload of a whole team'),
        _t('Trong một công ty, mỗi người có một quản lý trực tiếp và một số việc đang làm. Bạn hãy tính tổng số việc của cả '
           'nhóm dưới quyền từng người, tính cả chính họ.',
           'In a company everybody has a direct manager and some open tasks. For each person, work out the total number of '
           'tasks of everybody below them, including their own.'),
        _t('Người được đánh số từ 0. `managers[i]` là quản lý trực tiếp của người `i`, bằng `-1` nếu không có quản lý. '
           '`tasks[i]` là số việc của người `i`. Trả về danh sách tổng số việc của từng người cùng mọi cấp dưới của họ.',
           'People are numbered from 0. `managers[i]` is the direct manager of person `i`, or `-1` if there is none. '
           '`tasks[i]` is the number of tasks of person `i`. Return, for each person, the total of their own tasks and those '
           'of everybody below them at any level.'),
        'team_totals', 'managers, tasks', '[-1, 0, 0, 1], [2, 3, 1, 4]', '[10, 7, 1, 4]',
        (Fact('order', 'whether a manager always has a smaller number than their staff',
              _t('Không có thứ tự nào cả: quản lý có thể mang số lớn hơn nhân viên.',
                 'There is no order: a manager can have a larger number than their staff.'), needed=True),
         Fact('roots', 'whether there is exactly one person without a manager',
              _t('Có thể có nhiều người không có quản lý.', 'Several people can have no manager.'), needed=True),
         Fact('depth', 'how deep the hierarchy goes, or how many people there are',
              _t('Có thể tới hàng chục nghìn người, và chuỗi quản lý có thể rất dài.',
                 'Tens of thousands of people, and the chain of managers can be very long.'), needed=True),
         Fact('cycle', 'whether people can manage each other in a circle',
              _t('Không, không ai quản lý vòng tròn cả.', 'No, nobody manages in a circle.'))),
        (Approach('walk-up', 'for every person walk up through all managers and add their tasks (or traverse the subtree of '
                  'every person)', 'time n times the depth, worst case n squared'),
         Approach('bottom-up', 'treat it as a tree and add each finished person to their manager once: depth first search '
                  'afterwards order, or process people without unfinished staff first', 'time n, memory n', good=True)),
        (_t('Nếu đã biết tổng của từng nhân viên trực tiếp thì bạn tính tổng của người quản lý thế nào?',
            'If you already knew the total of each direct report, how would you get the total of the manager?'),
         _t('Đây là một cái cây. Tính từ dưới lên thì mỗi người chỉ cần được cộng đúng một lần vào quản lý của mình.',
            'This is a tree. Going from the bottom up, each person only has to be added to their manager once.'),
         _t('Xử lý từ dưới lên: bắt đầu với những người không có nhân viên, cộng tổng của họ vào quản lý, và khi một quản lý '
            'đã nhận đủ từ mọi nhân viên trực tiếp thì tới lượt người đó.',
            'Work from the bottom up: start with people who have no staff, add their total to their manager, and once a '
            'manager has received the totals of all direct reports, it is their turn.')),
        (Edge('manager-later', 'a manager has a larger number than their staff',
              _t('Nếu quản lý mang số lớn hơn nhân viên thì code của bạn còn đúng không?',
                 'Is your code still right when a manager has a larger number than their staff?')),
         Edge('many-roots', 'several people have no manager',
              _t('Nếu có hai người cùng không có quản lý thì sao?', 'What if two people have no manager?')),
         Edge('deep-chain', 'a very long chain of managers',
              _t('Nếu chuỗi quản lý dài hàng nghìn người thì code của bạn chạy thế nào?',
                 'How does your code behave when the chain of managers is thousands of people long?'))),
        (_t('Nếu số việc của một người vừa thay đổi thì bạn cập nhật các tổng thế nào mà không tính lại hết?',
            'If one person’s number of tasks changes, how would you update the totals without recomputing everything?'),
         _t('Nếu dữ liệu có lỗi, hai người quản lý lẫn nhau, thì code của bạn sẽ làm gì?',
            'If the data were broken and two people managed each other, what would your code do?')),
        _t('Cộng dồn từ dưới lên, mỗi người cộng vào quản lý đúng một lần: thời gian O(n), bộ nhớ O(n).',
           'Add totals from the bottom up, each person into their manager once: O(n) time, O(n) memory.')),
    LiveProblem(
        'charging-stations', 'medium',
        _t('Chỗ xa trạm sạc nhất', 'Farthest from a charger'),
        _t('Robot chạy trong một nhà kho chia thành ô vuông, có ô là trạm sạc, có ô là kệ hàng không đi qua được. '
           'Bạn hãy tìm xem ô xa trạm sạc nhất phải đi bao nhiêu bước.',
           'Robots move in a warehouse divided into squares. Some squares are chargers and some are shelves they cannot '
           'cross. Find how many steps the square farthest from a charger is away.'),
        _t('Cho `grid` là danh sách các dòng cùng độ dài: `"C"` là trạm sạc, `"."` là lối đi, `"#"` là kệ hàng. Khoảng cách '
           'của một ô là số bước ít nhất để tới trạm sạc gần nhất. Trả về khoảng cách lớn nhất.',
           '`grid` is a list of rows of the same length: `"C"` is a charger, `"."` is free floor, `"#"` is a shelf. The '
           'distance of a square is the fewest steps to its nearest charger. Return the largest distance.'),
        'farthest_from_charger', 'grid', '["C..", ".#.", "..."]', '4',
        (Fact('directions', 'in which directions a robot can move',
              _t('Robot đi được bốn hướng: lên, xuống, trái, phải; không đi chéo.',
                 'Robots move in four directions: up, down, left and right, not diagonally.'), needed=True),
         Fact('unreachable', 'squares that cannot reach any charger, or a warehouse without a charger',
              _t('Nếu có một ô lối đi không tới được trạm nào thì trả về âm một.',
                 'If some free square cannot reach any charger, return minus one.'), needed=True),
         Fact('no-floor', 'a warehouse without free squares',
              _t('Nếu không có ô lối đi nào thì trả về không.', 'If there is no free square, return zero.')),
         Fact('size', 'how large the warehouse is or how many chargers there are',
              _t('Kho có thể rộng hơn một trăm ô mỗi chiều, và có thể có nhiều trạm sạc.',
                 'More than a hundred squares on each side, and there can be many chargers.'))),
        (Approach('search-each', 'a breadth first search from every free square (or from every charger separately)',
                  'time squares squared'),
         Approach('all-chargers-at-once', 'one breadth first search that starts from all chargers at the same time',
                  'time and memory proportional to the number of squares', good=True)),
        (_t('Thay vì đi từ từng ô đến trạm sạc, bạn có thể đi theo chiều ngược lại không?',
            'Instead of going from each square to a charger, could you go the other way round?'),
         _t('Hãy tưởng tượng mọi trạm sạc cùng loang ra một lúc, mỗi bước thêm một vòng. Ô được chạm tới lần đầu ở bước nào '
            'thì đó là khoảng cách của nó.',
            'Imagine all chargers spreading out at the same time, one ring per step. The step at which a square is first '
            'reached is its distance.'),
         _t('Tìm theo chiều rộng một lần duy nhất: cho mọi trạm sạc vào hàng đợi với khoảng cách không, rồi loang sang các ô '
            'lối đi chưa thăm. Ô cuối cùng được thăm là ô xa nhất; còn ô chưa thăm thì trả về âm một.',
            'One breadth first search: put all chargers into the queue with distance zero, then spread to unvisited free '
            'squares. The last square visited is the farthest; if a free square is left, return minus one.')),
        (Edge('several-chargers', 'more than one charger',
              _t('Nếu có hai trạm sạc ở hai góc thì code của bạn tính ô ở giữa thế nào?',
                 'With two chargers in opposite corners, how does your code treat the squares in between?')),
         Edge('blocked', 'a free square is shut in by shelves',
              _t('Nếu có một ô bị kệ hàng vây kín thì sao?', 'What about a square that is shut in by shelves?')),
         Edge('no-charger', 'there is no charger',
              _t('Nếu kho không có trạm sạc nào thì code của bạn trả về gì?',
                 'What does your code return when there is no charger at all?')),
         Edge('only-chargers', 'there is no free square',
              _t('Nếu kho không có ô lối đi nào thì sao?', 'What if there is no free square?'))),
        (_t('Nếu có thêm một trạm sạc mới thì bạn cập nhật các khoảng cách thế nào mà không làm lại từ đầu?',
            'If one new charger were added, how would you update the distances without starting over?'),
         _t('Nếu đi qua mỗi ô tốn thời gian khác nhau thì cách này còn đúng không?',
            'If crossing each square took a different time, would this still be right?')),
        _t('Loang theo chiều rộng từ mọi trạm sạc cùng lúc: thời gian và bộ nhớ O(số ô).',
           'One breadth first search from all chargers at once: O(squares) time and memory.')),
    LiveProblem(
        'night-shifts', 'medium',
        _t('Chọn ca trực đêm', 'Choosing night shifts'),
        _t('Mỗi đêm trực có một mức thưởng khác nhau, nhưng sau mỗi đêm trực bạn phải nghỉ vài đêm. '
           'Bạn hãy tính tổng tiền thưởng nhiều nhất có thể nhận được.',
           'Each night shift pays a different bonus, but after working a night you have to rest for some nights. Work out the '
           'largest total bonus you can earn.'),
        _t('Cho `bonuses` là tiền thưởng của từng đêm. Sau mỗi đêm trực phải nghỉ ít nhất `rest` đêm rồi mới trực tiếp được. '
           'Trả về tổng tiền thưởng lớn nhất.',
           '`bonuses` is the bonus of each night. After working a night you must rest at least `rest` nights before the next '
           'one. Return the largest total bonus.'),
        'best_bonus', 'bonuses, rest', '[5, 1, 2, 6, 3], 1', '11',
        (Fact('rest-zero', 'whether rest can be zero',
              _t('Có, số đêm nghỉ có thể bằng không, khi đó trực đêm nào cũng được.',
                 'Yes, rest can be zero, and then you can work every night.'), needed=True),
         Fact('rest-long', 'whether rest can be longer than the list',
              _t('Có, số đêm nghỉ có thể dài hơn cả danh sách, khi đó chỉ trực được một đêm.',
                 'Yes, rest can be longer than the whole list; then you can only work one night.')),
         Fact('values', 'whether a bonus can be zero or negative',
              _t('Tiền thưởng không bao giờ âm.', 'A bonus is never negative.')),
         Fact('size', 'how many nights there are, or whether there can be none',
              _t('Có thể tới hàng chục nghìn đêm, và cũng có thể không có đêm nào.',
                 'Tens of thousands of nights, and there can also be none.'), needed=True)),
        (Approach('try-all', 'try working and not working every night, recursively without remembering results',
                  'exponential time'),
         Approach('best-so-far', 'dynamic programming: the best total up to each night is the larger of skipping it and of '
                  'working it plus the best total before the rest', 'time n, memory n (or rest)', good=True)),
        (_t('Xét riêng một đêm: bạn chỉ có hai lựa chọn nào, và mỗi lựa chọn dẫn tới bài toán nhỏ hơn nào?',
            'Look at one night only: which two choices do you have, and which smaller problem does each lead to?'),
         _t('Kết quả tốt nhất tính tới một đêm chỉ phụ thuộc vào kết quả tốt nhất của những đêm trước, nên hãy nhớ lại thay vì '
            'tính lại.',
            'The best total up to a night only depends on the best totals of earlier nights, so remember them instead of '
            'working them out again.'),
         _t('Đi qua từng đêm và lưu tổng tốt nhất tính tới đêm đó: lấy số lớn hơn giữa bỏ đêm này, và trực đêm này cộng với '
            'tổng tốt nhất trước quãng nghỉ.',
            'Go through the nights and store the best total up to each one: the larger of skipping this night, and working '
            'it plus the best total from before the rest.')),
        (Edge('rest-zero', 'rest is zero',
              _t('Nếu không phải nghỉ đêm nào thì code của bạn cho kết quả gì?',
                 'What does your code give when no rest is needed?')),
         Edge('rest-long', 'rest is longer than the list',
              _t('Nếu số đêm nghỉ dài hơn cả danh sách thì sao?', 'What if the rest is longer than the whole list?')),
         Edge('empty', 'there are no nights',
              _t('Nếu không có đêm nào thì code của bạn trả về gì?', 'What does your code return with no nights?'))),
        (_t('Nếu phải cho biết cần trực những đêm nào, chứ không chỉ tổng tiền, thì bạn thêm gì?',
            'If you also had to tell which nights to work, what would you add?'),
         _t('Bộ nhớ của cách này có giảm được nữa không?', 'Can the memory of this solution be reduced further?')),
        _t('Quy hoạch động, lưu tổng tốt nhất tính tới từng đêm: thời gian O(n), bộ nhớ O(n).',
           'Dynamic programming over the best total up to each night: O(n) time, O(n) memory.')),
    LiveProblem(
        'release-plan', 'hard',
        _t('Kế hoạch phát hành', 'Release plan'),
        _t('Một bản phát hành có nhiều việc, mỗi việc mất một số phút, và có việc phải chờ việc khác xong mới làm được. '
           'Bạn hãy tính xem sớm nhất bao lâu thì xong tất cả.',
           'A release consists of many tasks. Each takes some minutes, and some have to wait until others are done. Work out '
           'how soon everything can be finished.'),
        _t('Việc được đánh số từ 0, `minutes[i]` là số phút của việc `i`. `needs` là danh sách `[a, b]`: việc `b` chỉ bắt đầu '
           'được khi việc `a` đã xong. Trả về số phút ít nhất để xong tất cả.',
           'Tasks are numbered from 0 and `minutes[i]` is how long task `i` takes. `needs` is a list of `[a, b]`: task `b` can '
           'only start once task `a` is done. Return the fewest minutes until everything is done.'),
        'shortest_release', 'minutes, needs', '[3, 2, 4, 1], [[0, 2], [1, 2], [2, 3]]', '8',
        (Fact('parallel', 'how many tasks can be done at the same time',
              _t('Bao nhiêu việc làm song song cũng được, không giới hạn người.',
                 'Any number of tasks can run at the same time; there are enough people.'), needed=True),
         Fact('cycle', 'tasks that wait for each other in a circle',
              _t('Nếu các việc chờ nhau vòng tròn thì không bao giờ xong: trả về âm một.',
                 'If tasks wait for each other in a circle it can never be finished: return minus one.'), needed=True),
         Fact('repeated', 'whether a pair can appear more than once',
              _t('Có, một cặp có thể bị ghi lặp lại.', 'Yes, a pair can be listed more than once.')),
         Fact('size', 'how many tasks there are or how long a chain of tasks gets',
              _t('Có thể tới hàng chục nghìn việc, và có thể chờ nhau thành chuỗi rất dài.',
                 'Tens of thousands of tasks, and the chains of waiting tasks can be very long.'), needed=True)),
        (Approach('follow-all-paths', 'recursively follow every chain of tasks without remembering results',
                  'exponential time in the worst case'),
         Approach('topological', 'topological order: a task starts when the latest of its prerequisites ends; tasks left over '
                  'mean a circle (or memoised depth first search with cycle detection)', 'time and memory tasks plus needs',
                  good=True)),
        (_t('Một việc bắt đầu sớm nhất được vào lúc nào, nếu đã biết khi nào các việc trước nó xong?',
            'When is the earliest a task can start, if you know when the tasks before it are done?'),
         _t('Hãy xử lý theo thứ tự: chỉ tính một việc khi mọi việc nó phải chờ đã được tính xong.',
            'Work in order: only handle a task when everything it waits for has been handled.'),
         _t('Sắp xếp tô pô: đếm số việc mà mỗi việc phải chờ, bắt đầu với những việc không chờ ai. Xong một việc thì cập nhật '
            'lúc bắt đầu của các việc sau nó và giảm số đếm. Còn sót việc chưa xử lý thì có vòng tròn.',
            'Topological sort: count how many tasks each one waits for and start with those that wait for none. When one is '
            'done, update the start of the tasks after it and lower their counts. If tasks are left over, there is a circle.')),
        (Edge('cycle', 'tasks wait for each other in a circle',
              _t('Nếu hai việc chờ lẫn nhau thì code của bạn làm gì?', 'What does your code do when two tasks wait for each other?')),
         Edge('no-needs', 'no task waits for another',
              _t('Nếu không việc nào phải chờ việc nào thì kết quả là gì?', 'What is the result when no task waits for another?')),
         Edge('repeated-needs', 'the same pair is listed twice',
              _t('Nếu một cặp bị ghi hai lần thì code của bạn còn đúng không?',
                 'Is your code still right when a pair is listed twice?'))),
        (_t('Nếu chỉ có hai người làm thì bài toán khó hơn ở chỗ nào?',
            'If only two people could work on it, what would make the problem harder?'),
         _t('Làm sao biết những việc nào mà trễ một phút là cả bản phát hành trễ theo?',
            'How would you find the tasks for which one minute of delay delays the whole release?')),
        _t('Sắp xếp tô pô, mỗi việc bắt đầu khi việc trước nó xong muộn nhất: thời gian và bộ nhớ O(số việc + số cặp).',
           'Topological order, each task starting when the latest one before it ends: O(tasks + pairs) time and memory.')),
    LiveProblem(
        'cold-chain', 'hard',
        _t('Quãng nhiệt độ ổn định', 'Stable temperature'),
        _t('Một xe chở vắc xin đo nhiệt độ mỗi phút. Bạn hãy tìm quãng liên tiếp dài nhất mà nhiệt độ gần như ổn định, '
           'tức là lúc nóng nhất và lúc lạnh nhất không chênh nhau quá một mức cho trước.',
           'A truck carrying vaccines measures the temperature every minute. Find the longest unbroken stretch in which it '
           'stays stable: the warmest and the coldest reading differ by no more than a given amount.'),
        _t('Cho `temps` là nhiệt độ của từng phút và `spread` là mức chênh cho phép. Trả về độ dài của đoạn liên tiếp dài nhất '
           'mà nhiệt độ cao nhất trừ thấp nhất không vượt quá `spread`.',
           '`temps` holds the temperature of each minute and `spread` is the allowed difference. Return the length of the '
           'longest consecutive stretch whose highest minus lowest temperature is at most `spread`.'),
        'longest_stable', 'temps, spread', '[4, 6, 5, 9, 8, 7, 10], 3', '4',
        (Fact('negative', 'whether temperatures can be negative or fractions',
              _t('Nhiệt độ là số nguyên và có thể âm.', 'Temperatures are whole numbers and can be negative.'), needed=True),
         Fact('spread-zero', 'whether the allowed difference can be zero',
              _t('Có thể bằng không, khi đó mọi nhiệt độ trong đoạn phải bằng nhau.',
                 'It can be zero; then all readings of the stretch have to be equal.')),
         Fact('empty', 'whether there can be no readings',
              _t('Có thể không có số đo nào, khi đó trả về không.', 'There can be no readings; return zero then.'), needed=True),
         Fact('size', 'how many readings there are',
              _t('Có thể tới hàng chục nghìn số đo, và đoạn ổn định có thể rất dài.',
                 'Tens of thousands of readings, and the stable stretch can be very long.'))),
        (Approach('extend-each', 'from every start extend to the right with a running minimum and maximum', 'time n squared, constant memory'),
         Approach('window-with-extremes', 'a sliding window that knows its minimum and maximum: two monotonic queues, two heaps '
                  'or a sorted list', 'time n with monotonic queues, n log n with heaps; memory n', good=True)),
        (_t('Nếu một đoạn đã chênh quá mức, kéo dài nó sang phải thêm nữa có ích gì không?',
            'If a stretch already differs too much, is there any point in extending it further to the right?'),
         _t('Dùng cửa sổ trượt: kéo đầu phải ra, chênh quá mức thì kéo đầu trái lên. Khó ở chỗ biết ngay số lớn nhất và nhỏ '
            'nhất trong cửa sổ.',
            'Use a sliding window: move the right end on, and when the difference is too large move the left end up. The hard '
            'part is knowing the largest and smallest value inside at once.'),
         _t('Giữ hai hàng đợi đơn điệu cho cửa sổ: một hàng có giá trị giảm dần để đầu hàng là lớn nhất, một hàng tăng dần để '
            'đầu hàng là nhỏ nhất. Khi đầu trái dời lên thì bỏ khỏi đầu hàng những vị trí đã ra ngoài.',
            'Keep two monotonic queues for the window: one decreasing, so its front is the largest, and one increasing, so its '
            'front is the smallest. When the left end moves up, drop positions that left the window from the fronts.')),
        (Edge('negative', 'negative temperatures',
              _t('Nếu nhiệt độ xuống dưới không thì code của bạn còn đúng không?',
                 'Is your code still right when temperatures drop below zero?')),
         Edge('spread-zero', 'no difference is allowed',
              _t('Nếu không cho chênh chút nào thì code của bạn cho kết quả gì?',
                 'What does your code give when no difference is allowed?')),
         Edge('empty', 'there are no readings',
              _t('Nếu không có số đo nào thì code của bạn trả về gì?', 'What does your code return with no readings?'))),
        (_t('Nếu số đo đến liên tục và phải báo động ngay khi hết ổn định thì bạn đổi gì?',
            'If readings arrived live and you had to raise an alarm as soon as it is unstable, what would you change?'),
         _t('Nếu cho phép bỏ qua một số đo bị nhiễu thì bài toán đổi thế nào?',
            'If you were allowed to ignore one faulty reading, how would the problem change?')),
        _t('Cửa sổ trượt với hai hàng đợi đơn điệu giữ số lớn nhất và nhỏ nhất: thời gian O(n), bộ nhớ O(n).',
           'A sliding window with two monotonic queues for its largest and smallest value: O(n) time, O(n) memory.')),
    LiveProblem(
        'support-desk', 'hard',
        _t('Thời gian chờ hỗ trợ', 'Waiting for support'),
        _t('Khách gửi yêu cầu tới tổng đài, mỗi yêu cầu cần một số phút để xử lý. Ai rảnh trước thì nhận yêu cầu tiếp theo. '
           'Bạn hãy tìm xem người chờ lâu nhất phải chờ bao nhiêu phút.',
           'Customers send tickets to a support desk, and each takes some minutes to handle. Whoever is free first takes the '
           'next ticket. Find how many minutes the customer who waits longest has to wait.'),
        _t('Cho `tickets` là danh sách `[phút đến, số phút xử lý]` và `agents` là số nhân viên. Mỗi nhân viên xử lý một yêu cầu '
           'một lúc. Trả về thời gian chờ lâu nhất của một yêu cầu trước khi có người nhận.',
           '`tickets` is a list of `[minute it arrives, minutes it takes]` and `agents` is the number of people at the desk. '
           'Each handles one ticket at a time. Return the longest time a ticket waits before somebody takes it.'),
        'longest_wait', 'tickets, agents', '[[0, 5], [1, 3], [2, 4], [3, 2]], 2', '2',
        (Fact('order', 'in which order waiting tickets are handled, or whether they are sorted',
              _t('Danh sách đã xếp theo lúc đến, và ai đến trước thì được xử lý trước, kể cả khi đến cùng phút.',
                 'The tickets are sorted by arrival and handled first come, first served, also within the same minute.'),
              needed=True),
         Fact('same-moment', 'whether somebody can take a ticket in the very minute they finish another',
              _t('Được, vừa xong là nhận ngay yêu cầu kế tiếp trong cùng phút đó.',
                 'Yes, somebody who finishes can take the next ticket in the same minute.'), needed=True),
         Fact('empty', 'whether there can be no tickets',
              _t('Có thể không có yêu cầu nào, khi đó trả về không.', 'There can be none; return zero then.')),
         Fact('size', 'how many tickets and people there are',
              _t('Có thể tới hàng chục nghìn yêu cầu và hàng nghìn nhân viên.',
                 'Tens of thousands of tickets and thousands of people.'))),
        (Approach('scan-agents', 'for every ticket look through all people for the one who is free first, or simulate minute by '
                  'minute', 'time tickets times people'),
         Approach('heap', 'a heap (priority queue) of the times at which people become free', 'time tickets times log of people, '
                  'memory people', good=True)),
        (_t('Mỗi khi có yêu cầu mới, bạn cần biết đúng một điều về các nhân viên. Đó là gì?',
            'Whenever a ticket comes, you need to know just one thing about the people at the desk. What is it?'),
         _t('Bạn chỉ cần người rảnh sớm nhất. Hãy dùng một cấu trúc luôn lấy ra được số nhỏ nhất thật nhanh.',
            'You only need the one who is free first. Use a structure that gives you the smallest value quickly.'),
         _t('Giữ một heap các thời điểm rảnh của nhân viên. Có yêu cầu thì lấy thời điểm nhỏ nhất ra; lúc bắt đầu là số lớn hơn '
            'giữa lúc đó và lúc yêu cầu đến; rồi đưa lúc xong trở lại heap.',
            'Keep a heap of the times at which people become free. For a ticket take the smallest; it starts at the later of '
            'that time and its arrival; then put the time it ends back into the heap.')),
        (Edge('long-pause', 'nobody comes for a long time',
              _t('Nếu suốt một lúc lâu không có yêu cầu nào rồi mới có tiếp thì code của bạn tính lúc bắt đầu thế nào?',
                 'If no ticket comes for a long time and then one does, when does your code start it?')),
         Edge('more-agents', 'more people than tickets',
              _t('Nếu nhân viên nhiều hơn yêu cầu thì kết quả là gì?', 'What is the result with more people than tickets?')),
         Edge('empty', 'there are no tickets',
              _t('Nếu không có yêu cầu nào thì code của bạn trả về gì?', 'What does your code return with no tickets?'))),
        (_t('Nếu có yêu cầu gấp được chen lên trước thì bạn đổi cấu trúc dữ liệu thế nào?',
            'If urgent tickets could jump the queue, how would you change the data structures?'),
         _t('Làm sao tìm được số nhân viên ít nhất để không ai phải chờ quá năm phút?',
            'How would you find the fewest people needed so that nobody waits more than five minutes?')),
        _t('Heap các thời điểm rảnh, mỗi yêu cầu lấy người rảnh sớm nhất: thời gian O(n log k), bộ nhớ O(k).',
           'A heap of the times people become free, each ticket taking the earliest: O(n log k) time, O(k) memory.')),
)

PROBLEM_BY_ID = {problem.problem_id: problem for problem in LIVE_PROBLEMS}
# The hardest problems need a senior; an easy one says little about somebody experienced.
DIFFICULTIES: dict[str, tuple[Difficulty, ...]] = {
    'intern': ('easy',), 'junior': ('easy', 'medium'), 'middle': ('medium',), 'senior': ('medium', 'hard')}


@dataclass(frozen=True)
class LiveSide:
    side_id: str
    titles: dict[str, str]


# What a live-coding interview is graded on; the same for every role, like the topics of stories.
LIVE_SIDES = (
    LiveSide('LIVE-APPROACH', _t('Hiểu đề và cách giải', 'Understanding and approach')),
    LiveSide('LIVE-CODING', _t('Viết code', 'Writing code')),
    LiveSide('LIVE-TESTING', _t('Kiểm thử', 'Testing')),
    LiveSide('LIVE-COMMUNICATION', _t('Giao tiếp', 'Communication')),
)


def is_live_side(competency_id: str | None) -> bool:
    return bool(competency_id) and competency_id.startswith('LIVE-')
