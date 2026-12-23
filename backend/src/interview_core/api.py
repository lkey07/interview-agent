from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, Path, Query, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .contracts import (
    ControlInput,
    LiveInput,
    LiveRunInput,
    Principal,
    RetryInput,
    SessionConfig,
    SessionView,
    StartInput,
    TurnInput,
)
from .errors import CoreError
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

    async def runs(response: Response):
        if service.d.runs is None:
            raise CoreError('OBSERVABILITY_UNAVAILABLE', status=503)
        response.headers['Cache-Control'] = 'private, no-store'
        return service.d.runs

    # The days of the page are those of the viewer: ``offset`` is their clock in minutes ahead of UTC.
    Days = Literal['1', '7', '30']
    Offset = Annotated[int, Query(ge=-14 * 60, le=14 * 60)]

    @app.get('/v1/observability', dependencies=[Depends(require_admin)])
    async def observability(store=Depends(runs), days: Days = '7', offset: Offset = 0):
        return await store.overview(int(days), offset)

    @app.get('/v1/observability/runs', dependencies=[Depends(require_admin)])
    async def observability_runs(
        store=Depends(runs), days: Days = '7', offset: Offset = 0,
        show: Literal['all', 'problems', 'blocked'] = 'all',
        action: str | None = Query(default=None, max_length=32),
        session: str | None = Query(default=None, max_length=128),
        page: int = Query(default=1, ge=1, le=100_000),
    ):
        return await store.page(int(days), offset, show=show, action=action, session_id=session, page=page)

    @app.get('/v1/observability/runs/{run_id}', dependencies=[Depends(require_admin)])
    async def observability_run(run_id: Annotated[int, Path(ge=1, le=2**63 - 1)], store=Depends(runs)):
        run = await store.get(run_id)
        if run is None:
            raise CoreError('RUN_NOT_FOUND', status=404)
        return run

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
