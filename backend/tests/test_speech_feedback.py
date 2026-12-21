"""How the candidate spoke: the browser's timing is kept with spoken answers, the report says what
to change about length, pace, pauses and fillers, and behavioural answers get their STAR parts."""

import asyncio

from test_answer_again import finished, harness, save
from test_turn_trace import Harness, run

from evals.uc09.regression import _build_benchmark_fixture
from interview_app.features.feedback.skill import (
    InterviewFeedbackService,
    _PracticeFeedbackDraft,
)
from interview_app.features.knowledge.signals import QuestionSignalsStore
from interview_core.contracts import CallContext, SpeechTiming, Turn
from interview_core.delivery import question_delivery

TEN_WORDS = "Em dùng chỉ mục để tìm nhanh trong bảng lớn"


def turn(text, turn_id="u-1"):
    return Turn(turn_id=turn_id, role="user", question_id="q", text=text, input_mode="voice")


def said(text, *, talk_s, wait_s=1, pauses_s=(), language="vi"):
    timing = SpeechTiming(talk_ms=talk_s * 1000, wait_ms=wait_s * 1000, pauses_ms=[p * 1000 for p in pauses_s])
    return question_delivery("q", [turn(text)], {"u-1": timing}, language)


def test_an_even_answer_gets_no_notes():
    item = said(" ".join([TEN_WORDS] * 8), talk_s=30)
    assert item["pace"] == 160 and item["words"] == 80 and item["talk_seconds"] == 30
    assert item["notes"] == []


def test_pace_leaves_long_pauses_out_and_needs_enough_speech():
    # 80 words in 30 s of which 10 s were two pauses: 240 a minute while speaking.
    assert said(" ".join([TEN_WORDS] * 8), talk_s=30, pauses_s=(4, 6))["pace"] == 240
    assert said(" ".join([TEN_WORDS] * 3), talk_s=8)["pace"] is None


def test_each_habit_has_its_note():
    many = " ".join([TEN_WORDS] * 8)
    assert said(" ".join([TEN_WORDS] * 20), talk_s=30)["notes"] == ["fast"]  # 400 a minute
    assert said(many, talk_s=60)["notes"] == ["slow"]  # 80 a minute
    assert said(many, talk_s=40, pauses_s=(3, 4))["notes"] == ["long_pauses"]
    assert said(many, talk_s=40, pauses_s=(7,))["notes"] == ["long_pauses"]
    assert said(many, talk_s=30, pauses_s=(2,))["notes"] == []  # A breath is not a long pause.
    assert said(many, talk_s=30, wait_s=12)["notes"] == ["slow_start"]
    assert said("Em dùng B-tree", talk_s=4)["notes"] == ["short"]
    assert said(" ".join([TEN_WORDS] * 60), talk_s=200)["notes"] == ["long"]


def test_fillers_count_only_when_they_are_frequent():
    filled = "À thì em dùng ừm index B-tree, ờ để tìm nhanh hơn. Ừm cái đó"
    item = said(filled + " " + " ".join([TEN_WORDS] * 3), talk_s=15)
    assert item["fillers"] == 4 and "fillers" in item["notes"]
    # The same four in a long answer are normal speech; "kiểu" and the "à" of "và" are not fillers.
    item = said(filled + " kiểu dữ liệu và bảng " + " ".join([TEN_WORDS] * 10), talk_s=45)
    assert item["fillers"] == 4 and "fillers" not in item["notes"]
    english = "Um so I would uh add an index, er, on the column and then hmm check the plan " * 2
    assert said(english, talk_s=12, language="en")["fillers"] == 8


def test_without_timing_only_the_words_are_judged():
    item = question_delivery("q", [turn("Ừm à ờ em không chắc lắm ừm")], {}, "vi")
    assert "talk_seconds" not in item and "pace" not in item
    assert item["notes"] == ["fillers"]


def _post(client, auth, sid, turn_id, *, mode, timing):
    body = {"answer": "Em dùng index B-tree để tìm nhanh hơn", "client_turn_id": turn_id,
            "answer_to_question_id": "Q-01", "expected_revision": 0, "input_mode": mode, "timing": timing}
    return client.post(f"/core/v1/sessions/{sid}/turns",
                       headers={**auth, "Idempotency-Key": f"key-{turn_id}"}, json=body)


def test_the_timing_of_a_spoken_answer_is_kept_and_a_typed_one_has_none(tmp_path):
    h = Harness(tmp_path)
    timing = {"talk_ms": 12_000, "wait_ms": 1500, "pauses_ms": [2500]}

    async def scenario():
        async with h.client() as client:
            auth, owner, consent = await h.new_owner(client)
            for sid, mode in (("s-1", "voice"), ("s-2", "text")):
                await h.seed(owner, consent, sid)
                assert (await _post(client, auth, sid, f"t-{sid}", mode=mode, timing=timing)).status_code == 200
            assert (await h.store.get_owned("s-1", owner)).speech_timings == {"t-s-1": SpeechTiming(**timing)}
            assert (await h.store.get_owned("s-2", owner)).speech_timings == {}
            await h.seed(owner, consent, "s-3")
            bad = await _post(client, auth, "s-3", "t-3", mode="voice", timing={**timing, "pauses_ms": [-5]})
            assert bad.status_code == 422
    run(scenario())


def test_the_report_tells_how_each_spoken_question_went(tmp_path):
    h = harness(tmp_path)

    async def scenario():
        async with h.client() as client:
            auth, owner, _ = await h.new_owner(client)
            state = await finished(owner)
            for item in state.transcript:
                if item.role == "user":
                    item.input_mode = "voice"
                    state.speech_timings[item.turn_id] = SpeechTiming(talk_ms=4000, wait_ms=14_000)
            await save(h, state)
            report = (await client.get("/core/v1/sessions/s-1/report", headers=auth)).json()
            [item] = report["delivery"]
            assert item["question_id"] == "q-db-1" and item["wait_seconds"] == 14
            assert "slow_start" in item["notes"]
    asyncio.run(scenario())


def _feedback(star_parts):
    request = _build_benchmark_fixture()
    draft = _PracticeFeedbackDraft.model_validate({
        "question_feedbacks": [
            {"question_id": "BEJ-DATA-002", "sample_answer": "Dùng EXPLAIN rồi tạo index.",
             "star_parts": ["action"]},
            {"question_id": "BEJ-API-005", "sample_answer": "Kể theo STAR.", "star_parts": star_parts,
             "star_sample_answer": {"situation": "Dự án", "task": "Đổi API", "action": "Báo trước",
                                    "result": "Không gián đoạn"}},
        ],
        "improvement_plan": {"summary": "Ôn index."},
    })

    class Model:
        async def structured(self, messages, schema, budget):
            budget.model_request()
            return draft

    service = InterviewFeedbackService(Model(), signals_store=QuestionSignalsStore())
    ctx = CallContext(owner_id="o", session_id="s", run_id="r", operation_id="op")
    feedback = asyncio.run(service.generate_feedback(ctx, request))
    return {item.question_id: item.star_parts for item in feedback.question_feedbacks}


def test_behavioural_answers_get_their_star_parts_in_order():
    parts = _feedback(["result", "situation", "result"])
    assert parts == {"BEJ-DATA-002": None, "BEJ-API-005": ["situation", "result"]}
    assert _feedback([])["BEJ-API-005"] == []
    assert _feedback(None)["BEJ-API-005"] is None
