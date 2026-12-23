"""Practice mode: up to two hints a question, each taking 0.5 from that question's score, and the last
answer can be taken back and given again. The real mode has neither."""

import asyncio

from test_answer_again import finished, graders, harness, save
from test_turn_trace import FakeModel, Harness, run

from evals.uc06.cases import GOOD_ANSWERS, make_state, run_council
from interview_core.contracts import Hint


class HintModel(FakeModel):
    def __init__(self):
        self.hints = 0

    async def structured(self, messages, schema, budget):
        if schema.__name__ == "_Hint":
            self.hints += 1
            return schema(hint=f"Gợi ý {self.hints}: nghĩ về chi phí khi ghi.")
        return await super().structured(messages, schema, budget)


async def seed(h, owner, consent, sid, mode):
    await h.seed(owner, consent, sid)
    state = h.store.sessions[sid]
    state.config.mode = mode
    state.pending_question = "Câu Q-01?"


async def control(client, auth, sid, action, key):
    revision = (await client.get(f"/core/v1/sessions/{sid}", headers=auth)).json()["revision"]
    response = await client.post(f"/core/v1/sessions/{sid}/{action}", headers={**auth, "Idempotency-Key": key},
                                 json={"expected_revision": revision})
    return response.status_code, response.json()


def test_practice_gives_two_hints_a_question_and_the_real_mode_none(tmp_path):
    model = HintModel()
    h = Harness(tmp_path, model=model)

    async def scenario():
        async with h.client() as client:
            auth, owner, consent = await h.new_owner(client)
            await seed(h, owner, consent, "s-1", "practice")
            view = (await client.get("/core/v1/sessions/s-1", headers=auth)).json()
            assert view["mode"] == "practice" and view["hints_left"] == 2 and view["hints"] == []
            assert (await control(client, auth, "s-1", "hint", "h1"))[0] == 200
            status, view = await control(client, auth, "s-1", "hint", "h2")
            assert status == 200 and view["hints_left"] == 0
            assert view["hints"] == ["Gợi ý 1: nghĩ về chi phí khi ghi.", "Gợi ý 2: nghĩ về chi phí khi ghi."]
            status, error = await control(client, auth, "s-1", "hint", "h3")
            assert (status, error["code"]) == (429, "HINT_LIMIT_REACHED")
            assert model.hints == 2

            await seed(h, owner, consent, "s-2", "exam")
            view = (await client.get("/core/v1/sessions/s-2", headers=auth)).json()
            assert view["mode"] == "exam" and view["hints_left"] == 0
            assert (await control(client, auth, "s-2", "hint", "h4"))[0] == 409
            assert model.hints == 2
    run(scenario())


def test_the_last_answer_can_be_taken_back_once_in_practice(tmp_path):
    h = Harness(tmp_path, model=HintModel())

    async def scenario():
        async with h.client() as client:
            auth, owner, consent = await h.new_owner(client)
            await seed(h, owner, consent, "s-1", "practice")
            points = h.store.sessions["s-1"].answer_points = {"Q-01": ["Ít index vì ghi nhiều"]}
            assert (await control(client, auth, "s-1", "hint", "h1"))[0] == 200
            answered = (await h.post_turn(client, auth, "s-1", "turn-1", revision=1)).json()
            assert answered["can_redo"] and answered["question_id"] == "Q-02"
            assert len(answered["transcript"]) == 3

            status, view = await control(client, auth, "s-1", "redo", "r1")
            assert status == 200 and not view["can_redo"]
            assert view["question_id"] == "Q-01" and [t["turn_id"] for t in view["transcript"]] == ["t-0"]
            assert len(view["hints"]) == 1  # A hint once seen stays counted.
            assert h.store.sessions["s-1"].answer_points == points
            assert (await control(client, auth, "s-1", "redo", "r2"))[0] == 409  # Only the last answer.

            again = await h.post_turn(client, auth, "s-1", "turn-2", revision=view["revision"])
            assert again.status_code == 200 and again.json()["question_id"] == "Q-02"
            texts = [t["turn_id"] for t in again.json()["transcript"]]
            assert "turn-1" not in texts and "turn-2" in texts

            await seed(h, owner, consent, "s-2", "exam")
            answered = (await h.post_turn(client, auth, "s-2", "turn-3")).json()
            assert not answered["can_redo"]
            assert (await control(client, auth, "s-2", "redo", "r3"))[0] == 409
    run(scenario())


def test_hints_take_from_the_average_in_the_report_and_the_session_list(tmp_path):
    h = harness(tmp_path)

    async def scenario():
        async with h.client() as client:
            auth, owner, _ = await h.new_owner(client)
            state = await finished(owner)
            raw = state.report.conclusion.average_score
            state.config.mode = "practice"
            # Two hints on the graded question, one on the question left unanswered, which has no score.
            state.hints = [Hint(question_id=q, text="…", created_at=0) for q in ("q-db-1", "q-db-1", "q-api-1")]
            await save(h, state)
            report = (await client.get("/core/v1/sessions/s-1/report", headers=auth)).json()
            assert report["mode"] == "practice" and len(report["hints"]) == 3
            # 0.5 for each hint over the one graded question, but never below 1.
            assert report["conclusion"]["average_score"] == max(1.0, raw - 1.0)
            assert report["hint_penalty"] == round(raw - report["conclusion"]["average_score"], 2)

            state.hints *= 10  # Far more than the score: the report says what was really taken.
            h.store.sessions["s-1"] = state
            report = (await client.get("/core/v1/sessions/s-1/report", headers=auth)).json()
            assert report["conclusion"]["average_score"] == 1.0
            assert report["hint_penalty"] == round(raw - 1.0, 2)
    asyncio.run(scenario())


def test_grading_a_practice_interview_keeps_the_lower_average():
    async def graded(mode, hints):
        state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"], "q-api-1": GOOD_ANSWERS["q-api-1"]})
        state.config.mode = mode
        state.hints = [Hint(question_id="q-db-1", text="…", created_at=0)] * hints
        await run_council(state, graders())
        return state.report

    exam, practice = asyncio.run(graded("exam", 0)), asyncio.run(graded("practice", 1))
    # One hint on one of two graded questions: 0.25 off the average.
    assert practice.conclusion.average_score == exam.conclusion.average_score - 0.25
    assert f"{practice.conclusion.average_score:.1f}".replace(".", ",") in practice.summary
