"""Shared handling for skip and "I don't know" answers.

A skip ("bỏ qua", "skip this one") gives no evidence, so the question is left ungraded.
An "I don't know" answer is different: it is evidence that the candidate cannot answer,
so it is graded (as the lowest score) instead of being treated as a skip.
Both end the current question without a follow-up. "I don't know this, let us skip it" is both:
what the candidate cannot answer counts, whichever way they ask to go on.

Detection is deliberately conservative: an answer counts as "I don't know" only when it is
short, contains an admission phrase, and does not go on to attempt an answer ("but",
"maybe", "em nghĩ là"...). Anything else is graded as a normal answer, and the grader
prompt carries the same rule for wordings this module does not recognise.
"""

import re

SKIPS = frozenset({'bỏ qua', 'skip', 'next', 'next question', 'câu tiếp', 'câu tiếp theo',
                   'qua câu khác', 'chuyển câu', 'sang câu khác'})

# Politeness and pointers that do not change the meaning of a short reply.
_FILLER = re.compile(
    r"\b(xin lỗi|sorry|please|xin|cho (?:em|tôi|mình)|dạ|vâng|ạ|à|nhé|nha|nhá|ah|uh|um|hmm|ok|okay|"
    r"câu (?:này|hỏi này)|phần này|this one|this question|the question|for now|thôi|luôn|nữa|"
    r"ừ|ừm|ờ|ờm|ô|ồ|ơ|ôi|er|erm|oh|hm)\b")
# Asking for a moment to think: neither an answer nor a sign of one ("để em nghĩ" is not "em nghĩ là").
_THINKING = re.compile(
    r"\b(?:(?:để|cho|chờ|đợi)\s+(?:em|tôi|mình|con)\s+(?:xin\s+)?(?:suy\s+nghĩ|nghĩ|nhớ|xem)"
    r"(?:\s+(?:lại|thêm|đã|một|chút|tí|lát|xíu))*|let\s+me\s+(?:think|see)(?:\s+(?:about\s+(?:it|that|this)|"
    r"for\s+)?(?:\s*(?:a|one)\s+(?:second|moment|minute))?)?)\b")
_ADMISSION = re.compile(
    r"(\bi\s*(?:really\s*|honestly\s*|just\s*)?(?:do\s*not|don'?t|dont)\s*(?:really\s*)?(?:know|remember|recall)\b|"
    r"\b(?:can'?t|cannot|can\s*not)\s*(?:really\s*)?(?:remember|recall|explain|think\s*of)\b|\bnot\s*(?:really\s*)?familiar\b|"
    r"\bi\s*(?:have\s*|'?ve\s*)?(?:completely\s*|totally\s*)?forgot(?:ten)?\b(?!\s+to\b)|"
    r"\bidk\b|\bdunno\b|"
    r"\bno\s*(?:idea|clue)\b|\bnot\s*sure\b|\bunsure\b|\bhave\s*no\s*(?:idea|clue)\b|"
    r"\bcan'?t\s*answer\b|\bcannot\s*answer\b|\bhaven'?t\s*(?:learned|studied|used|worked)\b|"
    r"\bnever\s*(?:learned|studied|used|worked\s*with)\b|\bi\s*pass\b|"
    r"(?:không|chưa)\s*(?:còn\s*|hề\s*|thể\s*|thật\s*sự\s*|thực\s*sự\s*)?"
    r"(?:biết|rõ|nhớ|nắm|rành|nghĩ\s*ra|hiểu\s*(?:rõ|sâu|về|phần)|trả\s*lời\s*được|giải\s*thích\s*được)\b|"
    r"không\s*thể\s*(?:trả\s*lời|giải\s*thích)\b|nghĩ\s*(?:mãi\s*)?(?:không|chưa)\s*ra\b|quên\s*(?:mất|rồi|hết)\b|"
    r"chưa\s*(?:học|tìm\s*hiểu|làm|dùng|từng)|"
    r"^(?:em|tôi|mình)?\s*chịu$)")
# Signs that the candidate goes on to attempt an answer: grade it normally.
_ATTEMPT = re.compile(
    r"\b(but|however|although|though|maybe|perhaps|probably|i think|i guess|i believe|if|unless|"
    r"nếu|trừ khi|"
    r"nhưng|tuy nhiên|tuy vậy|có lẽ|chắc là|hình như|em nghĩ|tôi nghĩ|mình nghĩ|em đoán|theo em)\b")
# Long enough for a polite admission with its reason ("…chưa dùng X bao giờ nên không biết nó hoạt động
# thế nào ạ"); the leftover-word limit below keeps real answers out.
_MAX_ADMISSION_WORDS = 24
# Words that may surround an admission without adding content ("I'm really not sure about it",
# "Dạ em chưa dùng Docker Compose bao giờ nên em không biết ạ"): pronouns, connectives, time
# words and verbs of experience. Only topic names (e.g. "docker compose") should be left over.
_NEUTRAL = frozenset({
    'i', "i'm", 'im', "i've", 'ive', 'me', 'my', 'am', 'really', 'honestly', 'just', 'the', 'answer', 'to',
    'about', 'it', 'that', 'this', 'what', 'how', 'a', 'an', 'of', 'in', 'on', 'with', 'any', 'very', 'too',
    'so', 'because', 'since', 'ever', 'before', 'yet', 'never', 'not', 'have', 'had', 'used', 'use', 'using',
    'learned', 'worked', 'work', 'much', 'well', 'enough', 'topic', 'tool', 'experience', 'one',
    'em', 'tôi', 'mình', 'thật', 'sự', 'cái', 'này', 'đó', 'về', 'làm', 'sao', 'gì', 'được', 'câu', 'trả',
    'lời', 'thì', 'là', 'nên', 'vì', 'vậy', 'bao', 'giờ', 'từng', 'lần', 'nào', 'cả', 'hết', 'lắm', 'quá',
    'chút', 'nhiều', 'dùng', 'học', 'qua', 'với', 'phần', 'công', 'cụ', 'kiến', 'thức', 'kinh', 'nghiệm',
    'nghe', 'biết', 'cũng', 'chưa', 'không', 'có', 'ạ',
    # What is not known: "…không biết nó hoạt động thế nào / là gì / ra sao", "…how it works".
    'ra', 'nó', 'hoạt', 'động', 'thế', 'như', 'vận', 'hành', 'cơ', 'chế', 'cách', 'dụng', 'ứng', 'nguyên',
    'lý', 'đâu', 'mấy', 'lại', 'đến', 'tới', 'works', 'does', 'mean', 'means', 'is', 'are', 'why', 'handle', 'handles', 'concept', 'part', 'detail', 'details',
})
# Content words allowed after removing the admission ("I don't know Kubernetes" -> 1).
_MAX_LEFTOVER_WORDS = 3
# Upper bound for accepting the interviewer model's skip / don't-know label (see answer_kind).
_MAX_MODEL_LABEL_WORDS = 100


def _normalize(text: str) -> str:
    text = text.strip().casefold().replace('’', "'")
    text = re.sub(r"[.!?,;:…\"“”()\[\]-]+", " ", text)
    return " ".join(text.split())


def _core(text: str) -> str:
    """The reply without politeness words, e.g. "bỏ qua câu này ạ" -> "bỏ qua"."""
    return " ".join(_FILLER.sub(" ", _THINKING.sub(" ", _normalize(text))).split())


# A request to move on without answering, however politely it is worded ("Dạ câu này em xin
# phép bỏ qua", "Can we skip this one?"). "Pass" stays an "I don't know" admission.
_SKIP = re.compile(
    r"\b(?:bỏ\s+qua|skip|next\s+question|move\s+on|go\s+to\s+the\s+next|"
    r"(?:chuyển|qua|sang)\s+(?:sang\s+)?câu\s+(?:tiếp(?:\s+theo)?|khác|sau)|câu\s+(?:tiếp\s+theo|khác)|"
    r"(?:xin\s+)?phép\s+không\s+trả\s+lời|không\s+muốn\s+trả\s+lời|(?:would|'d)\s+rather\s+not\s+answer|"
    r"prefer\s+not\s+to\s+answer)\b")
# Words that may surround a skip request without adding content.
_SKIP_NEUTRAL = frozenset({
    'em', 'tôi', 'mình', 'chúng', 'xin', 'phép', 'cho', 'được', 'không', 'có', 'thể', 'chuyển', 'sang',
    'qua', 'câu', 'tiếp', 'theo', 'khác', 'sau', 'này', 'hỏi', 'muốn', 'hãy', 'đi', 'luôn', 'tạm', 'trước',
    'đã', 'với', 'lại', 'anh', 'chị', 'bạn', 'trả', 'lời', 'thì', 'nên', 'vì', 'là', 'ạ', 'nhé', 'nha',
    'i', 'we', 'can', 'could', 'let', 'us', "let's", 'lets', 'to', 'the', 'this', 'that', 'one', 'question',
    'would', "i'd", 'id', 'like', 'want', 'go', 'move', 'on', 'next', 'please', 'if', 'possible', 'and',
    'maybe', 'just', 'for', 'now', 'rather', 'not', 'answer', 'it', 'ok', 'okay',
})


def is_skip_answer(text: str) -> bool:
    """Explicit skip: the question gets no grade."""
    core = _core(text)
    if core in SKIPS:
        return True
    if not core or len(core.split()) > _MAX_ADMISSION_WORDS or not _SKIP.search(core):
        return False
    leftover = [word for word in _SKIP.sub(" ", core).split() if word not in _SKIP_NEUTRAL]
    return not leftover


def is_dont_know_answer(text: str) -> bool:
    """A short admission of not knowing, with no attempt at an answer."""
    normalized = _normalize(text)
    if not normalized or len(normalized.split()) > _MAX_ADMISSION_WORDS or is_clarification_request(text):
        return False
    if _ATTEMPT.search(_ADMISSION.sub(" ", _THINKING.sub(" ", normalized))):
        return False
    core = _core(text)
    if not _ADMISSION.search(core):
        return False
    leftover = [word for word in _ADMISSION.sub(" ", core).split() if word not in _NEUTRAL]
    return len(leftover) <= _MAX_LEFTOVER_WORDS


def ends_question(text: str) -> bool:
    """Answers that move the interview on without a follow-up."""
    return is_skip_answer(text) or is_dont_know_answer(text)


def answer_kind(text: str, model_label: str | None = None) -> str:
    """Classify a candidate message as 'skip', 'dont_know' or 'answer'.

    The text detectors above are deliberately conservative and miss long, polite wordings
    ("…em chưa làm streaming bao giờ, các project toàn chạy batch nên em không biết… có nghe
    qua watermark nhưng không rõ nó hoạt động thế nào"). The interviewer model reads the whole
    message and labels it; its label is accepted only when the text itself contains a skip or
    admission phrase, so a model mistake cannot turn a real answer into a zero.
    """
    if is_skip_answer(text):
        return 'skip'
    if is_dont_know_answer(text):
        return 'dont_know'
    core = _core(text)
    if not core or len(core.split()) > _MAX_MODEL_LABEL_WORDS:
        # A long message is an answer whatever it admits; graders still see the admission.
        return 'answer'
    if model_label in ('skip', 'dont_know'):
        # The two labels are close ("I used AI for this and no longer know it, let us skip it"), so
        # the words decide: the same message must not be graded once and left out the next time.
        if _ADMISSION.search(core):
            return 'dont_know'
        if _SKIP.search(core):
            return 'skip'
    return 'answer'


_EMPTY_WORDS = frozenset({'là', 'thì', 'mà', 'và', 'rồi', 'nên', 'so', 'well', 'and', 'the', 'i', 'em', 'tôi', 'mình'})


def says_nothing(text: str) -> bool:
    """A fragment without content, such as "Ừm" or "Ô là", which speech recognition sends now and then."""
    return all(word in _EMPTY_WORDS for word in _core(text).split())


def could_not_answer(turns) -> bool:
    """Whether everything said about a question is that the candidate does not know. Skips are left out before."""
    said = [turn for turn in turns if not says_nothing(turn.text)]
    return bool(said) and all(is_dont_know_turn(turn) for turn in said)


def answers_question(turn) -> bool:
    """A candidate turn about its question (anything but a request to clarify the question)."""
    return turn.role == 'user' and getattr(turn, 'kind', 'answer') != 'clarification_request'


def is_skip_turn(turn) -> bool:
    return getattr(turn, 'kind', 'answer') == 'skip' or is_skip_answer(turn.text)


def is_dont_know_turn(turn) -> bool:
    return getattr(turn, 'kind', 'answer') == 'dont_know' or is_dont_know_answer(turn.text)


# A request to clarify the question itself ("Do you mean X or Y?", "Ý anh là…?", "Cho em hỏi
# lại: anh muốn em tập trung vào X hay Y ạ?"), as opposed to an answer. It is not graded, and
# the interviewer rephrases the question. The interviewer prompt carries the same rule for
# wordings these patterns miss.
_ADDRESS = r"(?:anh|chị|bạn|thầy|cô|anh/chị|anh chị|ad|you)"
_SELF = r"(?:em|tôi|mình|con|i)"
_SCOPE_VERBS = (r"(?:trả\s+lời|tập\s+trung|nói|giải\s+thích|trình\s+bày|đi\s+sâu|viết|code|làm|mô\s+tả|"
                r"so\s+sánh|phân\s+tích|nêu|liệt\s+kê|focus|answer|talk|explain|describe|cover|write|code|"
                r"compare|go\s+into|discuss|elaborate)")
_CLARIFY = re.compile(
    # English
    r"(\b(?:do|did)\s+you\s+mean\b|\bwhat\s+do\s+you\s+mean\b|\byou\s+mean\b.*\?|"
    r"\b(?:could|can|would)\s+you\s+(?:please\s+)?(?:clarify|repeat|rephrase|restate|explain\s+(?:the|your|this)\s+question)\b|"
    r"\bare\s+you\s+asking\b|\bis\s+(?:the|this)\s+question\s+(?:about|asking)\b|"
    r"\bwhat\s+(?:exactly\s+)?(?:does|do)\s+(?:the\s+question|you)\s+(?:want|expect|mean)\b|"
    rf"\bshould\s+i\s+{_SCOPE_VERBS}\b.*\?|"
    rf"\b(?:do|would)\s+you\s+(?:want|like|prefer)\s+me\s+to\b|"
    r"\b(?:can|could|may)\s+i\s+ask\b|\bquick\s+question\b|"
    r"\b(?:i\s+)?(?:don'?t|do\s+not)\s+understand\s+(?:the|your|this)\s+question\b|"
    r"\bwhich\s+(?:one|part|aspect)\b.*\?|"
    # Vietnamese
    rf"\bý\s+{_ADDRESS}\s+(?:là|muốn|đang)\b|\bý\s+(?:là|của\s+câu\s+hỏi)\b.*\?|"
    rf"\bcó\s+phải\s+(?:{_ADDRESS}\s+)?(?:đang\s+|muốn\s+)?hỏi\b|"
    rf"\b{_ADDRESS}\s+(?:đang\s+|muốn\s+)hỏi\b|\bcâu\s+hỏi\s+(?:này\s+)?(?:là|muốn\s+hỏi|hỏi\s+về|nghĩa\s+là)\b.*\?|"
    rf"\bcho\s+{_SELF}\s+hỏi\b|\b{_SELF}\s+(?:muốn\s+|xin\s+)?hỏi\s+(?:lại|thêm|rõ|chút|một\s+chút|trước)\b|"
    rf"\b{_ADDRESS}\s+(?:có\s+)?(?:muốn|cần|mong)\s+{_SELF}\s+{_SCOPE_VERBS}\b|"
    rf"\b{_ADDRESS}\s+(?:có\s+thể\s+)?(?:nhắc|đọc|nói|lặp)\s+lại\b|"
    rf"\b{_ADDRESS}\s+(?:có\s+thể\s+)?(?:nói|giải\s+thích|làm)\s+rõ\b|"
    r"\bnhắc\s+lại\s+câu\s+hỏi\b|\bgiải\s+thích\s+(?:lại|rõ\s+hơn)\s+câu\s+hỏi\b|\bphạm\s+vi\s+(?:của\s+)?câu\s+hỏi\b|"
    rf"\b(?:chưa|không)\s+(?:(?:hiểu|nghe|nắm)(?:\s+(?:rõ|được|kịp|hết))?|rõ)\s+(?:câu\s+hỏi|ý\s+câu\s+hỏi|ý\s+{_ADDRESS})\b|"
    rf"\b{_SELF}\s+(?:có\s+)?(?:nên|cần|phải)\s+{_SCOPE_VERBS}\b.*\?|"
    r"\bhay\s+là\b.*\?)"
)
# Short meta-comments / pushbacks about the interviewer's own question ("đó là câu hỏi của bạn mà?",
# "You just asked that question."). Kept separate from _CLARIFY so real answers that casually refer
# to the question ("Về câu hỏi của anh, em sẽ dùng...", "As you just asked..., I would...") are
# never misclassified as clarifications.
_META_PUSHBACK = re.compile(
    r"(\bthat(?:'s| is)\s+your\s+question\b|\byou\s+just\s+asked\b|"
    r"\bwhat\s+are\s+you\s+asking\b|\bquestion\s+(?:doesn'?t|does\s+not)\s+make\s+sense\b|"
    rf"\b(?:đó|đây)\s+là\s+câu\s+hỏi\s+của\s+{_ADDRESS}\b|\b{_ADDRESS}\s+(?:vừa|mới)\s+hỏi\b|"
    rf"\bsao\s+{_ADDRESS}\s+lại\s+hỏi\b|\b{_ADDRESS}\s+(?:đang\s+|muốn\s+)?hỏi\s+gì\b|"
    r"\bcâu\s+hỏi\s+(?:này\s+)?(?:(?:bị|có\s+vẻ|nghe|hơi)\s+)+(?:lạ|khó\s+hiểu|lặp|trùng|sai|nhầm|không\s+liên\s+quan)\b)"
)
_META_ANSWER_PIVOT = re.compile(
    rf"(\b(?:nhưng|tuy\s+nhiên|về\s+câu\s+hỏi|but|however|i\s+would|i'd|i\s+will|i\s+use|we\s+use|"
    rf"as\s+you\s+just|như\s+{_ADDRESS}\s+(?:vừa|mới)|"
    rf"{_SELF}\s+(?:sẽ|dùng|sử\s+dụng|chọn|nghĩ|tạo|làm|triển\s+khai))\b)"
)
_BARE_REPEAT = re.compile(
    r"^(?:cái\s+gì(?:\s+cơ|\s+ạ|\s+vậy)?|sao\s+(?:cơ|ạ|vậy)|gì\s+(?:cơ|ạ|vậy)|hả|dạ\s+gì\s+ạ|"
    r"pardon|excuse\s+me|sorry|what|huh|come\s+again)\s*[?!.]*$"
)
_MAX_META_WORDS = 18
# "… X hay Y ạ?" / "… X or Y?": a choice put to the interviewer, when the whole message is
# that question (an answer may pose a rhetorical question and then go on to answer it).
_CHOICE = re.compile(r"\b(?:hay|hoặc|or)\b[^?]*\?\s*(?:ạ|nhé|nha|vậy|ạ\s*\?)?\s*$")
_ASKS_INTERVIEWER = re.compile(rf"\b{_ADDRESS}\b|\b{_SELF}\s+(?:có\s+)?(?:nên|cần|phải)\b|\bshould\s+i\b")
_MAX_CLARIFY_WORDS = 50
_MAX_BARE_CHOICE_WORDS = 10


def is_clarification_request(text: str) -> bool:
    """A short message asking what the question means instead of answering it."""
    raw = " ".join(text.strip().casefold().replace('’', "'").split())
    if not raw or len(raw.split()) > _MAX_CLARIFY_WORDS:
        return False
    if _BARE_REPEAT.match(raw) or _CLARIFY.search(raw):
        return True
    if len(raw.split()) <= _MAX_META_WORDS and _META_PUSHBACK.search(raw) and not _META_ANSWER_PIVOT.search(raw):
        return True
    # A bare short choice ("Training hay inference ạ?") is a question back, not an answer.
    return bool(_CHOICE.search(raw) and (_ASKS_INTERVIEWER.search(raw) or len(raw.split()) <= _MAX_BARE_CHOICE_WORDS))


# Self-reported background that the CV can confirm or contradict: ownership or seniority
# ("I led…", "em phụ trách…") and scale ("50 pipelines", "5 năm").
_FIRST_PERSON = re.compile(r"\b(i|i'm|i've|i'd|we|my|our|me|em|tôi|mình|chúng em|chúng tôi|bọn em)\b")
_OWNERSHIP = re.compile(
    r"\b(led|lead|leading|headed|managed|manage|managing|owned|own|architected|designed|built|"
    r"set up|created|founded|implemented|mentored|supervised|was responsible|am responsible|in charge|"
    r"experience|experienced|worked as|working as|certified|kinh nghiệm|từng làm|đã làm việc|chứng chỉ|"
    r"dẫn dắt|quản lý|phụ trách|chịu trách nhiệm|tự thiết kế|thiết kế|tự xây dựng|xây dựng|"
    r"đứng đầu|trưởng nhóm|leader|team lead|tech lead|điều hành|vận hành toàn bộ|toàn bộ hệ thống)\b")
# Running, processing or training at a stated volume is a claim too ("em vận hành hơn 200 DAG",
# "pipeline của em chạy một tỷ bản ghi mỗi ngày", "huấn luyện trên 5 triệu ảnh"). Without a volume these
# verbs only describe practice ("em chạy test") or a method ("lấy khoảng top 50, k khoảng 60").
_OPERATION = re.compile(
    r"\b(vận hành|chạy|triển khai|duy trì|xử lý|phát triển|đảm nhận|huấn luyện|"
    r"operate|operated|operating|run|ran|running|deploy|deployed|maintain|maintained|maintaining|"
    r"handle|handled|handling|process|processed|processing|developed|serve|served|serving|"
    r"train|trained|training)\b")
# Large magnitudes said in words ("một tỷ", "hàng triệu", "billions of"), not only in digits.
_MAGNITUDE = r"(?:chục|trăm|nghìn|ngàn|vạn|triệu|tỷ|tỉ|hundreds?|thousands?|millions?|billions?|trillions?)"
_UNITS = (
    r"(?:năm|years?|tháng|months?|pipelines?|services?|microservices?|nodes?|servers?|máy chủ|clusters?|"
    r"người|members?|engineers?|thành viên|users?|người dùng|khách hàng|customers?|dự án|projects?|"
    r"repos?|repositories|pb|tb|gb|rps|qps|requests?|deployments?|lần deploy|teams?|nhóm|"
    r"dags?|jobs?|tasks?|bảng|tables?|bản ghi|records?|dòng|rows?|sự kiện|events?|messages?|"
    r"truy vấn|queries|ảnh|images?|gpus?|samples?|mẫu|tài liệu|documents?|models?|mô hình)")
_WORD_MAGNITUDE = (
    rf"\b(?:hàng|vài|mấy|một|hai|ba|năm|mười|hơn|trên|gần|khoảng|over|several|a few|one|two|\d+(?:[.,]\d+)?)\s+"
    rf"{_MAGNITUDE}\b|\b{_MAGNITUDE}\s+of\b")
_COUNTED = rf"\b\d+(?:[.,]\d+)?\s*(?:k|m|b|triệu|nghìn|ngàn|tỷ|tỉ|million|thousand|billion)?\s*{_UNITS}\b"
# A counted amount of something: what operation verbs need to make a claim.
_VOLUME = re.compile(rf"({_WORD_MAGNITUDE}|{_COUNTED})")
# Any scale wording, including a bare approximate number ("hơn 3", "10+"); enough next to ownership.
_SCALE = re.compile(rf"(\b(?:hơn|trên|over|more than|about|khoảng|gần)\s+\d+|\d+\s*\+|{_WORD_MAGNITUDE}|{_COUNTED})")
_SENTENCE = re.compile(r"[^.!?\n;]+[.!?]?")


_EMPLOYER = re.compile(
    r"\b(worked at|work at|working at|interned at|intern at|at my (?:company|job|last job)|"
    r"làm việc tại|làm việc ở|làm tại|làm ở|thực tập tại|thực tập ở|công ty|dự án|project|production|khách hàng)\b")


def looks_like_self_claim(text: str) -> bool:
    """Whether a phrase states something about the candidate's background the CV could check.

    Used to discard probe output such as "Cách em áp dụng:" that is not a claim at all.
    """
    lowered = text.casefold()
    return (len(lowered.split()) >= 3
            and bool(_OWNERSHIP.search(lowered) or _SCALE.search(lowered) or _EMPLOYER.search(lowered)))


def find_self_claim(text: str) -> str | None:
    """The strongest verifiable claim about the candidate's own background, verbatim.

    A sentence qualifies when it states ownership/seniority together with first person or
    scale. Concept explanations ("Terraform builds infrastructure") do not qualify.
    """
    best, best_score = None, 0
    for match in _SENTENCE.finditer(text):
        sentence = match.group(0).strip()
        lowered = sentence.casefold()
        ownership = bool(_OWNERSHIP.search(lowered))
        operation = bool(_OPERATION.search(lowered))
        scale = bool(_SCALE.search(lowered))
        first_person = bool(_FIRST_PERSON.search(lowered))
        volume = bool(_VOLUME.search(lowered))
        if not ((ownership and (first_person or scale)) or (operation and volume)):
            continue
        score = 1 + scale + first_person
        if score > best_score:
            best, best_score = sentence.rstrip('.!?;').strip(), score
    return best or None


def dont_know_only_competencies(answers_by_question: dict, competency_of: dict[str, str]) -> set[str]:
    """Competencies whose every answered question is an "I don't know".

    They are graded, but there is nothing to praise, so their feedback has an
    improvement and no strength. ``answers_by_question`` holds non-skip user turns.
    """
    flags: dict[str, list[bool]] = {}
    for question_id, turns in answers_by_question.items():
        if turns:
            flags.setdefault(competency_of[question_id], []).append(could_not_answer(turns))
    return {cid for cid, values in flags.items() if all(values)}


# A competency scored at most this ("weak, with major gaps or errors") may have no strength:
# forcing one makes graders praise a misconception ("recognises schema drift" for a wrong answer).
OPTIONAL_STRENGTH_MAX_SCORE = 2


def optional_strength_ids(scores) -> set[str]:
    """Competencies whose (competency_id, score) pair allows omitting the strength."""
    return {cid for cid, score in scores if score is not None and score <= OPTIONAL_STRENGTH_MAX_SCORE}


def optional_improvement_ids(scores) -> set[str]:
    """Competencies with the full score: forcing an improvement there makes graders write praise into it."""
    return {cid for cid, score in scores if score == 5}


def feedback_coverage_ok(keys, competency_ids, *, no_strength_ids=frozenset(),
                         optional_strength_ids=frozenset(), optional_improvement_ids=frozenset()) -> bool:
    """Check the (competency, kind) pairs of public feedback.

    Every competency needs exactly one improvement, or at most one for ``optional_improvement_ids``
    (scored 5: there may be nothing to improve). It needs exactly one strength too,
    except: none for ``no_strength_ids`` (nothing but "I don't know"), and at most one
    for ``optional_strength_ids`` (scored 1-2: there may be nothing honest to praise).
    """
    keys = list(keys)
    competency_ids = set(competency_ids)
    if len(keys) != len(set(keys)) or any(cid not in competency_ids for cid, _ in keys):
        return False
    present = set(keys)
    for cid in competency_ids:
        if (cid, 'improvement') not in present and cid not in optional_improvement_ids:
            return False
        has_strength = (cid, 'strength') in present
        if cid in no_strength_ids:
            if has_strength:
                return False
        elif not has_strength and cid not in optional_strength_ids:
            return False
    return all(kind in ('strength', 'improvement') for _, kind in keys)
