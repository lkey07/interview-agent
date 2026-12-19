"""Vietnamese speech-to-text with Gipformer (MIT) on sherpa-onnx, behind an OpenAI-style API.

POST /v1/audio/transcriptions   multipart: file (16-bit PCM WAV), language, model, prompt,
                                response_format
GET  /health                    200 once the model is loaded, 503 before

Technical English terms said in Vietnamese speech are the model's weak spot, so decoding is
biased toward a glossary (hotwords.txt) plus the Latin-script words of ``prompt`` (the client
sends the interviewer's question there, as OpenAI's API uses it for context).

Audio is decoded in memory and never written to disk. The service is meant for the compose
network only (no published port); set STT_API_KEY to require a bearer token anyway.
"""

from __future__ import annotations

import asyncio
import hmac
import io
import logging
import os
import re
import time
import wave
from contextlib import asynccontextmanager

import numpy as np
import sentencepiece
import sherpa_onnx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from huggingface_hub import hf_hub_download
from starlette.formparsers import MultiPartParser

log = logging.getLogger("stt")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

REPO_ID = os.getenv("STT_MODEL_REPO", "g-group-ai-lab/gipformer1.5-68M-rnnt")
REVISION = os.getenv("STT_MODEL_REVISION", "dd9227dcd8705c13f33bdbe59728d546ab94480f")
PRECISION = os.getenv("STT_PRECISION", "int8")  # int8 | fp32
DECODING = os.getenv("STT_DECODING", "modified_beam_search")  # or greedy_search
THREADS = int(os.getenv("STT_THREADS", "4"))
MAX_BYTES = int(os.getenv("STT_MAX_BYTES", str(8 * 1024 * 1024)))
API_KEY = os.getenv("STT_API_KEY", "")
HOTWORDS_FILE = os.getenv("STT_HOTWORDS_FILE", os.path.join(os.path.dirname(__file__), "hotwords.txt"))
HOTWORDS_SCORE = float(os.getenv("STT_HOTWORDS_SCORE", "2.0"))
MAX_HOTWORDS = 300
_TERM = re.compile(r"[A-Za-z][A-Za-z0-9+#]*")
MODEL_NAME = "gipformer-1.5"
LANGUAGES = {"vi"}
SAMPLE_RATE = 16000

# Keep uploads up to the size limit in memory instead of a temp file on disk.
MultiPartParser.spool_max_size = MAX_BYTES + 1024 * 1024

_state: dict = {}
_lock = asyncio.Lock()  # one decode at a time; the model already uses THREADS cores


def load_glossary(path: str) -> list[str]:
    """One term per line; '#' starts a comment. Terms are matched in upper case."""
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as handle:
        lines = (line.split("#", 1)[0].strip() for line in handle)
        return list(dict.fromkeys(" ".join(line.upper().split()) for line in lines if line))


def prompt_terms(prompt: str) -> list[str]:
    """Latin-script words of the question (RAG, LangGraph, pgvector...) as extra hotwords."""
    return list(dict.fromkeys(word.upper() for word in _TERM.findall(prompt or "") if len(word) >= 2))


def _load() -> sherpa_onnx.OfflineRecognizer:
    suffix = ".int8.onnx" if PRECISION == "int8" else ".onnx"
    files = {name: hf_hub_download(REPO_ID, f"{name}{suffix}", revision=REVISION)
             for name in ("encoder", "decoder", "joiner")}
    tokens = hf_hub_download(REPO_ID, "tokens.txt", revision=REVISION)
    options = {}
    if DECODING == "modified_beam_search":
        # Hotwords are encoded with the model's BPE vocabulary, exported here from bpe.model.
        processor = sentencepiece.SentencePieceProcessor(
            model_file=hf_hub_download(REPO_ID, "bpe.model", revision=REVISION))
        vocab = os.path.join(os.environ.get("HF_HOME", "/tmp"), "gipformer-bpe.vocab")
        with open(vocab, "w", encoding="utf-8") as out:
            out.writelines(f"{processor.id_to_piece(index)}\t{processor.get_score(index)}\n" for index in range(processor.get_piece_size()))
        glossary = os.path.join(os.environ.get("HF_HOME", "/tmp"), "gipformer-hotwords.txt")
        with open(glossary, "w", encoding="utf-8") as out:
            out.write("\n".join(_state["glossary"]) + "\n")
        options = {"modeling_unit": "bpe", "bpe_vocab": vocab, "hotwords_file": glossary,
                   "hotwords_score": HOTWORDS_SCORE}
    return sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=files["encoder"], decoder=files["decoder"], joiner=files["joiner"], tokens=tokens,
        num_threads=THREADS, sample_rate=SAMPLE_RATE, feature_dim=80, decoding_method=DECODING, **options,
    )


def _decode(recognizer: sherpa_onnx.OfflineRecognizer, samples: np.ndarray, rate: int, prompt: str = "") -> str:
    extra = prompt_terms(prompt) if DECODING == "modified_beam_search" else []
    if extra:
        # A stream's own hotwords replace the file's, so the glossary goes along.
        terms = list(dict.fromkeys(extra + _state["glossary"]))[:MAX_HOTWORDS]
        stream = recognizer.create_stream(hotwords="/".join(terms))
    else:
        stream = recognizer.create_stream()
    stream.accept_waveform(rate, samples)
    recognizer.decode_streams([stream])
    return sentence_case(stream.result.text)


def sentence_case(text: str) -> str:
    """The model writes upper case only; lower-case it and capitalise the first letter."""
    text = " ".join(text.split()).lower()
    return text[:1].upper() + text[1:]


def read_wav(data: bytes) -> tuple[np.ndarray, int]:
    """16-bit PCM WAV (any rate, mono or stereo) to float32 mono samples."""
    try:
        with wave.open(io.BytesIO(data)) as wav:
            if wav.getsampwidth() != 2 or wav.getcomptype() != "NONE":
                raise ValueError("only 16-bit PCM WAV is supported")
            channels, rate = wav.getnchannels(), wav.getframerate()
            frames = wav.readframes(wav.getnframes())
    except (wave.Error, EOFError) as exc:
        raise ValueError("not a WAV file") from exc
    samples = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    return samples, rate


async def _load_background() -> None:
    started = time.monotonic()
    try:
        _state["glossary"] = load_glossary(HOTWORDS_FILE)
        recognizer = await asyncio.to_thread(_load)
        # Warm up so the first real request does not pay for session start-up.
        await asyncio.to_thread(_decode, recognizer, np.zeros(SAMPLE_RATE, dtype=np.float32), SAMPLE_RATE)
        _state["recognizer"] = recognizer
        _state.pop("load_error", None)
        log.info("loaded %s@%s (%s, %s, %d hotwords) in %.1fs", REPO_ID, REVISION[:8], PRECISION, DECODING,
                 len(_state["glossary"]), time.monotonic() - started)
    except Exception as exc:  # noqa: BLE001
        _state["load_error"] = type(exc).__name__
        log.exception("failed to load STT model: %s", exc)


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(_load_background())
    try:
        yield
    finally:
        if not task.done():
            task.cancel()


app = FastAPI(title="Vietnamese STT", lifespan=lifespan)


def _check_key(authorization: str | None) -> None:
    if API_KEY and not hmac.compare_digest(authorization or "", f"Bearer {API_KEY}"):
        raise HTTPException(401, "invalid api key")


@app.get("/health")
async def health():
    if "load_error" in _state:
        return JSONResponse({"status": "error", "detail": _state["load_error"]}, status_code=503)
    if "recognizer" not in _state:
        return JSONResponse({"status": "loading"}, status_code=503)
    return {"status": "ok", "model": MODEL_NAME, "languages": sorted(LANGUAGES)}


@app.post("/v1/audio/transcriptions")
async def transcriptions(request: Request, authorization: str | None = Header(None)):
    _check_key(authorization)
    recognizer = _state.get("recognizer")
    if recognizer is None:
        raise HTTPException(503, "model is loading")
    raw_len = request.headers.get("content-length")
    if raw_len:
        try:
            content_length = int(raw_len)
        except ValueError:
            raise HTTPException(400, "invalid content-length") from None
        if content_length > MAX_BYTES + 64 * 1024:
            raise HTTPException(413, "audio too large")
    form = await request.form()
    upload = form.get("file")
    if upload is None or isinstance(upload, str):
        raise HTTPException(400, "missing file")
    language = str(form.get("language") or "vi").split("-")[0].lower()
    if language not in LANGUAGES:
        raise HTTPException(400, f"language {language!r} is not supported")
    data = await upload.read()
    await form.close()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "audio too large")
    try:
        samples, rate = read_wav(data)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    del data
    started = time.monotonic()
    prompt = str(form.get("prompt") or "")[:2000]
    async with _lock:
        text = await asyncio.to_thread(_decode, recognizer, samples, rate, prompt)
    seconds = len(samples) / rate if rate else 0.0
    # Lengths and timings only: the transcript is not logged.
    log.info("transcribed %.1fs of audio in %.2fs", seconds, time.monotonic() - started)
    if str(form.get("response_format") or "json") == "text":
        return PlainTextResponse(text)
    return {"text": text, "duration": round(seconds, 2)}
