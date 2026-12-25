from __future__ import annotations

import asyncio
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any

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


def _misfit(exc: Exception) -> str:
    """Where an output does not fit its schema, without the output itself."""
    if isinstance(exc, ValidationError):
        first = exc.errors(include_url=False, include_context=False, include_input=False)[0]
        return f"{'.'.join(map(str, first['loc']))}:{first['type']}"
    return type(exc).__name__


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


# A provider that asks for a longer pause than this has no quota left for today.
QUOTA_SPENT_S = 600.0
_RETRY_DELAY = re.compile(r"retry[_ ]?delay['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", re.IGNORECASE)


def asked_delay(exc) -> float:
    """Seconds the provider asks to wait: under a minute for a limit per minute, hours for a spent daily quota."""
    match = _RETRY_DELAY.search(str(exc))
    return float(match.group(1)) if match else 0.0


def failure_reason(exc: BaseException) -> str:
    """Why a model call failed, in one word for the monitoring page."""
    while not isinstance(exc, TimeoutError) and not isinstance(_status(exc), int) and exc.__cause__ is not None:
        exc = exc.__cause__  # The provider's own error, inside the one of its library.
    status, message = _status(exc), str(exc).lower()
    if isinstance(exc, TimeoutError) or status in (408, 504):
        return 'timeout'
    if status == 429 or 'quota' in message:
        return 'quota' if asked_delay(exc) > QUOTA_SPENT_S or 'insufficient_quota' in message else 'rate_limit'
    if status == 503 or any(marker in message for marker in ('overloaded', 'high demand', 'capacity')):
        return 'overloaded'
    if status in (401, 403) or 'api key not valid' in message:
        return 'access_denied'
    if isinstance(status, int):
        return 'provider_error' if status >= 500 else 'rejected'
    return 'connection' if isinstance(exc, ConnectionError) else 'unknown'


def token_counts(message) -> tuple[int, int, int]:
    """Input tokens, output tokens, and how many of the input the provider had cached, as it reports them."""
    usage = getattr(message, 'usage_metadata', None) or {}
    cached = (usage.get('input_token_details') or {}).get('cache_read')
    return usage.get('input_tokens') or 0, usage.get('output_tokens') or 0, cached or 0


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

    async def _invoke(self, runnable_for, messages, budget: Budget, *, step: str = 'agent_model'):
        """The model's result and the name of the model; on overload another model is asked instead of waiting.

        ``runnable_for`` maps a provider to the runnable to call (a runnable is also accepted).
        """
        from .telemetry import span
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
        attempts = self.MAX_ATTEMPTS + len(self._fallbacks)
        for attempt in range(attempts):
            try:
                budget.model_request()
            except CoreError:
                if attempt == 0:
                    raise
                # The budget ran out while the provider was failing: that is an outage, not a
                # request that can never succeed, so the caller may try again later.
                raise CoreError('MODEL_UNAVAILABLE', status=503, retryable=True) from None
            try:
                # One span per attempt: a retry or fallback is its own start and end.
                async with span('model_call', step, model=model_name, attempt=attempt + 1) as call:
                    try:
                        if model_name not in runnables:
                            runnables[model_name] = runnable_for(provider)
                        async with asyncio.timeout(min(self.request_timeout, budget.request_timeout, budget.remaining)):
                            result = await runnables[model_name].ainvoke(messages, config={'callbacks': []})
                    except Exception as exc:
                        call.details['reason'] = failure_reason(exc)
                        raise
                    call.input_tokens, call.output_tokens, call.details['cached_tokens'] = token_counts(
                        result.get('raw') if isinstance(result, dict) else result)
                mark_answered(model_name)
                return result, model_name
            except Exception as exc:
                retryable = is_transient_error(exc)
                if not retryable or attempt == attempts - 1:
                    raise CoreError('MODEL_UNAVAILABLE', status=503, retryable=retryable) from None
                # With other models to try, a request that hangs until we or the provider end it is treated
                # like an overload: switch instead of waiting on the same model again.
                if is_overload_error(exc) or (failure_reason(exc) == 'timeout' and self._fallbacks):
                    mark_overloaded(model_name, exc)
                    if len(chain) == 1:
                        chain = list(self._provider_chain())
                    now = time.monotonic()
                    busy[model_name] = now + asked_delay(exc)
                    backoff = 0.0  # Another model has its own capacity: retry there right away.
                    if len(busy) == len(chain):
                        # Every model is busy: back off long enough for a demand spike to pass, but only a part of
                        # the time there is, and until the first of them may be asked again.
                        backoff = max(min(2.0 * (2 ** min(attempt, 3)), 15.0, budget.timeout / 6), min(busy.values()) - now)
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
            result, model = await self._invoke(runnable, history, budget, step=schema.__name__)
            parsing_error = result.get('parsing_error')
            try:
                if parsing_error or result.get('parsed') is None:
                    raise ValueError(str(parsing_error or 'no structured output returned'))
                return schema.model_validate(result['parsed'])
            except (ValueError, TypeError) as exc:
                # Tell the model what was wrong; a generic retry tends to repeat the same mistake.
                reason = ' '.join(str(exc).split())[:600]
                record_event('error', 'invalid_output', error='INVALID_OUTPUT', model=model, schema=schema.__name__,
                             problem=_misfit(parsing_error or exc) if parsing_error or result.get('parsed') else 'empty')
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

        return (await self._invoke(runnable, list(messages), budget))[0]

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
