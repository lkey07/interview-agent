import { useT, type Message } from '@/lib/i18n';
import React from 'react';
import { Check, X } from 'lucide-react';
import type { FactCheck } from '@/types/interview';

const SOURCE_LABELS: Record<FactCheck['sources'][number]['kind'], Message> = {
  docs: 'Tài liệu',
  code: 'Mã nguồn của bạn',
  run: 'Kết quả chạy thử',
};

/** Statements of an answer that the AI verified before grading, each with its source. */
export function FactChecks({ checks }: { checks: FactCheck[] }) {
  const t = useT();
  if (checks.length === 0) return null;
  return (
    <div className="mt-2.5">
      <p className="text-xs font-semibold text-foreground">{t('Đã kiểm chứng')}</p>
      <ul className="mt-1 space-y-2.5 text-[13px] leading-relaxed">
        {checks.map((check, index) => {
          const correct = check.verdict === 'correct';
          const Icon = correct ? Check : X;
          return (
            <li key={index} className="flex gap-2">
              <Icon
                className={`mt-0.5 h-4 w-4 shrink-0 ${correct ? 'text-success' : 'text-danger'}`}
                aria-hidden="true"
              />
              <div className="min-w-0 [overflow-wrap:anywhere]">
                <p>
                  <span className={`font-medium ${correct ? 'text-success' : 'text-danger'}`}>
                    {correct ? t('Đúng') : t('Chưa đúng')}:
                  </span>{' '}
                  “{check.claim}”
                </p>
                <p className="text-muted">{check.explanation}</p>
                {check.sources.map((source, position) => (
                  <details key={position} className="mt-0.5 text-xs text-muted">
                    <summary className="cursor-pointer">
                      {t(SOURCE_LABELS[source.kind])}: {source.title}
                    </summary>
                    <blockquote className="mt-1 whitespace-pre-wrap border-l-2 border-border-strong pl-2">
                      {source.quote}
                    </blockquote>
                    {source.url?.startsWith('https://') && (
                      <a
                        href={source.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="underline underline-offset-2 hover:text-foreground"
                      >
                        {t('Mở nguồn ↗')}
                      </a>
                    )}
                  </details>
                ))}
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
