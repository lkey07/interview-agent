'use client';

import { CircleAlert } from 'lucide-react';
import { useMonitoring, type Run, type Step } from './data';
import { formatDuration, formatInt } from './format';
import { BLOCKED_REASONS, errorName, isProblem, reasonName, stepName } from './labels';

const KINDS = [
  { kind: 'model_call', label: 'Gọi mô hình', color: 'var(--chart-1)' },
  { kind: 'tool_call', label: 'Dùng công cụ', color: 'var(--chart-2)' },
  { kind: 'step', label: 'Cả một bước', color: 'var(--muted)' },
];
const colorOf = (kind: string) =>
  KINDS.find((item) => item.kind === kind)?.color ?? 'var(--chart-bad)';

type Row = { step: Step; depth: number; whole: boolean };

/** Every step right below the one it belongs to, how deep it lies, and whether it is made of others. */
function nested(steps: Step[]): Row[] {
  const ids = new Set(steps.map((step) => step.id).filter(Boolean));
  const below = (parent: string | null, depth: number): Row[] =>
    steps
      .filter((step) => (step.parent && ids.has(step.parent) ? step.parent : null) === parent)
      .flatMap((step) => {
        const parts = step.id ? below(step.id, depth + 1) : [];
        return [{ step, depth, whole: step.kind === 'step' || parts.length > 0 }, ...parts];
      });
  return below(null, 0);
}

/** What went wrong in a step, and what is worth knowing about it. */
function about(step: Step): { problem: string | null; facts: string } {
  const {
    id: _id,
    parent: _parent,
    kind: _kind,
    name: _name,
    status,
    start_ms: _start,
    ms: _ms,
    error,
    reason,
    model,
    attempt,
    input_tokens,
    output_tokens,
    cached_tokens,
    requested,
    found,
    ...others
  } = step;
  const bad = isProblem(step);
  const facts = [
    model && `${model}${attempt && attempt > 1 ? `, lần gọi ${attempt}` : ''}`,
    input_tokens &&
      `${formatInt(input_tokens)} token vào${cached_tokens ? ` (${formatInt(cached_tokens)} từ bộ nhớ đệm)` : ''}, ${formatInt(output_tokens ?? 0)} ra`,
    requested !== undefined && `tìm được ${found}/${requested}`,
    status === 'cancelled' && reasonName('cancelled'),
    !bad && reason,
    ...Object.entries(others).map(([key, value]) => `${key}: ${[value].flat().join(', ')}`),
  ];
  return {
    problem: bad ? (reason ? reasonName(reason) : errorName(error ?? step.status)) : null,
    facts: facts.filter(Boolean).join(' · '),
  };
}

export function RunDetails({ id }: { id: number }) {
  const { data: run, failed } = useMonitoring<Run>(`/runs/${id}`);
  if (!run)
    return (
      <p role="status" className="px-4 pb-5 text-sm text-muted sm:px-5">
        {failed ? 'Không mở được lượt này.' : 'Đang mở…'}
      </p>
    );
  const length = Math.max(
    1,
    run.duration_ms,
    ...run.steps.map((step) => Math.max(0, step.start_ms) + step.ms),
  );
  const place = (ms: number) => `${(Math.max(0, ms) / length) * 100}%`;
  return (
    <div className="space-y-4 px-4 pb-5 sm:px-5">
      {run.blocked && (
        <div className="rounded-xl bg-warning-bg px-4 py-3 text-sm">
          <p className="font-semibold text-warning">
            {BLOCKED_REASONS[run.blocked.reason] ?? run.blocked.reason}
            {run.blocked.score !== null &&
              run.blocked.threshold !== null &&
              ` (điểm ${run.blocked.score}, chặn từ ${run.blocked.threshold})`}
          </p>
          <blockquote className="mt-1 whitespace-pre-wrap break-words">
            {run.blocked.text}
          </blockquote>
        </div>
      )}
      {run.steps.length === 0 ? (
        <p className="text-sm text-muted">Lượt này không có bước nào được ghi lại.</p>
      ) : (
        <div>
          <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
            {KINDS.map(({ kind, label, color }) => (
              <span key={kind} className="inline-flex items-center gap-1.5">
                <span
                  className={kind === 'step' ? 'h-1 w-4 rounded-full' : 'h-2.5 w-4 rounded-sm'}
                  style={{ background: color }}
                />
                {label}
              </span>
            ))}
          </p>
          <ol className="mt-2">
            {nested(run.steps).map(({ step, depth, whole }, index) => {
              const { problem, facts } = about(step);
              return (
                <li
                  key={index}
                  className="grid gap-x-5 gap-y-1 border-t border-border py-2 sm:grid-cols-2"
                >
                  <div
                    className="min-w-0"
                    style={{ paddingLeft: `${Math.min(depth, 5) * 0.9}rem` }}
                  >
                    <p className="text-[13px] font-medium leading-snug">{stepName(step.name)}</p>
                    {problem && (
                      <p className="mt-0.5 flex items-start gap-1 text-xs text-danger">
                        <CircleAlert className="mt-px h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                        Hỏng: {problem}
                      </p>
                    )}
                    {facts && <p className="mt-0.5 break-words text-xs text-muted">{facts}</p>}
                  </div>
                  <div className="flex items-center gap-3">
                    <div aria-hidden="true" className="relative h-2.5 flex-1">
                      <span className="absolute inset-x-0 top-1/2 h-px bg-border" />
                      <span
                        className={`absolute min-w-[3px] ${
                          whole ? 'top-[3px] h-1 rounded-full' : 'h-2.5 rounded-sm'
                        }`}
                        style={{
                          left: `min(${place(step.start_ms)}, calc(100% - 3px))`,
                          width: place(step.ms),
                          background: colorOf(whole ? 'step' : step.kind),
                        }}
                      />
                    </div>
                    <span className="w-20 shrink-0 text-right text-xs tabular-nums text-muted">
                      {step.kind === 'error' ? '' : formatDuration(step.ms)}
                    </span>
                  </div>
                </li>
              );
            })}
          </ol>
        </div>
      )}
    </div>
  );
}
