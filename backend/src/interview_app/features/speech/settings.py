"""Which provider transcribes answers (STT) and which reads questions (TTS).

    SPEECH_STT / SPEECH_TTS = browser | gemini | openai     (default: SPEECH_BACKEND, else browser)

``browser`` keeps speech in the candidate's browser (Web Speech API). ``openai`` is any server
with OpenAI's audio API; the compose ``speech`` profile runs local ones (Gipformer STT,
VieNeu TTS), so audio never leaves the deployment. ``gemini`` sends audio and text to Google.

    SPEECH_LIVE = gemini | off     (default: off)

``gemini`` adds real-time speech (live.py), which is then used instead of the two above; they stay
the fallback when a live connection fails.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from .common import Synthesizer, Transcriber
from .gemini import DEFAULT_STT_MODEL, DEFAULT_TTS_MODEL, DEFAULT_VOICE, GeminiSpeech
from .live import DEFAULT_LISTEN_MODEL, DEFAULT_SPEAK_MODEL, GeminiLive
from .openai_compat import OpenAICompatSynthesizer, OpenAICompatTranscriber

PROVIDERS = ("browser", "gemini", "openai")


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _languages(value: str) -> tuple[str, ...]:
    languages = tuple(sorted({part.strip().lower() for part in value.split(",") if part.strip()}))
    unknown = set(languages) - {"vi", "en"}
    if unknown or not languages:
        raise ValueError(f"Speech languages must be a list of vi/en, got {value!r}")
    return languages


@dataclass(frozen=True)
class OpenAIEndpoint:
    url: str
    model: str
    api_key: str = ""
    languages: tuple[str, ...] = ("vi",)
    external: bool = False
    voice: str = ""
    sample_rate: int | None = None


@dataclass(frozen=True)
class SpeechSettings:
    stt: str = "browser"
    tts: str = "browser"
    live: bool = False
    gemini_key: str = ""
    gemini_stt_model: str = DEFAULT_STT_MODEL
    gemini_tts_model: str = DEFAULT_TTS_MODEL
    gemini_voice: str = DEFAULT_VOICE
    live_listen_model: str = DEFAULT_LISTEN_MODEL
    live_speak_model: str = DEFAULT_SPEAK_MODEL
    stt_endpoint: OpenAIEndpoint = field(default_factory=lambda: OpenAIEndpoint(
        url="http://stt:8000/v1", model="gipformer-1.5", languages=("vi",)))
    tts_endpoint: OpenAIEndpoint = field(default_factory=lambda: OpenAIEndpoint(
        url="http://tts:8000/v1", model="vieneu-v3-turbo", languages=("en", "vi"), sample_rate=24000))
    timeout: float = 60.0

    @classmethod
    def from_env(cls) -> SpeechSettings:
        legacy = _env("SPEECH_BACKEND", "browser").lower()
        stt = _env("SPEECH_STT", legacy).lower()
        tts = _env("SPEECH_TTS", legacy).lower()
        for name, value in (("SPEECH_STT", stt), ("SPEECH_TTS", tts)):
            if value not in PROVIDERS:
                raise ValueError(f"Unknown {name} {value!r}; expected one of {', '.join(PROVIDERS)}")
        # The chat key is a Gemini key only when chat calls Gemini natively (no LLM_BASE_URL).
        native_chat_key = "" if _env("LLM_BASE_URL") else _env("LLM_API_KEY")
        gemini_key = _env("SPEECH_API_KEY") or _env("GEMINI_EMBEDDING_API_KEY") or native_chat_key
        live = _env("SPEECH_LIVE", "off").lower()
        if live not in ("gemini", "off"):
            raise ValueError(f"Unknown SPEECH_LIVE {live!r}; expected gemini or off")
        if "gemini" in (stt, tts) and not gemini_key:
            raise ValueError("Gemini speech needs SPEECH_API_KEY (or a Gemini key in "
                             "GEMINI_EMBEDDING_API_KEY / LLM_API_KEY)")
        rate = _env("SPEECH_TTS_SAMPLE_RATE", "24000")
        return cls(
            # Without a Gemini key (chat through another provider) speech just stays as it was.
            stt=stt, tts=tts, live=live == "gemini" and bool(gemini_key), gemini_key=gemini_key,
            gemini_stt_model=_env("GEMINI_STT_MODEL", DEFAULT_STT_MODEL),
            gemini_tts_model=_env("GEMINI_TTS_MODEL", DEFAULT_TTS_MODEL),
            gemini_voice=_env("GEMINI_TTS_VOICE", DEFAULT_VOICE),
            live_listen_model=_env("GEMINI_LIVE_LISTEN_MODEL", DEFAULT_LISTEN_MODEL),
            live_speak_model=_env("GEMINI_LIVE_SPEAK_MODEL", DEFAULT_SPEAK_MODEL),
            stt_endpoint=OpenAIEndpoint(
                url=_env("SPEECH_STT_URL", "http://stt:8000/v1"),
                model=_env("SPEECH_STT_MODEL", "gipformer-1.5"),
                api_key=_env("SPEECH_STT_API_KEY"),
                languages=_languages(_env("SPEECH_STT_LANGUAGES", "vi")),
                external=_env("SPEECH_STT_EXTERNAL", "false").lower() == "true"),
            tts_endpoint=OpenAIEndpoint(
                url=_env("SPEECH_TTS_URL", "http://tts:8000/v1"),
                model=_env("SPEECH_TTS_MODEL", "vieneu-v3-turbo"),
                api_key=_env("SPEECH_TTS_API_KEY"),
                languages=_languages(_env("SPEECH_TTS_LANGUAGES", "vi,en")),
                external=_env("SPEECH_TTS_EXTERNAL", "false").lower() == "true",
                voice=_env("SPEECH_TTS_VOICE"),
                sample_rate=int(rate) if rate and rate != "0" else None),
            timeout=float(_env("SPEECH_TIMEOUT_S", "60")),
        )

    def build_live(self) -> GeminiLive | None:
        return GeminiLive(self.gemini_key, listen_model=self.live_listen_model, speak_model=self.live_speak_model,
                          voice=self.gemini_voice) if self.live else None

    def build(self) -> tuple[Transcriber | None, Synthesizer | None]:
        """The server providers; None where the browser does the work."""
        gemini = (GeminiSpeech(self.gemini_key, stt_model=self.gemini_stt_model, tts_model=self.gemini_tts_model,
                               voice=self.gemini_voice, timeout=self.timeout)
                  if "gemini" in (self.stt, self.tts) else None)
        transcriber: Transcriber | None = None
        if self.stt == "gemini":
            transcriber = gemini
        elif self.stt == "openai":
            e = self.stt_endpoint
            transcriber = OpenAICompatTranscriber(e.url, model=e.model, api_key=e.api_key, languages=e.languages,
                                                  external=e.external, timeout=self.timeout)
        synthesizer: Synthesizer | None = None
        if self.tts == "gemini":
            synthesizer = gemini
        elif self.tts == "openai":
            e = self.tts_endpoint
            synthesizer = OpenAICompatSynthesizer(e.url, model=e.model, voice=e.voice, api_key=e.api_key,
                                                  languages=e.languages, sample_rate=e.sample_rate,
                                                  external=e.external, timeout=self.timeout)
        return transcriber, synthesizer


def describe(provider: Transcriber | Synthesizer | None) -> dict:
    """What the client needs to know: whether the server does this, for which languages,
    and whether audio or text leaves the deployment (the consent notice says so)."""
    if provider is None:
        return {"mode": "browser", "provider": "browser", "languages": [], "external": False}
    return {"mode": "server", "provider": provider.provider, "languages": sorted(provider.languages),
            "external": bool(provider.external)}
