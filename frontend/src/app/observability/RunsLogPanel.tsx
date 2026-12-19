'use client';

import { ChevronRight, Cpu, Filter, Wrench } from 'lucide-react';
import {
  calcCacheHitRate,
  formatDateTime,
  formatDuration,
  formatInt,
  formatPercent,
} from './format';
import {
  actions,
  codingReviewCategoryLabels,
  focusGroups,
  focusLabels,
  guardFlagLabels,
  modelFailureReasons,
  statusLabels,
  statusStyles,
  type Focus,
  type Run,
  type Snapshot,
} from './types';

type Props = {
  snapshot: Snapshot | null;
  loading: boolean;
  error: boolean;
  focus: Focus;
  selectedTool: string;
  selectedModel: string;
  selectedReason: string;
  onSelectFocus: (focus: Focus, tool?: string) => void;
  onModelChange: (model: string) => void;
  onReasonChange: (reason: string) => void;
  onPageChange: (page: number) => void;
  onInspectRun: (run: Run) => void;
};

const selectClass =
  'min-h-10 rounded-xl border border-border-strong bg-surface px-3 text-sm text-foreground outline-none focus:border-primary focus:ring-2 focus:ring-focus-ring';

const quickFilters: { id: Focus; label: string }[] = [
  { id: 'all', label: 'Tất cả' },
  { id: 'error', label: 'Thất bại' },
  { id: 'over_budget', label: 'Vượt token' },
  { id: 'latency', label: 'Chậm nhất' },
  { id: 'tool_errors', label: 'Lỗi tool' },
  { id: 'model_errors', label: 'Lỗi model' },
  { id: 'blocked', label: 'Backend chặn' },
];

export function RunsLogPanel({
  snapshot,
  loading,
  error,
  focus,
  selectedTool,
  selectedModel,
  selectedReason,
  onSelectFocus,
  onModelChange,
  onReasonChange,
  onPageChange,
  onInspectRun,
}: Props) {
  const summary = snapshot?.summary;
  const models = snapshot?.model_error_filters?.models ?? [];
  const reasons = snapshot?.model_error_filters?.reasons ?? [];

  return (
    <section
      id="agent-runs"
      aria-labelledby="runs-log-heading"
      className="rounded-2xl border border-border-strong bg-surface"
    >
      {/* Header & Controls */}
      <div className="space-y-3 border-b border-border-strong p-4 sm:px-5">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 id="runs-log-heading" className="text-base font-bold text-foreground">
              Nhật ký Lượt chạy (Model-verified)
            </h2>
            {summary && (
              <p className="mt-0.5 text-xs text-muted tabular-nums">
                Tổng <strong className="text-foreground">{formatInt(summary.total)}</strong> lượt
                {summary.success_rate !== null && (
                  <>
                    {' · '}
                    <strong className="text-foreground">
                      {formatPercent(summary.success_rate)}
                    </strong>{' '}
                    thành công ({formatInt(summary.success)}/
                    {formatInt(summary.success + summary.error)})
                  </>
                )}
                {focus !== 'all' && snapshot && (
                  <>
                    {' · '}
                    <span className="font-semibold text-primary">
                      {formatInt(snapshot.matching_runs)} khớp bộ lọc
                    </span>
                  </>
                )}
              </p>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex items-center gap-1.5 text-xs text-muted">
              <Filter className="size-3.5" aria-hidden="true" />
              <select
                aria-label="Lọc lượt chạy theo tiêu chí"
                value={focus}
                onChange={(e) => onSelectFocus(e.target.value as Focus, '')}
                className={selectClass}
              >
                <option value="all">{focusLabels.all}</option>
                {focusGroups.map(({ label, options }) => (
                  <optgroup key={label} label={label}>
                    {options.map((id) => (
                      <option key={id} value={id}>
                        {focusLabels[id]}
                      </option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </div>
            {focus !== 'all' && (
              <button
                type="button"
                onClick={() => onSelectFocus('all', '')}
                className="min-h-10 rounded-xl px-2.5 text-xs font-semibold text-primary hover:bg-item-hover"
              >
                Bỏ lọc
              </button>
            )}
          </div>
        </div>

        {/* Quick filter chips */}
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Bộ lọc nhanh">
          {quickFilters.map((chip) => {
            const active = focus === chip.id;
            return (
              <button
                key={chip.id}
                type="button"
                aria-pressed={active}
                onClick={() => onSelectFocus(active && chip.id !== 'all' ? 'all' : chip.id, '')}
                className={`rounded-full border px-3 py-1 text-xs font-semibold transition-colors ${
                  active
                    ? 'border-primary bg-primary text-primary-foreground'
                    : 'border-border-strong bg-background text-muted hover:bg-surface-hover hover:text-foreground'
                }`}
              >
                {chip.label}
              </button>
            );
          })}
        </div>

        {/* Sub-filters for model errors */}
        {focus === 'model_errors' && (
          <div className="grid gap-2 rounded-xl border border-border bg-background p-3 sm:grid-cols-2">
            <label className="flex flex-col gap-1 text-xs font-medium text-muted">
              Model gặp lỗi
              <select
                value={selectedModel}
                onChange={(e) => onModelChange(e.target.value)}
                className={selectClass}
              >
                <option value="">Tất cả model</option>
                {selectedModel && !models.includes(selectedModel) && (
                  <option value={selectedModel}>{selectedModel}</option>
                )}
                {models.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-xs font-medium text-muted">
              Loại lỗi
              <select
                value={selectedReason}
                onChange={(e) => onReasonChange(e.target.value)}
                className={selectClass}
              >
                <option value="">Tất cả loại lỗi</option>
                {selectedReason && !reasons.includes(selectedReason) && (
                  <option value={selectedReason}>
                    {modelFailureReasons[selectedReason] ?? selectedReason}
                  </option>
                )}
                {reasons.map((r) => (
                  <option key={r} value={r}>
                    {modelFailureReasons[r] ?? r}
                  </option>
                ))}
              </select>
            </label>
          </div>
        )}

        {selectedTool && (
          <div className="flex items-center gap-2 text-xs text-muted">
            <span>
              Đang lọc theo tool{' '}
              <code className="font-mono font-semibold text-foreground">{selectedTool}</code>
            </span>
            <button
              type="button"
              onClick={() => onSelectFocus('tool_errors', '')}
              className="font-semibold text-primary hover:underline"
            >
              Xem mọi tool lỗi
            </button>
          </div>
        )}
      </div>

      {/* Table */}
      <div aria-busy={loading} className="overflow-x-auto">
        {snapshot?.runs.length ? (
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border-strong bg-background text-xs font-semibold text-muted">
              <tr>
                <th className="px-4 py-2.5">Thời gian</th>
                <th className="px-3 py-2.5">Tác vụ</th>
                <th className="px-3 py-2.5">Trạng thái</th>
                <th className="px-3 py-2.5 text-right">Thời lượng</th>
                <th className="px-3 py-2.5 text-right">Token Input</th>
                <th className="px-3 py-2.5 text-right">Token Output</th>
                <th className="px-3 py-2.5 text-right">Tổng / Ngân sách</th>
                <th className="px-3 py-2.5 text-right">Xác thực / Tool</th>
                <th className="w-8 px-2 py-2.5" />
              </tr>
            </thead>
            <tbody className="divide-y divide-border tabular-nums">
              {snapshot.runs.map((run) => {
                const toolErrors = run.tools.reduce((acc, t) => acc + t.errors, 0);
                const statusLabel =
                  run.guard_source === 'backend'
                    ? 'Backend chặn'
                    : run.recovered
                      ? 'Đã phục hồi'
                      : run.success_with_issues
                        ? 'Hoàn tất có sự cố'
                        : statusLabels[run.status];

                const confirmedTotal =
                  run.confirmed_total_tokens ??
                  run.confirmed_input_tokens + run.confirmed_output_tokens;
                const runCacheRate = calcCacheHitRate(
                  run.confirmed_cached_tokens,
                  run.confirmed_input_tokens,
                  run.cache_hit_rate,
                );

                return (
                  <tr
                    key={run.id}
                    onClick={() => onInspectRun(run)}
                    className="cursor-pointer transition-colors hover:bg-surface-hover"
                  >
                    <td className="whitespace-nowrap px-4 py-3 text-xs text-muted">
                      {formatDateTime(run.started_at)}
                    </td>
                    <td className="px-3 py-3">
                      <span className="font-semibold text-foreground">{actions[run.action]}</span>
                      {run.coding_review_meta?.stage && (
                        <span className="block text-[11px] text-primary">
                          {run.coding_review_meta.stage === 'question'
                            ? `Sinh câu hỏi · ${codingReviewCategoryLabels[run.coding_review_meta.category ?? ''] ?? run.coding_review_meta.category ?? ''} (${run.coding_review_meta.source_type === 'llm' ? 'LLM' : 'AST'})`
                            : 'Chấm giải thích'}
                        </span>
                      )}
                      {run.error_code && (
                        <code className="block text-[11px] text-danger">{run.error_code}</code>
                      )}
                      {run.guard_flag ? (
                        <span className="block text-[11px] text-warning">
                          {guardFlagLabels[run.guard_flag] ?? run.guard_flag}
                          {run.guard_detail?.malicious_score != null
                            ? ` (${run.guard_detail.malicious_score.toFixed(2)})`
                            : ''}
                        </span>
                      ) : run.guard_detail?.malicious_score != null ? (
                        <span className="block text-[11px] text-success">
                          Guard an toàn ({run.guard_detail.malicious_score.toFixed(2)})
                        </span>
                      ) : null}
                    </td>
                    <td className="px-3 py-3">
                      <span
                        className={`inline-block whitespace-nowrap rounded-md px-2 py-0.5 text-xs font-semibold ${
                          run.success_with_issues && !run.recovered
                            ? statusStyles.pending
                            : statusStyles[run.status]
                        }`}
                      >
                        {statusLabel}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-right font-medium text-foreground">
                      {formatDuration(run.duration_ms)}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-right">
                      <span className="font-medium text-foreground">
                        {run.confirmed_usage_calls > 0 ? formatInt(run.confirmed_input_tokens) : '—'}
                      </span>
                      {(run.confirmed_cached_tokens ?? 0) > 0 && (
                        <span className="block text-[10px] text-success">
                          Cache {formatInt(run.confirmed_cached_tokens)}
                          {runCacheRate !== null ? ` (${formatPercent(runCacheRate)})` : ''}
                        </span>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-right font-medium text-foreground">
                      {run.confirmed_usage_calls > 0
                        ? formatInt(run.confirmed_output_tokens)
                        : '—'}
                    </td>
                    <td className="whitespace-nowrap px-3 py-3 text-right">
                      <span
                        className={`font-medium ${
                          run.token_status === 'over_budget'
                            ? 'font-semibold text-danger'
                            : 'text-foreground'
                        }`}
                      >
                        {run.confirmed_usage_calls > 0 ? formatInt(confirmedTotal) : '—'}
                      </span>
                      {run.token_budget !== null && !run.guard_source && (
                        <span className="text-[11px] text-muted">
                          {' '}
                          / {formatInt(run.token_budget)}
                        </span>
                      )}
                      {run.token_status === 'over_budget' && (
                        <span className="block text-[10px] font-semibold text-danger">
                          Vượt ngân sách
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-3 text-right text-xs">
                      <div className="inline-flex flex-col items-end gap-0.5">
                        {run.usage_calls > 0 ? (
                          <span
                            className={`inline-flex items-center gap-1 ${
                              run.tokens_fully_confirmed ? 'text-success' : 'text-warning'
                            }`}
                          >
                            <Cpu className="size-3" aria-hidden="true" />
                            {formatInt(run.confirmed_usage_calls)}/{formatInt(run.usage_calls)} call
                          </span>
                        ) : (
                          <span className="text-muted">0 call</span>
                        )}
                        {run.tools.length > 0 && (
                          <span
                            className={`inline-flex items-center gap-1 ${
                              toolErrors > 0 ? 'font-semibold text-danger' : 'text-muted'
                            }`}
                          >
                            <Wrench className="size-3" aria-hidden="true" />
                            {run.tools.reduce((acc, t) => acc + t.calls, 0)}
                            {toolErrors > 0 ? ` (${toolErrors} lỗi)` : ''}
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-2 py-3 text-right text-muted">
                      <ChevronRight className="size-4" aria-hidden="true" />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : (
          <p className="px-5 py-10 text-center text-sm text-muted">
            {loading
              ? 'Đang tải danh sách lượt chạy…'
              : error && !snapshot
                ? 'Chưa tải được danh sách lượt chạy.'
                : 'Không có lượt chạy nào phù hợp bộ lọc.'}
          </p>
        )}
      </div>

      {/* Pagination */}
      {snapshot && snapshot.page_count > 1 && (
        <nav
          aria-label="Phân trang lượt chạy"
          className="flex items-center justify-between gap-2 border-t border-border-strong px-4 py-3 text-xs sm:px-5"
        >
          <span className="text-muted tabular-nums">
            Trang <strong className="text-foreground">{snapshot.page}</strong> /{' '}
            {snapshot.page_count} ({formatInt(snapshot.matching_runs)} lượt)
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => onPageChange(snapshot.page - 1)}
              disabled={snapshot.page <= 1 || loading}
              className="min-h-9 rounded-lg border border-border-strong px-3 font-semibold text-foreground hover:bg-item-hover disabled:opacity-50"
            >
              Trang trước
            </button>
            <button
              type="button"
              onClick={() => onPageChange(snapshot.page + 1)}
              disabled={snapshot.page >= snapshot.page_count || loading}
              className="min-h-9 rounded-lg border border-border-strong px-3 font-semibold text-foreground hover:bg-item-hover disabled:opacity-50"
            >
              Trang sau
            </button>
          </div>
        </nav>
      )}
    </section>
  );
}
