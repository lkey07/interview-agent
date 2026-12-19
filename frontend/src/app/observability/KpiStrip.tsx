'use client';

import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Coins,
  Gauge,
  ShieldAlert,
  Wrench,
} from 'lucide-react';
import { calcCacheHitRate, formatDuration, formatInt, formatPercent } from './format';
import {
  actionKeys,
  actions,
  type Focus,
  type LatencyDetail,
  type SummaryMetrics,
  type ToolMetric,
} from './types';

type Props = {
  summary: SummaryMetrics;
  latencyByAction: Record<string, LatencyDetail>;
  toolMetrics: ToolMetric[];
  activeFocus?: Focus;
  onSelectFocus: (focus: Focus, tool?: string) => void;
};

const cardBase =
  'group relative flex min-w-0 flex-col justify-between rounded-2xl border border-border-strong bg-surface p-4 text-left transition-colors hover:bg-surface-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary';

export function KpiStrip({
  summary,
  latencyByAction,
  toolMetrics,
  activeFocus,
  onSelectFocus,
}: Props) {
  const completed = summary.success + summary.error;
  const topFailingTool = toolMetrics.find((t) => t.errors > 0) ?? null;
  const totalBlocked = summary.blocked;
  const confirmedRatio =
    summary.usage_calls > 0 ? summary.confirmed_usage_calls / summary.usage_calls : null;
  const cacheHitRate = calcCacheHitRate(
    summary.confirmed_cached_tokens,
    summary.confirmed_input_tokens,
    summary.cache_hit_rate,
  );

  const successTone =
    summary.success_rate === null
      ? 'text-muted'
      : summary.success_rate >= 0.95
        ? 'text-success'
        : summary.success_rate >= 0.8
          ? 'text-warning'
          : 'text-danger';

  return (
    <section
      aria-label="Năm chỉ số vận hành cốt lõi"
      className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5"
    >
      {/* 1. Số lượt chạy & tỷ lệ thành công */}
      <button
        type="button"
        onClick={() => onSelectFocus(summary.error > 0 ? 'error' : 'all')}
        className={`${cardBase} ${activeFocus === 'error' ? 'border-primary bg-primary-light' : ''}`}
      >
        <div className="flex items-start justify-between gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-muted">
            1. Lượt chạy &amp; Thành công
          </span>
          <span className="grid size-8 shrink-0 place-items-center rounded-xl bg-primary-light text-primary">
            <Activity className="size-4" aria-hidden="true" />
          </span>
        </div>

        <div className="mt-3">
          <div className="flex flex-wrap items-baseline gap-2">
            <span className={`text-2xl font-bold tabular-nums tracking-tight ${successTone}`}>
              {summary.success_rate === null ? '—' : formatPercent(summary.success_rate)}
            </span>
            <span className="text-xs font-medium text-muted tabular-nums">
              {formatInt(summary.total)} lượt
            </span>
          </div>
          <p className="mt-1 text-xs text-muted tabular-nums">
            {completed > 0
              ? `${formatInt(summary.success)}/${formatInt(completed)} hoàn tất thành công`
              : 'Chưa có lượt hoàn tất'}
          </p>
        </div>

        <div className="mt-3 flex flex-wrap gap-1.5 border-t border-border pt-2.5 text-[11px] font-medium tabular-nums">
          <span className="rounded-md bg-success-bg px-1.5 py-0.5 text-success">
            OK {formatInt(summary.success)}
          </span>
          <span
            className={`rounded-md px-1.5 py-0.5 ${summary.error > 0 ? 'bg-danger-bg text-danger' : 'bg-secondary text-muted'}`}
          >
            Lỗi {formatInt(summary.error)}
          </span>
          {summary.pending > 0 && (
            <span className="rounded-md bg-warning-bg px-1.5 py-0.5 text-warning">
              Chờ {formatInt(summary.pending)}
            </span>
          )}
          {summary.success_with_issues > 0 && (
            <span className="rounded-md bg-warning-bg px-1.5 py-0.5 text-warning">
              Có sự cố {formatInt(summary.success_with_issues)}
            </span>
          )}
        </div>
      </button>

      {/* 2. Chi phí token mỗi lượt (Input / Output chính xác từ model) */}
      <button
        type="button"
        onClick={() => onSelectFocus(summary.over_budget > 0 ? 'over_budget' : 'tokens')}
        className={`${cardBase} ${activeFocus === 'over_budget' || activeFocus === 'tokens' ? 'border-primary bg-primary-light' : ''}`}
      >
        <div className="flex items-start justify-between gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-muted">
            2. Token / Lượt (Model)
          </span>
          <span className="grid size-8 shrink-0 place-items-center rounded-xl bg-primary-light text-primary">
            <Coins className="size-4" aria-hidden="true" />
          </span>
        </div>

        <div className="mt-3">
          <div className="flex flex-wrap items-baseline gap-1.5">
            <span className="text-2xl font-bold tabular-nums tracking-tight text-foreground">
              {formatInt(summary.average_tokens)}
            </span>
            <span className="text-xs text-muted">TB/lượt</span>
          </div>
          <p className="mt-1 text-xs text-muted tabular-nums">
            {summary.token_samples > 0 ? (
              <>
                Input{' '}
                <strong className="text-foreground">{formatInt(summary.avg_input_tokens)}</strong>
                {' · '}Output{' '}
                <strong className="text-foreground">{formatInt(summary.avg_output_tokens)}</strong>
                {' · '}n={formatInt(summary.token_samples)}
                {summary.confirmed_cached_tokens > 0 && cacheHitRate !== null && (
                  <span className="block text-success">
                    Cache hit {formatPercent(cacheHitRate)} ({formatInt(summary.confirmed_cached_tokens)} token)
                  </span>
                )}
              </>
            ) : (
              'Chưa có lượt đủ usage từ model'
            )}
          </p>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-1 border-t border-border pt-2.5 text-[11px] tabular-nums">
          <span
            className={`inline-flex items-center gap-1 font-medium ${summary.over_budget > 0 ? 'text-danger' : 'text-muted'}`}
          >
            {summary.over_budget > 0 && <AlertTriangle className="size-3" aria-hidden="true" />}
            {formatInt(summary.over_budget)} vượt ngân sách
          </span>
          <span className="text-muted" title="Số lần gọi model có usage chính xác từ nhà cung cấp">
            {confirmedRatio === null
              ? '0 call'
              : `Xác thực ${formatInt(summary.confirmed_usage_calls)}/${formatInt(summary.usage_calls)}`}
          </span>
        </div>
      </button>

      {/* 3. Latency p95 tổng thể và theo từng tác vụ */}
      <button
        type="button"
        onClick={() => onSelectFocus('latency')}
        className={`${cardBase} ${activeFocus === 'latency' ? 'border-primary bg-primary-light' : ''}`}
      >
        <div className="flex items-start justify-between gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-muted">
            3. Latency P95
          </span>
          <span className="grid size-8 shrink-0 place-items-center rounded-xl bg-primary-light text-primary">
            <Gauge className="size-4" aria-hidden="true" />
          </span>
        </div>

        <div className="mt-3">
          <div className="flex flex-wrap items-baseline gap-2">
            <span className="text-2xl font-bold tabular-nums tracking-tight text-foreground">
              {formatDuration(summary.latency_p95_ms)}
            </span>
            <span className="text-xs text-muted tabular-nums">
              P50 {formatDuration(summary.latency_p50_ms)}
            </span>
          </div>
          <p className="mt-1 text-xs text-muted tabular-nums">
            Tổng thể · n={formatInt(summary.latency_samples)} lượt đo
          </p>
        </div>

        <div className="mt-3 grid grid-cols-2 gap-x-2 gap-y-1 border-t border-border pt-2 text-[11px] tabular-nums">
          {actionKeys.map((key) => {
            const stat = latencyByAction[key];
            const shortLabel =
              key === 'prepare'
                ? 'Chuẩn bị'
                : key === 'answer'
                  ? 'Trả lời'
                  : key === 'finish'
                    ? 'Chấm'
                    : 'Hỏi code';
            return (
              <div key={key} className="flex items-baseline justify-between gap-1 min-w-0">
                <span className="truncate text-muted" title={actions[key]}>
                  {shortLabel}
                </span>
                <span className="shrink-0 font-semibold text-foreground">
                  {formatDuration(stat?.p95_ms)}
                </span>
              </div>
            );
          })}
        </div>
      </button>

      {/* 4. Tool lỗi nhiều nhất */}
      <button
        type="button"
        onClick={() =>
          topFailingTool
            ? onSelectFocus('tool_errors', topFailingTool.name)
            : onSelectFocus('tool_errors')
        }
        className={`${cardBase} ${activeFocus === 'tool_errors' ? 'border-primary bg-primary-light' : ''}`}
      >
        <div className="flex items-start justify-between gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-muted">
            4. Tool lỗi nhiều nhất
          </span>
          <span
            className={`grid size-8 shrink-0 place-items-center rounded-xl ${topFailingTool ? 'bg-danger-bg text-danger' : 'bg-success-bg text-success'}`}
          >
            <Wrench className="size-4" aria-hidden="true" />
          </span>
        </div>

        <div className="mt-3 min-w-0">
          {topFailingTool ? (
            <>
              <p
                className="truncate font-mono text-base font-bold text-danger"
                title={topFailingTool.name}
              >
                {topFailingTool.name}
              </p>
              <p className="mt-1 text-xs text-muted tabular-nums">
                <strong className="text-danger">{formatInt(topFailingTool.errors)}</strong> lỗi /{' '}
                {formatInt(topFailingTool.calls)} gọi ({formatPercent(topFailingTool.error_rate)})
              </p>
            </>
          ) : (
            <>
              <div className="flex items-center gap-1.5 text-success">
                <CheckCircle2 className="size-5 shrink-0" aria-hidden="true" />
                <span className="text-lg font-bold">0 lỗi tool</span>
              </div>
              <p className="mt-1 text-xs text-muted tabular-nums">
                {summary.total_tool_calls > 0
                  ? `${formatInt(summary.total_tool_calls)} lần gọi ổn định`
                  : 'Chưa ghi nhận lần gọi tool'}
              </p>
            </>
          )}
        </div>

        <div className="mt-3 flex items-center justify-between gap-2 border-t border-border pt-2.5 text-[11px] text-muted tabular-nums">
          <span>
            Tổng {formatInt(summary.total_tool_errors)}/{formatInt(summary.total_tool_calls)} gọi
            lỗi
          </span>
          {topFailingTool && (
            <span className="font-medium text-foreground">
              {formatInt(topFailingTool.affected_runs)} lượt
            </span>
          )}
        </div>
      </button>

      {/* 5. Số lượt bị chặn & chờ duyệt */}
      <button
        type="button"
        onClick={() => onSelectFocus(summary.blocked > 0 ? 'blocked' : 'all')}
        className={`${cardBase} sm:col-span-2 xl:col-span-1 ${activeFocus === 'blocked' ? 'border-primary bg-primary-light' : ''}`}
      >
        <div className="flex items-start justify-between gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-muted">
            5. Bị chặn &amp; Chờ duyệt
          </span>
          <span
            className={`grid size-8 shrink-0 place-items-center rounded-xl ${totalBlocked > 0 || summary.awaiting_approval > 0 ? 'bg-warning-bg text-warning' : 'bg-secondary text-muted'}`}
          >
            <ShieldAlert className="size-4" aria-hidden="true" />
          </span>
        </div>

        <div className="mt-3">
          <div className="flex items-baseline gap-3 tabular-nums">
            <div>
              <span className="text-2xl font-bold tracking-tight text-foreground">
                {formatInt(totalBlocked)}
              </span>
              <span className="ml-1 text-xs text-muted">chặn</span>
            </div>
            <span className="text-border-strong" aria-hidden="true">
              |
            </span>
            <div>
              <span
                className={`text-2xl font-bold tracking-tight ${summary.awaiting_approval > 0 ? 'text-warning' : 'text-foreground'}`}
              >
                {formatInt(summary.awaiting_approval)}
              </span>
              <span className="ml-1 text-xs text-muted">chờ duyệt</span>
            </div>
          </div>
          <p className="mt-1 text-xs text-muted tabular-nums">
            Prompt Guard Backend {formatInt(summary.blocked)}
          </p>
        </div>

        <div className="mt-3 flex items-center justify-between gap-2 border-t border-border pt-2.5 text-[11px] text-muted">
          <span>
            {totalBlocked > 0 ? 'Lớp kiểm soát đang kích hoạt' : 'Chưa có lượt vi phạm kiểm soát'}
          </span>
        </div>
      </button>
    </section>
  );
}
