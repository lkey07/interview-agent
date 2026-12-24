"""What a candidate's message is: an answer, a question back, "I don't know" or a wish to skip."""

import pytest

from interview_core.answers import (
    answer_kind,
    ends_question,
    is_clarification_request,
    is_dont_know_answer,
    is_skip_answer,
)

DONT_KNOW_LONG = (
    "Dạ thật lòng thì phần streaming em chưa làm thực tế bao giờ ạ. Các project của em toàn chạy batch "
    "theo lịch trên Databricks, em chưa đụng tới Kafka hay Structured Streaming nên em không biết xử lý "
    "late data với thứ tự sự kiện cụ thể ra sao. Em có nghe qua chữ watermark nhưng không rõ nó hoạt động "
    "thế nào."
)
POLITE_SKIP = ("Dạ câu này em xin phép bỏ qua ạ, em muốn để thời gian cho các câu sau. "
               "Mình chuyển sang câu tiếp theo được không ạ?")


@pytest.mark.parametrize("text", [
    "Do you mean DevOps as a culture, or the specific tools and pipelines?",
    "Ý anh là hỏi về CI hay CD ạ?",
    "Anh có thể nhắc lại câu hỏi được không?",
    "Em chưa hiểu câu hỏi lắm",
    "Could you clarify what you mean by scaling?",
    "Should I focus on Docker or Kubernetes?",
    ("Dạ cho em hỏi lại chút: anh/chị muốn em tập trung vào kiến trúc tổng thể của Mixtral, "
     "hay đi sâu vào công thức của load balancing loss ạ?"),
    "Anh muốn em code luôn hay chỉ giải thích ý tưởng ạ?",
    "Em nên trình bày theo hướng lý thuyết hay thực tế ạ?",
    "Cho em hỏi câu này là về training hay inference ạ?",
    "Chị có thể nhắc lại câu hỏi được không ạ?",
    "Bạn có thể nói rõ hơn phạm vi câu hỏi không?",
    "Training hay inference ạ?",
    "Em muốn hỏi lại chút, ý anh là RAG nói chung hả?",
    "Do you want me to write the code or just explain?",
    "Can I ask whether this is about training or serving?",
    "Would you like me to focus on the router or the loss?",
    "Should I compare them on cost or on quality?",
    "LoRA or QLoRA?",
])
def test_a_question_back_is_recognised(text):
    assert is_clarification_request(text)


@pytest.mark.parametrize("text", [
    "CI is when code is merged frequently and tested automatically.",
    "Em dùng FROM python, copy code vào bằng COPY . ., chạy pip install.",
    "Is it better to use Docker or VMs? It depends on isolation needs.",
    "Em dùng Docker hay là Kubernetes thì tùy, Docker đơn giản hơn.",
    "MoE có nhiều expert, router chọn top-2 expert cho mỗi token, load balancing loss giúp phân tải đều.",
    "Em sẽ chọn LoRA hoặc QLoRA tùy VRAM, QLoRA tiết kiệm bộ nhớ hơn.",
    "Router dùng softmax trên logits rồi lấy top-k, sau đó cộng auxiliary loss.",
    "Trong dự án em viết system prompt yêu cầu model trích dẫn điều luật.",
])
def test_an_answer_is_no_question_back(text):
    assert not is_clarification_request(text)


@pytest.mark.parametrize("text", [
    "Dạ câu này em xin phép bỏ qua",
    "Dạ câu này em xin phép bỏ qua, mình chuyển sang câu tiếp theo được không ạ.",
    "Em xin phép không trả lời câu này ạ",
    "Cho em qua câu khác nhé",
    "Can we skip this one?",
    "I would rather not answer this one, can we move on?",
])
def test_polite_skips_are_skips(text):
    assert is_skip_answer(text)


@pytest.mark.parametrize("text", [
    "Em bỏ qua bước normalize vì dữ liệu đã sạch",
    "We skip the warmup phase and train directly",
    "Em không biết, bỏ qua câu này",  # an admission: graded, not skipped
])
def test_skip_words_inside_answers_are_not_skips(text):
    assert not is_skip_answer(text)


@pytest.mark.parametrize("text", [
    "Dạ thật ra em chưa dùng FlashAttention bao giờ nên em không biết nó hoạt động thế nào ạ.",
    "Em chưa tìm hiểu cơ chế này nên không rõ nó vận hành ra sao",
    "I don't know how FlashAttention works.",
    "Tôi không biết cách nó xử lý ạ",
])
def test_dont_know_with_what_is_unknown(text):
    assert is_dont_know_answer(text)


@pytest.mark.parametrize("text", [
    "Em không biết chắc nhưng em nghĩ FlashAttention chia Q K V thành block để giảm memory",
    "Em chưa làm MoE thực tế, router chọn top-2 expert bằng softmax gating và aux loss cân bằng tải",
])
def test_attempts_after_an_admission_are_answers(text):
    assert not is_dont_know_answer(text)


@pytest.mark.parametrize("text, expected", [
    ("Dạ em chưa dùng Docker Compose bao giờ nên em không biết ạ.", True),
    ("Dạ phần này em không rõ lắm ạ.", True),
    ("I've never used Docker Compose before so I don't know.", True),
    ("Nếu không biết trước tải thì dùng autoscaling", False),
    ("Docker Compose là công cụ định nghĩa nhiều container trong một file YAML, em chưa dùng nhiều.", False),
])
def test_dont_know_with_topic_and_connectives(text, expected):
    assert is_dont_know_answer(text) is expected


@pytest.mark.parametrize("text,skip,dont_know", [
    ("bỏ qua", True, False), ("Skip.", True, False),
    ("I don't know.", False, True), ("I don’t know", False, True), ("Tôi không biết", False, True),
    ("em không biết!", False, True), ("không rõ", False, True),
    ("I don't know Kubernetes well, but a Deployment has replicas.", False, False),
    # Variants that must generalise, not just the phrases seen in demo runs.
    ("Em không biết ạ, em chưa học phần này", False, True),
    ("Sorry, I really don't know the answer to this question.", False, True),
    ("I'm not sure.", False, True), ("No idea", False, True), ("idk", False, True),
    ("Em chịu", False, True), ("Mình không nhớ", False, True), ("I haven't used Terraform", False, True),
    ("Em không trả lời được câu này", False, True), ("Honestly, I don't know.", False, True),
    ("Tôi chưa nghĩ ra.", False, True), ("Em nghĩ mãi không ra ạ", False, True), ("Em quên mất rồi", False, True),
    ("Phần này em chưa nắm được ạ", False, True), ("Em không nắm rõ nữa", False, True), ("I can't recall.", False, True),
    ("I've completely forgotten.", False, True), ("I'm not familiar with Kafka", False, True),
    ("Để em nghĩ một chút. Em không biết ạ.", False, True), ("Let me think. I don't know.", False, True),
    ("Em không biết, mình qua câu khác nhé", False, True),
    ("Bỏ qua câu này ạ", True, False), ("Skip this one please", True, False), ("next question", True, False),
    ("cho em qua câu khác", True, False),
    # Real answers or stop-word utterances (handled by UI /finish button, not chat text).
    ("dừng lại", False, False), ("dừng", False, False),
    ("Nếu không biết trước tải thì dùng autoscaling", False, False),
    ("I'm not sure, maybe it uses YAML?", False, False),
    ("Em không chắc nhưng em nghĩ CI là tích hợp liên tục", False, False),
    ("Hệ thống chịu tải bằng load balancer", False, False),
    ("Em chưa làm thực tế nhưng em biết Terraform dùng HCL", False, False),
    ("Em không hiểu rõ câu hỏi ạ", False, False), ("I forgot to close the connection", False, False),
    ("Do quên đóng kết nối nên hết pool", False, False), ("Để em nghĩ một chút", False, False),
    ("A skip list", False, False), ("skip connections in ResNet", False, False),
])
def test_skip_and_dont_know_are_distinct(text, skip, dont_know):
    assert is_skip_answer(text) is skip
    assert is_dont_know_answer(text) is dont_know
    assert ends_question(text) is (skip or dont_know)


@pytest.mark.parametrize("label", ["skip", "dont_know"])
@pytest.mark.parametrize("text", [
    ("Trong quá trình xây dựng code, tôi có sử dụng AI để code phần này nên bây giờ tôi cũng không nắm rõ nữa. "
    "Hãy bỏ qua câu này nhé."),
    "Phần này giống như trước, trong lúc code em sử dụng AI nên bây giờ em chưa nắm rõ code. Mình bỏ qua câu này nhé.",
    "I let an assistant write that part of the project, so I can't explain how it works any more. Can we skip it?",
])
def test_the_same_admission_is_graded_whichever_label_the_model_gives(text, label):
    assert answer_kind(text, label) == "dont_know"


@pytest.mark.parametrize("text, label, expected", [
    (DONT_KNOW_LONG, "dont_know", "dont_know"),
    (DONT_KNOW_LONG, "answer", "answer"),
    (POLITE_SKIP, "skip", "skip"),
    ("Dạ câu này em xin phép bỏ qua ạ.", "answer", "skip"),        # text detector alone
    ("Em không biết ạ.", "answer", "dont_know"),                     # text detector alone
    # The model's label needs an admission / skip phrase in the text itself.
    ("Watermark giới hạn độ trễ, Spark giữ state tới khi event time vượt ngưỡng.", "dont_know", "answer"),
    ("Watermark giới hạn độ trễ, Spark giữ state tới khi event time vượt ngưỡng.", "skip", "answer"),
    # A long message is an answer whatever the label says.
    ("Em không rõ lắm nhưng " + "watermark giữ state theo event time " * 20, "dont_know", "answer"),
])
def test_the_words_said_weigh_more_than_the_label_of_the_model(text, label, expected):
    assert answer_kind(text, label) == expected
