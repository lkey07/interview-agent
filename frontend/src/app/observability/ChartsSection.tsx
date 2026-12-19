'use client';

import { AlertTriangle, CheckCircle2, Clock3, Code2, ShieldAlert, Wrench } from 'lucide-react';
import { useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  calcCacheHitRate,
  formatAge,
  formatDateTime,
  formatDuration,
  formatInt,
  formatPercent,
  shortId,
} from './format';
import {
  actionKeys,
  actions,
  codingReviewCategoryLabels,
  guardFlagLabels,
  levels,
  type Action,
  type Focus,
  type Snapshot,
} from './types';

type Props = {
  snapshot: Snapshot;
  selectedAction: Action | '';
  onSelectFocus: (focus: Focus, tool?: string) => void;
  onJumpToApprovals?: () => void;
};

const card = 'rounded-2xl border border-border-strong bg-surface p-4 sm:p-5';

function EmptyChart({ message }: { message: string }) {
  return (
    <div className="flex h-56 items-center justify-center rounded-xl border border-dashed border-border-strong bg-background px-4 text-center text-sm text-muted">
      {message}
    </div>
  );
}

export function ChartsSection({
  snapshot,
  selectedAction,
  onSelectFocus,
  onJumpToApprovals,
}: Props) {
  const [tokenChartAction, setTokenChartAction] = useState<Action | 'all'>(selectedAction || 'all');

  const effectiveTokenAction = selectedAction || tokenChartAction;

  const tokenSeries = useMemo(() => {
    const filtered =
      effectiveTokenAction === 'all'
        ? snapshot.recent_token_series
        : snapshot.recent_token_series.filter((item) => item.action === effectiveTokenAction);
    return filtered.map((item, idx) => ({
      ...item,
      indexLabel: `#${idx + 1}`,
      shortLabel: shortId(item.id, 6),
    }));
  }, [snapshot.recent_token_series, effectiveTokenAction]);

  const activeBudgetLine =
    effectiveTokenAction !== 'all' ? snapshot.token_budgets[effectiveTokenAction] : null;

  const latencyChartData = useMemo(() => {
    const rows: {
      name: string;
      key: string;
      p50_s: number;
      p95_s: number;
      p50_ms: number | null;
      p95_ms: number | null;
      samples: number;
    }[] = [];

    if (!selectedAction) {
      const overall = snapshot.latency_breakdown.overall;
      rows.push({
        name: 'Tổng thể',
        key: 'overall',
        p50_s: overall.p50_ms ? Number((overall.p50_ms / 1000).toFixed(2)) : 0,
        p95_s: overall.p95_ms ? Number((overall.p95_ms / 1000).toFixed(2)) : 0,
        p50_ms: overall.p50_ms,
        p95_ms: overall.p95_ms,
        samples: overall.samples,
      });
    }

    for (const key of actionKeys) {
      if (selectedAction && selectedAction !== key) continue;
      const stat = snapshot.latency_breakdown.by_action[key];
      rows.push({
        name:
          key === 'prepare'
            ? 'Chuẩn bị'
            : key === 'answer'
              ? 'Trả lời'
              : key === 'finish'
                ? 'Chấm điểm'
                : 'Hỏi đáp code',
        key,
        p50_s: stat?.p50_ms ? Number((stat.p50_ms / 1000).toFixed(2)) : 0,
        p95_s: stat?.p95_ms ? Number((stat.p95_ms / 1000).toFixed(2)) : 0,
        p50_ms: stat?.p50_ms ?? null,
        p95_ms: stat?.p95_ms ?? null,
        samples: stat?.samples ?? 0,
      });
    }
    return rows;
  }, [snapshot.latency_breakdown, selectedAction]);

  const toolMetrics = snapshot.tool_metrics ?? [];
  const failingTools = toolMetrics.filter((t) => t.errors > 0);
  const guardFlags = Object.entries(snapshot.guard_breakdown?.flags ?? {});

  return (
    <div className="space-y-4">
      {/* Row 1: Token Input/Output per Turn + Latency P50/P95 by Action */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Token Chart */}
        <section className={card} aria-labelledby="chart-tokens-heading">
          <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
            <div>
              <h2 id="chart-tokens-heading" className="text-base font-bold text-foreground">
                Chi phí Token Input / Output từng lượt
              </h2>
              <p className="text-xs text-muted">
                Chỉ hiển thị các lượt có số liệu xác nhận đầy đủ từ Model API (30 lượt gần nhất)
              </p>
            </div>
            {!selectedAction && (
              <div className="flex flex-wrap gap-1 rounded-xl border border-border-strong bg-background p-0.5 text-xs">
                {(['all', ...actionKeys] as const).map((opt) => (
                  <button
                    key={opt}
                    type="button"
                    onClick={() => setTokenChartAction(opt)}
                    className={`rounded-lg px-2 py-1 font-medium transition-colors ${
                      tokenChartAction === opt
                        ? 'bg-primary text-primary-foreground'
                        : 'text-muted hover:text-foreground'
                    }`}
                  >
                    {opt === 'all'
                      ? 'Tất cả'
                      : opt === 'prepare'
                        ? 'Chuẩn bị'
                        : opt === 'answer'
                          ? 'Trả lời'
                          : opt === 'finish'
                            ? 'Chấm điểm'
                            : 'Hỏi đáp code'}
                  </button>
                ))}
              </div>
            )}
          </div>

          {tokenSeries.length > 0 ? (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={tokenSeries} margin={{ top: 8, right: 12, left: 0, bottom: 4 }}>
                  <CartesianGrid
                    strokeDasharray="3 3"
                    stroke="var(--border-strong)"
                    vertical={false}
                  />
                  <XAxis
                    dataKey="indexLabel"
                    tick={{ fill: 'var(--muted)', fontSize: 11 }}
                    axisLine={{ stroke: 'var(--border-strong)' }}
                    tickLine={false}
                  />
                  <YAxis
                    tick={{ fill: 'var(--muted)', fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                    tickFormatter={(v) => (v >= 1000 ? `${Math.round(v / 1000)}k` : String(v))}
                  />
                  <Tooltip
                    cursor={{ fill: 'var(--item-hover)', opacity: 0.6 }}
                    content={({ active, payload }) => {
                      if (!active || !payload?.length) return null;
                      const item = payload[0].payload as (typeof tokenSeries)[number];
                      return (
                        <div className="rounded-xl border border-border-strong bg-surface p-3 text-xs shadow-lift">
                          <p className="font-semibold text-foreground">
                            {actions[item.action]} · {formatDateTime(item.started_at)}
                          </p>
                          <div className="mt-1.5 space-y-1 tabular-nums">
                            <p className="flex justify-between gap-4">
                              <span className="text-muted">Token Input (Model):</span>
                              <strong className="text-foreground">
                                {formatInt(item.input_tokens)}
                              </strong>
                            </p>
                            {(item.cached_tokens ?? 0) > 0 && (
                              <p className="flex justify-between gap-4">
                                <span className="text-muted">Cache đọc:</span>
                                <span className="font-semibold text-success">
                                  {formatInt(item.cached_tokens)}
                                  {(() => {
                                    const rate = calcCacheHitRate(
                                      item.cached_tokens,
                                      item.input_tokens,
                                      item.cache_hit_rate,
                                    );
                                    return rate !== null ? ` (${formatPercent(rate)})` : '';
                                  })()}
                                </span>
                              </p>
                            )}
                            <p className="flex justify-between gap-4">
                              <span className="text-muted">Token Output (Model):</span>
                              <strong className="text-foreground">
                                {formatInt(item.output_tokens)}
                              </strong>
                            </p>
                            {item.reasoning_tokens > 0 && (
                              <p className="flex justify-between gap-4">
                                <span className="text-muted">Reasoning:</span>
                                <span>{formatInt(item.reasoning_tokens)}</span>
                              </p>
                            )}
                            <p className="flex justify-between gap-4 border-t border-border pt-1">
                              <span className="text-muted">Tổng:</span>
                              <strong
                                className={item.over_budget ? 'text-danger' : 'text-foreground'}
                              >
                                {formatInt(item.total_tokens)}
                                {item.token_budget ? ` / ${formatInt(item.token_budget)}` : ''}
                              </strong>
                            </p>
                          </div>
                        </div>
                      );
                    }}
                  />
                  <Legend
                    wrapperStyle={{ fontSize: '12px', paddingTop: '6px' }}
                    formatter={(val) => (val === 'input_tokens' ? 'Token Input' : 'Token Output')}
                  />
                  <Bar
                    dataKey="input_tokens"
                    stackId="tokens"
                    fill="var(--primary)"
                    radius={[0, 0, 0, 0]}
                    maxBarSize={28}
                  />
                  <Bar
                    dataKey="output_tokens"
                    stackId="tokens"
                    fill="var(--pop)"
                    radius={[4, 4, 0, 0]}
                    maxBarSize={28}
                  />
                  {activeBudgetLine && (
                    <ReferenceLine
                      y={activeBudgetLine}
                      stroke="var(--danger)"
                      strokeDasharray="5 4"
                      strokeWidth={1.5}
                      label={{
                        value: `Ngân sách ${formatInt(activeBudgetLine)}`,
                        position: 'insideTopRight',
                        fill: 'var(--danger)',
                        fontSize: 11,
                      }}
                    />
                  )}
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <EmptyChart message="Chưa có lượt nào có đủ số liệu token xác nhận từ Model API trong phạm vi lọc." />
          )}

          {/* Per-action exact token breakdown table */}
          <div className="mt-4 overflow-x-auto rounded-xl border border-border">
            <table className="w-full text-left text-xs tabular-nums">
              <thead className="border-b border-border bg-background text-muted">
                <tr>
                  <th className="px-3 py-2 font-semibold">Tác vụ</th>
                  <th className="px-2 py-2 text-right font-semibold">Mẫu</th>
                  <th className="px-2 py-2 text-right font-semibold">TB Input</th>
                  <th className="px-2 py-2 text-right font-semibold">Cache hit</th>
                  <th className="px-2 py-2 text-right font-semibold">TB Output</th>
                  <th className="px-2 py-2 text-right font-semibold">P95 Tổng</th>
                  <th className="px-3 py-2 text-right font-semibold">Ngân sách</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {actionKeys
                  .filter((k) => !selectedAction || selectedAction === k)
                  .map((key) => {
                    const row = snapshot.token_by_action[key];
                    const actionCacheRate = calcCacheHitRate(
                      row?.total_cached_tokens,
                      row?.total_input_tokens,
                      row?.cache_hit_rate,
                    );
                    return (
                      <tr key={key} className="hover:bg-surface-hover">
                        <td className="px-3 py-2 font-medium text-foreground">{actions[key]}</td>
                        <td className="px-2 py-2 text-right text-muted">
                          {formatInt(row?.samples)}
                        </td>
                        <td className="px-2 py-2 text-right">{formatInt(row?.avg_input_tokens)}</td>
                        <td className="px-2 py-2 text-right font-medium text-success">
                          {actionCacheRate !== null ? formatPercent(actionCacheRate) : '—'}
                        </td>
                        <td className="px-2 py-2 text-right">
                          {formatInt(row?.avg_output_tokens)}
                        </td>
                        <td className="px-2 py-2 text-right font-semibold">
                          {formatInt(row?.p95_total_tokens)}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2 text-right">
                          <span>{formatInt(row?.budget)}</span>
                          {row && row.over_budget > 0 && (
                            <span className="ml-2 inline-block rounded bg-danger-bg px-1.5 py-0.5 text-[10px] font-semibold text-danger">
                              {row.over_budget} vượt
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
              </tbody>
            </table>
          </div>
        </section>

        {/* Latency P50 & P95 Chart + Distribution Table */}
        <section className={card} aria-labelledby="chart-latency-heading">
          <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
            <div>
              <h2 id="chart-latency-heading" className="text-base font-bold text-foreground">
                Latency P50 &amp; P95 (Tổng thể &amp; Từng tác vụ)
              </h2>
              <p className="text-xs text-muted">
                Tính bằng phân vị rời rạc nearest-rank trên các lượt hoàn tất (không nội suy)
              </p>
            </div>
            <button
              type="button"
              onClick={() => onSelectFocus('latency')}
              className="text-xs font-semibold text-primary hover:underline"
            >
              Xem lượt chậm nhất
            </button>
          </div>

          {snapshot.summary.latency_samples > 0 ? (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={latencyChartData}
                  margin={{ top: 8, right: 12, left: 0, bottom: 4 }}
                >
                  <CartesianGrid
                    strokeDasharray="3 3"
                    stroke="var(--border-strong)"
                    vertical={false}
                  />
                  <XAxis
                    dataKey="name"
                    tick={{ fill: 'var(--muted)', fontSize: 12 }}
                    axisLine={{ stroke: 'var(--border-strong)' }}
                    tickLine={false}
                  />
                  <YAxis
                    tick={{ fill: 'var(--muted)', fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                    unit="s"
                  />
                  <Tooltip
                    cursor={{ fill: 'var(--item-hover)', opacity: 0.6 }}
                    content={({ active, payload }) => {
                      if (!active || !payload?.length) return null;
                      const item = payload[0].payload as (typeof latencyChartData)[number];
                      return (
                        <div className="rounded-xl border border-border-strong bg-surface p-3 text-xs shadow-lift tabular-nums">
                          <p className="font-semibold text-foreground">
                            {item.name} · n={formatInt(item.samples)} lượt
                          </p>
                          <p className="mt-1 flex justify-between gap-4">
                            <span className="text-muted">P50 (Trung vị):</span>
                            <strong>{formatDuration(item.p50_ms)}</strong>
                          </p>
                          <p className="flex justify-between gap-4">
                            <span className="text-muted">P95:</span>
                            <strong className="text-primary">{formatDuration(item.p95_ms)}</strong>
                          </p>
                        </div>
                      );
                    }}
                  />
                  <Legend
                    wrapperStyle={{ fontSize: '12px', paddingTop: '6px' }}
                    formatter={(v) => (v === 'p50_s' ? 'P50 Trung vị (giây)' : 'P95 (giây)')}
                  />
                  <Bar
                    dataKey="p50_s"
                    fill="var(--success)"
                    radius={[4, 4, 0, 0]}
                    maxBarSize={36}
                  />
                  <Bar
                    dataKey="p95_s"
                    fill="var(--primary)"
                    radius={[4, 4, 0, 0]}
                    maxBarSize={36}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <EmptyChart message="Chưa có lượt hoàn tất (thành công hoặc thất bại) để tính Latency P95." />
          )}

          {/* Exact latency statistical table */}
          <div className="mt-4 overflow-x-auto rounded-xl border border-border">
            <table className="w-full text-left text-xs tabular-nums">
              <thead className="border-b border-border bg-background text-muted">
                <tr>
                  <th className="px-3 py-2 font-semibold">Phạm vi</th>
                  <th className="px-2 py-2 text-right font-semibold">n</th>
                  <th className="px-2 py-2 text-right font-semibold">Min</th>
                  <th className="px-2 py-2 text-right font-semibold">P50</th>
                  <th className="px-2 py-2 text-right font-semibold">P95</th>
                  <th className="px-3 py-2 text-right font-semibold">Max</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                <tr className="bg-primary-light/30 font-medium">
                  <td className="px-3 py-2 text-foreground">Tổng thể</td>
                  <td className="px-2 py-2 text-right text-muted">
                    {formatInt(snapshot.latency_breakdown.overall.samples)}
                  </td>
                  <td className="px-2 py-2 text-right">
                    {formatDuration(snapshot.latency_breakdown.overall.min_ms)}
                  </td>
                  <td className="px-2 py-2 text-right">
                    {formatDuration(snapshot.latency_breakdown.overall.p50_ms)}
                  </td>
                  <td className="px-2 py-2 text-right font-bold text-primary">
                    {formatDuration(snapshot.latency_breakdown.overall.p95_ms)}
                  </td>
                  <td className="px-3 py-2 text-right">
                    {formatDuration(snapshot.latency_breakdown.overall.max_ms)}
                  </td>
                </tr>
                {actionKeys
                  .filter((k) => !selectedAction || selectedAction === k)
                  .map((key) => {
                    const stat = snapshot.latency_breakdown.by_action[key];
                    return (
                      <tr key={key} className="hover:bg-surface-hover">
                        <td className="px-3 py-2 text-foreground">{actions[key]}</td>
                        <td className="px-2 py-2 text-right text-muted">
                          {formatInt(stat?.samples)}
                        </td>
                        <td className="px-2 py-2 text-right">{formatDuration(stat?.min_ms)}</td>
                        <td className="px-2 py-2 text-right">{formatDuration(stat?.p50_ms)}</td>
                        <td className="px-2 py-2 text-right font-semibold">
                          {formatDuration(stat?.p95_ms)}
                        </td>
                        <td className="px-3 py-2 text-right">{formatDuration(stat?.max_ms)}</td>
                      </tr>
                    );
                  })}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      {/* Row 2: Run Outcomes Timeline + Tool Reliability & Guardrails */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Outcomes Timeline */}
        <section className={`${card} lg:col-span-5`} aria-labelledby="chart-timeline-heading">
          <div className="mb-3">
            <h2 id="chart-timeline-heading" className="text-base font-bold text-foreground">
              Lượt chạy &amp; Kết quả theo thời gian
            </h2>
            <p className="text-xs text-muted">Phân bố chính xác theo trạng thái xử lý của Agent</p>
          </div>

          {snapshot.timeline.length > 0 ? (
            <div className="h-60 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={snapshot.timeline}
                  margin={{ top: 8, right: 8, left: -12, bottom: 4 }}
                >
                  <CartesianGrid
                    strokeDasharray="3 3"
                    stroke="var(--border-strong)"
                    vertical={false}
                  />
                  <XAxis
                    dataKey="label"
                    tick={{ fill: 'var(--muted)', fontSize: 11 }}
                    axisLine={{ stroke: 'var(--border-strong)' }}
                    tickLine={false}
                  />
                  <YAxis
                    allowDecimals={false}
                    tick={{ fill: 'var(--muted)', fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip
                    cursor={{ fill: 'var(--item-hover)', opacity: 0.6 }}
                    contentStyle={{
                      backgroundColor: 'var(--surface)',
                      borderColor: 'var(--border-strong)',
                      borderRadius: '12px',
                      fontSize: '12px',
                    }}
                  />
                  <Legend
                    wrapperStyle={{ fontSize: '11px', paddingTop: '6px' }}
                    formatter={(v) =>
                      v === 'success'
                        ? 'Thành công'
                        : v === 'error'
                          ? 'Thất bại'
                          : v === 'blocked'
                            ? 'Bị chặn'
                            : 'Đang chờ'
                    }
                  />
                  <Bar dataKey="success" stackId="s" fill="var(--success)" maxBarSize={28} />
                  <Bar dataKey="blocked" stackId="s" fill="var(--warning)" maxBarSize={28} />
                  <Bar dataKey="pending" stackId="s" fill="var(--muted)" maxBarSize={28} />
                  <Bar
                    dataKey="error"
                    stackId="s"
                    fill="var(--danger)"
                    radius={[4, 4, 0, 0]}
                    maxBarSize={28}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <EmptyChart message="Chưa có lượt chạy trong khoảng thời gian đã chọn." />
          )}
        </section>

        {/* Tool Health Table */}
        <section className={`${card} lg:col-span-4`} aria-labelledby="tools-health-heading">
          <div className="mb-3 flex items-center justify-between gap-2">
            <div>
              <h2
                id="tools-health-heading"
                className="flex items-center gap-1.5 text-base font-bold text-foreground"
              >
                <Wrench className="size-4 text-primary" aria-hidden="true" />
                Tool
              </h2>
              <p className="text-xs text-muted">Sắp xếp theo số lỗi giảm dần để ưu tiên sửa</p>
            </div>
            {failingTools.length > 0 && (
              <span className="rounded-full bg-danger-bg px-2.5 py-0.5 text-xs font-semibold text-danger tabular-nums">
                {failingTools.length} tool có lỗi
              </span>
            )}
          </div>

          {toolMetrics.length > 0 ? (
            <div className="max-h-60 overflow-auto rounded-xl border border-border">
              <table className="w-full text-left text-xs tabular-nums">
                <thead className="sticky top-0 border-b border-border bg-background text-muted">
                  <tr>
                    <th className="px-3 py-2 font-semibold">Tool</th>
                    <th className="px-2 py-2 text-right font-semibold">Lỗi/Gọi</th>
                    <th className="px-2 py-2 text-right font-semibold">Tỷ lệ</th>
                    <th className="px-2 py-2 text-right font-semibold">P95</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {toolMetrics.map((tool) => (
                    <tr
                      key={tool.name}
                      className={
                        tool.errors > 0
                          ? 'cursor-pointer hover:bg-danger-bg/40'
                          : 'hover:bg-surface-hover'
                      }
                      onClick={() => {
                        if (tool.errors > 0) onSelectFocus('tool_errors', tool.name);
                      }}
                    >
                      <td className="px-3 py-2">
                        <code
                          className="block max-w-[140px] truncate font-mono font-semibold text-foreground"
                          title={tool.name}
                        >
                          {tool.name}
                        </code>
                        {Object.keys(tool.error_codes).length > 0 && (
                          <span className="text-[10px] text-danger">
                            {Object.entries(tool.error_codes)
                              .map(([c, n]) => `${c}×${n}`)
                              .join(', ')}
                          </span>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-2 py-2 text-right">
                        <span className={tool.errors > 0 ? 'font-bold text-danger' : 'text-muted'}>
                          {formatInt(tool.errors)}
                        </span>
                        /{formatInt(tool.calls)}
                      </td>
                      <td
                        className={`whitespace-nowrap px-2 py-2 text-right font-semibold ${tool.errors > 0 ? 'text-danger' : 'text-success'}`}
                      >
                        {formatPercent(tool.error_rate)}
                      </td>
                      <td className="whitespace-nowrap px-2 py-2 text-right text-muted">
                        {formatDuration(tool.p95_duration_ms)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="flex h-52 flex-col items-center justify-center rounded-xl border border-dashed border-border-strong bg-background px-4 text-center">
              <CheckCircle2 className="size-6 text-success" aria-hidden="true" />
              <p className="mt-2 text-xs text-muted">
                Chưa ghi nhận lần gọi tool nào trong phạm vi này.
              </p>
            </div>
          )}
        </section>

        {/* Guardrails & Pending Approvals */}
        <section className={`${card} lg:col-span-3`} aria-labelledby="guardrails-heading">
          <div className="mb-3">
            <h2
              id="guardrails-heading"
              className="flex items-center gap-1.5 text-base font-bold text-foreground"
            >
              <ShieldAlert className="size-4 text-warning" aria-hidden="true" />
              Kiểm soát &amp; Chờ duyệt
            </h2>
            <p className="text-xs text-muted">Guardrails &amp; kịch bản chờ ứng viên duyệt</p>
          </div>

          <div className="space-y-2.5 text-xs">
            <button
              type="button"
              onClick={() => onSelectFocus('blocked')}
              className="w-full rounded-xl border border-border-strong bg-background p-2.5 text-left tabular-nums hover:bg-surface-hover"
            >
              <span className="block text-[11px] text-muted">Backend chặn</span>
              <span className="mt-0.5 block text-lg font-bold text-foreground">
                {formatInt(snapshot.summary.blocked)}
              </span>
            </button>

            {guardFlags.length > 0 && (
              <div className="rounded-xl border border-border bg-background p-2.5">
                <p className="font-semibold text-foreground">Phân loại chặn</p>
                <ul className="mt-1 space-y-1">
                  {guardFlags.map(([flag, count]) => (
                    <li key={flag} className="flex justify-between gap-2 tabular-nums">
                      <span className="text-muted">{guardFlagLabels[flag] ?? flag}</span>
                      <strong className="text-warning">{formatInt(count)}</strong>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="rounded-xl border border-border bg-background p-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-foreground">
                  Chờ duyệt ({formatInt(snapshot.summary.awaiting_approval)})
                </span>
                {snapshot.approvals.length > 0 && onJumpToApprovals && (
                  <button
                    type="button"
                    onClick={onJumpToApprovals}
                    className="font-semibold text-primary hover:underline"
                  >
                    Xem phiên
                  </button>
                )}
              </div>
              {snapshot.approvals.length > 0 ? (
                <ul className="mt-2 max-h-28 space-y-1.5 overflow-auto">
                  {snapshot.approvals.slice(0, 6).map((item, idx) => (
                    <li
                      key={`${item.role}-${item.created_at}-${idx}`}
                      className="flex items-center justify-between gap-2 border-t border-border pt-1.5 first:border-0 first:pt-0"
                    >
                      <span className="min-w-0 truncate font-medium text-foreground">
                        {item.role} · {levels[item.level] ?? item.level}
                      </span>
                      <span className="inline-flex shrink-0 items-center gap-1 text-[11px] text-warning tabular-nums">
                        <Clock3 className="size-3" aria-hidden="true" />
                        {formatAge(snapshot.updated_at - (item.ready_at ?? item.created_at))}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-1 text-muted">Không có kịch bản nào đang chờ duyệt.</p>
              )}
            </div>

            {snapshot.summary.incomplete_tokens > 0 && (
              <button
                type="button"
                onClick={() => onSelectFocus('incomplete_tokens')}
                className="flex w-full items-center gap-2 rounded-xl border border-warning/40 bg-warning-bg p-2.5 text-left text-warning hover:opacity-90"
              >
                <AlertTriangle className="size-4 shrink-0" aria-hidden="true" />
                <span>
                  <strong>{formatInt(snapshot.summary.incomplete_tokens)}</strong> lượt thiếu usage
                  từ model (nhấn để kiểm tra)
                </span>
              </button>
            )}
          </div>
        </section>
      </div>

      {/* Row 3: Post-Coding Debrief Diversity & Source Breakdown (Exact DB counts) */}
      {snapshot.coding_review_stats &&
        snapshot.coding_review_stats.questions_llm +
          snapshot.coding_review_stats.questions_ast +
          snapshot.coding_review_stats.explanations_graded >
          0 && (
          <section className={card} aria-labelledby="coding-review-diversity-heading">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2
                  id="coding-review-diversity-heading"
                  className="flex items-center gap-1.5 text-base font-bold text-foreground"
                >
                  <Code2 className="size-4 text-primary" aria-hidden="true" />
                  Đa dạng câu hỏi &amp; Chấm giải thích sau Code Sandbox
                </h2>
                <p className="text-xs text-muted">
                  Thống kê thực tế số câu hỏi sinh bằng LLM theo ngữ cảnh vs AST fallback và phân bố
                  góc độ phỏng vấn
                </p>
              </div>
              <div className="flex flex-wrap gap-2 text-xs tabular-nums">
                <span className="rounded-lg bg-primary-light px-2.5 py-1 font-semibold text-primary">
                  LLM theo ngữ cảnh: {formatInt(snapshot.coding_review_stats.questions_llm)}
                </span>
                <span className="rounded-lg bg-secondary px-2.5 py-1 font-semibold text-foreground">
                  AST fallback: {formatInt(snapshot.coding_review_stats.questions_ast)}
                </span>
                <span className="rounded-lg bg-success-bg px-2.5 py-1 font-semibold text-success">
                  Đã chấm giải thích: {formatInt(snapshot.coding_review_stats.explanations_graded)}
                </span>
              </div>
            </div>

            {Object.keys(snapshot.coding_review_stats.categories).length > 0 && (
              <div className="mt-3 flex flex-wrap gap-2">
                {Object.entries(snapshot.coding_review_stats.categories)
                  .sort((a, b) => b[1] - a[1])
                  .map(([cat, count]) => (
                    <div
                      key={cat}
                      className="inline-flex items-center gap-2 rounded-xl border border-border-strong bg-background px-3 py-1.5 text-xs tabular-nums"
                    >
                      <span className="font-medium text-foreground">
                        {codingReviewCategoryLabels[cat] ?? cat}
                      </span>
                      <span className="rounded-md bg-primary-light px-1.5 py-0.5 font-bold text-primary">
                        {formatInt(count)}
                      </span>
                    </div>
                  ))}
              </div>
            )}
          </section>
        )}
    </div>
  );
}
