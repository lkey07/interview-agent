'use client';

import {
  AlertCircle,
  CheckCircle2,
  Clock3,
  Copy,
  Cpu,
  Layers,
  ShieldAlert,
  ShieldCheck,
  Wrench,
  X,
} from 'lucide-react';
import { useState } from 'react';
import {
  calcCacheHitRate,
  formatDateTime,
  formatDuration,
  formatInt,
  formatPercent,
  formatTime,
} from './format';
import {
  actions,
  codingReviewCategoryLabels,
  guardFlagLabels,
  modelFailureReasons,
  statusLabels,
  statusStyles,
  type ModelCallRecord,
  type Run,
  type TraceSpan,
} from './types';

function CopyChip({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value);
          setCopied(true);
          window.setTimeout(() => setCopied(false), 1800);
        } catch {
          // ignore
        }
      }}
      title={`Sao chép ${label}: ${value}`}
      className="inline-flex max-w-full items-center gap-1.5 rounded-lg border border-border-strong bg-surface px-2 py-1 text-xs text-muted hover:bg-item-hover hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
    >
      <span>{label}:</span>
      <code className="max-w-[180px] truncate font-mono text-foreground">{value}</code>
      <Copy className="size-3 shrink-0" aria-hidden="true" />
      {copied && <span className="font-semibold text-success">Đã chép</span>}
    </button>
  );
}

function CallTokenCell({ call }: { call: ModelCallRecord }) {
  if (!call.attempted) {
    return <span className="text-xs text-muted">Chưa gửi model</span>;
  }
  const hasExactIn = call.input_tokens != null && !call.estimated_input;
  const hasExactOut = call.output_tokens != null && !call.estimated_output;

  if (!hasExactIn && !hasExactOut) {
    return (
      <span className="inline-flex flex-col text-xs text-warning">
        <span>Chưa có usage từ model</span>
        {call.reconciliation === 'pending' && (
          <span className="text-[11px] text-muted">Đang chờ đối soát OpenRouter</span>
        )}
        {call.reconciliation === 'unavailable' && (
          <span className="text-[11px] text-muted">Nhà cung cấp không trả số liệu</span>
        )}
      </span>
    );
  }

  return (
    <div className="space-y-0.5 text-xs tabular-nums">
      <div className="flex flex-wrap items-center gap-x-2">
        <span>
          Input:{' '}
          <strong className="text-foreground">
            {hasExactIn ? formatInt(call.input_tokens) : '—'}
          </strong>
        </span>
        <span>
          Output:{' '}
          <strong className="text-foreground">
            {hasExactOut ? formatInt(call.output_tokens) : '—'}
          </strong>
        </span>
      </div>
      {(call.reasoning_tokens != null || call.cached_tokens != null) && (
        <div className="flex flex-wrap gap-x-2 text-[11px] text-muted">
          {call.reasoning_tokens != null && call.reasoning_tokens > 0 && (
            <span>Reasoning: {formatInt(call.reasoning_tokens)}</span>
          )}
          {call.cached_tokens != null && call.cached_tokens > 0 && (
            <span>Cache đọc: {formatInt(call.cached_tokens)}</span>
          )}
        </div>
      )}
      {call.reconciliation === 'confirmed' && (
        <span className="inline-block text-[11px] text-success">Đã đối soát từ nhà cung cấp</span>
      )}
    </div>
  );
}

function SpanWaterfall({
  spans,
  totalDurationMs,
}: {
  spans: TraceSpan[];
  totalDurationMs: number;
}) {
  if (!spans.length) {
    return (
      <p className="rounded-xl border border-border-strong bg-background px-4 py-6 text-center text-sm text-muted">
        Chưa có bản ghi trace span chi tiết cho lượt này.
      </p>
    );
  }

  const byId = new Map(spans.map((s) => [s.span_id, s]));
  const depthOf = (span: TraceSpan): number => {
    let depth = 0;
    let cur = span.parent_id;
    const seen = new Set<string>();
    while (cur && byId.has(cur) && !seen.has(cur) && depth < 6) {
      seen.add(cur);
      depth += 1;
      cur = byId.get(cur)!.parent_id;
    }
    return depth;
  };

  const maxDur = Math.max(totalDurationMs || 1, ...spans.map((s) => s.duration_ms || 0), 1);

  return (
    <div className="space-y-2">
      <p className="text-xs text-muted">
        Mỗi thanh thể hiện thời lượng thực tế (ms) của từng bước workflow, lần gọi tool hoặc model.
      </p>
      <ol className="divide-y divide-border rounded-xl border border-border-strong bg-surface">
        {spans.map((span) => {
          const depth = depthOf(span);
          const pct = Math.max(2, Math.min(100, (span.duration_ms / maxDur) * 100));
          const typeTone =
            span.type === 'model'
              ? 'bg-primary text-primary-foreground'
              : span.type === 'tool'
                ? 'bg-warning-bg text-warning'
                : 'bg-secondary text-foreground';
          const barColor =
            span.status === 'error' || span.status === 'timeout'
              ? 'bg-danger'
              : span.type === 'model'
                ? 'bg-primary'
                : 'bg-success';

          return (
            <li key={`${span.span_id}-${span.status}`} className="px-3 py-2.5 text-xs">
              <div
                className="flex flex-wrap items-center justify-between gap-2"
                style={{ paddingLeft: `${depth * 16}px` }}
              >
                <div className="flex min-w-0 items-center gap-2">
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${typeTone}`}
                  >
                    {span.type}
                  </span>
                  <code className="truncate font-mono font-semibold text-foreground">
                    {span.name}
                  </code>
                  {span.attempt != null && (
                    <span className="text-[11px] text-muted">lần {span.attempt}</span>
                  )}
                  {span.error_code && (
                    <code className="rounded bg-danger-bg px-1.5 py-0.5 text-[11px] text-danger">
                      {span.error_code}
                    </code>
                  )}
                </div>
                <span className="font-mono font-semibold tabular-nums text-foreground">
                  {formatDuration(span.duration_ms)}
                </span>
              </div>
              <div
                className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-secondary"
                style={{ marginLeft: `${depth * 16}px`, width: `calc(100% - ${depth * 16}px)` }}
              >
                <div className={`h-full rounded-full ${barColor}`} style={{ width: `${pct}%` }} />
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export function RunInspector({ run, onClose }: { run: Run; onClose: () => void }) {
  const [tab, setTab] = useState<'calls' | 'tools' | 'spans'>('calls');
  const calls = run.model_call_records ?? [];
  const failures = run.model_call_failures ?? [];
  const spans = run.spans ?? [];
  const confirmedTotal =
    run.confirmed_total_tokens ?? run.confirmed_input_tokens + run.confirmed_output_tokens;
  const runCacheRate = calcCacheHitRate(
    run.confirmed_cached_tokens,
    run.confirmed_input_tokens,
    run.cache_hit_rate,
  );
  const budgetPct =
    run.token_budget && run.token_budget > 0
      ? Math.min(100, Math.round((confirmedTotal / run.token_budget) * 100))
      : null;

  const statusLabel =
    run.guard_source === 'backend'
      ? 'Backend chặn'
      : run.recovered
        ? 'Đã phục hồi'
        : run.success_with_issues
          ? 'Hoàn tất có sự cố'
          : statusLabels[run.status];

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-foreground/30 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-label="Chi tiết lượt chạy"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="flex h-full w-full max-w-2xl flex-col border-l border-border-strong bg-surface shadow-lift">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-border-strong px-5 py-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs font-semibold ${
                  run.success_with_issues && !run.recovered
                    ? statusStyles.pending
                    : statusStyles[run.status]
                }`}
              >
                {statusLabel}
              </span>
              <span className="text-xs font-medium text-muted">
                {actions[run.action]}
                {run.turn_number != null ? ` · Lượt trả lời #${run.turn_number}` : ''}
                {run.coding_review_meta?.stage
                  ? run.coding_review_meta.stage === 'question'
                    ? ` · Sinh câu hỏi (${codingReviewCategoryLabels[run.coding_review_meta.category ?? ''] ?? run.coding_review_meta.category ?? 'AST'})`
                    : ' · Chấm giải thích'
                  : ''}
              </span>
            </div>
            <h2 className="mt-1.5 text-lg font-bold text-foreground">
              Chi tiết lượt chạy · {formatDateTime(run.started_at)}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng bảng chi tiết"
            className="grid size-9 shrink-0 place-items-center rounded-xl border border-border-strong bg-surface text-muted hover:bg-item-hover hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-4">
          {/* Exact KPI Summary Grid */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-border-strong bg-background p-3">
              <span className="text-[11px] font-semibold uppercase text-muted">Thời lượng</span>
              <p className="mt-1 text-base font-bold tabular-nums text-foreground">
                {formatDuration(run.duration_ms)}
              </p>
              <span className="text-[11px] text-muted">{run.attempts} lần thử tác vụ</span>
            </div>
            <div className="rounded-xl border border-border-strong bg-background p-3">
              <span className="text-[11px] font-semibold uppercase text-muted">Token Input</span>
              <p className="mt-1 text-base font-bold tabular-nums text-foreground">
                {run.confirmed_usage_calls > 0 ? formatInt(run.confirmed_input_tokens) : '—'}
              </p>
              <span className="text-[11px] text-muted">
                {(run.confirmed_cached_tokens ?? 0) > 0
                  ? `Cache đọc ${formatInt(run.confirmed_cached_tokens)}${runCacheRate !== null ? ` (${formatPercent(runCacheRate)})` : ''}`
                  : 'Model xác nhận'}
              </span>
            </div>
            <div className="rounded-xl border border-border-strong bg-background p-3">
              <span className="text-[11px] font-semibold uppercase text-muted">Token Output</span>
              <p className="mt-1 text-base font-bold tabular-nums text-foreground">
                {run.confirmed_usage_calls > 0 ? formatInt(run.confirmed_output_tokens) : '—'}
              </p>
              <span className="text-[11px] text-muted">
                {run.confirmed_reasoning_tokens
                  ? `Gồm ${formatInt(run.confirmed_reasoning_tokens)} reasoning`
                  : 'Model xác nhận'}
              </span>
            </div>
            <div className="rounded-xl border border-border-strong bg-background p-3">
              <span className="text-[11px] font-semibold uppercase text-muted">Độ xác thực</span>
              <p
                className={`mt-1 text-base font-bold tabular-nums ${
                  run.tokens_fully_confirmed ? 'text-success' : 'text-warning'
                }`}
              >
                {formatInt(run.confirmed_usage_calls)}/{formatInt(run.usage_calls)}
              </p>
              <span className="text-[11px] text-muted">Call có usage</span>
            </div>
          </div>

          {/* Budget Progress Bar */}
          {run.token_budget !== null && !run.guard_source && (
            <div className="rounded-xl border border-border-strong bg-background p-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-medium text-foreground">
                  Ngân sách lượt ({actions[run.action]})
                </span>
                <span className="tabular-nums text-muted">
                  <strong
                    className={
                      run.token_status === 'over_budget' ? 'text-danger' : 'text-foreground'
                    }
                  >
                    {run.confirmed_usage_calls > 0 ? formatInt(confirmedTotal) : '—'}
                  </strong>{' '}
                  / {formatInt(run.token_budget)} token
                  {budgetPct !== null && run.confirmed_usage_calls > 0 ? ` (${budgetPct}%)` : ''}
                </span>
              </div>
              <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-secondary">
                <div
                  className={`h-full rounded-full ${
                    run.token_status === 'over_budget' ? 'bg-danger' : 'bg-primary'
                  }`}
                  style={{ width: `${budgetPct ?? 0}%` }}
                />
              </div>
              {!run.tokens_fully_confirmed && run.usage_calls > 0 && (
                <p className="mt-1.5 text-[11px] text-warning">
                  Một số lần gọi model chưa nhận được số liệu usage từ nhà cung cấp — con số trên
                  chỉ cộng các lần gọi đã được model xác nhận, tuyệt đối không ước lượng.
                </p>
              )}
            </div>
          )}

          {/* Error Alerts */}
          {(run.error_code || (run.previous_error_codes?.length ?? 0) > 0) && (
            <div className="space-y-2 rounded-xl border border-danger/40 bg-danger-bg p-3 text-xs">
              {run.error_code && (
                <p className="flex items-center gap-1.5 font-semibold text-danger">
                  <AlertCircle className="size-4 shrink-0" aria-hidden="true" />
                  Mã lỗi tác vụ: <code className="font-mono">{run.error_code}</code>
                </p>
              )}
              {run.previous_error_codes && run.previous_error_codes.length > 0 && (
                <p className="text-muted">
                  Lỗi các lần thử trước:{' '}
                  <code className="font-mono text-foreground">
                    {[...new Set(run.previous_error_codes)].join(' · ')}
                  </code>
                </p>
              )}
            </div>
          )}

          {/* Prompt Guard Details (shown for both blocked and safe runs) */}
          {(run.guard_flag || run.guard_detail) && (() => {
            const guardBlocked =
              run.guard_detail?.blocked ?? (run.status === 'blocked' || Boolean(run.guard_flag));
            return (
              <div
                className={`space-y-2 rounded-xl border p-3 text-xs ${
                  guardBlocked
                    ? 'border-danger/40 bg-danger-bg'
                    : 'border-success/40 bg-success-bg'
                }`}
              >
                <div
                  className={`flex flex-wrap items-center justify-between gap-2 font-semibold ${
                    guardBlocked ? 'text-warning' : 'text-success'
                  }`}
                >
                  <span className="flex items-center gap-1.5">
                    {guardBlocked ? (
                      <ShieldAlert className="size-4 shrink-0" aria-hidden="true" />
                    ) : (
                      <ShieldCheck className="size-4 shrink-0" aria-hidden="true" />
                    )}
                    {guardBlocked ? (
                      <>
                        Lớp kiểm soát kích hoạt:{' '}
                        <span>
                          {run.guard_flag
                            ? (guardFlagLabels[run.guard_flag] ?? run.guard_flag)
                            : 'Backend chặn'}
                        </span>
                      </>
                    ) : (
                      <span>Prompt Guard · An toàn (Đi qua)</span>
                    )}
                  </span>
                  {run.guard_detail?.malicious_score != null && (
                    <span
                      className={`rounded-md border bg-surface px-2 py-0.5 font-mono text-[11px] text-foreground ${
                        guardBlocked ? 'border-warning/40' : 'border-success/40'
                      }`}
                    >
                      Score {run.guard_detail.malicious_score.toFixed(4)}
                      {run.guard_detail.threshold != null
                        ? ` / ngưỡng ${run.guard_detail.threshold}`
                        : ''}
                    </span>
                  )}
                </div>
                {run.guard_detail && (
                  <div className="space-y-2 rounded-lg border border-border-strong bg-surface p-2.5 text-[11px] text-foreground">
                    <div className="grid gap-x-4 gap-y-1 sm:grid-cols-2">
                      {run.guard_detail.reason && (
                        <div>
                          <span className="text-muted">Lý do: </span>
                          <code className="font-mono font-semibold">{run.guard_detail.reason}</code>
                        </div>
                      )}
                      {run.guard_detail.detected_at && (
                        <div>
                          <span className="text-muted">Thời gian: </span>
                          <span className="font-mono">{run.guard_detail.detected_at}</span>
                        </div>
                      )}
                      {run.guard_detail.session_id && (
                        <div className="truncate">
                          <span className="text-muted">Session ID: </span>
                          <code className="font-mono">{run.guard_detail.session_id}</code>
                        </div>
                      )}
                      {run.guard_detail.user_id && (
                        <div className="truncate">
                          <span className="text-muted">User ID: </span>
                          <code className="font-mono">{run.guard_detail.user_id}</code>
                        </div>
                      )}
                      {run.guard_detail.question_id && (
                        <div>
                          <span className="text-muted">Question ID: </span>
                          <code className="font-mono">{run.guard_detail.question_id}</code>
                        </div>
                      )}
                      {run.guard_detail.model_id && (
                        <div className="truncate">
                          <span className="text-muted">Guard Model: </span>
                          <code className="font-mono">{run.guard_detail.model_id}</code>
                        </div>
                      )}
                    </div>
                    {run.guard_detail.blocked_text != null && (
                      <div className="space-y-1 border-t border-border pt-2">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-muted">
                            {guardBlocked ? 'Nội dung bị chặn' : 'Nội dung đã kiểm tra'}
                          </span>
                          <CopyChip label="text" value={run.guard_detail.blocked_text} />
                        </div>
                        <pre className="max-h-40 overflow-auto whitespace-pre-wrap break-words rounded-md border border-border bg-background p-2 font-mono text-[11px] leading-relaxed text-foreground">
                          {run.guard_detail.blocked_text || '(rỗng)'}
                        </pre>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })()}

          {/* Sub-tabs */}
          <div className="flex gap-1 border-b border-border-strong">
            {[
              { id: 'calls' as const, label: `Model Calls (${calls.length})`, icon: Cpu },
              { id: 'tools' as const, label: `Tools (${run.tools.length})`, icon: Wrench },
              { id: 'spans' as const, label: `Trace Spans (${spans.length})`, icon: Layers },
            ].map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                onClick={() => setTab(id)}
                className={`inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-xs font-semibold transition-colors ${
                  tab === id
                    ? 'border-primary text-primary'
                    : 'border-transparent text-muted hover:text-foreground'
                }`}
              >
                <Icon className="size-3.5" aria-hidden="true" />
                {label}
              </button>
            ))}
          </div>

          {/* Tab 1: Model Calls */}
          {tab === 'calls' && (
            <div className="space-y-3">
              {calls.length > 0 ? (
                <ol className="space-y-2.5">
                  {calls.map((call) => (
                    <li
                      key={`${call.invocation_id}-${call.attempt}`}
                      className="rounded-xl border border-border-strong bg-background p-3.5 text-xs"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            {call.status === 'ok' && !call.validation_error ? (
                              <CheckCircle2
                                className="size-3.5 shrink-0 text-success"
                                aria-hidden="true"
                              />
                            ) : (
                              <AlertCircle
                                className="size-3.5 shrink-0 text-danger"
                                aria-hidden="true"
                              />
                            )}
                            <code className="break-all font-mono font-semibold text-foreground">
                              {call.model}
                            </code>
                            {call.provider_model && call.provider_model !== call.model && (
                              <span className="rounded bg-secondary px-1.5 py-0.5 text-[11px] text-muted">
                                thực tế: <code>{call.provider_model}</code>
                              </span>
                            )}
                          </div>
                          <p className="mt-1 text-[11px] text-muted">
                            {[
                              call.provider,
                              call.step,
                              `Lần thử ${call.attempt}`,
                              formatTime(call.started_at),
                            ]
                              .filter(Boolean)
                              .join(' · ')}
                          </p>
                        </div>
                        <span className="inline-flex items-center gap-1 rounded-md bg-surface px-2 py-0.5 font-mono font-semibold tabular-nums text-foreground">
                          <Clock3 className="size-3 text-muted" aria-hidden="true" />
                          {formatDuration(call.duration_ms)}
                        </span>
                      </div>

                      {call.validation_error && (
                        <p className="mt-2 rounded-lg bg-danger-bg px-2.5 py-1.5 text-danger">
                          Sai định dạng schema: <code>{call.validation_error}</code>
                        </p>
                      )}
                      {call.status === 'error' && (
                        <p className="mt-2 rounded-lg bg-danger-bg px-2.5 py-1.5 text-danger">
                          {modelFailureReasons[call.reason ?? 'unknown'] ?? call.reason}
                        </p>
                      )}

                      <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-2">
                        <CallTokenCell call={call} />
                        <div className="flex flex-wrap gap-1.5">
                          {call.request_id && <CopyChip label="req" value={call.request_id} />}
                          {call.generation_id && (
                            <CopyChip label="gen" value={call.generation_id} />
                          )}
                        </div>
                      </div>
                    </li>
                  ))}
                </ol>
              ) : failures.length > 0 ? (
                <ul className="space-y-2">
                  {failures.map((f, idx) => (
                    <li
                      key={`${f.model}-${f.attempt}-${idx}`}
                      className="rounded-xl border border-danger/30 bg-danger-bg p-3 text-xs"
                    >
                      <div className="font-mono font-semibold text-foreground">
                        {f.model} · Lần {f.attempt}
                      </div>
                      <p className="mt-1 text-danger">
                        {modelFailureReasons[f.reason] ?? f.reason}
                        {f.http_status ? ` (HTTP ${f.http_status})` : ''}
                        {f.provider_code ? ` · ${f.provider_code}` : ''}
                      </p>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="rounded-xl border border-border-strong bg-background px-4 py-6 text-center text-sm text-muted">
                  Lượt này không phát sinh lần gọi model nào.
                </p>
              )}
            </div>
          )}

          {/* Tab 2: Tools */}
          {tab === 'tools' && (
            <div>
              {run.tools.length > 0 ? (
                <div className="overflow-hidden rounded-xl border border-border-strong">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-border-strong bg-background text-muted">
                      <tr>
                        <th className="px-3 py-2 font-semibold">Tool</th>
                        <th className="px-3 py-2 text-right font-semibold">Lần gọi</th>
                        <th className="px-3 py-2 text-right font-semibold">Lỗi</th>
                        <th className="px-3 py-2 font-semibold">Mã lỗi</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border bg-surface tabular-nums">
                      {run.tools.map((tool) => (
                        <tr key={tool.name}>
                          <td className="px-3 py-2.5 font-mono font-medium text-foreground">
                            {tool.name}
                          </td>
                          <td className="px-3 py-2.5 text-right">{formatInt(tool.calls)}</td>
                          <td
                            className={`px-3 py-2.5 text-right font-semibold ${tool.errors > 0 ? 'text-danger' : 'text-success'}`}
                          >
                            {formatInt(tool.errors)}
                          </td>
                          <td className="px-3 py-2.5">
                            {Object.keys(tool.error_codes).length > 0 ? (
                              <div className="flex flex-wrap gap-1">
                                {Object.entries(tool.error_codes).map(([code, count]) => (
                                  <code
                                    key={code}
                                    className="rounded bg-danger-bg px-1.5 py-0.5 text-[11px] text-danger"
                                  >
                                    {code} ×{count}
                                  </code>
                                ))}
                              </div>
                            ) : (
                              <span className="text-muted">—</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="rounded-xl border border-border-strong bg-background px-4 py-6 text-center text-sm text-muted">
                  Không có lời gọi tool nào trong lượt này.
                </p>
              )}
            </div>
          )}

          {/* Tab 3: Span Waterfall */}
          {tab === 'spans' && (
            <SpanWaterfall spans={spans} totalDurationMs={run.duration_ms ?? 0} />
          )}

          {/* Footer IDs */}
          <div className="flex flex-wrap gap-2 border-t border-border pt-3">
            <CopyChip label="run_id" value={run.id} />
          </div>
        </div>
      </div>
    </div>
  );
}
