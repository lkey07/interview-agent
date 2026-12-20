import { useT, type Message } from '@/lib/i18n';
import React from 'react';
import type { PlanChange } from '@/types/interview';

const KIND_LABELS: Record<PlanChange['kind'], Message> = {
  add: 'Thêm câu hỏi',
  drop: 'Bỏ câu hỏi',
  move: 'Hỏi sớm hơn',
};

/** How the interviewer adapted the approved plan to the candidate's answers, and why. */
export function PlanChanges({ changes }: { changes: PlanChange[] }) {
  const t = useT();
  if (changes.length === 0) return null;
  return (
    <section
      aria-labelledby="plan-changes-title"
      className="mb-6 rounded-xl border border-border-strong bg-surface p-5"
    >
      <h2 id="plan-changes-title" className="text-base font-semibold text-foreground">
        {t('AI đã điều chỉnh buổi phỏng vấn theo câu trả lời của bạn')}
      </h2>
      <ol className="mt-3 space-y-3 text-sm">
        {changes.map((change, index) => (
          <li key={index}>
            <p className="text-foreground">
              <span className="font-medium">{t(KIND_LABELS[change.kind])}:</span>{' '}
              {change.question_text}
            </p>
            <p className="mt-0.5 text-muted">{change.reason}</p>
          </li>
        ))}
      </ol>
    </section>
  );
}
