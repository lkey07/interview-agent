'use client';

import { useEffect, useRef, useState } from 'react';
import type { ContextStatusView } from '@/types/interview';

interface ContextStatusBadgeProps {
  status?: ContextStatusView | null;
}

export function ContextStatusBadge({ status }: ContextStatusBadgeProps) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    }
    if (open) {
      document.addEventListener('mousedown', handleClickOutside);
      return () => document.removeEventListener('mousedown', handleClickOutside);
    }
  }, [open]);

  if (!status) return null;

  const pct = Math.min(100, Math.max(0, status.utilization_pct));

  // Color classes based on utilization
  const badgeColors =
    pct >= 80
      ? 'border-danger bg-danger-bg text-danger'
      : pct >= 60
        ? 'border-warning bg-warning-bg text-warning'
        : 'border-border-strong bg-surface text-muted hover:bg-item-hover hover:text-foreground';

  const progressBg = pct >= 80 ? 'bg-danger' : pct >= 60 ? 'bg-warning' : 'bg-primary';

  return (
    <div ref={containerRef} className="relative inline-block text-left">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        title="Nhấp để xem chi tiết Context và Checkpoint"
        aria-expanded={open}
        className={`flex min-h-9 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium tabular-nums transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${badgeColors}`}
      >
        <span className="text-xs">⚡</span>
        <span>{pct}% Context</span>
        {status.is_compacted && (
          <span className="rounded bg-secondary px-1.5 py-0.5 text-[10px] font-semibold text-muted">
            v{status.checkpoint_version}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 z-50 mt-2 max-h-[calc(100dvh-9rem)] w-80 max-w-[calc(100vw-2rem)] space-y-3 overflow-y-auto rounded-xl border border-border-strong bg-surface p-3.5 text-[13px] text-foreground shadow-lift">
          <div className="flex items-center justify-between gap-2 border-b border-border-strong pb-2">
            <span className="text-sm font-semibold">Ngữ cảnh phiên phỏng vấn</span>
            {status.is_compacted ? (
              <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-success bg-success-bg px-2 py-0.5 text-[11px] font-medium text-success">
                Đã nén (v{status.checkpoint_version})
              </span>
            ) : (
              <span className="shrink-0 text-xs text-muted">Chưa nén</span>
            )}
          </div>

          {/* Token progress bar */}
          <div className="space-y-1.5">
            <div className="flex flex-wrap justify-between gap-1 text-xs text-muted">
              <span>Dung lượng Token</span>
              <span className="font-mono text-foreground">
                {status.current_tokens.toLocaleString()} / {status.max_tokens.toLocaleString()} (
                {pct}%)
              </span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-secondary">
              <div
                className={`h-full rounded-full transition-all duration-300 ${progressBg}`}
                style={{ width: `${pct}%` }}
              />
            </div>
          </div>

          {/* Details */}
          <div className="space-y-1.5 text-muted">
            <div className="flex justify-between gap-2">
              <span>Lần nén gần nhất:</span>
              <span className="font-medium text-foreground">
                {status.is_compacted ? `Turn ${status.compacted_turn}` : 'Chưa có'}
              </span>
            </div>
            <div className="flex justify-between gap-2">
              <span>Trần an toàn Agent Core:</span>
              <span className="font-mono text-foreground">{status.max_tokens} tokens</span>
            </div>
          </div>

          {/* Covered competencies */}
          <div className="space-y-2 border-t border-border-strong pt-3">
            <div className="text-xs font-semibold text-muted">Kỹ năng đã tóm tắt (Covered):</div>
            {status.covered_competencies && status.covered_competencies.length > 0 ? (
              <div className="flex flex-wrap gap-1.5">
                {status.covered_competencies.map((comp) => (
                  <span
                    key={comp}
                    className="rounded bg-secondary px-2 py-0.5 text-[11px] font-medium text-foreground [overflow-wrap:anywhere]"
                  >
                    {comp}
                  </span>
                ))}
              </div>
            ) : (
              <p className="text-xs italic text-muted">
                Chưa có phần nào được chuyển vào checkpoint.
              </p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
