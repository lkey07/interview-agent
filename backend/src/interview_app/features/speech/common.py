"""Shared pieces for server speech providers: limits, WAV helpers, provider calls, cache.

Audio is handled in memory only: it is never written to disk, the database or the trace, so
there is no audio to retain or purge. Provider error messages may echo request content, so
only status codes are kept.
"""

from __future__ import annotations

import asyncio
import io
import re
import time
import wave
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

import httpx

from interview_core.errors import CoreError

# 16 kHz mono 16-bit WAV is 32 KB/s: 8 MB is about four minutes of speech.
MAX_AUDIO_BYTES = 8 * 1024 * 1024
MAX_TTS_CHARS = 3000
MAX_PROMPT_CHARS = 1000
CACHE_ITEMS = 32
# A provider asking to wait longer than this is out of quota, not briefly busy: stop calling it
# until the time it gave instead of retrying.
MAX_RETRY_WAIT_S = 3.0
MAX_BLOCK_S = 24 * 3600
_SECONDS = re.compile(r"^\s*(\d+(?:\.\d+)?)s?\s*$")


@dataclass(frozen=True)
class SpeechResult:
    """What one provider call cost; never the audio or the text itself."""
    model: str
    duration_ms: float
    input_tokens: int = 0
    output_tokens: int = 0


class Transcriber(Protocol):
    provider: str
    model: str
    languages: frozenset[str]
    external: bool

    async def transcribe(self, audio: bytes, language: str, prompt: str = "") -> tuple[str, SpeechResult]:
        """``prompt`` is the question being answered: context for technical terms, never an instruction."""


class Synthesizer(Protocol):
    provider: str
    model: str
    languages: frozenset[str]
    external: bool

    async def synthesize(self, text: str, language: str) -> tuple[bytes, SpeechResult]: ...


def _new_client(timeout: float) -> httpx.AsyncClient:
    """A client for one call; tests replace this to answer without the network."""
    return httpx.AsyncClient(timeout=timeout)


def is_wav(data: bytes) -> bool:
    return len(data) > 44 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"


def pcm_to_wav(pcm: bytes, rate: int = 24000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm)
    return buffer.getvalue()


def retry_after_seconds(response: httpx.Response) -> float | None:
    """How long the provider asked us to wait: a Retry-After header or Google's RetryInfo."""
    header = response.headers.get("retry-after")
    if header and (match := _SECONDS.match(header)):
        return float(match.group(1))
    try:
        details = (response.json().get("error") or {}).get("details") or []
    except (ValueError, AttributeError):
        return None
    for detail in details if isinstance(details, list) else []:
        delay = detail.get("retryDelay") if isinstance(detail, dict) else None
        if isinstance(delay, str) and (match := _SECONDS.match(delay)):
            return float(match.group(1))
    return None


class ProviderGate:
    """Remembers a quota refusal so later calls fail at once instead of hitting the provider."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._blocked_until = 0.0

    def check(self) -> None:
        remaining = self._blocked_until - self._clock()
        if remaining > 0:
            raise CoreError("SPEECH_RATE_LIMITED", status=429, retryable=True,
                            detail={"retry_after_s": int(remaining) + 1})

    def block(self, seconds: float) -> None:
        self._blocked_until = self._clock() + min(seconds, MAX_BLOCK_S)


async def call_provider(gate: ProviderGate, timeout: float,
                        send: Callable[[httpx.AsyncClient], Awaitable[httpx.Response]]) -> httpx.Response:
    """One provider request with a single retry when it is briefly busy.

    429 with a long wait (a daily quota) blocks the provider until then and is reported as
    SPEECH_RATE_LIMITED; other failures are SPEECH_UNAVAILABLE or SPEECH_TIMEOUT.
    """
    gate.check()
    client = _new_client(timeout)
    try:
        for attempt in range(2):
            try:
                response = await send(client)
            except httpx.TimeoutException:
                raise CoreError("SPEECH_TIMEOUT", status=503, retryable=True) from None
            except httpx.HTTPError:
                raise CoreError("SPEECH_UNAVAILABLE", status=503, retryable=True) from None
            if response.status_code not in (429, 503):
                break
            wait = retry_after_seconds(response)
            if response.status_code == 429 and wait is not None and wait > MAX_RETRY_WAIT_S:
                gate.block(wait)
                raise CoreError("SPEECH_RATE_LIMITED", status=429, retryable=True,
                                detail={"retry_after_s": int(wait) + 1})
            if response.status_code == 503 and wait is not None and wait > MAX_RETRY_WAIT_S:
                raise CoreError("SPEECH_UNAVAILABLE", status=503, retryable=True)
            if attempt == 0:
                delay = min(wait, MAX_RETRY_WAIT_S) if wait is not None else 1.0
                await asyncio.sleep(max(0.0, delay))
    finally:
        await client.aclose()
    if response.status_code == 429:
        raise CoreError("SPEECH_RATE_LIMITED", status=429, retryable=True)
    if response.status_code >= 400:
        raise CoreError("SPEECH_UNAVAILABLE", status=503, retryable=response.status_code in (500, 502, 503, 504))
    return response


class AudioCache:
    """Recently read questions, so a replayed question costs no provider call."""

    def __init__(self, size: int = CACHE_ITEMS):
        self._size = size
        self._items: OrderedDict[str, bytes] = OrderedDict()

    def get(self, key: str) -> bytes | None:
        if key in self._items:
            self._items.move_to_end(key)
            return self._items[key]
        return None

    def put(self, key: str, audio: bytes) -> None:
        self._items[key] = audio
        if len(self._items) > self._size:
            self._items.popitem(last=False)


def check_text(text: str) -> str:
    text = " ".join(text.split())
    if not text:
        raise CoreError("INVALID_SPEECH_TEXT", status=400)
    if len(text) > MAX_TTS_CHARS:
        raise CoreError("SPEECH_TEXT_TOO_LONG", status=400)
    return text


def check_audio(audio: bytes) -> None:
    if not is_wav(audio):
        raise CoreError("INVALID_AUDIO", status=400)
    if len(audio) > MAX_AUDIO_BYTES:
        raise CoreError("AUDIO_TOO_LARGE", status=413)
