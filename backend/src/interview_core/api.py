import asyncio
import time
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, Query, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .contracts import (
    ControlInput,
    LiveInput,
    LiveRunInput,
    Principal,
    RetryInput,
    SessionConfig,
    SessionState,
    SessionView,
    StartInput,
    TurnInput,
)
from .errors import CoreError
from .observability import (
    RunAction,
    RunFocus,
    aggregate_sessions,
    aggregate_users,
    build_session_detail,
    dashboard,
)
from .telemetry import TraceView


def create_app(settings, service, identity_provider):
    if service is None or identity_provider is None:
        raise ValueError('Service and identity provider are required')
    if settings.mode == 'integrated' and any(getattr(x, 'demo_only', False) for x in
        (service.d.store, service.d.privacy, service.d.source, service.d.knowledge, service.d.grader, identity_provider)):
        raise ValueError('Explicit production adapters required in integrated mode')
    app = FastAPI(title='Interview Practice Core', version='0.1.0')

    async def principal(authorization: str = Header(default='')):
        if not authorization.startswith('Bearer '):
            raise CoreError('UNAUTHORIZED', status=401)
        try:
            return await identity_provider.resolve(authorization[7:])
        except CoreError:
            raise CoreError('UNAUTHORIZED', status=401) from None
        except Exception:
            raise CoreError('UNAUTHORIZED', status=401) from None

    async def idempotency(key: str = Header(alias='Idempotency-Key', min_length=1, max_length=128)):
        if not key.strip():
            raise CoreError('IDEMPOTENCY_KEY_REQUIRED')
        return key

    async def require_admin(user: Principal = Depends(principal)):
        if user.role != 'admin':
            raise CoreError('ADMIN_REQUIRED', status=403)

    @app.exception_handler(CoreError)
    async def core_error(request, exc):
        return JSONResponse(exc.public(), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        return JSONResponse(CoreError('INVALID_REQUEST').public(), status_code=422)

    @app.exception_handler(Exception)
    async def internal_error(request, exc):
        return JSONResponse(CoreError('INTERNAL_ERROR', status=500).public(), status_code=500)

    def response(result):
        return JSONResponse(result.body, status_code=result.http_status)

    @app.get('/health')
    async def health():
        return {'status': 'ok', 'mode': settings.mode, 'model': settings.model_id or None,
                'adapters': 'demo' if getattr(service.d.store, 'demo_only', False) else 'injected'}

    @app.get('/v1/observability/access', status_code=204, response_class=Response,
             dependencies=[Depends(require_admin)])
    async def observability_access():
        return Response(status_code=204, headers={'Cache-Control': 'private, no-store'})

    @app.get('/v1/observability', dependencies=[Depends(require_admin)])
    async def observability(
        response: Response,
        days: Literal['1', '7', '30'] = '7',
        action: RunAction | None = None,
        focus: RunFocus = 'all',
        tool: str | None = Query(default=None, max_length=100),
        model: str | None = Query(default=None, max_length=256),
        reason: str | None = Query(default=None, max_length=64),
        owner_id: str | None = Query(default=None, max_length=128),
        session_id: str | None = Query(default=None, max_length=128),
        page: int = Query(default=1, ge=1),
    ):
        read_runs = getattr(service.d.store, 'read_observability_runs', None)
        if read_runs is None:
            raise CoreError('OBSERVABILITY_UNAVAILABLE', status=503)
        now = time.time()
        window_days = int(days)
        groups, approvals = await asyncio.to_thread(
            read_runs, now - window_days * 86400, action, owner_id=owner_id, session_id=session_id,
        )
        response.headers['Cache-Control'] = 'private, no-store'
        return dashboard(
            groups, len(approvals), now, focus, tool, page, token_budgets=settings.token_budgets,
            approvals=approvals, model=model, reason=reason,
            window_days=window_days,
        )

    @app.get('/v1/observability/users', dependencies=[Depends(require_admin)])
    async def observability_users(
        response: Response,
        days: Literal['1', '7', '30'] = '7',
        search: str = Query(default='', max_length=120),
        sort: Literal['last_active', 'runs', 'tokens', 'errors', 'latency'] = 'last_active',
    ):
        read_hierarchy = getattr(service.d.store, 'read_observability_hierarchy', None)
        if read_hierarchy is None:
            raise CoreError('OBSERVABILITY_UNAVAILABLE', status=503)
        now = time.time()
        sessions, runs_by_session = await asyncio.to_thread(
            read_hierarchy, now - int(days) * 86400,
        )
        users = aggregate_users(
            sessions, runs_by_session, settings.token_budgets,
            search=search, sort=sort,
        )
        response.headers['Cache-Control'] = 'private, no-store'
        return {'updated_at': now, 'total': len(users), 'users': users}

    @app.get('/v1/observability/sessions', dependencies=[Depends(require_admin)])
    async def observability_sessions(
        response: Response,
        days: Literal['1', '7', '30'] = '7',
        owner_id: str | None = Query(default=None, max_length=128),
        status: str = Query(default='', max_length=32),
        search: str = Query(default='', max_length=120),
        sort: Literal['recent', 'tokens', 'errors', 'latency', 'runs'] = 'recent',
    ):
        read_hierarchy = getattr(service.d.store, 'read_observability_hierarchy', None)
        if read_hierarchy is None:
            raise CoreError('OBSERVABILITY_UNAVAILABLE', status=503)
        now = time.time()
        sessions, runs_by_session = await asyncio.to_thread(
            read_hierarchy, now - int(days) * 86400, owner_id=owner_id,
        )
        items = aggregate_sessions(
            sessions, runs_by_session, settings.token_budgets,
            status_filter=status, search=search, sort=sort,
        )
        response.headers['Cache-Control'] = 'private, no-store'
        return {'updated_at': now, 'total': len(items), 'sessions': items}

    @app.get('/v1/observability/sessions/{session_id}/runs', dependencies=[Depends(require_admin)])
    async def observability_session_runs(
        session_id: str,
        response: Response,
    ):
        read_detail = getattr(service.d.store, 'read_observability_session_detail', None)
        if read_detail is None:
            raise CoreError('OBSERVABILITY_UNAVAILABLE', status=503)
        now = time.time()
        detail = await asyncio.to_thread(read_detail, session_id)
        if detail is None:
            raise CoreError('SESSION_NOT_FOUND', status=404)
        session_meta, groups, spans_by_run = detail
        raw_state = session_meta.pop('_state', None)
        context_status = None
        if raw_state is not None:
            state_obj = (
                SessionState.model_validate_json(raw_state)
                if isinstance(raw_state, str)
                else SessionState.model_validate(raw_state)
            )
            context_status = service.build_context_status(
                state_obj, include_admin_logs=True,
            ).model_dump(mode='json')
        response.headers['Cache-Control'] = 'private, no-store'
        result = build_session_detail(
            session_meta, groups, spans_by_run, now,
            token_budgets=settings.token_budgets,
        )
        result['context_status'] = context_status
        return result

    @app.post('/v1/sessions', response_model=SessionView, status_code=201)
    async def create(body: SessionConfig, user=Depends(principal), key=Depends(idempotency)):
        return response(await service.create(user, body, key))

    @app.get('/v1/sessions/{session_id}', response_model=SessionView)
    async def get(session_id: str, user=Depends(principal)):
        return await service.get(user, session_id)

    @app.post('/v1/sessions/{session_id}/turns', response_model=SessionView)
    async def turns(session_id: str, body: TurnInput, user=Depends(principal), key=Depends(idempotency)):
        return response(await service.answer(user, session_id, body, key))

    # Owner only, like GET of the session itself: another account, admins included, gets 404.
    @app.get('/v1/sessions/{session_id}/traces', response_model=TraceView)
    async def traces(
        session_id: str,
        turn_id: Annotated[str, Query(min_length=1, max_length=128)],
        user: Annotated[Principal, Depends(principal)],
        response: Response,
        after: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=500)] = 200,
    ):
        response.headers['Cache-Control'] = 'private, no-store'
        return await service.traces(user, session_id, turn_id, after, limit)

    @app.post('/v1/sessions/{session_id}/start', response_model=SessionView)
    async def start(
        session_id: str, body: StartInput,
        user: Annotated[Principal, Depends(principal)], key: Annotated[str, Depends(idempotency)],
    ):
        return response(await service.start(user, session_id, body, key))

    def register_control(action):
        async def control(session_id: str, body: ControlInput, user=Depends(principal), key=Depends(idempotency)):
            return response(await getattr(service, action)(user, session_id, body, key))
        app.add_api_route('/v1/sessions/{session_id}/' + action, control, methods=['POST'],
                          name=action, response_model=SessionView)

    for action in ('prepare', 'pause', 'resume', 'finish', 'hint', 'redo'):
        register_control(action)

    @app.post('/v1/sessions/{session_id}/live', response_model=SessionView)
    async def live(session_id: str, body: LiveInput, user=Depends(principal), key=Depends(idempotency)):
        return response(await service.live(user, session_id, body, key))

    @app.post('/v1/sessions/{session_id}/live/run', response_model=SessionView)
    async def live_run(session_id: str, body: LiveRunInput, user=Depends(principal), key=Depends(idempotency)):
        return response(await service.live_run(user, session_id, body, key))

    @app.post('/v1/sessions/{session_id}/retry', response_model=SessionView)
    async def retry(session_id: str, body: RetryInput, user=Depends(principal), key=Depends(idempotency)):
        return response(await service.retry(user, session_id, body, key))

    @app.get('/v1/sessions/{session_id}/report')
    async def report(session_id: str, user=Depends(principal)):
        return response(await service.report(user, session_id))

    return app
