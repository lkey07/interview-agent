"""What a behavioural interview asks about: soft-skill topics, their questions and what a good story shows.

The topics are the same for every role and level, so a story told for one job description counts for all.
Every question can be answered with something from school, a personal project or a job, and asks for one
thing: it is heard, not read.
"""

from dataclasses import dataclass

from .contracts import Level


@dataclass(frozen=True)
class StoryTopic:
    topic_id: str
    titles: dict[str, str]
    # What job descriptions call it; the model matches their lines against this.
    covers: str
    questions: dict[str, tuple[str, ...]]
    # What a good story shows. For the graders and the feedback after the interview.
    signals: dict[str, tuple[str, ...]]
    levels: tuple[Level, ...] = ('intern', 'junior', 'middle', 'senior')


# In the order an interview takes them when neither the job description nor earlier results say otherwise.
STORY_TOPICS: tuple[StoryTopic, ...] = (
    StoryTopic(
        'BHV-TEAMWORK', {'vi': 'Làm việc nhóm', 'en': 'Teamwork'},
        'working in a team, collaboration, cooperating with other departments, helping colleagues',
        {
            'vi': (
                'Kể về một lần bạn cùng nhiều người hoàn thành một việc mà một mình bạn không làm nổi.',
                'Kể về một lần bạn giúp một người trong nhóm đang bị chậm hoặc gặp khó.',
                'Kể về một lần nhóm bạn phân công chưa ổn và bạn đã xử lý ra sao.',
                'Kể về một lần bạn phải làm chung với người có cách làm việc rất khác bạn.',
            ),
            'en': (
                'Tell me about a time you and others finished something you could not have done alone.',
                'Tell me about a time you helped someone on your team who was behind or stuck.',
                'Tell me about a time the work in your team was divided badly and what you did about it.',
                'Tell me about a time you had to work with someone whose way of working was very different from yours.',
            ),
        },
        {
            'vi': ('Nói rõ phần việc của mình trong nhóm', 'Chủ động phối hợp hoặc hỗ trợ người khác',
                   'Đặt mục tiêu chung lên trên phần việc riêng', 'Kết quả của cả nhóm và điều rút ra'),
            'en': ('Says clearly what their own part in the team was', 'Took the initiative to coordinate or help',
                   'Put the shared goal above their own part', 'The result for the team and what they learned'),
        }),
    StoryTopic(
        'BHV-OWNERSHIP', {'vi': 'Chủ động và trách nhiệm', 'en': 'Ownership and initiative'},
        'being proactive, responsibility, ownership, working independently, commitment, carefulness, discipline',
        {
            'vi': (
                'Kể về một lần bạn tự nhận một việc mà không ai giao cho bạn.',
                'Kể về một lần bạn phát hiện một vấn đề mà người khác bỏ qua.',
                'Kể về một việc bạn theo đến cùng dù giữa chừng rất dễ bỏ cuộc.',
                'Kể về một lần bạn phải tự quyết định khi không có ai hướng dẫn.',
            ),
            'en': (
                'Tell me about a time you took on something nobody had asked you to do.',
                'Tell me about a time you noticed a problem that others had overlooked.',
                'Tell me about something you saw through to the end when it would have been easy to give up.',
                'Tell me about a time you had to decide on your own with nobody to guide you.',
            ),
        },
        {
            'vi': ('Tự nhận ra việc cần làm', 'Hành động cụ thể của chính mình, không chờ được giao',
                   'Theo việc đến khi xong', 'Kết quả cụ thể của việc đã làm'),
            'en': ('Saw for themselves what had to be done', 'Concrete steps of their own, without waiting to be told',
                   'Followed the work through to the end', 'A concrete result of what they did'),
        }),
    StoryTopic(
        'BHV-CONFLICT', {'vi': 'Bất đồng và xung đột', 'en': 'Disagreement and conflict'},
        'handling conflict, negotiation, persuading others, difficult customers or stakeholders',
        {
            'vi': (
                'Kể về một lần bạn bất đồng ý kiến với người làm chung.',
                'Kể về một lần bạn phải thuyết phục người khác đổi ý.',
                'Kể về một lần bạn phải làm theo một quyết định mà bạn không đồng ý.',
                'Kể về một lần bạn phải làm việc với một người khó tính.',
            ),
            'en': (
                'Tell me about a time you disagreed with someone you were working with.',
                'Tell me about a time you had to change someone else\'s mind.',
                'Tell me about a time you had to go along with a decision you disagreed with.',
                'Tell me about a time you had to deal with a difficult person.',
            ),
        },
        {
            'vi': ('Trình bày được cả quan điểm của người kia', 'Trao đổi trực tiếp, dựa vào lý lẽ hoặc dữ kiện',
                   'Giữ được quan hệ làm việc', 'Cách bất đồng được giải quyết và điều rút ra'),
            'en': ('Explains the other person\'s point of view as well', 'Talked it over directly, with reasons or facts',
                   'Kept the working relationship', 'How the disagreement ended and what they learned'),
        }),
    StoryTopic(
        'BHV-FAILURE', {'vi': 'Sai lầm và tiếp nhận góp ý', 'en': 'Mistakes and feedback'},
        'accepting feedback or criticism, honesty, learning from mistakes, improving oneself',
        {
            'vi': (
                'Kể về một lần bạn mắc sai lầm gây ảnh hưởng đến công việc.',
                'Kể về một lần bạn đặt mục tiêu nhưng không đạt được.',
                'Kể về một lời góp ý khó nghe mà bạn từng nhận được.',
                'Kể về một việc bạn đã làm mà nếu được làm lại, bạn sẽ làm khác.',
            ),
            'en': (
                'Tell me about a time a mistake of yours affected the work.',
                'Tell me about a time you set a goal and did not reach it.',
                'Tell me about a piece of criticism you received that was hard to hear.',
                'Tell me about something you did that you would do differently today.',
            ),
        },
        {
            'vi': ('Nhận phần lỗi của mình, không đổ cho hoàn cảnh', 'Việc đã làm để sửa hoặc giảm hậu quả',
                   'Nêu được nguyên nhân', 'Thay đổi cụ thể sau đó để không lặp lại'),
            'en': ('Owns their part instead of blaming circumstances', 'What they did to repair or limit the damage',
                   'Names the cause', 'A concrete change afterwards so that it does not happen again'),
        }),
    StoryTopic(
        'BHV-PROBLEM', {'vi': 'Giải quyết vấn đề', 'en': 'Problem solving'},
        'problem solving, analytical or logical thinking, critical thinking, creativity, decision making',
        {
            'vi': (
                'Kể về vấn đề khó nhất mà bạn từng giải quyết được.',
                'Kể về một lần bạn phải quyết định khi chưa có đủ thông tin.',
                'Kể về một lần cách làm đầu tiên của bạn không hiệu quả.',
                'Kể về một lần bạn tìm ra cách làm tốt hơn cách mọi người đang làm.',
            ),
            'en': (
                'Tell me about the hardest problem you have managed to solve.',
                'Tell me about a time you had to decide without enough information.',
                'Tell me about a time your first approach did not work.',
                'Tell me about a time you found a better way than the one everybody was using.',
            ),
        },
        {
            'vi': ('Mô tả rõ vấn đề và vì sao nó khó', 'Tìm nguyên nhân hoặc so sánh các lựa chọn trước khi làm',
                   'Các bước chính mình đã làm và lý do', 'Kết quả đo được hoặc kiểm chứng được'),
            'en': ('Describes the problem and why it was hard', 'Looked for the cause or compared options first',
                   'The steps they took themselves and why', 'A result that was measured or checked'),
        }),
    StoryTopic(
        'BHV-PRESSURE', {'vi': 'Áp lực và ưu tiên công việc', 'en': 'Pressure and priorities'},
        'working under pressure, deadlines, time management, multitasking, prioritising, planning and organising',
        {
            'vi': (
                'Kể về một lần bạn phải hoàn thành công việc với hạn chót rất gấp.',
                'Kể về một lần bạn có nhiều việc cùng đến hạn.',
                'Kể về một lần yêu cầu bị thay đổi khi bạn đã làm được một nửa.',
                'Kể về một lần bạn nhận ra mình sẽ không kịp hạn.',
            ),
            'en': (
                'Tell me about a time you had to finish something with very little time.',
                'Tell me about a time several things were due at once.',
                'Tell me about a time the requirements changed when you were halfway through.',
                'Tell me about a time you realised you were going to miss a deadline.',
            ),
        },
        {
            'vi': ('Nói rõ áp lực đến từ đâu', 'Cách chọn việc làm trước và lý do',
                   'Báo sớm hoặc thương lượng khi cần', 'Việc có kịp hay không và điều rút ra'),
            'en': ('Says where the pressure came from', 'How they chose what to do first and why',
                   'Warned others early or negotiated when needed', 'Whether it was done in time and what they learned'),
        }),
    StoryTopic(
        'BHV-LEARNING', {'vi': 'Học hỏi và thích nghi', 'en': 'Learning and adapting'},
        'eagerness to learn, self-study, adapting to change, curiosity, keeping up with new things',
        {
            'vi': (
                'Kể về một lần bạn phải học một thứ hoàn toàn mới trong thời gian ngắn.',
                'Kể về một lần bạn phải thích nghi với một thay đổi lớn.',
                'Kể về một điều bạn tự học rồi đem dùng được vào việc thật.',
                'Kể về một lần bạn nhận ra mình còn thiếu một kỹ năng quan trọng.',
            ),
            'en': (
                'Tell me about a time you had to learn something completely new in a short time.',
                'Tell me about a time you had to adapt to a big change.',
                'Tell me about something you taught yourself and then put to real use.',
                'Tell me about a time you realised you were missing an important skill.',
            ),
        },
        {
            'vi': ('Lý do phải học hoặc thay đổi', 'Cách học cụ thể: nguồn, thứ tự, cách tự kiểm tra',
                   'Dùng điều đã học vào việc thật', 'Kết quả và cách học sau này khác đi thế nào'),
            'en': ('Why they had to learn or change', 'How they learned: sources, order, checking themselves',
                   'Used what they learned in real work', 'The result and how they learn differently since'),
        }),
    StoryTopic(
        'BHV-COMMUNICATION', {'vi': 'Giao tiếp', 'en': 'Communication'},
        'communication, presentation, explaining to non-experts, reporting, listening, writing documents',
        {
            'vi': (
                'Kể về một lần bạn phải giải thích một điều phức tạp cho người không cùng chuyên môn.',
                'Kể về một lần hai bên hiểu lầm nhau khi làm việc.',
                'Kể về một lần bạn phải báo tin xấu cho người khác.',
                'Kể về một lần bạn phải thuyết trình trước nhiều người.',
            ),
            'en': (
                'Tell me about a time you had to explain something complex to someone outside your field.',
                'Tell me about a time there was a misunderstanding at work or in a project.',
                'Tell me about a time you had to give someone bad news.',
                'Tell me about a time you had to present to a group of people.',
            ),
        },
        {
            'vi': ('Hiểu người nghe cần gì', 'Chọn cách nói phù hợp: ví dụ, hình vẽ, bớt thuật ngữ',
                   'Kiểm tra lại xem người nghe đã hiểu chưa', 'Kết quả của cuộc trao đổi'),
            'en': ('Understood what the listener needed', 'Chose a fitting way: examples, drawings, less jargon',
                   'Checked whether the listener had understood', 'What came of the conversation'),
        }),
    StoryTopic(
        'BHV-LEADERSHIP', {'vi': 'Dẫn dắt và kèm cặp', 'en': 'Leading and mentoring'},
        'leadership, leading a team, mentoring or coaching others, delegating, managing people',
        {
            'vi': (
                'Kể về một lần bạn dẫn dắt một nhóm qua giai đoạn khó khăn.',
                'Kể về một lần bạn kèm cặp một người và người đó tiến bộ.',
                'Kể về một lần bạn phải giao việc quan trọng cho người khác.',
                'Kể về một lần bạn phải đưa ra một quyết định mà nhóm không thích.',
            ),
            'en': (
                'Tell me about a time you led a group through a difficult period.',
                'Tell me about a time you mentored someone and they got better.',
                'Tell me about a time you had to hand important work over to someone else.',
                'Tell me about a time you had to make a decision your team did not like.',
            ),
        },
        {
            'vi': ('Vai trò dẫn dắt thật sự của mình', 'Hiểu từng người và chọn cách phù hợp',
                   'Chịu trách nhiệm về kết quả chung', 'Thay đổi thấy được ở nhóm hoặc ở người được kèm'),
            'en': ('Their actual role in leading', 'Understood each person and chose a fitting way',
                   'Took responsibility for the shared result', 'A visible change in the team or the person'),
        },
        ('middle', 'senior')),
)

# How nearly every real interview begins. It asks for no story, so it is asked, read and graded in its own
# way, and it opens every interview that has room for more than one question.
INTRO = StoryTopic(
    'BHV-INTRO', {'vi': 'Giới thiệu bản thân', 'en': 'Introducing yourself'},
    'introducing oneself, motivation for the job',
    {
        'vi': ('Để bắt đầu, bạn giới thiệu ngắn gọn về bản thân nhé.',),
        'en': ('To start with, please tell me briefly about yourself.',),
    },
    {
        'vi': ('Hiện đang làm gì hoặc học gì', 'Kinh nghiệm cụ thể gần với công việc này',
               'Lý do muốn làm công việc này', 'Ngắn gọn, có mạch, không đọc lại cả CV'),
        'en': ('What they do or study now', 'Concrete experience that is close to this job',
               'Why they want this job', 'Short and connected, not the whole CV read aloud'),
    })

TOPIC_BY_ID = {topic.topic_id: topic for topic in (INTRO, *STORY_TOPICS)}


def is_story_topic(competency_id: str | None) -> bool:
    return competency_id in TOPIC_BY_ID


def story_signals(topic_id: str, language: str) -> list[str]:
    return list(TOPIC_BY_ID[topic_id].signals[language])
