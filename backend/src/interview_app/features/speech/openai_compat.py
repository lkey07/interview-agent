"""Speech servers that speak OpenAI's audio API (/v1/audio/transcriptions, /v1/audio/speech).

The compose ``speech`` profile runs two such servers on the internal network:
``stt`` (Gipformer 1.5 on sherpa-onnx, Vietnamese) and ``tts`` (VieNeu-TTS v3 Turbo,
Vietnamese and English). The same adapter reaches any other server with this API.
"""

from __future__ import annotations

import hashlib
import time

from interview_core.errors import CoreError

from .common import (
    AudioCache,
    ProviderGate,
    SpeechResult,
    call_provider,
    check_audio,
    check_text,
    is_wav,
    pcm_to_wav,
)

# OpenAI's "pcm" format is 24 kHz unless the server says otherwise (X-Sample-Rate).
DEFAULT_PCM_RATE = 24000


def _headers(api_key: str) -> dict:
    return {"Authorization": f"Bearer {api_key}"} if api_key else {}


class OpenAICompatTranscriber:
    provider = "openai"

    def __init__(self, base_url: str, *, model: str, api_key: str = "", languages=("vi",),
                 external: bool = False, timeout: float = 60.0):
        self.base_url, self.model, self.api_key = base_url.rstrip("/"), model, api_key
        self.languages, self.external, self.timeout = frozenset(languages), external, timeout
        self._gate = ProviderGate()

    async def transcribe(self, audio: bytes, language: str, prompt: str = "") -> tuple[str, SpeechResult]:
        check_audio(audio)
        started = time.monotonic()
        response = await call_provider(self._gate, self.timeout, lambda client: client.post(
            f"{self.base_url}/audio/transcriptions", headers=_headers(self.api_key),
            files={"file": ("answer.wav", audio, "audio/wav")},
            data={"model": self.model, "language": language, "response_format": "json",
                  **({"prompt": prompt} if prompt else {})}))
        try:
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("expected JSON object")
        except (ValueError, TypeError):
            raise CoreError("SPEECH_UNAVAILABLE", status=503, retryable=True) from None
        text = str(payload.get("text") or "").strip()
        return text, SpeechResult(model=self.model, duration_ms=round((time.monotonic() - started) * 1000, 1))


class OpenAICompatSynthesizer:
    provider = "openai"

    def __init__(self, base_url: str, *, model: str, voice: str = "", api_key: str = "",
                 languages=("vi", "en"), sample_rate: int | None = None, external: bool = False,
                 timeout: float = 60.0):
        self.base_url, self.model, self.voice, self.api_key = base_url.rstrip("/"), model, voice, api_key
        self.languages, self.sample_rate = frozenset(languages), sample_rate
        self.external, self.timeout = external, timeout
        self._gate = ProviderGate()
        self._cache = AudioCache()

    async def synthesize(self, text: str, language: str) -> tuple[bytes, SpeechResult]:
        text = check_text(text)
        key = hashlib.sha256(f"{self.model}|{self.voice}|{language}|{text}".encode()).hexdigest()
        if (cached := self._cache.get(key)) is not None:
            return cached, SpeechResult(model=self.model, duration_ms=0)
        # Raw PCM, wrapped here, gives a WAV with a correct length header; streamed WAV from
        # some servers carries an "unknown length" header.
        body: dict = {"model": self.model, "input": text, "response_format": "pcm"}
        if self.voice:
            body["voice"] = self.voice
        if self.sample_rate:
            body["sample_rate"] = self.sample_rate  # a VieNeu extra; plain OpenAI is fixed at 24 kHz
        started = time.monotonic()
        response = await call_provider(self._gate, self.timeout, lambda client: client.post(
            f"{self.base_url}/audio/speech", headers=_headers(self.api_key), json=body))
        audio = response.content
        if len(audio) < 2:
            raise CoreError("SPEECH_UNAVAILABLE", status=503, retryable=True)
        if not is_wav(audio):
            raw_rate = response.headers.get("x-sample-rate")
            if raw_rate:
                try:
                    rate = int(raw_rate)
                    if rate <= 0:
                        raise ValueError("non-positive rate")
                except ValueError:
                    raise CoreError("SPEECH_UNAVAILABLE", status=503, retryable=True) from None
            else:
                rate = self.sample_rate or DEFAULT_PCM_RATE
            audio = pcm_to_wav(audio, rate)
        self._cache.put(key, audio)
        return audio, SpeechResult(model=self.model, duration_ms=round((time.monotonic() - started) * 1000, 1))
