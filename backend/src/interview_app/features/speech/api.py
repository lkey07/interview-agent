"""HTTP routes for server-side speech (SPEECH_STT / SPEECH_TTS not 'browser').

Both routes need a signed-in candidate whose latest consent allowed voice. Every call is logged
with its provider, model, duration, size and tokens, never with audio or text.
"""

from __future__ import annotations

import base64
import binascii
from typing import Literal

from fastapi import FastAPI, Query, Request, Response
from pydantic import BaseModel, Field

from interview_app.utils.logging_config import get_logger
from interview_core.errors import CoreError

from .common import (
    MAX_AUDIO_BYTES,
    MAX_PROMPT_CHARS,
    MAX_TTS_CHARS,
    Synthesizer,
    Transcriber,
)
from .live import GeminiLive, Voice

logger = get_logger(__name__)


class SynthesizeInput(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TTS_CHARS)
    language: Literal["vi", "en"] = "vi"
    session_id: str | None = Field(default=None, max_length=200)


class LiveInput(BaseModel):
    kind: Literal["listen", "speak"]
    language: Literal["vi", "en"] = "vi"
    voice: Voice = "female"
    session_id: str | None = Field(default=None, max_length=200)


def register_speech_routes(app: FastAPI, *, transcriber: Transcriber | None, synthesizer: Synthesizer | None,
                           identity, privacy, usage=None, live: GeminiLive | None = None) -> None:
    async def allowed_principal(request: Request):
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            raise CoreError("UNAUTHORIZED", status=401)
        try:
            principal = await identity.resolve(authorization[7:])
        except (CoreError, ValueError, TypeError, KeyError, RuntimeError):
            raise CoreError("UNAUTHORIZED", status=401) from None
        check = getattr(privacy, "check_speech_consent", None)
        if check is not None and not await check(principal):
            raise CoreError("SPEECH_CONSENT_REQUIRED", status=403)
        return principal

    def supported(provider, language: str) -> None:
        if language not in provider.languages:
            raise CoreError("SPEECH_LANGUAGE_UNSUPPORTED", status=400)

    def log(name, provider, session_id, outcome, *, failed=False):
        """How a call went. The browser chooses the session id, so control characters in it are escaped."""
        (logger.warning if failed else logger.info)(
            "%s by %s, session %r: %s", name, provider.provider, (session_id or "-")[:8], outcome)

    async def logged(name, provider, session_id, operation, size):
        try:
            value, result = await operation
        except CoreError as exc:
            log(name, provider, session_id, f"{exc.code}, size {size}", failed=True)
            raise
        log(name, provider, session_id, f"{result.model}, {result.duration_ms:.0f} ms, size {size}, "
                                        f"{result.input_tokens}+{result.output_tokens} tokens")
        return value

    def _decode_prompt(header_value: str | None, query_prompt: str) -> str:
        """Accept base64-encoded UTF-8 prompt via header (keeps CV/JD quotes out of URL logs) or query."""
        if header_value:
            try:
                decoded = base64.b64decode(header_value.strip(), validate=True).decode("utf-8", errors="ignore")
                return decoded[:MAX_PROMPT_CHARS]
            except (binascii.Error, ValueError):
                pass
        return (query_prompt or "")[:MAX_PROMPT_CHARS]

    if live is not None:
        @app.post("/api/v1/speech/live")
        async def open_live_connection(body: LiveInput, request: Request, response: Response):
            """A token for one direct connection between this browser and the live speech service."""
            principal = await allowed_principal(request)
            if usage is not None:
                await usage.take(principal, "speech")
            try:
                connection = await live.connection(body.kind, body.language, body.voice)
            except CoreError as exc:
                log(f"live_{body.kind}", live, body.session_id, exc.code, failed=True)
                raise
            log(f"live_{body.kind}", live, body.session_id, live.models[body.kind])
            response.headers["Cache-Control"] = "private, no-store"
            return connection

    if transcriber is not None:
        @app.post("/api/v1/speech/transcribe")
        async def transcribe(request: Request, language: Literal["vi", "en"] = "vi",
                             session_id: str | None = Query(default=None, max_length=200),
                             prompt: str = Query(default="", max_length=MAX_PROMPT_CHARS)):
            principal = await allowed_principal(request)
            supported(transcriber, language)
            if request.headers.get("content-type", "").split(";")[0].strip().lower() != "audio/wav":
                raise CoreError("INVALID_AUDIO", status=400)
            if usage is not None:
                await usage.take(principal, "speech")
            resolved_prompt = _decode_prompt(request.headers.get("x-speech-prompt"), prompt)
            # The body is read straight into memory (multipart uploads would spool to a temp file),
            # stopping as soon as it passes the limit.
            chunks, size = [], 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_AUDIO_BYTES:
                    raise CoreError("AUDIO_TOO_LARGE", status=413)
                chunks.append(chunk)
            audio = b"".join(chunks)
            text = await logged("speech_to_text", transcriber, session_id,
                                transcriber.transcribe(audio, language, resolved_prompt), size)
            del audio, chunks  # Nothing keeps the recording after this request.
            return {"text": text}

    if synthesizer is not None:
        @app.post("/api/v1/speech/synthesize")
        async def synthesize(body: SynthesizeInput, request: Request):
            principal = await allowed_principal(request)
            supported(synthesizer, body.language)
            if usage is not None:
                await usage.take(principal, "speech")
            audio = await logged("text_to_speech", synthesizer, body.session_id,
                                 synthesizer.synthesize(body.text, body.language), len(body.text))
            return Response(content=audio, media_type="audio/wav",
                            headers={"Cache-Control": "private, no-store"})
