'use client';

import { useT } from '@/lib/i18n';
import React, { useId, useState } from 'react';
import {
  AudioLines,
  Check,
  ChevronRight,
  Clock,
  Cpu,
  Loader2,
  Wrench,
  Workflow,
  X,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import {
  STATUS_LABELS,
  TYPE_LABELS,
  currentLabel,
  formatDuration,
  stepLabel,
  turnDuration,
} from '@/lib/trace';
import type { TraceStatus, TraceStep, TraceType } from '@/types/interview';

const TYPE_ICONS: Record<TraceType, LucideIcon> = {
  tool: Wrench,
  model: Cpu,
  workflow: Workflow,
};

function StatusIcon({ status }: { status: TraceStatus }) {
  const common = 'h-3.5 w-3.5';
  if (status === 'running')
    return <Loader2 className={`${common} animate-spin text-primary`} aria-hidden="true" />;
  if (status === 'ok') return <Check className={`${common} text-success`} aria-hidden="true" />;
  if (status === 'error') return <X className={`${common} text-danger`} aria-hidden="true" />;
  return <Clock className={`${common} text-warning`} aria-hidden="true" />;
}

const PROBLEM_STYLE: Partial<Record<TraceStatus, string>> = {
  error: 'text-danger',
  timeout: 'text-warning',
  cancelled: 'text-warning',
};

function TraceStepList({ steps }: { steps: TraceStep[] }) {
  const t = useT();
  const attempts = Math.max(1, ...steps.map((step) => step.attempt));
  return (
    <ol
      aria-label={t('Các bước đã thực hiện')}
      className="mt-1 border-t border-border-strong py-1 text-xs sm:min-w-[22rem]"
    >
      {steps.map((step, index) => {
        const TypeIcon = TYPE_ICONS[step.type];
        const isRoot = step.depth === 0;
        return (
          <React.Fragment key={step.spanId}>
            {attempts > 1 && (index === 0 || steps[index - 1].attempt !== step.attempt) && (
              <li className="px-1.5 pb-0.5 pt-2 font-semibold text-muted">
                {t('Lần xử lý {0}', step.attempt)}
              </li>
            )}
            <li
              className={`flex items-center gap-2 rounded px-1.5 py-1 ${isRoot ? 'bg-surface-hover' : ''}`}
              style={{ marginLeft: `${Math.min(step.depth, 3) * 0.875}rem` }}
            >
              <StatusIcon status={step.status} />
              <span
                className={`min-w-0 flex-1 truncate text-foreground ${isRoot ? 'font-medium' : ''}`}
                title={t(TYPE_LABELS[step.type])}
              >
                {stepLabel(step, step.status === 'running' ? 'running' : 'done', t)}
              </span>
              {PROBLEM_STYLE[step.status] && (
                <span className={`shrink-0 ${PROBLEM_STYLE[step.status]}`}>
                  {t(STATUS_LABELS[step.status])}
                </span>
              )}
              <span className="inline-flex shrink-0 items-center gap-1 text-muted">
                <TypeIcon className="h-3 w-3" aria-hidden="true" />
                <span className="hidden sm:inline">{t(TYPE_LABELS[step.type])}</span>
              </span>
              <span className="w-12 shrink-0 text-right tabular-nums text-muted">
                {step.durationMs !== null ? formatDuration(step.durationMs) : '…'}
              </span>
            </li>
          </React.Fragment>
        );
      })}
    </ol>
  );
}

/**
 * One line, one behaviour for a turn's trace: the whole line toggles the full step history.
 * While the agent works the line names the step in progress; afterwards it summarises the turn.
 */
function TraceRow({
  steps,
  label,
  leading,
  tone = 'text-muted',
}: {
  steps: TraceStep[];
  label: string;
  leading: React.ReactNode;
  tone?: string;
}) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const expandable = steps.length > 0;
  const content = (
    <>
      {expandable && (
        <ChevronRight
          className={`h-4 w-4 shrink-0 transition-transform ${open ? 'rotate-90' : ''}`}
          aria-hidden="true"
        />
      )}
      {leading}
      <span>{label}</span>
    </>
  );
  return (
    <div className="text-[13px]">
      {expandable ? (
        <button
          type="button"
          onClick={() => setOpen(!open)}
          aria-expanded={open}
          aria-controls={panelId}
          className={`inline-flex min-h-9 items-center gap-2 rounded text-left underline-offset-4 hover:text-foreground hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${tone}`}
        >
          {content}
        </button>
      ) : (
        <span className={`inline-flex min-h-9 items-center gap-2 ${tone}`}>{content}</span>
      )}
      <div id={panelId} hidden={!open}>
        {open && <TraceStepList steps={steps} />}
      </div>
    </div>
  );
}

/** The wait line of a turn in flight: the real step as soon as the first event arrives. */
export function LiveTrace({ steps }: { steps: TraceStep[] }) {
  const t = useT();
  return (
    <li role="status" className="w-fit max-w-full rounded-xl border border-border-strong px-3 py-1">
      <TraceRow
        steps={steps}
        label={
          currentLabel(steps, t) ?? (steps.length ? t('Đang xử lý…') : t('Đang chờ agent trả lời…'))
        }
        leading={
          <AudioLines className="h-4 w-4 shrink-0 animate-pulse text-primary" aria-hidden="true" />
        }
      />
    </li>
  );
}

/** The same line once the turn is over; kept under the reply (or error) it belongs to. */
export function TraceDisclosure({
  steps,
  failed = false,
}: {
  steps: TraceStep[];
  failed?: boolean;
}) {
  const t = useT();
  if (steps.length === 0) return null;
  const total = formatDuration(turnDuration(steps));
  return (
    <TraceRow
      steps={steps}
      tone={failed ? 'text-warning' : 'text-muted'}
      leading={null}
      label={t(
        '{0} · {1} bước{2}',
        failed ? t('Lượt xử lý gặp lỗi') : t('AI đã làm gì'),
        steps.length,
        total ? ` · ${total}` : '',
      )}
    />
  );
}
