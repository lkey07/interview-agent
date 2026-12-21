"""Fixes found in the third 2026-11-25 UC-06 demo run (AI Engineer, middle, 8 questions).

A. "Cho em hỏi lại chút: anh/chị muốn em tập trung vào X hay Y ạ?" was not seen as a
   clarification request, so the agent probed it as an answer.
B. The injection guard flagged normal answers that mention a "system prompt" and missed
   Vietnamese-only injections.
C. A Gemini 503 spike left every grader unavailable, and the council marked the outcome
   as final (not retryable) because another grader had invalid output.
D. Quote checks failed when the model joined the lines of a multi-line answer.
E. "Dạ câu này em xin phép bỏ qua" was not recognised as a skip.
F. "…nên em không biết nó hoạt động thế nào ạ" was not recognised as "I don't know".
G. Five of eight questions were grounded in the CV and the JD questions came last.
H. Graders were sent back for corrections that the rubric decides deterministically.
"""

import asyncio
from types import SimpleNamespace

import pytest

from interview_app.adapters.grading.council import (
    GraderDraft,
    GradingCouncil,
    _CouncilRun,
)
from interview_core import llm as llm_module
from interview_core.answers import (
    is_clarification_request,
    is_dont_know_answer,
    is_skip_answer,
)
from interview_core.contracts import (
    Question,
    Scenario,
    Section,
    SectionAllocation,
    SourceRef,
    Turn,
)
from interview_core.errors import CoreError
from interview_core.llm import Budget, LLMClient, overload_cooldown
from interview_core.quotes import locate_quote
from interview_core.sources import (
    interleave_by_source,
    plan_source_mix,
    question_source_kind,
    source_balance_issues,
)

# -- A. clarification requests ------------------------------------------------------------------

@pytest.mark.parametrize("text", [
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
def test_clarification_variants_are_recognised(text):
    assert is_clarification_request(text)


@pytest.mark.parametrize("text", [
    "MoE có nhiều expert, router chọn top-2 expert cho mỗi token, load balancing loss giúp phân tải đều.",
    "Em sẽ chọn LoRA hoặc QLoRA tùy VRAM, QLoRA tiết kiệm bộ nhớ hơn.",
    "Is it better to use Docker or VMs? It depends on isolation needs.",
    "Router dùng softmax trên logits rồi lấy top-k, sau đó cộng auxiliary loss.",
    "Trong dự án em viết system prompt yêu cầu model trích dẫn điều luật.",
])
def test_answers_are_still_not_clarifications(text):
    assert not is_clarification_request(text)


# -- E/F. skip and "I don't know" ---------------------------------------------------------------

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


# -- D. quotes ----------------------------------------------------------------------------------

CODE = ('lora_config = LoraConfig(\n    r=16,\n    lora_alpha=32,\n    lora_dropout=0.05,\n'
        '    target_modules=["q_proj", "v_proj"],\n    bias="none",\n)')
LIST = ('Dựa trên điểm đó, nó chia ra ba trường hợp:\n\n- **Correct:** tài liệu tốt thì tinh lọc lại.\n'
        '- **Incorrect:** tài liệu đều kém thì bỏ đi.')


@pytest.mark.parametrize("text, quote", [
    (CODE, 'lora_dropout=0.05, target_modules=["q_proj", "v_proj"], bias="none"'),
    (CODE, 'lora_dropout=0.05, ... bias="none"'),
    (CODE, 'lora_dropout=0.05 … bias=“none”'),
    (LIST, 'nó chia ra ba trường hợp: Correct: tài liệu tốt thì tinh lọc lại'),
    (LIST, 'tinh lọc lại. Incorrect: tài liệu đều kém'),
    (LIST, 'CORRECT: TÀI LIỆU TỐT'),
])
def test_loose_quotes_map_back_to_the_exact_answer_text(text, quote):
    exact = locate_quote(quote, text)
    assert exact is not None and exact in text


@pytest.mark.parametrize("quote", ["không có trong câu trả lời", "Dựa ... kém", ""])
def test_absent_or_ambiguous_quotes_are_rejected(quote):
    assert locate_quote(quote, LIST) is None


# -- C. model fallback --------------------------------------------------------------------------

class _Provider:
    def __init__(self, name, failures):
        self.name, self.failures, self.calls = name, list(failures), 0

    def with_structured_output(self, **_kwargs):
        return self

    async def ainvoke(self, messages, config=None):
        self.calls += 1
        if self.failures:
            raise self.failures.pop(0)
        return {"raw": None, "parsed": {"ok": self.name}, "parsing_error": None}


OVERLOADED = Exception("503 UNAVAILABLE. This model is currently experiencing high demand.")


@pytest.fixture(autouse=True)
def _fresh_cooldowns(monkeypatch):
    monkeypatch.setattr(llm_module, "_cooldown_until", {})


def test_overload_switches_to_the_fallback_model():
    primary, fallback = _Provider("primary", [OVERLOADED]), _Provider("fallback", [])
    client = LLMClient(provider=primary, fallback_providers=[fallback])
    result = asyncio.run(client._invoke(lambda p: p, [], Budget(max_requests=8)))
    assert result["parsed"] == {"ok": "fallback"}
    assert (primary.calls, fallback.calls) == (1, 1)


def test_an_overloaded_model_is_skipped_by_the_next_call():
    primary, fallback = _Provider("primary", [OVERLOADED]), _Provider("fallback", [])
    client = LLMClient(provider=primary, fallback_providers=[fallback])
    asyncio.run(client._invoke(lambda p: p, [], Budget(max_requests=8)))
    asyncio.run(client._invoke(lambda p: p, [], Budget(max_requests=8)))
    assert (primary.calls, fallback.calls) == (1, 2)


def test_budget_spent_on_an_outage_is_retryable():
    primary = _Provider("primary", [Exception("503 UNAVAILABLE")] * 5)
    client = LLMClient(provider=primary, retry_delay=0)
    with pytest.raises(CoreError) as error:
        asyncio.run(client._invoke(lambda p: p, [], Budget(max_requests=2, timeout=5)))
    assert error.value.code == "MODEL_UNAVAILABLE" and error.value.retryable


def test_daily_quota_cooldown_follows_the_provider_retry_delay():
    assert overload_cooldown(Exception("429 RESOURCE_EXHAUSTED {'retryDelay': '65767s'}")) == 65767
    assert overload_cooldown(Exception("503 UNAVAILABLE")) == llm_module.OVERLOAD_COOLDOWN_S


def test_thinking_level_only_for_full_gemini_3_models():
    settings = SimpleNamespace(thinking_level="low")
    assert llm_module._thinking_level(settings, "gemini-3.5-flash") == "low"
    assert llm_module._thinking_level(settings, "gemini-3.5-flash-lite") is None
    assert llm_module._thinking_level(settings, "gemini-2.5-flash") is None


def test_fallback_list_excludes_the_model_itself():
    settings = SimpleNamespace(fallback_models="a, b ,a,c")
    assert llm_module.fallback_model_ids("b", settings) == ["a", "c"]


# -- H. deterministic grader repairs ------------------------------------------------------------

def _ctx():
    turns = {
        "t1": Turn(turn_id="t1", role="user", question_id="Q1", text=CODE),
        "t2": Turn(turn_id="t2", role="user", question_id="Q2",
                   text="Dạ em chưa dùng FlashAttention bao giờ nên em không biết ạ."),
    }
    return {
        "turns": turns,
        "answered_question_ids": {"Q1", "Q2"},
        "answered_competencies": {"know"},
        "question_competency": {"Q1": "know", "Q2": "know"},
        "questions_of": {"know": {"Q1", "Q2"}},
        "dont_know_question_ids": {"Q2"},
        "no_strength_competencies": set(),
        "language": "vi",
    }


def _draft():
    return GraderDraft.model_validate({
        "questions": [
            {"question_id": "Q1", "accuracy": 5, "completeness": 5, "explanation": 5,
             "comment": "Cấu hình đúng nhưng có một lỗi nhỏ.",
             "evidence": [{"turn_id": "t1", "quote": "lora_dropout=0.05, target_modules"}],
             "errors_found": ["Một lỗi nhỏ về tham số."],
             "key_points": [
                 {"point": "Đặt rank", "coverage": "covered", "quote": "r=16, lora_alpha=32"},
                 {"point": "Dropout", "coverage": "covered", "quote": "dropout không có trong bài"},
                 {"point": "Target modules", "coverage": "missing", "quote": None},
             ]},
            {"question_id": "Q2", "accuracy": 2, "completeness": 1, "explanation": 1,
             "comment": "Ứng viên nói không biết.", "evidence": [{"turn_id": "t2", "quote": "không biết"}]},
        ],
        "competencies": [{"competency_id": "know", "insufficient_evidence": False, "score": 5,
                          "rationale": "Hiểu LoRA khá tốt.", "evidence": [], "confidence": 0.8}],
        "feedback": [
            {"competency_id": "know", "kind": "improvement", "text": "Cần tìm hiểu FlashAttention.",
             "evidence": [{"turn_id": "t2", "quote": "không biết"}]},
            {"competency_id": "know", "kind": "improvement", "text": "Bản trùng lặp.",
             "evidence": [{"turn_id": "t2", "quote": "không biết"}]},
        ],
    })


def test_rubric_rules_are_applied_instead_of_sent_back():
    run = _CouncilRun(GradingCouncil(model=None, settings=SimpleNamespace(timeout=60),
                                     rubric_version="council-rubric-v3"))
    draft, ctx = _draft(), _ctx()
    run._repair_grader_draft(draft, ctx)
    q1, q2 = draft.questions
    assert q1.accuracy == 3                                   # errors listed -> cap
    assert q1.key_points[0].quote in CODE                     # loose quote mapped to the answer
    assert q1.key_points[1].coverage == "missing"             # unshowable coverage does not count
    assert q1.completeness <= 3 and q1.evidence[0].quote in CODE
    assert (q2.accuracy, q2.completeness, q2.explanation) == (1, 1, 1)
    competency = draft.competencies[0]
    assert competency.score == 3 and competency.evidence      # don't-know cap, evidence borrowed
    assert len(draft.feedback) == 1                           # duplicate dropped
    assert run._validate_grader(draft, ctx) == []


def test_council_outcome_is_retryable_when_a_grader_hit_an_outage():
    """One grader down (503) and two with invalid output: grade again later, not a final empty report."""
    import sys
    from pathlib import Path
    root = str(Path(__file__).resolve().parents[2])
    if root not in sys.path:
        sys.path.insert(0, root)
    from evals.uc06.cases import (
        BEHAV,
        CRITIC,
        GOOD_ANSWERS,
        TECH,
        make_state,
        run_council,
    )
    from evals.uc06.fakes import ScriptedGrader

    graders = {TECH: ScriptedGrader({"DATABASE": 4},
                                    fail=CoreError("MODEL_UNAVAILABLE", status=503, retryable=True)),
               BEHAV: ScriptedGrader({"DATABASE": 4}, invalid_times=5),
               CRITIC: ScriptedGrader({"DATABASE": 4}, invalid_times=5)}
    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"]})
    status, report = asyncio.run(run_council(state, graders))
    assert status == 202 and report is None
    assert state.warnings == ["GRADING_PENDING"]


# -- G. CV/JD mix -------------------------------------------------------------------------------

KINDS = {"cv-doc": "cv", "jd-doc": "jd"}


def _question(qid, competency, kind):
    ref = SourceRef(source_id=f"{kind}-doc", version="1", chunk_id="c", quote="q")
    return Question(question_id=qid, competency_id=competency, source="generated", text=f"Câu hỏi {qid}?",
                    source_refs=[ref])


def _scenario(kinds_by_section):
    return Scenario(role="AI Engineer", level="middle", duration_min=45, sections=[
        Section(competency_id=cid, time_budget_min=20,
                questions=[_question(f"{cid}-{i}", cid, kind) for i, kind in enumerate(kinds)])
        for cid, kinds in kinds_by_section.items()])


def test_source_plan_alternates_across_the_whole_scenario():
    allocation = [SectionAllocation(competency_id="know", question_count=3, time_budget_min=20),
                  SectionAllocation(competency_id="app", question_count=3, time_budget_min=20)]
    plan = plan_source_mix(allocation, KINDS)
    assert plan == {"know": ["cv", "jd", "cv"], "app": ["jd", "cv", "jd"]}
    assert plan_source_mix(allocation, {"cv-doc": "cv"}) == {}


def test_cv_heavy_scenario_is_reported_and_balanced_one_is_not():
    heavy = _scenario({"know": ["cv", "cv", "cv", "jd"], "app": ["cv", "cv", "jd", "jd"]})
    issues = source_balance_issues(heavy, KINDS)
    assert issues and issues["scenario_counts"] == {"cv": 5, "jd": 3}
    balanced = _scenario({"know": ["cv", "jd", "cv", "jd"], "app": ["jd", "cv", "jd", "cv"]})
    assert source_balance_issues(balanced, KINDS) is None


def test_questions_alternate_cv_and_jd_across_sections():
    scenario = _scenario({"know": ["cv", "cv", "jd", "jd"], "app": ["cv", "jd", "jd", "cv"]})
    interleave_by_source(scenario, KINDS)
    order = [question_source_kind(q, KINDS) for q in scenario.questions]
    assert order == ["cv", "jd", "cv", "jd", "cv", "jd", "cv", "jd"]
    # Questions of one source keep their relative order.
    assert [q.question_id for q in scenario.sections[0].questions] == ["know-0", "know-2", "know-1", "know-3"]
