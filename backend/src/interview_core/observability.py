"""Measurements for the interview operations shown on the dashboard."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from math import ceil
from typing import Literal

from pydantic import Field

from .config import DEFAULT_TOKEN_BUDGETS
from .contracts import Contract
from .telemetry import TraceEvent

RunAction = Literal['prepare', 'answer', 'live', 'finish', 'coding_review']
RunFocus = Literal[
    'all', 'error', 'pending', 'success_with_issues', 'model_errors', 'tokens',
    'over_budget', 'incomplete_tokens', 'no_model', 'latency', 'blocked', 'tool_errors',
]
RunStatus = Literal['success', 'error', 'pending', 'blocked']
RUN_ACTIONS = frozenset(DEFAULT_TOKEN_BUDGETS)
RUNS_PER_PAGE = 20


class ToolUsage(Contract):
    name: str
    calls: int
    errors: int
    error_codes: dict[str, int] = Field(default_factory=dict)


class ModelCallFailure(Contract):
    model: str
    attempt: int
    reason: str
    http_status: int | None = None
    retryable: bool
    exception_type: str | None = None
    step: str | None = None
    provider: str | None = None
    provider_code: str | None = None
    provider_hint: str | None = None
    request_id: str | None = None
    occurred_at: str | None = None
    duration_ms: float | None = None
    response_model: str | None = None
    response_provider: str | None = None
    response_attempt: int | None = None


class ModelCallRecord(Contract):
    invocation_id: str
    attempt: int
    started_at: float
    duration_ms: float
    model: str
    provider_model: str | None = None
    provider: str | None = None
    step: str | None = None
    status: Literal['ok', 'error']
    attempted: bool
    reason: str | None = None
    validation_error: str | None = None
    request_id: str | None = None
    generation_id: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    reasoning_tokens: int | None = None
    cached_tokens: int | None = None
    estimated_input: bool = False
    estimated_output: bool = False
    reconciliation: Literal['pending', 'confirmed', 'unavailable'] | None = None

    @property
    def has_usage(self) -> bool:
        return self.input_tokens is not None and self.output_tokens is not None

    @property
    def confirmed(self) -> bool:
        return self.attempted and self.has_usage and not (self.estimated_input or self.estimated_output)


class GuardDetail(Contract):
    blocked: bool | None = None
    session_id: str | None = None
    user_id: str | None = None
    detected_at: str | None = None
    blocked_text: str | None = None
    malicious_score: float | None = None
    threshold: float | None = None
    reason: str | None = None
    question_id: str | None = None
    model_id: str | None = None


class RunAttempt(Contract):
    run_id: str
    action: RunAction
    started_at: float
    ended_at: float
    status: RunStatus
    error_code: str | None = None
    guard_flag: str | None = None
    guard_detail: GuardDetail | None = None
    input_tokens: int
    output_tokens: int
    model_calls: int
    model_call_errors: int | None = None
    model_call_failures: list[ModelCallFailure] = Field(default_factory=list)
    model_call_records: list[ModelCallRecord] | None = None
    output_recovered: bool = False
    estimated_model_calls: int | None = None
    token_budget: int | None = None
    tools: list[ToolUsage]
    tool_durations_ms: dict[str, list[float]] = Field(default_factory=dict)
    coding_review_meta: dict[str, str] | None = None


@dataclass
class RunMeasurement:
    run_id: str
    action: RunAction
    started_at: float
    token_budget: int | None = None
    status: RunStatus = 'error'
    error_code: str | None = 'INTERNAL_ERROR'

    def summarize(self, events: list[TraceEvent], ended_at: float) -> RunAttempt:
        models = [event for event in events if event.kind == 'model_call']
        failures = [
            event for event in events
            if event.kind == 'error' and event.name == 'model_call_error' and event.status == 'error'
        ]
        responses = {
            event.details['invocation_id']: event.details for event in models
            if event.status == 'ok' and 'invocation_id' in event.details
        }
        model_events = models + failures
        validation_errors = {
            event.details.get('invocation_id'): event.details.get('validation_error')
            for event in events if event.name == 'structured_output_invalid'
        }
        guard_event = next(
            (
                event
                for event in reversed(events)
                if event.name == 'guard' and (
                    (event.details.get('blocked') and event.details.get('flag'))
                    or event.details.get('malicious_score') is not None
                )
            ),
            None,
        )
        is_blocked = bool(guard_event.details.get('blocked')) if guard_event is not None else False
        guard_flag = (
            str(guard_event.details.get('flag'))
            if guard_event is not None and is_blocked and guard_event.details.get('flag')
            else None
        )
        guard_detail = None
        if guard_event is not None:
            gd = guard_event.details
            raw_score = gd.get('malicious_score')
            raw_threshold = gd.get('threshold')
            guard_detail = GuardDetail(
                blocked=is_blocked,
                session_id=gd.get('session_id') or guard_event.session_id,
                user_id=gd.get('user_id') or guard_event.user_id,
                detected_at=gd.get('detected_at') or guard_event.timestamp,
                blocked_text=gd.get('blocked_text') if 'blocked_text' in gd else gd.get('answer'),
                malicious_score=float(raw_score) if raw_score is not None else None,
                threshold=float(raw_threshold) if raw_threshold is not None else None,
                reason=str(gd.get('reason') or guard_flag) if (gd.get('reason') or guard_flag) else None,
                question_id=gd.get('question_id'),
                model_id=gd.get('model_id'),
            )
        call_records = []
        for event in model_events:
            data = event.details
            if 'attempted' not in data:
                continue
            attempted = data['attempted']
            input_tokens = data.get('reported_input_tokens')
            output_tokens = data.get('reported_output_tokens')
            reasoning_tokens = data.get('reported_reasoning_tokens')
            cached_tokens = data.get('reported_cached_tokens')
            estimated_input = event.status == 'ok' and input_tokens is None
            estimated_output = event.status == 'ok' and output_tokens is None
            call_records.append(ModelCallRecord(
                invocation_id=data['invocation_id'], attempt=data['attempt'], started_at=data['started_at'],
                duration_ms=event.duration_ms, model=data['model'], provider=data.get('provider'),
                provider_model=data.get('provider_model'),
                step=data.get('step'), status=event.status, attempted=attempted, reason=data.get('reason'),
                validation_error=validation_errors.get(data['invocation_id']),
                request_id=data.get('request_id'), generation_id=data.get('generation_id'),
                input_tokens=event.input_tokens if estimated_input else input_tokens,
                output_tokens=event.output_tokens if estimated_output else output_tokens,
                reasoning_tokens=reasoning_tokens,
                cached_tokens=cached_tokens,
                estimated_input=estimated_input, estimated_output=estimated_output,
                reconciliation=(
                    'pending' if attempted and data.get('provider') == 'OpenRouter' and data.get('generation_id')
                    and (input_tokens is None or output_tokens is None) else None
                ),
            ))
        call_records.sort(key=lambda call: (call.started_at, call.attempt))
        model_failures = []
        for event in failures:
            if 'reason' not in event.details:
                continue
            response = responses.get(event.details.get('invocation_id'), {})
            details = {key: event.details[key] for key in ModelCallFailure.model_fields if key in event.details}
            model_failures.append(ModelCallFailure.model_validate({
                **details, 'occurred_at': event.timestamp, 'duration_ms': event.duration_ms,
                'response_model': response.get('model'), 'response_provider': response.get('provider'),
                'response_attempt': response.get('attempt'),
            }))
        tool_events = [event for event in events if event.kind == 'tool_call']
        tools = count_tools(
            ToolUsage(
                name=event.name, calls=1, errors=int(event.status == 'error'),
                error_codes={event.error: 1} if event.status == 'error' and event.error else {},
            )
            for event in tool_events
        )
        tool_durations: dict[str, list[float]] = defaultdict(list)
        for event in tool_events:
            if event.duration_ms >= 0:
                tool_durations[event.name].append(round(float(event.duration_ms), 1))
        coding_review_meta = next(
            (
                {str(k): str(v) for k, v in event.details.items() if v is not None}
                for event in reversed(events)
                if event.name in ('coding_question_generated', 'coding_explanation_assessed')
            ),
            None,
        )
        return RunAttempt(
            run_id=self.run_id, action=self.action, started_at=self.started_at,
            ended_at=max(self.started_at, ended_at), status=self.status, error_code=self.error_code,
            guard_flag=guard_flag,
            guard_detail=guard_detail,
            input_tokens=sum(event.input_tokens for event in models),
            output_tokens=sum(event.output_tokens for event in models),
            model_calls=len(models),
            model_call_errors=len(failures),
            model_call_failures=model_failures,
            model_call_records=call_records if len(call_records) == len(model_events) else None,
            output_recovered=any(event.name == 'structured_output_recovered' for event in events),
            estimated_model_calls=(
                sum(event.details['estimated_usage'] for event in models)
                if all('estimated_usage' in event.details for event in models) else None
            ),
            token_budget=self.token_budget, tools=tools,
            tool_durations_ms=dict(tool_durations),
            coding_review_meta=coding_review_meta,
        )


def count_tools(usages: Iterable[ToolUsage]) -> list[ToolUsage]:
    calls, errors = Counter(), Counter()
    codes: dict[str, Counter] = {}
    for usage in usages:
        calls[usage.name] += usage.calls
        errors[usage.name] += usage.errors
        codes.setdefault(usage.name, Counter()).update(usage.error_codes)
    return [
        ToolUsage(name=name, calls=calls[name], errors=errors[name], error_codes=dict(codes[name]))
        for name in sorted(calls, key=lambda name: (-errors[name], -(errors[name] / calls[name]), name))
    ]


def _cache_hit_rate(cached: int, input_tokens: int) -> float | None:
    if input_tokens <= 0:
        return None
    return round(min(1.0, max(0.0, cached / input_tokens)), 4)


def _nearest_rank(sorted_values: Sequence[int | float], quantile: float) -> int | float | None:
    """Exact discrete nearest-rank percentile (never interpolates fabricated values)."""
    if not sorted_values:
        return None
    index = max(0, min(len(sorted_values) - 1, ceil(quantile * len(sorted_values)) - 1))
    return sorted_values[index]


def latency_stats(runs: list[dict]) -> dict:
    durations = sorted(
        run['duration_ms'] for run in runs
        if run['status'] in ('success', 'error') and run['duration_ms'] is not None
    )
    return {
        'p95_ms': _nearest_rank(durations, 0.95),
        'samples': len(durations),
    }


def latency_detail(runs: list[dict]) -> dict:
    durations = sorted(
        run['duration_ms'] for run in runs
        if run['status'] in ('success', 'error') and run['duration_ms'] is not None
    )
    if not durations:
        return {
            'samples': 0,
            'p50_ms': None,
            'p95_ms': None,
            'min_ms': None,
            'max_ms': None,
            'avg_ms': None,
        }
    return {
        'samples': len(durations),
        'p50_ms': _nearest_rank(durations, 0.50),
        'p95_ms': _nearest_rank(durations, 0.95),
        'min_ms': durations[0],
        'max_ms': durations[-1],
        'avg_ms': round(sum(durations) / len(durations)),
    }


def summarize_run_group(
    run_id: str,
    attempts: list[RunAttempt],
    budgets: dict[str, int],
) -> tuple[dict, dict[str, list[float]]]:
    """Aggregate all attempts of a single logical run into one exact record."""
    first, last = attempts[0], attempts[-1]
    duration_ms = None if last.status == 'pending' else round((last.ended_at - first.started_at) * 1000)
    legacy = [attempt for attempt in attempts if attempt.model_call_records is None]
    records = [call for attempt in attempts for call in (attempt.model_call_records or [])]
    sent = [call for call in records if call.attempted]

    # Legacy totals (kept for backward compatibility with historical rows and tests).
    input_tokens = sum(attempt.input_tokens for attempt in legacy) + sum(call.input_tokens or 0 for call in sent)
    output_tokens = sum(attempt.output_tokens for attempt in legacy) + sum(call.output_tokens or 0 for call in sent)
    total_tokens = input_tokens + output_tokens

    # Strictly provider-reported confirmed tokens (NEVER includes character-length estimates).
    confirmed_input_tokens = (
        sum(call.input_tokens or 0 for call in sent if call.confirmed)
        + sum(attempt.input_tokens for attempt in legacy if attempt.estimated_model_calls == 0)
    )
    confirmed_output_tokens = (
        sum(call.output_tokens or 0 for call in sent if call.confirmed)
        + sum(attempt.output_tokens for attempt in legacy if attempt.estimated_model_calls == 0)
    )
    reasoning_values = [call.reasoning_tokens for call in sent if call.confirmed and call.reasoning_tokens is not None]
    cached_values = [call.cached_tokens for call in sent if call.confirmed and call.cached_tokens is not None]
    confirmed_reasoning_tokens = sum(reasoning_values) if reasoning_values else 0
    confirmed_cached_tokens = sum(cached_values) if cached_values else 0
    confirmed_total_tokens = confirmed_input_tokens + confirmed_output_tokens
    cache_hit_rate = _cache_hit_rate(confirmed_cached_tokens, confirmed_input_tokens)

    model_calls = sum(attempt.model_calls for attempt in attempts)
    failed_calls = sum(attempt.model_call_errors or 0 for attempt in attempts)
    failures = [failure for attempt in attempts for failure in attempt.model_call_failures]
    previous_errors = [attempt for attempt in attempts[:-1] if attempt.status == 'error']

    token_source = 'reported'
    if any(attempt.estimated_model_calls for attempt in legacy) or any(
        call.estimated_input or call.estimated_output for call in sent
    ):
        token_source = 'estimated'
    elif any(attempt.model_calls and attempt.estimated_model_calls is None for attempt in legacy):
        token_source = 'unknown'

    # Older failed requests could lack a successful usage event even after calling the model.
    missing_usage = any(not call.has_usage for call in sent) or any(
        attempt.model_call_errors
        or (attempt.model_call_errors is None and attempt.status == 'error') for attempt in legacy
    )
    usage_calls = len(sent) + sum(attempt.model_calls + (attempt.model_call_errors or 0) for attempt in legacy)
    confirmed_calls = sum(call.confirmed for call in sent) + sum(
        attempt.model_calls for attempt in legacy if attempt.estimated_model_calls == 0
    )
    tokens_fully_confirmed = bool(
        usage_calls and not missing_usage and usage_calls == confirmed_calls
    )

    limit = first.token_budget if first.token_budget is not None else budgets[first.action]
    budget_tokens = total_tokens if legacy else confirmed_total_tokens
    if budget_tokens > limit:
        token_status = 'over_budget'
    elif missing_usage:
        token_status = 'unknown'
    elif not usage_calls:
        token_status = 'no_model'
    else:
        token_status = 'within_budget'

    tools = count_tools(item for attempt in attempts for item in attempt.tools)
    tool_durations: dict[str, list[float]] = defaultdict(list)
    for attempt in attempts:
        for tool_name, durs in attempt.tool_durations_ms.items():
            tool_durations[tool_name].extend(durs)

    guard_flag = next((attempt.guard_flag for attempt in reversed(attempts) if attempt.guard_flag), None)
    guard_detail = next((attempt.guard_detail for attempt in reversed(attempts) if attempt.guard_detail), None)
    coding_review_meta = next(
        (attempt.coding_review_meta for attempt in reversed(attempts) if attempt.coding_review_meta),
        None,
    )
    success_with_issues = last.status == 'success' and bool(
        failed_calls or previous_errors or any(item.errors for item in tools)
        or any(call.validation_error for call in records)
    )
    recovered = success_with_issues and bool(
        previous_errors or any(failure.response_model for failure in failures)
        or any(attempt.output_recovered for attempt in attempts)
    )

    run_dict = {
        'id': run_id,
        'action': first.action,
        'started_at': first.started_at,
        'ended_at': last.ended_at,
        'status': last.status,
        'error_code': last.error_code,
        'guard_flag': guard_flag,
        'guard_detail': guard_detail.model_dump(exclude_none=True) if guard_detail else None,
        'duration_ms': duration_ms,
        'attempts': len(attempts),
        'input_tokens': input_tokens,
        'output_tokens': output_tokens,
        'confirmed_input_tokens': confirmed_input_tokens,
        'confirmed_output_tokens': confirmed_output_tokens,
        'confirmed_total_tokens': confirmed_total_tokens,
        'confirmed_reasoning_tokens': confirmed_reasoning_tokens,
        'confirmed_cached_tokens': confirmed_cached_tokens,
        'cache_hit_rate': cache_hit_rate,
        'tokens_fully_confirmed': tokens_fully_confirmed,
        'model_calls': model_calls,
        'model_call_errors': failed_calls,
        'model_call_failures': [failure.model_dump() for failure in failures],
        'model_call_records': records,
        'model_output_errors': sum(bool(call.validation_error) for call in records),
        'usage_calls': usage_calls,
        'confirmed_usage_calls': confirmed_calls,
        'pending_usage_calls': sum(call.reconciliation == 'pending' for call in sent),
        'success_with_issues': success_with_issues,
        'recovered': recovered,
        'previous_error_codes': [attempt.error_code for attempt in previous_errors if attempt.error_code],
        'token_budget': limit,
        'budget_is_current': first.token_budget is None,
        'token_status': token_status,
        'missing_usage': missing_usage,
        'token_source': token_source,
        'guard_source': 'backend' if last.status == 'blocked' else None,
        'coding_review_meta': coding_review_meta,
        'tools': tools,
    }
    return run_dict, dict(tool_durations)


def _build_tool_metrics(
    runs: list[dict],
    affected_by_tool: Counter,
    tool_durations_all: dict[str, list[float]],
) -> list[dict]:
    counted = count_tools(tool for run in runs for tool in run['tools'])
    metrics = []
    for item in counted:
        durs = sorted(tool_durations_all.get(item.name, []))
        metrics.append({
            **item.model_dump(),
            'affected_runs': affected_by_tool[item.name],
            'error_rate': item.errors / item.calls if item.calls else 0.0,
            'duration_samples': len(durs),
            'avg_duration_ms': round(sum(durs) / len(durs), 1) if durs else None,
            'p95_duration_ms': _nearest_rank(durs, 0.95),
        })
    return metrics


def _build_timeline(runs: list[dict], window_days: int) -> list[dict]:
    if not runs:
        return []
    hourly = window_days <= 1
    buckets: dict[int, list[dict]] = defaultdict(list)
    for run in runs:
        ts = run['started_at']
        dt = datetime.fromtimestamp(ts, tz=UTC)
        if hourly:
            key = int(dt.replace(minute=0, second=0, microsecond=0).timestamp())
        else:
            key = int(dt.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
        buckets[key].append(run)

    result = []
    for bucket_ts in sorted(buckets):
        items = buckets[bucket_ts]
        dt = datetime.fromtimestamp(bucket_ts, tz=UTC)
        lat = latency_stats(items)
        counts = Counter(item['status'] for item in items)
        result.append({
            'bucket_start': bucket_ts,
            'label': dt.strftime('%H:00') if hourly else dt.strftime('%d/%m'),
            'total': len(items),
            'success': counts['success'],
            'error': counts['error'],
            'blocked': counts['blocked'],
            'pending': counts['pending'],
            'confirmed_input_tokens': sum(item['confirmed_input_tokens'] for item in items),
            'confirmed_output_tokens': sum(item['confirmed_output_tokens'] for item in items),
            'latency_p95_ms': lat['p95_ms'],
            'latency_samples': lat['samples'],
        })
    return result


def _token_by_action(runs: list[dict], budgets: dict[str, int]) -> dict[str, dict]:
    result = {}
    for action, budget in budgets.items():
        action_runs = [run for run in runs if run['action'] == action]
        confirmed = [run for run in action_runs if run['tokens_fully_confirmed']]
        totals = sorted(run['confirmed_input_tokens'] + run['confirmed_output_tokens'] for run in confirmed)
        total_in = sum(run['confirmed_input_tokens'] for run in action_runs)
        total_out = sum(run['confirmed_output_tokens'] for run in action_runs)
        total_cached = sum(run['confirmed_cached_tokens'] for run in action_runs)
        result[action] = {
            'budget': budget,
            'runs': len(action_runs),
            'samples': len(confirmed),
            'total_input_tokens': total_in,
            'total_output_tokens': total_out,
            'total_cached_tokens': total_cached,
            'cache_hit_rate': _cache_hit_rate(total_cached, total_in),
            'avg_input_tokens': (
                round(sum(run['confirmed_input_tokens'] for run in confirmed) / len(confirmed))
                if confirmed else None
            ),
            'avg_output_tokens': (
                round(sum(run['confirmed_output_tokens'] for run in confirmed) / len(confirmed))
                if confirmed else None
            ),
            'avg_total_tokens': round(sum(totals) / len(totals)) if totals else None,
            'p95_total_tokens': _nearest_rank(totals, 0.95),
            'max_total_tokens': totals[-1] if totals else None,
            'over_budget': sum(1 for run in action_runs if run['token_status'] == 'over_budget'),
        }
    return result


def _serialize_run(run: dict) -> dict:
    serialized = dict(run)
    serialized['model_call_records'] = [
        call.model_dump(exclude_none=True) if isinstance(call, ModelCallRecord) else call
        for call in run['model_call_records']
    ]
    return serialized


def dashboard(
    groups: dict[str, list[RunAttempt]], awaiting_approval: int, now: float,
    focus: RunFocus = 'all', tool: str | None = None, page: int = 1, *,
    token_budgets: dict[str, int] | None = None, approvals: Sequence[dict] = (),
    model: str | None = None, reason: str | None = None,
    window_days: int = 7,
) -> dict:
    budgets = token_budgets or DEFAULT_TOKEN_BUDGETS
    runs = []
    affected_by_tool = Counter()
    tool_durations_all: dict[str, list[float]] = defaultdict(list)

    for run_id, attempts in groups.items():
        run_dict, tool_durs = summarize_run_group(run_id, attempts, budgets)
        affected_by_tool.update(item.name for item in run_dict['tools'] if item.errors)
        for name, durs in tool_durs.items():
            tool_durations_all[name].extend(durs)
        runs.append(run_dict)

    runs.sort(key=lambda run: (run['started_at'], run['id']), reverse=True)
    totals = Counter(run['status'] for run in runs)
    statuses = Counter(run['token_status'] for run in runs)
    completed = totals['success'] + totals['error']
    latency = latency_detail(runs)

    token_samples = [run for run in runs if run['tokens_fully_confirmed']]
    tokens = sorted(
        run['confirmed_input_tokens'] + run['confirmed_output_tokens'] for run in token_samples
    )
    token_sources = Counter(run['token_source'] for run in runs if run['usage_calls'])

    confirmed_in_total = sum(run['confirmed_input_tokens'] for run in runs)
    confirmed_out_total = sum(run['confirmed_output_tokens'] for run in runs)
    confirmed_reasoning_total = sum(run['confirmed_reasoning_tokens'] for run in runs)
    confirmed_cached_total = sum(run['confirmed_cached_tokens'] for run in runs)

    all_tools = count_tools(item for run in runs for item in run['tools'])
    total_tool_calls = sum(item.calls for item in all_tools)
    total_tool_errors = sum(item.errors for item in all_tools)
    tool_metrics = _build_tool_metrics(runs, affected_by_tool, tool_durations_all)

    guard_flags = Counter(
        run['guard_flag'] for run in runs if run['status'] == 'blocked' and run['guard_flag']
    )

    coding_categories = Counter()
    coding_questions_llm = 0
    coding_questions_ast = 0
    coding_explanations_graded = 0
    for run in runs:
        meta = run.get('coding_review_meta')
        if not meta:
            continue
        stage = meta.get('stage')
        if stage == 'question':
            if meta.get('source_type') == 'llm':
                coding_questions_llm += 1
            else:
                coding_questions_ast += 1
            if meta.get('category'):
                coding_categories[meta['category']] += 1
        elif stage == 'explanation':
            coding_explanations_graded += 1

    failure_filters = {
        run['id']: [(failure['model'], failure['reason']) for failure in run['model_call_failures']]
        + [(call.model, 'invalid_output') for call in run['model_call_records'] if call.validation_error]
        for run in runs
    }

    rows = runs
    if focus == 'tokens':
        rows = sorted(
            (run for run in runs if run['usage_calls'] and (
                run['confirmed_input_tokens'] or run['confirmed_output_tokens']
                or run['confirmed_usage_calls']
            )),
            key=lambda run: run['confirmed_input_tokens'] + run['confirmed_output_tokens'], reverse=True,
        )
    elif focus in ('over_budget', 'no_model'):
        rows = [run for run in runs if run['token_status'] == focus]
    elif focus == 'incomplete_tokens':
        rows = [run for run in runs if run['missing_usage']]
    elif focus == 'success_with_issues':
        rows = [run for run in runs if run['success_with_issues']]
    elif focus == 'model_errors':
        rows = [run for run in runs if run['model_call_errors'] or run['model_output_errors']]
    elif focus == 'latency':
        rows = sorted(
            (run for run in runs if run['status'] in ('success', 'error') and run['duration_ms'] is not None),
            key=lambda run: run['duration_ms'], reverse=True,
        )
    elif focus in ('blocked', 'error', 'pending'):
        rows = [run for run in runs if run['status'] == focus]
    elif focus == 'tool_errors':
        rows = [
            run for run in runs
            if any(item.errors and (tool is None or item.name == tool) for item in run['tools'])
        ]
    if model or reason:
        rows = [
            run for run in rows if any(
                (not model or failed_model == model) and (not reason or failure_reason == reason)
                for failed_model, failure_reason in failure_filters.get(run['id'], [])
            )
        ]

    page_count = max(1, ceil(len(rows) / RUNS_PER_PAGE))
    page = min(page, page_count)
    offset = (page - 1) * RUNS_PER_PAGE
    page_rows = [_serialize_run(run) for run in rows[offset:offset + RUNS_PER_PAGE]]

    # Last 30 runs with confirmed usage (oldest -> newest) for per-turn token chart.
    recent_token_series = [
        {
            'id': run['id'],
            'action': run['action'],
            'started_at': run['started_at'],
            'status': run['status'],
            'input_tokens': run['confirmed_input_tokens'],
            'output_tokens': run['confirmed_output_tokens'],
            'reasoning_tokens': run['confirmed_reasoning_tokens'],
            'cached_tokens': run['confirmed_cached_tokens'],
            'cache_hit_rate': run['cache_hit_rate'],
            'total_tokens': run['confirmed_input_tokens'] + run['confirmed_output_tokens'],
            'fully_confirmed': run['tokens_fully_confirmed'],
            'token_budget': run['token_budget'],
            'over_budget': run['token_status'] == 'over_budget',
            'duration_ms': run['duration_ms'],
        }
        for run in reversed([r for r in runs if r['tokens_fully_confirmed']][:30])
    ]

    return {
        'updated_at': now,
        'summary': {
            'total': len(runs),
            'success': totals['success'],
            'error': totals['error'],
            'pending': totals['pending'],
            'blocked': totals['blocked'],
            'awaiting_approval': awaiting_approval,
            'success_with_issues': sum(run['success_with_issues'] for run in runs),
            'model_error_runs': sum(bool(run['model_call_errors'] or run['model_output_errors']) for run in runs),
            'success_rate': totals['success'] / completed if completed else None,
            'average_tokens': round(sum(tokens) / len(tokens)) if tokens else None,
            'avg_input_tokens': (
                round(sum(run['confirmed_input_tokens'] for run in token_samples) / len(token_samples))
                if token_samples else None
            ),
            'avg_output_tokens': (
                round(sum(run['confirmed_output_tokens'] for run in token_samples) / len(token_samples))
                if token_samples else None
            ),
            'p95_tokens': _nearest_rank(tokens, 0.95),
            'max_tokens': tokens[-1] if tokens else None,
            'confirmed_input_tokens': confirmed_in_total,
            'confirmed_output_tokens': confirmed_out_total,
            'confirmed_total_tokens': confirmed_in_total + confirmed_out_total,
            'confirmed_reasoning_tokens': confirmed_reasoning_total,
            'confirmed_cached_tokens': confirmed_cached_total,
            'cache_hit_rate': _cache_hit_rate(confirmed_cached_total, confirmed_in_total),
            'token_samples': len(tokens),
            'estimated_token_samples': token_sources['estimated'],
            'unknown_source_token_samples': token_sources['unknown'],
            'usage_calls': sum(run['usage_calls'] for run in runs),
            'confirmed_usage_calls': sum(run['confirmed_usage_calls'] for run in runs),
            'pending_usage_calls': sum(run['pending_usage_calls'] for run in runs),
            'over_budget': statuses['over_budget'],
            'no_model': statuses['no_model'],
            'incomplete_tokens': sum(run['missing_usage'] for run in runs),
            'unknown_tokens': statuses['unknown'],
            'latency_p95_ms': latency['p95_ms'],
            'latency_p50_ms': latency['p50_ms'],
            'latency_min_ms': latency['min_ms'],
            'latency_max_ms': latency['max_ms'],
            'latency_avg_ms': latency['avg_ms'],
            'latency_samples': latency['samples'],
            'total_tool_calls': total_tool_calls,
            'total_tool_errors': total_tool_errors,
            'tool_error_rate': total_tool_errors / total_tool_calls if total_tool_calls else None,
        },
        'token_budgets': budgets,
        'latency_by_action': {
            action: latency_stats([run for run in runs if run['action'] == action])
            for action in budgets
        },
        'latency_breakdown': {
            'overall': latency,
            'by_action': {
                action: latency_detail([run for run in runs if run['action'] == action])
                for action in budgets
            },
        },
        'token_by_action': _token_by_action(runs, budgets),
        'guard_breakdown': {
            'backend_blocked': totals['blocked'],
            'awaiting_approval': awaiting_approval,
            'flags': dict(guard_flags),
        },
        'coding_review_stats': {
            'questions_llm': coding_questions_llm,
            'questions_ast': coding_questions_ast,
            'explanations_graded': coding_explanations_graded,
            'categories': dict(coding_categories),
        },
        'timeline': _build_timeline(runs, window_days),
        'recent_token_series': recent_token_series,
        'approvals': approvals,
        'model_error_filters': {
            'models': sorted({name for filters in failure_filters.values() for name, _ in filters}),
            'reasons': sorted({reason for filters in failure_filters.values() for _, reason in filters}),
        },
        'tools': [
            {**item.model_dump(), 'affected_runs': affected_by_tool[item.name]}
            for item in all_tools
        ],
        'tool_metrics': tool_metrics,
        'runs': page_rows,
        'matching_runs': len(rows),
        'page': page,
        'page_count': page_count,
    }


def _aggregate_run_metrics(runs: list[dict]) -> dict:
    totals = Counter(run['status'] for run in runs)
    completed = totals['success'] + totals['error']
    lat = latency_detail(runs)
    confirmed_runs = [run for run in runs if run['tokens_fully_confirmed']]
    confirmed_in = sum(run['confirmed_input_tokens'] for run in runs)
    confirmed_out = sum(run['confirmed_output_tokens'] for run in runs)
    confirmed_cached = sum(run['confirmed_cached_tokens'] for run in runs)
    return {
        'run_count': len(runs),
        'success_count': totals['success'],
        'error_count': totals['error'],
        'pending_count': totals['pending'],
        'blocked_count': totals['blocked'],
        'success_with_issues': sum(1 for run in runs if run['success_with_issues']),
        'success_rate': totals['success'] / completed if completed else None,
        'confirmed_input_tokens': confirmed_in,
        'confirmed_output_tokens': confirmed_out,
        'confirmed_total_tokens': confirmed_in + confirmed_out,
        'confirmed_reasoning_tokens': sum(run['confirmed_reasoning_tokens'] for run in runs),
        'confirmed_cached_tokens': confirmed_cached,
        'cache_hit_rate': _cache_hit_rate(confirmed_cached, confirmed_in),
        'confirmed_runs': len(confirmed_runs),
        'usage_calls': sum(run['usage_calls'] for run in runs),
        'confirmed_usage_calls': sum(run['confirmed_usage_calls'] for run in runs),
        'over_budget_runs': sum(1 for run in runs if run['token_status'] == 'over_budget'),
        'latency_p95_ms': lat['p95_ms'],
        'latency_p50_ms': lat['p50_ms'],
        'latency_samples': lat['samples'],
        'tool_calls': sum(item.calls for run in runs for item in run['tools']),
        'tool_errors': sum(item.errors for run in runs for item in run['tools']),
        'model_errors': sum(run['model_call_errors'] + run['model_output_errors'] for run in runs),
        'last_active_at': max((run['started_at'] for run in runs), default=None),
    }


def aggregate_users(
    sessions: Sequence[dict],
    runs_by_session: dict[str, dict[str, list[RunAttempt]]],
    budgets: dict[str, int] | None = None,
    *,
    search: str = '',
    sort: Literal['last_active', 'runs', 'tokens', 'errors', 'latency'] = 'last_active',
) -> list[dict]:
    """Build exact per-user observability summaries from sessions and their runs."""
    active_budgets = budgets or DEFAULT_TOKEN_BUDGETS
    by_owner: dict[str, dict] = {}
    for session in sessions:
        owner_id = session['owner_id']
        entry = by_owner.setdefault(owner_id, {
            'owner_id': owner_id,
            'email': session.get('owner_email'),
            'is_verified': session.get('owner_verified'),
            'sessions': [],
            'runs': [],
        })
        entry['sessions'].append(session)
        sid = session['session_id']
        for run_id, attempts in runs_by_session.get(sid, {}).items():
            run_dict, _ = summarize_run_group(run_id, attempts, active_budgets)
            entry['runs'].append(run_dict)

    query = search.strip().lower()
    users = []
    for entry in by_owner.values():
        if query:
            haystack = f"{entry['email'] or ''} {entry['owner_id']}".lower()
            if query not in haystack:
                continue
        metrics = _aggregate_run_metrics(entry['runs'])
        session_statuses = Counter(s.get('session_status') or '' for s in entry['sessions'])
        last_session_ts = max((s['created_at'] for s in entry['sessions']), default=None)
        last_active = max(
            (ts for ts in (metrics['last_active_at'], last_session_ts) if ts is not None),
            default=None,
        )
        users.append({
            'owner_id': entry['owner_id'],
            'email': entry['email'],
            'is_verified': entry['is_verified'],
            'session_count': len(entry['sessions']),
            'active_sessions': session_statuses['ACTIVE'] + session_statuses['PAUSED'],
            'awaiting_approval_sessions': sum(1 for s in entry['sessions'] if s.get('awaiting_approval')),
            'completed_sessions': session_statuses['COMPLETED'],
            **metrics,
            'last_active_at': last_active,
        })

    if sort == 'runs':
        users.sort(key=lambda u: (u['run_count'], u['session_count'], u['last_active_at'] or 0), reverse=True)
    elif sort == 'tokens':
        users.sort(
            key=lambda u: (u['confirmed_input_tokens'] + u['confirmed_output_tokens'], u['run_count']),
            reverse=True,
        )
    elif sort == 'errors':
        users.sort(
            key=lambda u: (u['error_count'] + u['tool_errors'] + u['model_errors'], u['run_count']),
            reverse=True,
        )
    elif sort == 'latency':
        users.sort(key=lambda u: (u['latency_p95_ms'] or -1, u['run_count']), reverse=True)
    else:
        users.sort(key=lambda u: (u['last_active_at'] or 0, u['run_count']), reverse=True)
    return users


def aggregate_sessions(
    sessions: Sequence[dict],
    runs_by_session: dict[str, dict[str, list[RunAttempt]]],
    budgets: dict[str, int] | None = None,
    *,
    status_filter: str = '',
    search: str = '',
    sort: Literal['recent', 'tokens', 'errors', 'latency', 'runs'] = 'recent',
) -> list[dict]:
    """Build exact per-session observability summaries."""
    active_budgets = budgets or DEFAULT_TOKEN_BUDGETS
    query = search.strip().lower()
    items = []
    for session in sessions:
        sid = session['session_id']
        if status_filter:
            if status_filter == 'awaiting_approval':
                if not session.get('awaiting_approval'):
                    continue
            elif (session.get('session_status') or '').upper() != status_filter.upper():
                continue
        if query:
            haystack = ' '.join(
                str(part or '') for part in (
                    sid, session.get('owner_email'), session.get('owner_id'),
                    session.get('role'), session.get('level'),
                )
            ).lower()
            if query not in haystack:
                continue

        run_dicts = [
            summarize_run_group(run_id, attempts, active_budgets)[0]
            for run_id, attempts in runs_by_session.get(sid, {}).items()
        ]
        action_counts = Counter(run['action'] for run in run_dicts)
        metrics = _aggregate_run_metrics(run_dicts)
        items.append({
            'session_id': sid,
            'owner_id': session['owner_id'],
            'owner_email': session.get('owner_email'),
            'role': session.get('role') or '',
            'level': session.get('level') or '',
            'duration_min': session.get('duration_min'),
            'language': session.get('language') or 'vi',
            'session_status': session.get('session_status') or '',
            'awaiting_approval': bool(session.get('awaiting_approval')),
            'created_at': session['created_at'],
            'ready_at': session.get('ready_at'),
            'prepare_runs': action_counts['prepare'],
            'answer_runs': action_counts['answer'] + action_counts['live'],
            'finish_runs': action_counts['finish'],
            'coding_review_runs': action_counts['coding_review'],
            **metrics,
        })

    if sort == 'tokens':
        items.sort(
            key=lambda s: (s['confirmed_input_tokens'] + s['confirmed_output_tokens'], s['created_at']),
            reverse=True,
        )
    elif sort == 'errors':
        items.sort(
            key=lambda s: (s['error_count'] + s['tool_errors'] + s['model_errors'], s['created_at']),
            reverse=True,
        )
    elif sort == 'latency':
        items.sort(key=lambda s: (s['latency_p95_ms'] or -1, s['created_at']), reverse=True)
    elif sort == 'runs':
        items.sort(key=lambda s: (s['run_count'], s['created_at']), reverse=True)
    else:
        items.sort(key=lambda s: (s['last_active_at'] or s['created_at'], s['created_at']), reverse=True)
    return items


def build_session_detail(
    session_meta: dict,
    groups: dict[str, list[RunAttempt]],
    spans_by_run: dict[str, list[dict]],
    now: float,
    *,
    token_budgets: dict[str, int] | None = None,
) -> dict:
    """Build complete drill-down view of one session: scoped 5 KPIs + chronological turns + trace spans."""
    budgets = token_budgets or DEFAULT_TOKEN_BUDGETS
    scoped = dashboard(
        groups,
        awaiting_approval=1 if session_meta.get('awaiting_approval') else 0,
        now=now,
        token_budgets=budgets,
        approvals=[{
            'role': session_meta.get('role') or '',
            'level': session_meta.get('level') or '',
            'created_at': session_meta['created_at'],
            'ready_at': session_meta.get('ready_at'),
        }] if session_meta.get('awaiting_approval') else [],
    )
    # Build chronological turn list (oldest -> newest) with sequence numbers and trace spans.
    all_runs = []
    for run_id, attempts in groups.items():
        run_dict, _ = summarize_run_group(run_id, attempts, budgets)
        serialized = _serialize_run(run_dict)
        serialized['spans'] = spans_by_run.get(run_id, [])
        all_runs.append(serialized)
    all_runs.sort(key=lambda r: (r['started_at'], r['id']))
    answer_seq = 0
    for idx, run in enumerate(all_runs, start=1):
        run['sequence'] = idx
        if run['action'] == 'answer':
            answer_seq += 1
            run['turn_number'] = answer_seq
        else:
            run['turn_number'] = None

    return {
        'updated_at': now,
        'session': session_meta,
        'summary': scoped['summary'],
        'token_budgets': budgets,
        'latency_breakdown': scoped['latency_breakdown'],
        'token_by_action': scoped['token_by_action'],
        'tool_metrics': scoped['tool_metrics'],
        'guard_breakdown': scoped['guard_breakdown'],
        'runs': all_runs,
    }
