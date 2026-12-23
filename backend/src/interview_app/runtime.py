"""Assemble the interview API with PostgreSQL, pgvector, and Gemini adapters."""

import os
import threading
from dataclasses import replace

from sqlalchemy import create_engine

from interview_app.adapters.identity.local import LocalIdentity
from interview_app.adapters.rag.context import RetrievedContext
from interview_app.adapters.rag.github_ingestion.code import GitHubCodeReader
from interview_app.adapters.rag.github_ingestion.evidence import ReadmeEvidence
from interview_app.adapters.rag.github_ingestion.service import GitHubIngestionService
from interview_app.adapters.rag.github_ingestion.storage import ReadmeRepository
from interview_app.adapters.rag.ingesting import DocumentIntake
from interview_app.adapters.rag.question_bank import VectorKnowledgePort
from interview_app.adapters.rag.sources import IngestedSourcePort
from interview_app.adapters.storage.memory_store import PostgresMemoryStore
from interview_app.adapters.storage.postgres import PostgresSessionStore
from interview_app.adapters.storage.trace import SqlTraceStore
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
from interview_core.config import CoreSettings, PromptGuardSettings
from interview_core.llm import LLMClient
from interview_core.prompt_guard import OnnxPromptGuard

logger = get_logger(__name__)


def build_app():
    settings = CoreSettings.from_chat_env(
        mode="demo",
        input_tokens=int(os.getenv("LLM_INPUT_TOKENS", "64000")),
        timeout=120,
        # Profile, questions, their check and corrections; also rides out a Gemini overload. Stays
        # under the frontend proxy's 300 s response wait.
        prepare_timeout=float(os.getenv("PREPARE_TIMEOUT_S", "240")),
        max_requests=16,
        max_tools=15,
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
    feedback_model = LLMClient(replace(settings, request_timeout=max(60.0, settings.request_timeout)))
    feedback = InterviewFeedbackService(feedback_model, signals_store=signals_store, settings=settings)
    identity = LocalIdentity(require_strong_secret=True)
    readmes = ReadmeRepository(engine, store)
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
        intake=DocumentIntake(vector_store, GitHubIngestionService(readmes, vector_store)),
        source=IngestedSourcePort(engine),
        knowledge=kb.interviewer,
        readme=ReadmeEvidence(readmes, vector_store),
        code=GitHubCodeReader(readmes),
        reference=ReferenceDocs(engine),
        model=model,
        memory=memory,
        feedback=feedback,
        context=RetrievedContext(vector_store),
        turn_trace=LoggingTraceSink(turn_store),
        prompt_guard=prompt_guard,
        settings=settings,
        require_auth=True,
        kb=kb,
        usage=UsageLimits.from_env(engine),
    )


app = build_app()
