"""Minimal HTTP application around the existing interview core.

The team's source, question bank and model adapters are injected when available.
This module deliberately does not create substitute CV/JD data or questions.
"""

import asyncio
import os
from functools import partial
from typing import Protocol

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from interview_core.api import create_app as create_core_app
from interview_core.config import CoreSettings
from interview_core.contracts import ControlInput, Principal
from interview_core.errors import CoreError
from interview_core.ports import (
    Clock,
    CodePort,
    ContextPort,
    FeedbackPort,
    GradingPort,
    KnowledgePort,
    MemoryPort,
    ModelPort,
    PrivacyPort,
    ProfileSearchPort,
    PromptGuardPort,
    ReadmePort,
    ReferencePort,
    SessionStore,
    SourcePort,
    TraceSink,
    UsagePort,
)
from interview_core.service import CoreDependencies, CoreService
from interview_core.telemetry import record_event

from .adapters.grading import BasicGrader, GradingCouncil, RubricKnowledgeRAG
from .adapters.grading.competency_rubrics import CompetencyRubrics
from .adapters.grading.rubric import QuestionGuidance
from .adapters.identity.local import (
    LocalClock,
    LocalIdentity,
    LocalPrivacy,
    UserIdentity,
    UserPrivacy,
)
from .adapters.storage.memory_store import (
    InMemoryCandidateMemoryStore,
    PostgresMemoryStore,
)
from .adapters.storage.postgres import PostgresSessionStore
from .api.auth import register_auth_routes
from .api.memory import register_memory_routes
from .database import upgrade
from .features.auth.mail import MailPort, SmtpMailService
from .features.auth.service import (
    AuthService,
    InMemoryAuthStore,
    PostgresAuthStore,
    seed_admin_from_env,
)
from .features.feedback import InterviewFeedbackService
from .features.knowledge.signals import QuestionSignalsStore
from .features.speech.api import register_speech_routes
from .features.speech.settings import SpeechSettings, describe
from .usage_reconciliation import usage_lifespan
from .utils.logging_config import get_logger

logger = get_logger(__name__)


class IntakePort(Protocol):
    async def ingest(self, principal: Principal, request: Request) -> dict[str, str]:
        """Accept CV/JD and return real cv_id and jd_id owned by principal."""


class ConsentIdentityPort(Protocol):
    def issue(self) -> dict[str, str | int]: ...
    def issue_for(
        self, owner_id: str, *, email: str | None = None, ttl_seconds: int = ...
    ) -> dict[str, str | int]: ...
    def resolve_payload(self, bearer_token: str) -> dict: ...
    async def resolve(self, bearer_token: str) -> Principal: ...


class ConsentInput(BaseModel):
    accepted: bool
    consent_ref: str | None = None
    consent_speech_to_text: bool = False


class ResumeLinkInput(BaseModel):
    resume_token: str
    expected_revision: int = 0


def _delete_pg_owner_artifacts_sync(engine, owner_id: str) -> None:
    from sqlalchemy import text

    with engine.begin() as db:
        if db.execute(text("SELECT to_regclass('public.langchain_pg_embedding')")).scalar():
            db.execute(
                text("DELETE FROM langchain_pg_embedding WHERE cmetadata->>'owner_id' = :owner_id"),
                {"owner_id": owner_id},
            )
        if db.execute(text("SELECT to_regclass('public.github_readme_session_sources')")).scalar():
            db.execute(
                text("DELETE FROM github_readme_session_sources WHERE owner_id = :owner_id"),
                {"owner_id": owner_id},
            )
        if db.execute(text("SELECT to_regclass('public.github_readme_sources')")).scalar():
            db.execute(
                text("DELETE FROM github_readme_sources WHERE owner_id = :owner_id"),
                {"owner_id": owner_id},
            )


def parse_agent_models(spec: str | None) -> dict[str, str]:
    """Parse ``"grader_critic=gemini-2.5-flash,moderator=gemini-2.5-flash"``."""
    result = {}
    for part in (spec or "").split(","):
        if not part.strip():
            continue
        agent, sep, name = part.partition("=")
        if not sep or not agent.strip() or not name.strip():
            raise ValueError(f"Invalid COUNCIL_AGENT_MODELS entry {part!r}; expected agent_id=model")
        result[agent.strip()] = name.strip()
    return result


# These two agree most often (91% of 135 graded answers), so the third grader is rarely needed.
FIRST_GRADERS = ("grader_behavioral", "grader_critic")


def build_grader(model: ModelPort, settings: CoreSettings, mode: str = "basic", *,
                 rubric_version: str | None = None, agent_models: str | None = None,
                 rubric_source=None) -> GradingPort:
    """``basic``: one grader. ``council``: UC-06 panel of three graders plus a moderator.

    ``rubric_source`` (UC-11): graders read reference answers through the interview-kb MCP
    server with the grader token instead of opening the private guidance file.

    For the council, ``rubric_version`` (env ``COUNCIL_RUBRIC_VERSION``) selects the rubric
    and ``agent_models`` (env ``COUNCIL_AGENT_MODELS``) gives some agents a different model,
    so that graders do not all share the same blind spots.
    """
    from dataclasses import replace

    from interview_core.llm import LLMClient

    raw_grading_temp = os.getenv("GRADING_TEMPERATURE", "0.0").strip().lower()
    grading_temp = None if raw_grading_temp in ("", "none", "default") else float(raw_grading_temp)

    def _grading_client(base_model, base_settings, *, model_id=None, request_timeout=None, thinking_level=None):
        if not isinstance(base_model, LLMClient) or not isinstance(base_settings, CoreSettings):
            return base_model
        updates = {}
        if model_id is not None:
            updates["model_id"] = model_id
        if request_timeout is not None:
            updates["request_timeout"] = request_timeout
        if thinking_level is not None:
            updates["thinking_level"] = thinking_level
        if grading_temp is not None:
            updates["temperature"] = grading_temp
        return LLMClient(replace(base_settings, **updates)) if updates else base_model

    mode = (mode or "basic").strip().lower()
    if mode == "basic":
        # UC-05: the single grader reads expected_signals and the competency rubric too, through
        # the interview-kb MCP server when given (grader identity), else from the private files,
        # backed by RubricKnowledgeRAG (K3) for generated or paraphrased questions outside the bank.
        rubrics = CompetencyRubrics.from_env()
        rag = RubricKnowledgeRAG.from_env(rubrics=rubrics)
        basic_model = _grading_client(model, settings)
        if rubric_source is not None:
            return BasicGrader(basic_model, settings, rubric_source=rubric_source, rubric_rag=rag)
        return BasicGrader(basic_model, settings, reference_answers=QuestionGuidance.from_env().get_reference_answer,
                           competency_rubrics=rubrics, rubric_rag=rag)
    if mode != "council":
        raise ValueError(f"Unknown GRADING_MODE: {mode!r} (expected 'basic' or 'council')")

    from .adapters.grading.council import DEFAULT_PANEL, MODERATOR_ID, RUBRIC_VERSION

    rubric_version = rubric_version or os.getenv("COUNCIL_RUBRIC_VERSION") or RUBRIC_VERSION
    overrides = parse_agent_models(agent_models if agent_models is not None
                                   else os.getenv("COUNCIL_AGENT_MODELS"))
    known = {persona.grader_id for persona in DEFAULT_PANEL} | {MODERATOR_ID}
    unknown = sorted(set(overrides) - known)
    if unknown:
        raise ValueError(f"COUNCIL_AGENT_MODELS names unknown agents {unknown}; expected {sorted(known)}")
    request_timeout = float(os.getenv("COUNCIL_REQUEST_TIMEOUT", "40"))
    thinking_level = os.getenv("COUNCIL_THINKING_LEVEL", "low")
    council_base_model = _grading_client(
        model, settings, request_timeout=request_timeout, thinking_level=thinking_level,
    )
    models = {}
    if overrides:
        models = {agent: LLMClient(replace(settings, model_id=name, request_timeout=request_timeout,
                                           thinking_level=thinking_level,
                                           **({"temperature": grading_temp} if grading_temp is not None else {})))
                  for agent, name in overrides.items()}
    default_label = getattr(settings, "model_id", None) or "default"
    labels = {agent: overrides.get(agent, default_label) for agent in known}
    rubrics = CompetencyRubrics.from_env()
    rag = RubricKnowledgeRAG.from_env(rubrics=rubrics)
    if rubric_source is not None:
        return GradingCouncil(council_base_model, settings, models=models, first_round=FIRST_GRADERS, rubric_source=rubric_source,
                              rubric_rag=rag, rubric_version=rubric_version, model_labels=labels)
    guidance = QuestionGuidance.from_env()
    return GradingCouncil(council_base_model, settings, models=models, first_round=FIRST_GRADERS, reference_answers=guidance.get_reference_answer,
                          competency_rubrics=rubrics, rubric_rag=rag,
                          rubric_version=rubric_version, model_labels=labels)


def create_application(
    *,
    store: SessionStore | None = None,
    identity: ConsentIdentityPort | None = None,
    privacy: PrivacyPort | None = None,
    clock: Clock | None = None,
    intake: IntakePort | None = None,
    source: SourcePort | None = None,
    search: ProfileSearchPort | None = None,
    knowledge: KnowledgePort | None = None,
    readme: ReadmePort | None = None,
    code: CodePort | None = None,
    reference: ReferencePort | None = None,
    model: ModelPort | None = None,
    grader: GradingPort | None = None,
    memory: MemoryPort | None = None,
    feedback: FeedbackPort | None = None,
    context: ContextPort | None = None,
    trace: TraceSink | None = None,
    turn_trace: TraceSink | None = None,
    prompt_guard: PromptGuardPort | None = None,
    settings: CoreSettings | None = None,
    grading_mode: str = "basic",
    auth: AuthService | None = None,
    mail: MailPort | None = None,
    require_auth: bool = False,
    speech_settings: SpeechSettings | None = None,
    kb=None,
    usage: UsagePort | None = None,
) -> FastAPI:
    """Wire adapters into the core without changing its API or implementation."""
    identity = identity or LocalIdentity(require_strong_secret=require_auth)
    if require_auth and isinstance(identity, LocalIdentity) and not identity.has_strong_secret:
        raise RuntimeError(
            "LOCAL_TOKEN_SECRET must be set to a strong random value (>=16 chars)"
        )
    if store is None:
        from sqlalchemy import create_engine

        engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
        upgrade(engine)
        store = PostgresSessionStore(engine)
    clock = clock or LocalClock()
    settings = settings or CoreSettings(mode="demo")
    if grader is None and model is not None:
        grader = build_grader(model, settings, grading_mode,
                              rubric_source=getattr(kb, "rubric_source", None))
    pg_engine = getattr(store, "engine", None)
    if memory is None:
        memory = (
            PostgresMemoryStore(pg_engine, clock=clock)
            if pg_engine is not None
            else InMemoryCandidateMemoryStore(clock=clock)
        )
    if feedback is None and model is not None:
        signals_store = (
            QuestionSignalsStore(engine=pg_engine)
            if pg_engine is not None
            else QuestionSignalsStore()
        )
        feedback = InterviewFeedbackService(model, signals_store=signals_store, settings=settings)
    if auth is None:
        auth_store = PostgresAuthStore(pg_engine) if pg_engine is not None else InMemoryAuthStore()
        auth = AuthService(auth_store, identity, mail or SmtpMailService.from_env(), clock)
    if require_auth:
        seed_admin_from_env(auth.store, now=clock.now())
    if require_auth and isinstance(identity, LocalIdentity):
        identity = UserIdentity(identity, auth.store)
        auth.identity = identity
        if privacy is None or isinstance(privacy, LocalPrivacy):
            privacy = UserPrivacy(auth.store)
    elif privacy is None:
        if not isinstance(identity, LocalIdentity):
            raise ValueError("A custom identity requires a matching privacy adapter")
        privacy = LocalPrivacy(identity)

    dependencies = CoreDependencies(
        store=store, privacy=privacy, clock=clock, source=source, search=search,
        knowledge=knowledge, model=model, grader=grader, context=context, trace=trace,
        memory=memory, feedback=feedback, readme=readme, code=code, reference=reference, turn_trace=turn_trace,
        prompt_guard=prompt_guard, usage=usage,
    )
    service = CoreService(settings, dependencies)
    app = FastAPI(title="Interview Agent Backend", version="0.1.0", lifespan=partial(usage_lifespan, store, settings, memory=memory))
    app.mount("/core", create_core_app(settings, service, identity))
    catalog = getattr(getattr(kb, "service", None), "catalog", None) or getattr(knowledge, "catalog", None)
    register_memory_routes(
        app,
        memory_store=memory,
        identity=identity,
        clock=clock,
        trace=trace,
        catalog=catalog,
    )

    async def cleanup_owner_data(owner_id: str) -> None:
        delete_owner = getattr(store, "delete_owner", None)
        if delete_owner is not None:
            await asyncio.to_thread(delete_owner, owner_id)
        delete_mem_all = getattr(memory, "delete_owner_all", None)
        if delete_mem_all is not None:
            await delete_mem_all(owner_id)
        else:
            await memory.memory_delete(owner_id)
        if trace is not None and hasattr(trace, "delete_owner"):
            await trace.delete_owner(owner_id)
        if turn_trace is not None and hasattr(turn_trace, "delete_owner"):
            await turn_trace.delete_owner(owner_id)
        if pg_engine is not None:
            await asyncio.to_thread(_delete_pg_owner_artifacts_sync, pg_engine, owner_id)

    register_auth_routes(app, auth_service=auth, delete_cleanup=cleanup_owner_data)
    if kb is not None:
        from .features.interview_kb.admin_api import register_kb_admin_routes

        register_kb_admin_routes(app, kb=kb, identity=identity)

    # Voice: STT and TTS each run in the browser or on a server provider (SPEECH_STT / SPEECH_TTS).
    speech_settings = speech_settings or SpeechSettings.from_env()
    transcriber, synthesizer = speech_settings.build()
    if transcriber is not None or synthesizer is not None:
        register_speech_routes(app, transcriber=transcriber, synthesizer=synthesizer, identity=identity,
                               privacy=privacy, trace=trace, usage=usage)

    if isinstance(store, PostgresSessionStore):
        from .features.coding.agent import PostgresCodingSandboxAdapter
        from .features.coding.api import (
            coding_duration_seconds,
            coding_report,
            coding_router,
        )
        coding_sandbox = PostgresCodingSandboxAdapter(store.engine, clock)
        dependencies.coding_duration_seconds = coding_duration_seconds
        dependencies.coding_report = partial(coding_report, store.engine, clock)
        dependencies.coding_sandbox = coding_sandbox
        if model is not None and hasattr(model, "invoke_tools"):
            from dataclasses import replace

            from interview_core.llm import LLMClient

            from .features.coach import CoachService, CoachStore, register_coach_routes

            dependencies.coach = CoachStore(store.engine)
            # Nobody waits for the coach, so its model may be a stronger one that thinks longer.
            thinking = LLMClient(replace(settings, thinking_level="high", model_id=os.getenv("COACH_MODEL") or settings.model_id)
                                 ) if isinstance(model, LLMClient) else model
            coach = CoachService(dependencies.coach, store, memory, settings, replace(dependencies, model=thinking))
            dependencies.on_graded = coach.start
            register_coach_routes(app, coach=coach, identity=identity)
        app.include_router(
            coding_router(
                store,
                identity,
                clock,
                model,
                privacy,
                prompt_guard=prompt_guard,
                coding_sandbox=coding_sandbox,
            )
        )

    @app.exception_handler(CoreError)
    async def core_error(_request: Request, exc: CoreError):
        return JSONResponse(exc.public(), status_code=exc.status)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/api/v1/capabilities")
    async def capabilities():
        return {
            "intake": intake is not None,
            "prepare": all(adapter is not None for adapter in (source, knowledge, model)),
            "grading": grader is not None,
            "grading_council": isinstance(grader, GradingCouncil),
            # Where speech runs; the consent notice and the chat follow it.
            "speech": {"stt": describe(transcriber), "tts": describe(synthesizer)},
            "interview_kb": getattr(kb, "transport", None),
        }

    @app.post("/api/v1/consent")
    async def consent(body: ConsentInput, request: Request):
        if not body.accepted:
            raise CoreError("CONSENT_REQUIRED", status=403)
        authorization = request.headers.get("Authorization", "")
        if require_auth:
            if not authorization.startswith("Bearer "):
                raise CoreError("UNAUTHORIZED", status=401)
            principal = await identity.resolve(authorization[7:])
            return await auth.record_consent(principal.owner_id, body.consent_speech_to_text)
        if body.consent_ref and authorization.startswith("Bearer "):
            try:
                principal = await identity.resolve(authorization[7:])
            except CoreError as exc:
                if exc.status != 401:
                    raise
            else:
                if await privacy.check_consent(principal, body.consent_ref):
                    return Response(status_code=204)
        return identity.issue()

    @app.get("/api/v1/sessions")
    async def list_sessions(request: Request):
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            raise CoreError("UNAUTHORIZED", status=401)
        principal = await identity.resolve(authorization[7:])
        lister = getattr(store, "list_owned", None)
        sessions = await lister(principal.owner_id) if lister is not None else []
        return {"sessions": sessions}

    @app.post("/api/v1/sessions/{session_id}/resume-link")
    async def create_resume_link(session_id: str, request: Request):
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            raise CoreError("UNAUTHORIZED", status=401)
        principal = await identity.resolve(authorization[7:])
        await service.get(principal, session_id)
        issued = identity.issue_resume_token(session_id, principal.owner_id, now=clock.now())
        token = str(issued["resume_token"])
        return {
            "session_id": session_id,
            "resume_token": token,
            "resume_url": f"/interview/{session_id}?resume_token={token}",
            "expires_at": issued["expires_at"],
            "ttl_seconds": issued["ttl_seconds"],
        }

    @app.post("/api/v1/sessions/{session_id}/resume-via-link")
    async def resume_session_via_link(session_id: str, body: ResumeLinkInput, request: Request):
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            raise CoreError("UNAUTHORIZED", status=401)
        principal = await identity.resolve(authorization[7:])
        try:
            identity.verify_resume_token(
                body.resume_token,
                session_id=session_id,
                owner_id=principal.owner_id,
                now=clock.now(),
            )
        except CoreError as exc:
            logger.warning(
                "Rejected resume link for session=%s reason=%s",
                session_id,
                exc.code,
            )
            await record_event(
                "error",
                "resume_link_rejected",
                session_id=session_id,
                status="error",
                error=exc.code,
                details={"reason": exc.code, "category": "security"},
                sink=trace,
            )
            raise

        view = await service.get(principal, session_id)
        if view.status == "PAUSED":
            idempotency_key = request.headers.get("Idempotency-Key") or f"resume-link-{session_id}-{view.revision}"
            result = await service.resume(
                principal,
                session_id,
                ControlInput(expected_revision=body.expected_revision or view.revision),
                idempotency_key,
            )
            return JSONResponse(result.body, status_code=result.http_status)
        return view.model_dump(mode="json")

    @app.post("/api/v1/intake")
    async def receive_documents(request: Request):
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            raise CoreError("UNAUTHORIZED", status=401)
        principal = await identity.resolve(authorization[7:])
        if intake is None:
            raise CoreError("SOURCE_INTAKE_UNAVAILABLE", status=501)
        if usage is not None:
            await usage.take(principal, "upload")
        result = await intake.ingest(principal, request)
        if not isinstance(result, dict) or not all(
            isinstance(result.get(key), str) and result[key].strip()
            for key in ("cv_id", "jd_id")
        ):
            raise CoreError("INVALID_INTAKE_RESULT", status=502)
        return {"cv_id": result["cv_id"], "jd_id": result["jd_id"]}

    return app


# The configured runtime is assembled in interview_app.runtime.
