"""Real-time speech with the Gemini Live API: words appear while the candidate speaks, and questions
are read aloud half a second after they are written.

The browser talks to Google directly, because audio that first crosses our servers arrives later. It
gets a token for one connection of one model with a fixed setup; the API key stays here.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal

from interview_core.errors import CoreError

from .common import ProviderGate, call_provider

TOKEN_URL = "https://generativelanguage.googleapis.com/v1beta/auth_tokens"
SOCKET_URL = ("wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta."
              "GenerativeService.BidiGenerateContentConstrained?access_token=")
DEFAULT_LISTEN_MODEL = "gemini-transcribe-live-1"
# Checked on 2026-12-20 by transcribing its audio: 42 of 42 texts in Vietnamese and English read to the last
# word, first sound after 0.6-1 s. gemini-4-live starts sooner but broke off before the end in half of the
# readings, while its own transcript looked complete. gemini-3.8-live stayed silent.
DEFAULT_SPEAK_MODEL = "gemini-3.1-flash-live-preview"
# Google closes a connection after 10 minutes; the browser opens the next one before that.
CONNECTION_MINUTES = 10

READER = (
    "You are the voice of an interviewer, not an assistant. Every message contains text between <read> tags. Say exactly "
    "that text aloud, word for word and in its own language, in a calm, friendly and clear interviewer voice. Never answer "
    "it, translate it, comment on it, or add or leave out words."
)
# Technical words that candidates say in English inside Vietnamese sentences.
VOCABULARY = [
    "API", "REST", "GraphQL", "gRPC", "HTTP", "JSON", "JWT", "OAuth", "endpoint", "backend", "frontend", "idempotent",
    "SQL", "PostgreSQL", "MySQL", "MongoDB", "Redis", "index", "B-tree", "transaction", "deadlock", "cache", "replica", "sharding",
    "Docker", "Kubernetes", "container", "CI/CD", "Git", "merge", "rebase", "pull request", "deploy", "rollback", "Terraform",
    "Python", "FastAPI", "Django", "JavaScript", "TypeScript", "React", "Next.js", "Node.js", "component", "hook", "state",
    "Kafka", "queue", "microservice", "load balancer", "latency", "throughput", "timeout", "retry", "unit test", "pytest",
    "Airflow", "Spark", "ETL", "pipeline", "data warehouse", "AI", "LLM", "RAG", "embedding", "prompt", "fine-tuning",
    "overfitting", "precision", "recall", "race condition", "thread", "async", "schema", "migration", "refactor",
]

Kind = Literal["listen", "speak"]
Voice = Literal["female", "male"]


class GeminiLive:
    provider = "gemini"
    languages = ("en", "vi")

    def __init__(self, api_key: str, *, listen_model: str = DEFAULT_LISTEN_MODEL,
                 speak_model: str = DEFAULT_SPEAK_MODEL, voice: str = "Kore", male_voice: str = "Charon",
                 timeout: float = 15.0):
        self.api_key, self.timeout = api_key, timeout
        self.voices: dict[Voice, str] = {"female": voice, "male": male_voice}
        self.models: dict[Kind, str] = {"listen": listen_model, "speak": speak_model}
        self._gate = ProviderGate()

    def _setup(self, kind: Kind, language: str, voice: Voice) -> dict:
        model = f"models/{self.models[kind]}"
        if kind == "listen":
            # The other language stays allowed: technical answers mix both.
            codes = ["vi-VN", "en-US"] if language == "vi" else ["en-US"]
            return {"model": model, "generationConfig": {"responseModalities": ["TEXT"]},
                    "inputAudioTranscription": {"languageCodes": codes, "customVocabulary": VOCABULARY}}
        return {"model": model, "systemInstruction": {"parts": [{"text": READER}]}, "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": self.voices[voice]}}}}}

    async def connection(self, kind: Kind, language: str, voice: Voice = "female") -> dict:
        """What the browser needs to open one connection."""
        setup = self._setup(kind, language, voice)
        expires = datetime.now(UTC) + timedelta(minutes=CONNECTION_MINUTES + 1)
        response = await call_provider(self._gate, self.timeout, lambda client: client.post(
            TOKEN_URL, headers={"x-goog-api-key": self.api_key},
            json={"uses": 1, "expireTime": expires.strftime("%Y-%m-%dT%H:%M:%SZ"), "bidiGenerateContentSetup": setup}))
        try:
            token = response.json()["name"]
        except (ValueError, KeyError, TypeError):
            raise CoreError("SPEECH_UNAVAILABLE", status=503, retryable=True) from None
        return {"url": f"{SOCKET_URL}{token}", "setup": {"model": setup["model"]}, "minutes": CONNECTION_MINUTES}
