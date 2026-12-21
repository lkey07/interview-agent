"""Voice answers: browser speech-to-text needs the speech consent, is recorded on the turn and
in its trace, and tells the graders the text was transcribed."""

import asyncio

from test_turn_trace import Harness, folded, run

from interview_app.adapters.identity.local import LocalPrivacy, UserPrivacy
from interview_app.features.auth.service import InMemoryAuthStore
from interview_core.contracts import Principal


def _post(client, auth, sid, turn_id, *, mode=None):
    body = {"answer": "Em dùng index B-tree để tìm nhanh hơn", "client_turn_id": turn_id,
            "answer_to_question_id": "Q-01", "expected_revision": 0}
    if mode is not None:
        body["input_mode"] = mode
    return client.post(f"/core/v1/sessions/{sid}/turns",
                       headers={**auth, "Idempotency-Key": f"key-{turn_id}"}, json=body)


class _NoSpeechPrivacy(LocalPrivacy):
    async def check_speech_consent(self, principal):
        return False


def test_voice_turn_is_recorded_and_traced_as_speech_to_text(tmp_path):
    h = Harness(tmp_path)

    async def scenario():
        async with h.client() as client:
            auth, owner, consent = await h.new_owner(client)
            await h.seed(owner, consent, "s-1")
            response = await _post(client, auth, "s-1", "turn-1", mode="voice")
            assert response.status_code == 200
            assert response.json()["language"] == "vi"
            user_turn = next(t for t in response.json()["transcript"] if t["turn_id"] == "turn-1")
            assert user_turn["input_mode"] == "voice"
            events = folded((await h.read(client, auth, "s-1", "turn-1")).json()["events"])
            speech = [e for e in events if e["name"] == "speech_to_text"]
            assert len(speech) == 1 and speech[0]["type"] == "tool" and speech[0]["status"] == "ok"
    run(scenario())


def test_text_turn_has_no_speech_step(tmp_path):
    h = Harness(tmp_path)

    async def scenario():
        async with h.client() as client:
            auth, owner, consent = await h.new_owner(client)
            await h.seed(owner, consent, "s-1")
            response = await _post(client, auth, "s-1", "turn-1")
            assert response.status_code == 200
            user_turn = next(t for t in response.json()["transcript"] if t["turn_id"] == "turn-1")
            assert user_turn["input_mode"] == "text"
            names = {e["name"] for e in (await h.read(client, auth, "s-1", "turn-1")).json()["events"]}
            assert "speech_to_text" not in names
    run(scenario())


def test_voice_turn_without_speech_consent_is_refused_and_not_stored(tmp_path, monkeypatch):
    # The harness wires LocalPrivacy; make it track speech consent and refuse it.
    monkeypatch.setattr(LocalPrivacy, "check_speech_consent", _NoSpeechPrivacy.check_speech_consent,
                        raising=False)
    h = Harness(tmp_path)

    async def scenario():
        async with h.client() as client:
            auth, owner, consent = await h.new_owner(client)
            await h.seed(owner, consent, "s-1")
            refused = await _post(client, auth, "s-1", "turn-1", mode="voice")
            assert refused.status_code == 403
            assert refused.json()["code"] == "SPEECH_CONSENT_REQUIRED"
            state = await h.store.get_owned("s-1", owner)
            assert state.revision == 0 and all(t.turn_id != "turn-1" for t in state.transcript)
            # Typing the same answer still works.
            assert (await _post(client, auth, "s-1", "turn-2")).status_code == 200
    run(scenario())


def test_user_privacy_checks_the_speech_option_of_the_latest_consent():
    store = InMemoryAuthStore()

    async def scenario():
        user = await store.upsert_unverified_user("lan@example.test", "hash", 1.0)
        await store.mark_user_verified(user.id, 2.0)
        privacy, principal = UserPrivacy(store), Principal(owner_id=user.id)
        assert not await privacy.check_speech_consent(principal)  # no consent yet
        await store.record_consent(user.id, True, 3.0)
        assert await privacy.check_speech_consent(principal)
        await store.record_consent(user.id, False, 4.0)  # a later session without voice
        assert not await privacy.check_speech_consent(principal)
    asyncio.run(scenario())


def test_graders_are_told_which_answers_were_spoken():
    from evals.uc06.cases import (
        BEHAV,
        CRITIC,
        GOOD_ANSWERS,
        TECH,
        make_state,
        run_council,
    )
    from evals.uc06.fakes import ScriptedGrader

    state = make_state({"q-db-1": GOOD_ANSWERS["q-db-1"], "q-api-1": GOOD_ANSWERS["q-api-1"]})
    for turn in state.transcript:
        if turn.turn_id == "u-q-db-1":
            turn.input_mode = "voice"
    graders = {gid: ScriptedGrader({"DATABASE": 4, "BACKEND_API": 4}) for gid in (TECH, BEHAV, CRITIC)}
    status, _ = asyncio.run(run_council(state, graders))
    assert status == 200
    answers = {a["turn_id"]: a for item in graders[TECH].calls[0][1]["question_answers"] for a in item["answers"]}
    assert answers["u-q-db-1"].get("spoken") is True
    assert "spoken" not in answers["u-q-api-1"]


def test_basic_grader_is_told_which_answers_were_spoken():
    import json

    from evals.uc05.suite import ITEMS, _finish, _RecordingModel, _state

    state = _state(ITEMS[0])
    for turn in state.transcript:
        if turn.role == "user":
            turn.input_mode = "voice"
    model = _RecordingModel()
    status, _ = _finish(state, model)
    assert status == 200
    payload = json.loads(model.payloads[0])
    assert payload["question_answers"][0]["answers"][0].get("spoken") is True
    assert "spoken=true" in model.system_prompts[0]
