"""Assemble the interview API with PostgreSQL, pgvector, and Gemini adapters."""

import asyncio
import os
import threading
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi import Request
from sqlalchemy import create_engine
from starlette.datastructures import UploadFile

from interview_app.adapters.identity.local import LocalIdentity
from interview_app.adapters.rag.context import RetrievedContext
from interview_app.adapters.rag.github_ingestion.code import GitHubCodeReader
from interview_app.adapters.rag.github_ingestion.evidence import ReadmeEvidence
from interview_app.adapters.rag.github_ingestion.links import document_links
from interview_app.adapters.rag.github_ingestion.service import GitHubIngestionService
from interview_app.adapters.rag.github_ingestion.storage import ReadmeRepository
from interview_app.adapters.rag.ingesting import IngestionPipeline
from interview_app.adapters.rag.question_bank import VectorKnowledgePort
from interview_app.adapters.rag.sources import IngestedSourcePort
from interview_app.adapters.rag.vector import ScopedProfileSearch, VectorGateway
from interview_app.adapters.storage.memory_store import PostgresMemoryStore
from interview_app.adapters.storage.postgres import PostgresSessionStore
from interview_app.adapters.storage.trace import SqlTraceStore
from interview_app.adapters.storage.trace_store import PostgresTraceSink
from interview_app.database import upgrade
from interview_app.features.feedback import InterviewFeedbackService
from interview_app.features.interview_kb.wiring import build_kb_runtime
from interview_app.features.knowledge.signals import QuestionSignalsStore
from interview_app.features.reference_docs import ReferenceDocs
from interview_app.main import create_application
from interview_app.usage_limits import UsageLimits
from interview_app.utils.db_connect import create_vector_store
from interview_app.utils.logging_config import get_logger
from interview_app.utils.trace_log import LoggingTraceSink
from interview_core.config import CompactorSettings, CoreSettings, PromptGuardSettings
from interview_core.errors import CoreError
from interview_core.llm import LLMClient
from interview_core.prompt_guard import OnnxPromptGuard
from interview_core.telemetry import set_active_sink

logger = get_logger(__name__)

MAX_BYTES = 5 * 1024 * 1024


class DocumentIntake:
    def __init__(self, engine, vector_store, github):
        self.engine = engine
        self.vector_store = vector_store
        self.github = github

    @staticmethod
    async def read_file(value, kind):
        if not isinstance(value, UploadFile):
            raise CoreError(f"{kind.upper()}_REQUIRED", status=400)
        suffix = Path(value.filename or "").suffix.lower()
        if suffix not in {".pdf", ".docx", ".txt"}:
            raise CoreError("UNSUPPORTED_DOCUMENT_TYPE", status=400)
        data = await value.read(MAX_BYTES + 1)
        if not data or len(data) > MAX_BYTES:
            raise CoreError("INVALID_DOCUMENT_SIZE", status=400)
        return data, suffix

    async def ingest(self, principal, request: Request):
        form = await request.form()
        cv = await self.read_file(form.get("cv"), "cv")
        jd_file = form.get("jd")
        jd_text = form.get("jd_text")
        if (jd_file is None) == (jd_text is None):
            raise CoreError("JD_REQUIRED", status=400)
        if jd_file is not None:
            jd = await self.read_file(jd_file, "jd")
        elif isinstance(jd_text, str) and jd_text.strip():
            data = jd_text.strip().encode("utf-8")
            if len(data) > MAX_BYTES:
                raise CoreError("INVALID_DOCUMENT_SIZE", status=400)
            jd = data, ".txt"
        else:
            raise CoreError("JD_REQUIRED", status=400)

        intake_id = f"intake-{uuid4().hex}"
        cv_id, jd_id = f"{intake_id}-cv", f"{intake_id}-jd"
        indexed_ids = []
        cv_links = ''
        try:
            pipeline = IngestionPipeline(self.engine, self.vector_store)
            with TemporaryDirectory(prefix="intake-intake-") as directory:
                for kind, source_id, (content, suffix) in (
                    ("cv", cv_id, cv), ("jd", jd_id, jd)
                ):
                    path = Path(directory) / f"{kind}{suffix}"
                    path.write_bytes(content)
                    if kind == "cv":
                        cv_links = await asyncio.to_thread(document_links, path)
                    ids = await asyncio.to_thread(
                        pipeline.ingest_document, path, kind,
                        owner_id=principal.owner_id, source_id=source_id,
                    )
                    if not ids:
                        raise ValueError("Document produced no indexed chunks")
                    indexed_ids.extend(ids)
        except Exception as exc:
            if indexed_ids:
                await asyncio.to_thread(self.vector_store.delete, ids=indexed_ids)
            if isinstance(exc, CoreError):
                raise
            raise CoreError("DOCUMENT_INGESTION_FAILED", status=503, retryable=True) from exc

        # README intake is optional when the CV contains no GitHub repository.
        try:
            await asyncio.to_thread(self.github.ingest_cv, principal.owner_id, cv_id, cv_links)
        except Exception:
            pass
        return {"cv_id": cv_id, "jd_id": jd_id}


def build_app():
    settings = CoreSettings.from_chat_env(
        mode="demo",
        input_tokens=int(os.getenv("LLM_INPUT_TOKENS", "64000")),
        timeout=120,
        # Profile, planner, review and corrections; also rides out a Gemini overload. Stays under
        # the frontend proxy's 300 s response wait.
        prepare_timeout=float(os.getenv("PREPARE_TIMEOUT_S", "240")),
        max_requests=16,
        max_tools=15,
        require_grounded_questions=True,
        compactor=CompactorSettings.from_env(),
    )
    model = LLMClient(settings)
    engine = create_engine(os.environ["DATABASE_URL"], pool_size=5, max_overflow=10)
    upgrade(engine)
    vector_store = create_vector_store(
        engine, os.getenv("INTERVIEW_VECTOR_COLLECTION", "interview_sources_gemini")
    )
    question_store = create_vector_store(
        engine, os.getenv("INTERVIEW_KNOWLEDGE_COLLECTION", "interview_knowledge_v2")
    )
    knowledge = VectorKnowledgePort(question_store)

    def preindex_knowledge():
        try:
            knowledge._index()
        except Exception:
            logger.exception("Knowledge catalog pre-indexing failed; it will retry on demand")

    threading.Thread(target=preindex_knowledge, name="knowledge-indexer", daemon=True).start()
    # UC-11: the interviewer and the grader reach the bank only through the interview-kb MCP
    # server, each with its own token (questions:read vs questions:read + rubric:read).
    kb = build_kb_runtime(knowledge=knowledge, engine=engine)
    store = PostgresSessionStore(engine)
    memory = PostgresMemoryStore(engine)
    signals_store = QuestionSignalsStore(vector_store=question_store)
    trace = PostgresTraceSink(engine)
    set_active_sink(trace)
    feedback_model = LLMClient(replace(settings, request_timeout=max(60.0, settings.request_timeout)))
    feedback = InterviewFeedbackService(
        feedback_model,
        signals_store=signals_store,
        settings=settings,
        trace=trace,
    )
    identity = LocalIdentity(require_strong_secret=True)
    source = IngestedSourcePort(engine)
    search = ScopedProfileSearch(source, VectorGateway(vector_store))
    readmes = ReadmeRepository(engine, store)
    # The live per-turn view is a separate channel from ``trace`` above.
    try:
        turn_store = SqlTraceStore(engine)
    except Exception:
        # Optional: without it the interview still runs, just without the step list.
        logger.exception("Turn trace store unavailable; turn traces are not saved")
        turn_store = None
    prompt_guard = None
    pg_settings = PromptGuardSettings.from_env()
    if pg_settings.enabled:
        prompt_guard = OnnxPromptGuard.singleton_from_env(pg_settings)
        threading.Thread(target=prompt_guard.warmup, name="prompt-guard-warmup", daemon=True).start()
    return create_application(
        store=store,
        identity=identity,
        intake=DocumentIntake(engine, vector_store, GitHubIngestionService(readmes, vector_store)),
        source=source,
        search=search,
        knowledge=kb.interviewer,
        readme=ReadmeEvidence(readmes, vector_store),
        code=GitHubCodeReader(readmes),
        reference=ReferenceDocs(engine),
        model=model,
        memory=memory,
        feedback=feedback,
        context=RetrievedContext(search),
        trace=trace,
        turn_trace=LoggingTraceSink(turn_store),
        prompt_guard=prompt_guard,
        settings=settings,
        grading_mode=os.getenv("GRADING_MODE", "council"),
        require_auth=True,
        kb=kb,
        usage=UsageLimits.from_env(engine),
    )


app = build_app()
