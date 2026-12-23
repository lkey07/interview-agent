"""Server-side speech: consent, limits, providers, quota handling, no audio or text in the log.

Providers are replaced by an httpx MockTransport, so these tests never reach the network.
"""

import base64
import json
import logging

import httpx
import pytest
from test_turn_trace import Harness, run

from interview_app.adapters.identity.local import LocalPrivacy
from interview_app.features.speech import common as common_module
from interview_app.features.speech.common import (
    MAX_AUDIO_BYTES,
    ProviderGate,
    is_wav,
    pcm_to_wav,
    retry_after_seconds,
)
from interview_app.features.speech.settings import OpenAIEndpoint, SpeechSettings

GEMINI = SpeechSettings(stt="gemini", tts="gemini", gemini_key="test-key")
LOCAL = SpeechSettings(
    stt="openai", tts="openai",
    stt_endpoint=OpenAIEndpoint(url="http://stt:8000/v1", model="gipformer-1.5", languages=("vi",)),
    tts_endpoint=OpenAIEndpoint(url="http://tts:8000/v1", model="vieneu-v3-turbo", languages=("en", "vi"),
                                voice="Ngọc Huyền", sample_rate=24000),
)
SPOKEN = "Dạ, em dùng index B-tree để truy vấn nhanh hơn."
QUESTION = "Database index B-tree hoạt động thế nào?"


class FakeGemini:
    """Answers generateContent like Gemini: text for the transcribe model, audio for TTS."""

    def __init__(self, *, status=200, tts_mime="audio/wav", error_body=None):
        self.status, self.tts_mime, self.error_body, self.calls = status, tts_mime, error_body, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.calls.append((request.url.path, request.headers.get("x-goog-api-key"), body))
        if self.status != 200:
            return httpx.Response(self.status, json=self.error_body or {"error": {"message": f"echo {SPOKEN}"}})
        if "tts" in request.url.path:
            pcm = b"\x00\x01" * 2400
            data = pcm_to_wav(pcm) if self.tts_mime == "audio/wav" else pcm
            part = {"inlineData": {"mimeType": self.tts_mime, "data": base64.b64encode(data).decode()}}
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [part]}}],
                                             "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 31}})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": SPOKEN}]}}],
                                         "usageMetadata": {"promptTokenCount": 163, "candidatesTokenCount": 20}})


class FakeOpenAIAudio:
    """A local STT/TTS server with OpenAI's audio API (the compose speech profile)."""

    def __init__(self, *, responses=None):
        self.calls, self.responses = [], list(responses or [])

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if self.responses:
            return self.responses.pop(0)
        if request.url.path.endswith("/audio/transcriptions"):
            return httpx.Response(200, json={"text": SPOKEN})
        return httpx.Response(200, content=b"\x00\x01" * 4800, headers={"X-Sample-Rate": "24000"})


def _answer_with(monkeypatch, fake):
    monkeypatch.setattr(common_module, "_new_client",
                        lambda timeout: httpx.AsyncClient(transport=httpx.MockTransport(fake), timeout=timeout))
    monkeypatch.setattr(common_module.asyncio, "sleep", _no_sleep)


async def _no_sleep(_seconds):
    return None


@pytest.fixture
def gemini(monkeypatch):
    fake = FakeGemini()
    _answer_with(monkeypatch, fake)
    return fake


@pytest.fixture
def local(monkeypatch):
    fake = FakeOpenAIAudio()
    _answer_with(monkeypatch, fake)
    return fake


@pytest.fixture
def log():
    """What the speech routes logged."""
    records, handler, logger = [], logging.Handler(), logging.getLogger("interview_app.features.speech.api")
    handler.emit = records.append
    logger.addHandler(handler)
    yield records
    logger.removeHandler(handler)


def _wav(seconds=1.0):
    return pcm_to_wav(b"\x00\x00" * int(16000 * seconds), rate=16000)


def _transcribe(client, auth, audio, *, content_type="audio/wav", language="vi", prompt=None):
    params = {"language": language, "session_id": "s-1", **({"prompt": prompt} if prompt else {})}
    return client.post("/api/v1/speech/transcribe", params=params,
                       headers={**auth, "Content-Type": content_type}, content=audio)


def _synthesize(client, auth, text="Database index là gì?", language="vi"):
    return client.post("/api/v1/speech/synthesize", headers=auth,
                       json={"text": text, "language": language, "session_id": "s-1"})


async def _false():
    return False


# -- Gemini ----------------------------------------------------------------------------------

def test_transcribe_returns_text_and_logs_the_call_without_content(tmp_path, gemini, log):
    h = Harness(tmp_path, speech_settings=GEMINI)

    async def scenario():
        async with h.client() as client:
            auth, _, _ = await h.new_owner(client)
            response = await _transcribe(client, auth, _wav(), prompt=QUESTION)
            assert response.status_code == 200 and response.json() == {"text": SPOKEN}
            path, key, body = gemini.calls[0]
            assert path.endswith("/gemini-3.5-transcribe:generateContent") and key == "test-key"
            instruction = body["contents"][0]["parts"][0]["text"]
            assert "Vietnamese" in instruction and QUESTION in instruction
            [line] = [record.getMessage() for record in log]
            assert line.startswith("speech_to_text by gemini, session 's-1': gemini-3.5-transcribe, ")
            assert " 163+" in line and SPOKEN not in line and QUESTION not in line
    run(scenario())


def test_transcribe_refuses_bad_audio_large_audio_and_missing_consent(tmp_path, gemini, monkeypatch):
    h = Harness(tmp_path, speech_settings=GEMINI)

    async def scenario():
        async with h.client() as client:
            auth, _, _ = await h.new_owner(client)
            assert (await _transcribe(client, auth, b"not audio")).json()["code"] == "INVALID_AUDIO"
            webm = await _transcribe(client, auth, _wav(), content_type="audio/webm")
            assert webm.status_code == 400
            too_long = await _transcribe(client, auth, b"\x00" * (MAX_AUDIO_BYTES + 1))
            assert too_long.status_code == 413 and too_long.json()["code"] == "AUDIO_TOO_LARGE"
            assert (await _transcribe(client, {}, _wav())).status_code == 401
            monkeypatch.setattr(LocalPrivacy, "check_speech_consent",
                                lambda self, principal: _false(), raising=False)
            refused = await _transcribe(client, auth, _wav())
            assert refused.status_code == 403 and refused.json()["code"] == "SPEECH_CONSENT_REQUIRED"
            assert gemini.calls == [], "nothing reaches the provider without valid audio and consent"
    run(scenario())


def test_provider_errors_are_reported_without_echoing_the_provider_message(tmp_path, monkeypatch, log):
    fake = FakeGemini(status=500)
    _answer_with(monkeypatch, fake)
    h = Harness(tmp_path, speech_settings=GEMINI)

    async def scenario():
        async with h.client() as client:
            auth, _, _ = await h.new_owner(client)
            response = await _transcribe(client, auth, _wav())
            assert response.status_code == 503 and response.json()["code"] == "SPEECH_UNAVAILABLE"
            assert SPOKEN not in response.text
            [record] = log
            assert record.levelname == "WARNING" and "SPEECH_UNAVAILABLE" in record.getMessage()
            assert SPOKEN not in record.getMessage()
    run(scenario())


def test_synthesize_returns_wav_and_replays_a_repeated_question_from_cache(tmp_path, gemini):
    h = Harness(tmp_path, speech_settings=GEMINI)

    async def scenario():
        async with h.client() as client:
            auth, _, _ = await h.new_owner(client)
            first = await _synthesize(client, auth)
            again = await _synthesize(client, auth)
            assert first.status_code == again.status_code == 200
            assert first.headers["content-type"] == "audio/wav" and is_wav(first.content)
            assert first.content == again.content and len(gemini.calls) == 1
            config = gemini.calls[0][2]["generationConfig"]
            assert config["responseModalities"] == ["AUDIO"]
            assert config["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Kore"
            assert config["speechConfig"]["languageCode"] == "vi-VN"
            assert (await _synthesize(client, auth, "a" * 3001)).status_code == 422
    run(scenario())


def test_raw_pcm_from_the_provider_is_wrapped_as_wav(tmp_path, monkeypatch):
    fake = FakeGemini(tts_mime="audio/L16;codec=pcm;rate=24000")
    _answer_with(monkeypatch, fake)
    h = Harness(tmp_path, speech_settings=GEMINI)

    async def scenario():
        async with h.client() as client:
            auth, _, _ = await h.new_owner(client)
            response = await _synthesize(client, auth, "Câu hỏi tiếp theo.")
            assert response.status_code == 200 and is_wav(response.content)
    run(scenario())


# -- Quota -----------------------------------------------------------------------------------

DAILY_QUOTA = {"error": {"code": 429, "message": "Quota exceeded ...", "details": [
    {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "43171s"}]}}


def test_a_daily_quota_refusal_pauses_the_provider_instead_of_calling_it_again(tmp_path, monkeypatch):
    fake = FakeGemini(status=429, error_body=DAILY_QUOTA)
    _answer_with(monkeypatch, fake)
    h = Harness(tmp_path, speech_settings=GEMINI)

    async def scenario():
        async with h.client() as client:
            auth, _, _ = await h.new_owner(client)
            first = await _synthesize(client, auth)
            assert first.status_code == 429 and first.json()["code"] == "SPEECH_RATE_LIMITED"
            assert len(fake.calls) == 1, "a long wait is not retried"
            second = await _synthesize(client, auth, "Câu khác.")
            assert second.status_code == 429 and len(fake.calls) == 1, "paused: no new provider call"
    run(scenario())


def test_a_briefly_busy_server_is_retried_once(tmp_path, monkeypatch):
    fake = FakeOpenAIAudio(responses=[httpx.Response(429, headers={"Retry-After": "1"})])
    _answer_with(monkeypatch, fake)
    h = Harness(tmp_path, speech_settings=LOCAL)

    async def scenario():
        async with h.client() as client:
            auth, _, _ = await h.new_owner(client)
            assert (await _synthesize(client, auth)).status_code == 200 and len(fake.calls) == 2
    run(scenario())


def test_retry_delay_parsing_and_gate():
    assert retry_after_seconds(httpx.Response(429, headers={"Retry-After": "7"})) == 7
    assert retry_after_seconds(httpx.Response(429, json=DAILY_QUOTA)) == 43171
    assert retry_after_seconds(httpx.Response(429, text="busy")) is None
    now = [100.0]
    gate = ProviderGate(clock=lambda: now[0])
    gate.block(30)
    with pytest.raises(Exception, match="SPEECH_RATE_LIMITED"):
        gate.check()
    now[0] = 131.0
    gate.check()


# -- Local servers with OpenAI's audio API -----------------------------------------------------

def test_local_stt_gets_the_wav_language_and_question_as_multipart(tmp_path, local, log):
    h = Harness(tmp_path, speech_settings=LOCAL)

    async def scenario():
        async with h.client() as client:
            auth, _, _ = await h.new_owner(client)
            response = await _transcribe(client, auth, _wav(), prompt=QUESTION)
            assert response.status_code == 200 and response.json() == {"text": SPOKEN}
            request = local.calls[0]
            assert str(request.url) == "http://stt:8000/v1/audio/transcriptions"
            body = request.content.decode("latin-1")
            assert 'name="file"; filename="answer.wav"' in body and "RIFF" in body
            assert 'name="language"\r\n\r\nvi' in body and 'name="model"\r\n\r\ngipformer-1.5' in body
            assert QUESTION.encode().decode("latin-1") in body
            assert "speech_to_text by openai, session 's-1': gipformer-1.5, " in log[0].getMessage()
    run(scenario())


def test_local_tts_pcm_is_wrapped_as_wav_with_the_server_rate(tmp_path, local):
    h = Harness(tmp_path, speech_settings=LOCAL)

    async def scenario():
        async with h.client() as client:
            auth, _, _ = await h.new_owner(client)
            first = await _synthesize(client, auth)
            again = await _synthesize(client, auth)
            assert first.status_code == 200 and is_wav(first.content) and first.content == again.content
            assert len(local.calls) == 1, "a replayed question comes from the cache"
            body = json.loads(local.calls[0].content)
            assert body == {"model": "vieneu-v3-turbo", "input": "Database index là gì?", "response_format": "pcm",
                            "voice": "Ngọc Huyền", "sample_rate": 24000}
            assert first.content[24:28] == (24000).to_bytes(4, "little"), "WAV header carries the server rate"
            english = await _synthesize(client, auth, "What is a database index?", language="en")
            assert english.status_code == 200
    run(scenario())


def test_a_language_the_provider_does_not_support_is_refused_before_calling_it(tmp_path, local):
    h = Harness(tmp_path, speech_settings=LOCAL)

    async def scenario():
        async with h.client() as client:
            auth, _, _ = await h.new_owner(client)
            refused = await _transcribe(client, auth, _wav(), language="en")
            assert refused.status_code == 400 and refused.json()["code"] == "SPEECH_LANGUAGE_UNSUPPORTED"
            assert local.calls == []
    run(scenario())


# -- Configuration -----------------------------------------------------------------------------

def test_browser_mode_exposes_no_speech_routes_and_reports_it(tmp_path):
    h = Harness(tmp_path, speech_settings=SpeechSettings())

    async def scenario():
        async with h.client() as client:
            speech = (await client.get("/api/v1/capabilities")).json()["speech"]
            assert speech["stt"]["mode"] == speech["tts"]["mode"] == "browser"
            auth, _, _ = await h.new_owner(client)
            assert (await _transcribe(client, auth, _wav())).status_code == 404
            assert (await _synthesize(client, auth)).status_code == 404
    run(scenario())


def test_stt_and_tts_can_use_different_providers(tmp_path, local):
    settings = SpeechSettings(stt="browser", tts="openai", tts_endpoint=LOCAL.tts_endpoint)
    h = Harness(tmp_path, speech_settings=settings)

    async def scenario():
        async with h.client() as client:
            speech = (await client.get("/api/v1/capabilities")).json()["speech"]
            assert speech["stt"] == {"mode": "browser", "provider": "browser", "languages": [], "external": False}
            assert speech["tts"] == {"mode": "server", "provider": "openai", "languages": ["en", "vi"],
                                     "external": False}
            auth, _, _ = await h.new_owner(client)
            assert (await _transcribe(client, auth, _wav())).status_code == 404
            assert (await _synthesize(client, auth)).status_code == 200
    run(scenario())


def test_gemini_is_reported_as_external(tmp_path):
    h = Harness(tmp_path, speech_settings=GEMINI)

    async def scenario():
        async with h.client() as client:
            speech = (await client.get("/api/v1/capabilities")).json()["speech"]
            assert speech["stt"]["external"] is speech["tts"]["external"] is True
            assert speech["stt"]["provider"] == "gemini" and speech["stt"]["languages"] == ["en", "vi"]
    run(scenario())


SPEECH_ENV = ("SPEECH_BACKEND", "SPEECH_STT", "SPEECH_TTS", "SPEECH_API_KEY", "GEMINI_EMBEDDING_API_KEY",
              "LLM_API_KEY", "LLM_BASE_URL", "GEMINI_STT_MODEL", "GEMINI_TTS_MODEL", "SPEECH_STT_URL",
              "SPEECH_TTS_URL", "SPEECH_STT_LANGUAGES", "SPEECH_TTS_LANGUAGES", "SPEECH_TTS_VOICE",
              "SPEECH_TTS_SAMPLE_RATE", "SPEECH_STT_EXTERNAL", "SPEECH_TTS_EXTERNAL")


def test_settings_from_env(monkeypatch):
    for name in SPEECH_ENV:
        monkeypatch.delenv(name, raising=False)
    settings = SpeechSettings.from_env()
    assert (settings.stt, settings.tts) == ("browser", "browser")
    monkeypatch.setenv("SPEECH_BACKEND", "gemini")  # the older single switch still works
    with pytest.raises(ValueError):
        SpeechSettings.from_env()  # no Gemini key anywhere
    monkeypatch.setenv("LLM_API_KEY", "chat-key")
    settings = SpeechSettings.from_env()
    assert (settings.stt, settings.tts, settings.gemini_key) == ("gemini", "gemini", "chat-key")
    monkeypatch.setenv("LLM_BASE_URL", "http://router/v1")  # chat key belongs to another provider
    with pytest.raises(ValueError):
        SpeechSettings.from_env()
    monkeypatch.setenv("GEMINI_EMBEDDING_API_KEY", "embed-key")
    assert SpeechSettings.from_env().gemini_key == "embed-key"
    monkeypatch.setenv("SPEECH_API_KEY", "speech-key")
    assert SpeechSettings.from_env().gemini_key == "speech-key"
    monkeypatch.setenv("SPEECH_BACKEND", "azure")
    with pytest.raises(ValueError):
        SpeechSettings.from_env()


def test_local_settings_from_env(monkeypatch):
    for name in SPEECH_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SPEECH_STT", "openai")
    monkeypatch.setenv("SPEECH_TTS", "openai")
    settings = SpeechSettings.from_env()  # no Gemini key needed
    assert settings.stt_endpoint.url == "http://stt:8000/v1" and settings.stt_endpoint.languages == ("vi",)
    assert settings.tts_endpoint.languages == ("en", "vi") and settings.tts_endpoint.sample_rate == 24000
    transcriber, synthesizer = settings.build()
    assert transcriber.provider == synthesizer.provider == "openai" and not transcriber.external
    monkeypatch.setenv("SPEECH_STT_LANGUAGES", "vi,fr")
    with pytest.raises(ValueError):
        SpeechSettings.from_env()
    monkeypatch.setenv("SPEECH_STT_LANGUAGES", "vi")
    monkeypatch.setenv("SPEECH_TTS_SAMPLE_RATE", "0")
    monkeypatch.setenv("SPEECH_STT_EXTERNAL", "true")
    settings = SpeechSettings.from_env()
    assert settings.tts_endpoint.sample_rate is None and settings.stt_endpoint.external is True


def test_gemini_tts_quota_does_not_block_stt(tmp_path, monkeypatch):
    """B2: Free-tier TTS 429 daily quota must block only TTS, leaving STT working."""
    def handler(request: httpx.Request):
        if "tts" in request.url.path:
            return httpx.Response(
                429,
                json={"error": {"details": [{"retryDelay": "43171s"}]}},
            )
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "Em dùng B-tree index."}]}}]},
        )

    monkeypatch.setattr(common_module, "_new_client", lambda timeout: httpx.AsyncClient(
        transport=httpx.MockTransport(handler), timeout=timeout))
    h = Harness(tmp_path, speech_settings=GEMINI)

    async def scenario():
        async with h.client() as client:
            auth, _, _ = await h.new_owner(client)
            assert (await _synthesize(client, auth)).status_code == 429
            # Second TTS call hits the TTS gate immediately.
            assert (await _synthesize(client, auth)).status_code == 429
            # STT must still succeed with its independent gate.
            stt = await _transcribe(client, auth, _wav())
            assert stt.status_code == 200 and stt.json()["text"] == "Em dùng B-tree index."
    run(scenario())


def test_503_with_large_retry_after_fails_fast(tmp_path, monkeypatch):
    """B8.1: 503 with Retry-After > MAX_RETRY_WAIT_S must not sleep for an hour."""
    sleeps: list[float] = []

    async def fake_sleep(seconds: float):
        sleeps.append(seconds)

    monkeypatch.setattr(common_module.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(common_module, "_new_client", lambda timeout: httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(503, headers={"Retry-After": "3600"})),
        timeout=timeout))
    h = Harness(tmp_path, speech_settings=LOCAL)

    async def scenario():
        async with h.client() as client:
            auth, _, _ = await h.new_owner(client)
            res = await _transcribe(client, auth, _wav())
            assert res.status_code == 503 and res.json()["code"] == "SPEECH_UNAVAILABLE"
            assert sleeps == []
    run(scenario())


def test_malformed_upstream_payloads_return_503_not_500(tmp_path, monkeypatch):
    """B8.2: non-JSON body or invalid X-Sample-Rate header returns 503 SPEECH_UNAVAILABLE."""
    def handler(request: httpx.Request):
        if request.url.path.endswith("/audio/transcriptions"):
            return httpx.Response(200, content=b"<html>bad gateway</html>", headers={"content-type": "text/html"})
        return httpx.Response(200, content=b"\x00\x01" * 100, headers={"x-sample-rate": "not-a-number"})

    monkeypatch.setattr(common_module, "_new_client", lambda timeout: httpx.AsyncClient(
        transport=httpx.MockTransport(handler), timeout=timeout))
    h = Harness(tmp_path, speech_settings=LOCAL)

    async def scenario():
        async with h.client() as client:
            auth, _, _ = await h.new_owner(client)
            stt = await _transcribe(client, auth, _wav())
            assert stt.status_code == 503 and stt.json()["code"] == "SPEECH_UNAVAILABLE"
            tts = await _synthesize(client, auth)
            assert tts.status_code == 503 and tts.json()["code"] == "SPEECH_UNAVAILABLE"
    run(scenario())


def test_synthesize_requires_auth_and_speech_consent(tmp_path, monkeypatch, local):
    h = Harness(tmp_path, speech_settings=LOCAL)

    async def scenario():
        async with h.client() as client:
            no_auth = await client.post("/api/v1/speech/synthesize", json={"text": "Xin chào", "language": "vi"})
            assert no_auth.status_code == 401
            auth, _, _ = await h.new_owner(client)
            async def _deny(_self, _p):
                return False

            monkeypatch.setattr(LocalPrivacy, "check_speech_consent", _deny, raising=False)
            refused = await _synthesize(client, auth)
            assert refused.status_code == 403 and refused.json()["code"] == "SPEECH_CONSENT_REQUIRED"
    run(scenario())


def test_transcribe_accepts_base64_prompt_header(tmp_path, monkeypatch):
    """B1: X-Speech-Prompt base64 UTF-8 header passes technical context without putting it in URL logs."""
    captured: list[str] = []

    def handler(request: httpx.Request):
        captured.append(request.content.decode("utf-8", errors="ignore"))
        return httpx.Response(200, json={"text": "Dùng pgvector và LangGraph."})

    monkeypatch.setattr(common_module, "_new_client", lambda timeout: httpx.AsyncClient(
        transport=httpx.MockTransport(handler), timeout=timeout))
    h = Harness(tmp_path, speech_settings=LOCAL)

    async def scenario():
        async with h.client() as client:
            auth, _, _ = await h.new_owner(client)
            prompt = "Bạn tối ưu pgvector và LangGraph như thế nào?"
            b64_prompt = base64.b64encode(prompt.encode("utf-8")).decode("ascii")
            res = await client.post(
                "/api/v1/speech/transcribe?language=vi",
                headers={**auth, "Content-Type": "audio/wav", "X-Speech-Prompt": b64_prompt},
                content=_wav(),
            )
            assert res.status_code == 200
            assert "pgvector" in captured[0] and "LangGraph" in captured[0]
    run(scenario())


# -- real-time speech ---------------------------------------------------------------------------

LIVE = SpeechSettings(live=True, gemini_key="test-key")


class FakeTokens:
    def __init__(self, status=200):
        self.status, self.requests = status, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((request.headers.get("x-goog-api-key"), json.loads(request.content)))
        return httpx.Response(self.status, json={"name": "auth_tokens/one-use"} if self.status == 200 else {"error": {}})


def test_live_connection_gives_the_browser_a_locked_token_but_never_the_key(tmp_path, monkeypatch):
    fake = FakeTokens()
    _answer_with(monkeypatch, fake)
    h = Harness(tmp_path, speech_settings=LIVE)

    async def scenario():
        async with h.client() as client:
            auth, _owner, _consent = await h.new_owner(client)
            speech = (await client.get("/api/v1/capabilities")).json()["speech"]
            replies = [await client.post("/api/v1/speech/live", headers=auth, json=body)
                       for body in ({"kind": "listen", "language": "vi"}, {"kind": "listen", "language": "en"},
                                    {"kind": "speak", "language": "vi"}, {"kind": "speak", "voice": "male"})]
            stranger = await client.post("/api/v1/speech/live", json={"kind": "speak"})
            return speech, replies, stranger

    speech, replies, stranger = run(scenario())
    assert speech["live"] is True and stranger.status_code == 401
    assert all(reply.status_code == 200 and "test-key" not in reply.text for reply in replies)
    assert replies[0].json()["url"].endswith("?access_token=auth_tokens/one-use")
    assert {key for key, _ in fake.requests} == {"test-key"}
    listen, english, speak, male = (body["bidiGenerateContentSetup"] for _, body in fake.requests)
    assert all(body["uses"] == 1 for _, body in fake.requests)
    assert listen["inputAudioTranscription"]["languageCodes"] == ["vi-VN", "en-US"]
    assert "PostgreSQL" in listen["inputAudioTranscription"]["customVocabulary"]
    assert english["inputAudioTranscription"]["languageCodes"] == ["en-US"]
    # The voice is told to read, so the token is of little use for anything else.
    assert "Never answer" in speak["systemInstruction"]["parts"][0]["text"]
    names = [setup["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] for setup in (speak, male)]
    assert names == ["Kore", "Charon"]


def test_live_connection_needs_the_speech_consent_and_reports_an_outage(tmp_path, monkeypatch):
    class Refusing(LocalPrivacy):
        async def check_speech_consent(self, principal):
            return False

    def post(h):
        async def scenario():
            async with h.client() as client:
                auth, _owner, _consent = await h.new_owner(client)
                return await client.post("/api/v1/speech/live", headers=auth, json={"kind": "listen"})
        return run(scenario())

    fake = FakeTokens(status=500)
    _answer_with(monkeypatch, fake)
    h = Harness(tmp_path, speech_settings=LIVE)
    h2 = Harness(tmp_path, speech_settings=LIVE, privacy=Refusing(h.identity))
    assert post(h2).json()["code"] == "SPEECH_CONSENT_REQUIRED" and fake.requests == []
    assert post(h).json()["code"] == "SPEECH_UNAVAILABLE"


def test_live_speech_is_off_without_a_gemini_key(monkeypatch):
    for name in ("SPEECH_API_KEY", "GEMINI_EMBEDDING_API_KEY", "LLM_API_KEY"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("SPEECH_LIVE", "gemini")
    assert SpeechSettings.from_env().build_live() is None
    monkeypatch.setenv("SPEECH_API_KEY", "k")
    assert SpeechSettings.from_env().build_live().models["speak"] == "gemini-3.1-flash-live-preview"
    monkeypatch.setenv("SPEECH_LIVE", "maybe")
    with pytest.raises(ValueError, match="SPEECH_LIVE"):
        SpeechSettings.from_env()
