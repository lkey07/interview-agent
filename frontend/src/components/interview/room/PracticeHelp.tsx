import { Lightbulb, Undo2 } from 'lucide-react';
import { useT } from '@/lib/i18n';
import { WithCode } from '../ReportParts';

/** Practice mode: hints for the question being asked, and taking back the last answer. */
export function PracticeHelp({
  hints,
  hintsLeft,
  canRedo,
  loadingHint,
  disabled,
  onHint,
  onRedo,
}: {
  hints: string[];
  hintsLeft: number;
  canRedo: boolean;
  loadingHint: boolean;
  disabled: boolean;
  onHint: () => void;
  onRedo: () => void;
}) {
  const t = useT();
  return (
    <div className="max-w-[62ch] space-y-2">
      {hints.length > 0 && (
        <ol aria-label={t('Gợi ý')} className="space-y-1.5">
          {hints.map((hint, index) => (
            <li
              key={index}
              className="flex gap-2 rounded-xl bg-warning-bg px-3 py-2 text-sm leading-relaxed"
            >
              <Lightbulb className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
              <span>
                <WithCode>{hint}</WithCode>
              </span>
            </li>
          ))}
        </ol>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {hintsLeft > 0 ? (
          <button
            type="button"
            onClick={onHint}
            disabled={disabled}
            className="ui-btn ui-btn-secondary min-h-9 px-3 text-sm"
          >
            <Lightbulb className="h-4 w-4" aria-hidden="true" />
            {loadingHint
              ? t('Đang nghĩ gợi ý…')
              : t('Xin gợi ý (còn {0}, trừ 0,5 điểm)', hintsLeft)}
          </button>
        ) : (
          hints.length > 0 && (
            <p className="text-[13px] text-muted">{t('Câu này đã dùng hết gợi ý.')}</p>
          )
        )}
        {canRedo && (
          <button
            type="button"
            onClick={onRedo}
            disabled={disabled}
            className="ui-btn ui-btn-secondary min-h-9 px-3 text-sm"
          >
            <Undo2 className="h-4 w-4" aria-hidden="true" />
            {t('Làm lại câu trả lời vừa rồi')}
          </button>
        )}
      </div>
    </div>
  );
}
