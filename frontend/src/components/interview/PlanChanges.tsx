import { useT, type Message } from '@/lib/i18n';
import { toReader } from '@/lib/wording';
import { ChevronDown } from 'lucide-react';
import type { PlanChange } from '@/types/interview';
import { WithCode } from './ReportParts';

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
    <details className="group/changes ui-card rise-in">
      <summary className="flex min-h-12 cursor-pointer list-none items-center gap-3 rounded-2xl px-4 py-3 transition-colors hover:bg-item-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary sm:px-5 [&::-webkit-details-marker]:hidden">
        <span className="min-w-0 flex-1">
          <span className="block text-base font-semibold">
            {t('AI đã điều chỉnh buổi phỏng vấn theo câu trả lời của bạn')}
          </span>
          <span className="block text-[13px] text-muted">
            {t('{0} thay đổi so với kịch bản ban đầu', changes.length)}
          </span>
        </span>
        <ChevronDown
          className="h-4 w-4 shrink-0 text-muted transition-transform duration-200 group-open/changes:rotate-180"
          aria-hidden="true"
        />
      </summary>
      <ol className="space-y-3 px-4 pb-4 text-sm sm:px-5">
        {changes.map((change, index) => (
          <li key={index}>
            <p className="text-foreground">
              <span className="font-medium">{t(KIND_LABELS[change.kind])}:</span>{' '}
              <WithCode>{change.question_text}</WithCode>
            </p>
            <p className="mt-0.5 text-muted">
              {/* Reasons written before they were checked can still name a question by its ID. */}
              {toReader(change.reason).replace(/\s*\((?:[a-z]+-)+\d+\)/g, '')}
            </p>
          </li>
        ))}
      </ol>
    </details>
  );
}
