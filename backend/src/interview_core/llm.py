from __future__ import annotations

import asyncio
import os
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from pydantic import ValidationError

from .errors import CoreError


@dataclass
class Budget:
    max_requests: int = 12
    max_tools: int = 4
    max_corrections: int = 6
    timeout: float = 60
    # Give up on one hanging model call after this long, sooner than the client's own limit.
    request_timeout: float = float('inf')
    requests: int = 0
    tools: int = 0
    corrections: int = 0
    started: float = field(default_factory=time.monotonic)

    @property
    def remaining(self) -> float:
        value = self.timeout - (time.monotonic() - self.started)
        if value <= 0:
            raise CoreError('DEADLINE_EXCEEDED', status=503, retryable=True)
        return value

    def model_request(self) -> None:
        _ = self.remaining  # Raises DEADLINE_EXCEEDED when time is up.
        if self.requests >= self.max_requests:
            raise CoreError('MODEL_BUDGET_EXCEEDED')
        self.requests += 1

    def ensure_tools(self, count: int) -> None:
        _ = self.remaining  # Raises DEADLINE_EXCEEDED when time is up.
        if self.tools + count > self.max_tools:
            raise CoreError('TOOL_BUDGET_EXCEEDED')

    def tool_execution(self) -> None:
        self.ensure_tools(1)
        self.tools += 1

    def correction(self) -> None:
        if self.corrections >= self.max_corrections:
            raise CoreError('INVALID_MODEL_OUTPUT')
        self.corrections += 1


def _estimated_tokens(messages) -> int:
    """For a provider that does not count them."""
    return sum(len(str(getattr(m, 'content', ''))) for m in messages) // 4


async def external(awaitable, budget: Budget):
    try:
        async with asyncio.timeout(budget.remaining):
            return await awaitable
    except TimeoutError as exc:
        # Keep the cause so traces can report a timeout rather than a generic failure.
        raise CoreError('DEPENDENCY_UNAVAILABLE', status=503, retryable=True) from exc
    except ConnectionError:
        raise CoreError('DEPENDENCY_UNAVAILABLE', status=503, retryable=True) from None


# Provider errors that mean "this model is busy right now", not "the request is wrong".
OVERLOAD_MARKERS = ('429', '503', 'unavailable', 'overloaded', 'high demand', 'resource_exhausted',
                    'resource exhausted', 'too many requests', 'rate limit', 'ratelimit', 'quota', 'capacity')
TRANSIENT_MARKERS = OVERLOAD_MARKERS + ('500', '502', '504', 'timeout', 'timed out', 'deadline',
                                        'connection', 'internal error', 'busy', 'try again')


def _status(exc):
    return getattr(exc, 'status_code', None) or getattr(exc, 'code', None)


def is_overload_error(exc) -> bool:
    text = str(exc).lower()
    return _status(exc) in (429, 503) or any(marker in text for marker in OVERLOAD_MARKERS)


def is_transient_error(exc) -> bool:
    text = str(exc).lower()
    return (isinstance(exc, (TimeoutError, ConnectionError)) or _status(exc) in (429, 500, 502, 503, 504)
            or any(marker in text for marker in TRANSIENT_MARKERS)
            # OpenRouter-style gateways report transient upstream problems as 4xx provider errors.
            or 'openrouter' in text or 'provider' in text)


def _model_failure_reason(exc, http_status: int | None) -> str:
    if isinstance(exc, TimeoutError) or http_status in (408, 504):
        return 'timeout'
    message = str(exc).lower()
    if 'quota' in message:
        return 'quota'
    if any(marker in message for marker in ('overloaded', 'high demand', 'capacity')):
        return 'overloaded'
    if http_status == 429:
        return 'rate_limit'
    if http_status == 503:
        return 'unavailable'
    if http_status in (401, 403):
        return 'access_denied'
    if http_status == 404:
        return 'not_found'
    if http_status is not None:
        return 'provider_error' if http_status >= 500 else 'request_rejected'
    if isinstance(exc, ConnectionError):
        return 'connection'
    return 'unknown'


# Provider bodies can contain prompts and credentials. Only recognized diagnostics reach the dashboard.
_PROVIDER_CODES = frozenset({
    'ABORTED', 'DEADLINE_EXCEEDED', 'FAILED_PRECONDITION', 'INTERNAL', 'INVALID_ARGUMENT',
    'NOT_FOUND', 'PERMISSION_DENIED', 'RESOURCE_EXHAUSTED', 'UNAUTHENTICATED', 'UNAVAILABLE',
    'content_policy_violation', 'context_length_exceeded', 'insufficient_quota', 'invalid_api_key',
    'model_not_found', 'rate_limit_exceeded', 'server_error',
})
_PROVIDER_HINTS = (
    ('high demand', ('high demand',)),
    ('context length exceeded', ('context_length_exceeded', 'maximum context length')),
    ('insufficient quota', ('insufficient_quota', 'exceeded your current quota')),
    ('invalid API key', ('invalid_api_key', 'api key not valid')),
    ('model overloaded', ('overloaded',)),
)
_REQUEST_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}')
_GENERATION_ID = re.compile(r'gen-[A-Za-z0-9_-]{1,120}')
_MODEL_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:/-]{0,255}')


def usage_count(value) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _identifier(value, pattern=_REQUEST_ID) -> str | None:
    return value if isinstance(value, str) and pattern.fullmatch(value) else None


def _response_accounting(raw, provider: str | None) -> dict:
    usage = getattr(raw, 'usage_metadata', None)
    usage = usage if isinstance(usage, Mapping) else {}
    metadata = getattr(raw, 'response_metadata', None)
    metadata = metadata if isinstance(metadata, Mapping) else {}
    headers = metadata.get('headers')
    headers = headers if isinstance(headers, Mapping) else {}
    original_usage = metadata.get('token_usage')
    cached_tokens: int | None = None
    reasoning_tokens: int | None = None
    if isinstance(original_usage, Mapping):
        input_tokens = usage_count(original_usage.get('prompt_tokens'))
        output_tokens = usage_count(original_usage.get('completion_tokens'))
        prompt_details = original_usage.get('prompt_tokens_details')
        completion_details = original_usage.get('completion_tokens_details')
        if isinstance(prompt_details, Mapping):
            cached_tokens = usage_count(prompt_details.get('cached_tokens'))
        if cached_tokens is None:
            input_details = usage.get('input_token_details')
            if isinstance(input_details, Mapping):
                cached_tokens = usage_count(input_details.get('cache_read'))
                if cached_tokens is None:
                    cached_tokens = usage_count(input_details.get('cached_tokens'))
        if isinstance(completion_details, Mapping):
            reasoning_tokens = usage_count(completion_details.get('reasoning_tokens'))
    else:
        input_tokens = usage_count(usage.get('input_tokens'))
        output_tokens = usage_count(usage.get('output_tokens'))
        input_details = usage.get('input_token_details')
        output_details = usage.get('output_token_details')
        if isinstance(input_details, Mapping):
            cached_tokens = usage_count(input_details.get('cache_read'))
            if cached_tokens is None:
                cached_tokens = usage_count(input_details.get('cached_tokens'))
        if cached_tokens is None:
            meta_usage = metadata.get('usage_metadata')
            if isinstance(meta_usage, Mapping):
                cached_tokens = usage_count(meta_usage.get('cached_content_token_count'))
        if isinstance(output_details, Mapping):
            reasoning_tokens = usage_count(output_details.get('reasoning'))
        # Gemini's SDK fills omitted fields with zero. Its nonzero total can verify a zero component.
        if provider == 'Gemini API':
            total_tokens = usage_count(usage.get('total_tokens'))
            in_plus_out = (input_tokens or 0) + (output_tokens or 0)
            in_plus_out_reasoning = in_plus_out + (reasoning_tokens or 0)
            if not total_tokens or total_tokens not in (in_plus_out, in_plus_out_reasoning):
                input_tokens = input_tokens or None
                output_tokens = output_tokens or None
    return {
        'reported_input_tokens': input_tokens,
        'reported_output_tokens': output_tokens,
        'reported_reasoning_tokens': reasoning_tokens,
        'reported_cached_tokens': cached_tokens,
        'request_id': _identifier(headers.get('x-request-id') or headers.get('x-goog-request-id')),
        'generation_id': (_identifier(getattr(raw, 'id', None), _GENERATION_ID)
                          or _identifier(metadata.get('id'), _GENERATION_ID)),
        'provider_model': _identifier(metadata.get('model_name') or metadata.get('model'), _MODEL_ID),
    }


def _provider_diagnostics(exc: BaseException) -> dict:
    chain = [exc]
    while chain[-1].__cause__ is not None and chain[-1].__cause__ not in chain:
        chain.append(chain[-1].__cause__)
    provider_error = next((error for error in chain if isinstance(_status(error), int)), chain[-1])
    status = _status(provider_error)
    http_status = int(status) if isinstance(status, int) and 400 <= status <= 599 else None
    payload = getattr(provider_error, 'body', None)
    payload = payload if isinstance(payload, Mapping) else {}
    body = payload.get('error', payload)
    usage = payload.get('usage')
    usage = usage if isinstance(usage, Mapping) else {}
    code = getattr(provider_error, 'code', None)
    if not isinstance(code, str):
        code = getattr(provider_error, 'status', None)
    if not isinstance(code, str) and isinstance(body, Mapping):
        code = body.get('code')
    headers = getattr(getattr(provider_error, 'response', None), 'headers', None) or {}
    request_id = (getattr(provider_error, 'request_id', None) or headers.get('x-request-id')
                  or headers.get('x-goog-request-id'))
    message = str(provider_error).lower()
    return {
        'http_status': http_status,
        'provider_code': code if isinstance(code, str) and code in _PROVIDER_CODES else None,
        'provider_hint': next((hint for hint, markers in _PROVIDER_HINTS if any(m in message for m in markers)), None),
        'request_id': _identifier(request_id),
        'generation_id': (_identifier(payload.get('id'), _GENERATION_ID)
                          or _identifier(payload.get('generation_id'), _GENERATION_ID)),
        'reported_input_tokens': usage_count(usage.get('prompt_tokens')),
        'reported_output_tokens': usage_count(usage.get('completion_tokens')),
        'reason': ('cancelled' if isinstance(exc, asyncio.CancelledError)
                   else _model_failure_reason(provider_error, http_status)),
        'exception_type': type(provider_error).__name__,
    }


def _provider_name(settings: Any, injected: bool) -> str | None:
    base_url = getattr(settings, 'base_url', '')
    if not base_url:
        return None if injected else 'Gemini API'
    endpoint = urlsplit(base_url)
    if endpoint.hostname == 'openrouter.ai' and endpoint.scheme == 'https':
        return 'OpenRouter'
    if endpoint.hostname == 'api.openai.com':
        return 'OpenAI'
    return 'API tương thích OpenAI'


def fallback_model_ids(model_id: str, settings: Any = None) -> list[str]:
    """Models to switch to when ``model_id`` is overloaded: ``LLM_MODEL``, for an agent that has a model of
    its own, and then ``LLM_FALLBACK_MODELS`` (comma-separated)."""
    raw = getattr(settings, 'fallback_models', None) if settings else None
    if raw is None:
        raw = f"{os.getenv('LLM_MODEL', '')},{os.getenv('LLM_FALLBACK_MODELS', '')}"
    names = raw if isinstance(raw, (list, tuple)) else str(raw).split(',')
    return [name for name in dict.fromkeys(n.strip() for n in names) if name and name != model_id]


def _request_timeout(settings: Any) -> float:
    return float(getattr(settings, 'request_timeout', None) or 30)


def _thinking_level(settings: Any, model_id: str) -> str | None:
    """Reasoning effort for Gemini 3 models (env ``LLM_THINKING_LEVEL``); long default thinking makes
    grader calls several times slower. Lite models are left at their default."""
    level = (getattr(settings, 'thinking_level', None) if settings else None) or os.getenv('LLM_THINKING_LEVEL', '')
    level = level.strip().lower()
    if not level or not model_id.startswith('gemini-3') or 'lite' in model_id:
        return None
    return level


# Overloaded models are avoided for a while by every client in this process, so each call does
# not first wait for the same 503 before switching. Under "high demand" Gemini holds a request for
# about 20 s before answering 503, and the spike lasts minutes, so each further overload in a row
# doubles the pause (up to MAX_OVERLOAD_COOLDOWN_S).
OVERLOAD_COOLDOWN_S = 120.0
MAX_OVERLOAD_COOLDOWN_S = 30 * 60.0
_cooldown_until: dict[str, float] = {}
_overload_strikes: dict[str, int] = {}
# When the primary model is cooling down, calls start on the model that answered most recently.
_last_success: dict[str, float] = {}


# A provider that asks for a longer pause than this has no quota left for today.
QUOTA_SPENT_S = 600.0
_RETRY_DELAY = re.compile(r"retry[_ ]?delay['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", re.IGNORECASE)


def asked_delay(exc) -> float:
    """Seconds the provider asks to wait: under a minute for a limit per minute, hours for a spent daily quota."""
    match = _RETRY_DELAY.search(str(exc))
    return float(match.group(1)) if match else 0.0


def overload_cooldown(exc, strikes: int = 1) -> float:
    """How long to avoid a model: as long as the provider asks, and at least a pause that doubles with
    each overload in a row."""
    pause = min(OVERLOAD_COOLDOWN_S * 2 ** (max(1, strikes) - 1), MAX_OVERLOAD_COOLDOWN_S)
    return min(max(pause, asked_delay(exc)), 24 * 3600)


def mark_overloaded(model_id: str, exc) -> None:
    strikes = _overload_strikes.get(model_id, 0) + 1
    _overload_strikes[model_id] = strikes
    _cooldown_until[model_id] = time.monotonic() + overload_cooldown(exc, strikes)


def mark_answered(model_id: str) -> None:
    _overload_strikes.pop(model_id, None)
    _last_success[model_id] = time.monotonic()


def _cooling(model_id: str) -> bool:
    return _cooldown_until.get(model_id, 0.0) > time.monotonic()


def build_provider(settings: Any, model_id: str):
    temperature = getattr(settings, 'temperature', None)
    if getattr(settings, 'base_url', ''):
        from langchain_openai import ChatOpenAI

        extra = {'temperature': temperature} if temperature is not None else {}
        return ChatOpenAI(
            model=model_id,
            api_key=settings.api_key,
            base_url=settings.base_url,
            use_responses_api=False,
            max_retries=0,
            include_response_headers=True,
            timeout=_request_timeout(settings),
            max_tokens=settings.output_reserve,
            **extra,
        )
    api_key = (getattr(settings, "api_key", None) if settings else None) or os.getenv("LLM_API_KEY") or ""
    if not api_key:
        raise CoreError('GEMINI_CONFIG_REQUIRED')
    from langchain_google_genai import ChatGoogleGenerativeAI

    extra = {}
    if temperature is not None:
        extra['temperature'] = temperature
    thinking = _thinking_level(settings, model_id)
    if thinking:
        extra['thinking_level'] = thinking
    return ChatGoogleGenerativeAI(
        model=model_id,
        api_key=api_key,
        vertexai=False,
        max_retries=0,
        timeout=_request_timeout(settings),
        max_output_tokens=getattr(settings, "output_reserve", 2000) if settings else 2000,
        **extra,
    )


class LLMClient:
    MAX_ATTEMPTS = 4

    def __init__(self, settings: Any = None, *, provider: Any = None, retry_delay: float = 0.25,
                 fallback_providers: list[Any] | None = None):
        self.provider_name = _provider_name(settings, provider is not None)
        model_id = ((getattr(settings, "model_id", None) if settings else None)
                    or os.getenv("LLM_MODEL") or "gemini-2.5-flash")
        if provider is None:
            provider = build_provider(settings, model_id)
            fallback_ids = fallback_model_ids(model_id, settings)
        else:
            fallback_ids = []
        self.provider = provider
        self.model_id = model_id
        # Built lazily: a fallback is only needed when the primary model is overloaded.
        self._fallbacks: list[tuple[str, Any]] = (
            [(f'fallback-{i}', p) for i, p in enumerate(fallback_providers)] if fallback_providers is not None
            else [(name, None) for name in fallback_ids])
        self._settings = settings
        self.request_timeout = _request_timeout(settings)
        self.retry_delay = retry_delay
        self.usage = {'input_tokens': 0, 'output_tokens': 0}

    def _provider_chain(self):
        yield self.model_id, self.provider
        for index, (name, provider) in enumerate(self._fallbacks):
            if provider is None:
                try:
                    provider = build_provider(self._settings, name)
                except Exception:
                    continue
                self._fallbacks[index] = (name, provider)
            yield name, provider

    async def _invoke(self, runnable_for, messages, budget: Budget, *, step: str | None = None,
                      invocation_id: str | None = None):
        """Call the model; on overload switch to the next fallback model instead of waiting it out.

        ``runnable_for`` maps a provider to the runnable to call (a runnable is also accepted).
        """
        from .telemetry import record_event, span
        if hasattr(runnable_for, 'ainvoke'):
            fixed = runnable_for
            runnable_for = lambda _provider: fixed
        chain = [(self.model_id, self.provider)]
        if _cooling(self.model_id) and self._fallbacks:
            # Start on a model that is not known to be overloaded right now, preferring the one
            # that answered most recently; models still cooling down go last.
            chain = sorted(self._provider_chain(),
                           key=lambda item: (_cooling(item[0]), -_last_success.get(item[0], 0.0)))
        model_name, provider = chain[0]
        runnables = {}
        busy: dict[str, float] = {}  # Models that refused this call, and until when they asked to be left alone.
        invocation_id = invocation_id or uuid4().hex
        attempts = self.MAX_ATTEMPTS + len(self._fallbacks)
        for attempt in range(attempts):
            started = time.monotonic()
            calling_provider = False
            details = {
                'invocation_id': invocation_id, 'attempt': attempt + 1,
                'model': model_name, 'provider': self.provider_name, 'step': step,
                'started_at': time.time(),
            }
            try:
                budget.model_request()
            except CoreError:
                if attempt == 0:
                    raise
                # The budget ran out while the provider was failing: that is an outage, not a
                # request that can never succeed, so the caller may try again later.
                raise CoreError('MODEL_UNAVAILABLE', status=503, retryable=True) from None
            try:
                runnable = runnables.get(model_name)
                if runnable is None:
                    runnable = runnables[model_name] = runnable_for(provider)
                # One turn-trace span per attempt: a retry or fallback is its own start/end pair.
                async with span('model_call', step or 'agent_model', details={'attempt': attempt + 1}) as handle:
                    async with asyncio.timeout(min(self.request_timeout, budget.request_timeout, budget.remaining)):
                        calling_provider = True
                        result = await runnable.ainvoke(messages, config={'callbacks': []})
                    usage = getattr(result.get('raw') if isinstance(result, dict) else result,
                                    'usage_metadata', None)
                    if isinstance(usage, Mapping):
                        handle.tokens(usage_count(usage.get('input_tokens')) or 0,
                                      usage_count(usage.get('output_tokens')) or 0)
                raw = result.get('raw') if isinstance(result, dict) else result
                accounting = _response_accounting(raw, self.provider_name)
                in_tok = accounting['reported_input_tokens']
                out_tok = accounting['reported_output_tokens']
                estimated_usage = in_tok is None or out_tok is None
                if in_tok is None:
                    in_tok = _estimated_tokens(messages)
                if out_tok is None:
                    parsed = result.get('parsed') if isinstance(result, dict) else result
                    out_tok = max(1, len(str(parsed)) // 4)
                mark_answered(model_name)
                self.usage['input_tokens'] += in_tok
                self.usage['output_tokens'] += out_tok
                await record_event(
                    kind="model_call",
                    name="llm_invoke",
                    duration_ms=(time.monotonic() - started) * 1000,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    status="ok",
                    details={**details, **accounting, 'estimated_usage': estimated_usage, 'attempted': True},
                )
                return result
            except (Exception, asyncio.CancelledError) as exc:
                cancelled = isinstance(exc, asyncio.CancelledError)
                if cancelled and not calling_provider:
                    raise
                retryable = not cancelled and is_transient_error(exc)
                diagnostics = _provider_diagnostics(exc)
                if not calling_provider:
                    diagnostics.update(reason='setup', reported_input_tokens=0, reported_output_tokens=0)
                await record_event(
                    kind="error",
                    name="model_call_error",
                    duration_ms=(time.monotonic() - started) * 1000,
                    status="error",
                    error=str(exc),
                    details={**details, **diagnostics, 'retryable': retryable,
                             'attempted': calling_provider},
                )
                if cancelled:
                    raise
                if not retryable or attempt == attempts - 1:
                    raise CoreError('MODEL_UNAVAILABLE', status=503, retryable=retryable) from None
                # With other models to try, a request that hangs until its timeout is treated like an
                # overload: switch instead of waiting on the same model again.
                if is_overload_error(exc) or (isinstance(exc, TimeoutError) and self._fallbacks):
                    mark_overloaded(model_name, exc)
                    if len(chain) == 1:
                        chain = list(self._provider_chain())
                    now = time.monotonic()
                    busy[model_name] = now + asked_delay(exc)
                    backoff = 0.0  # Another model has its own capacity: retry there right away.
                    if len(busy) == len(chain):
                        # Every model is busy: back off long enough for a demand spike to pass, and until the
                        # first of them may be asked again.
                        backoff = max(min(2.0 * (2 ** min(attempt, 3)), 15.0), min(busy.values()) - now)
                        busy = {name: until for name, until in busy.items() if until > now + backoff}
                    model_name, provider = next(item for item in chain if item[0] not in busy)
                else:
                    backoff = self.retry_delay * (2 ** attempt)
                if backoff >= budget.remaining - 1:
                    # Do not let anybody wait for a call that can no longer be made.
                    raise CoreError('MODEL_UNAVAILABLE', status=503, retryable=True, detail=(
                        {'available_at': time.time() + backoff} if backoff > QUOTA_SPENT_S else None)) from None
                await asyncio.sleep(backoff)

    async def structured(self, messages, schema, budget: Budget):
        from langchain_core.messages import HumanMessage
        def runnable(provider):
            return provider.with_structured_output(schema=schema, method='json_schema', include_raw=True)

        from .telemetry import record_event
        history = list(messages)
        for correction in range(3):
            invocation_id = uuid4().hex
            result = await self._invoke(runnable, history, budget, step=schema.__name__,
                                        invocation_id=invocation_id)
            parsing_error = result.get('parsing_error')
            try:
                if parsing_error or result.get('parsed') is None:
                    raise ValueError(str(parsing_error or 'no structured output returned'))
                parsed = schema.model_validate(result['parsed'])
                if correction:
                    await record_event('step', 'structured_output_recovered')
                return parsed
            except (ValueError, TypeError) as exc:
                # Tell the model what was wrong; a generic retry tends to repeat the same mistake.
                reason = ' '.join(str(exc).split())[:600]
                validation_error = parsing_error or exc
                error_type = type(validation_error).__name__
                if isinstance(validation_error, ValidationError):
                    codes = dict.fromkeys(item['type'] for item in validation_error.errors(
                        include_url=False, include_context=False, include_input=False,
                    ))
                    error_type = ', '.join(list(codes)[:3])
                elif not parsing_error and result.get('parsed') is None:
                    error_type = 'EmptyOutput'
                await record_event(kind='error', name='structured_output_invalid', status='error',
                                   error=reason, details={
                                       'schema': schema.__name__, 'attempt': correction + 1,
                                       'invocation_id': invocation_id, 'validation_error': error_type,
                                   })
                if correction == 2:
                    # The model, not the client request, produced the invalid data.
                    raise CoreError('INVALID_MODEL_OUTPUT', status=502, retryable=True) from None
                budget.correction()
                history.append(HumanMessage(content=(
                    f'The previous output was invalid for schema {schema.__name__}: {reason} '
                    'Return the complete required schema again with every required field filled.')))

    async def invoke_tools(self, messages, tools, budget: Budget):
        """Invoke the model with bound tools through the standard retry/fallback/budget path."""
        def runnable(provider):
            return provider.bind_tools(tools)

        return await self._invoke(runnable, list(messages), budget)

    async def count_tokens(self, messages) -> int:
        try:
            if hasattr(self.provider, "get_num_tokens_from_messages"):
                async with asyncio.timeout(10):
                    return await asyncio.to_thread(self.provider.get_num_tokens_from_messages, messages)
            return _estimated_tokens(messages)
        except asyncio.CancelledError:
            raise
        except Exception:
            return _estimated_tokens(messages)


# Alias for backward-compatible naming
GeminiClient = LLMClient
