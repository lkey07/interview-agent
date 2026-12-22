import { useT } from '@/lib/i18n';
import type { ReactNode } from 'react';
import { Loader2 } from 'lucide-react';

/** The result tab until the graders are done. */
export function GradingPanel({
  stalled,
  stories,
}: {
  /** Shown instead of the progress when every automatic retry was used. */
  stalled: ReactNode;
  /** A behavioural interview: there are no facts to check. */
  stories: boolean;
}) {
  const t = useT();
  return (
    <section className="ui-card mx-auto max-w-2xl space-y-3 p-5 sm:p-6">
      <h2 className="flex items-center gap-2.5 text-lg font-semibold">
        {!stalled && (
          <Loader2
            className="h-5 w-5 shrink-0 text-primary motion-safe:animate-spin"
            aria-hidden="true"
          />
        )}
        {stalled ? t('Chưa chấm xong') : t('AI đang chấm câu trả lời của bạn')}
      </h2>
      <div role="status" className="text-sm leading-relaxed text-muted">
        {stalled || (
          <p>
            {stories
              ? t(
                  'Thường mất dưới một phút: nhiều giám khảo AI chấm từng câu chuyện rồi viết nhận xét. Kết quả sẽ tự hiện ở đây.',
                )
              : t(
                  'Thường mất dưới một phút: AI kiểm chứng các ý kỹ thuật, nhiều giám khảo chấm độc lập rồi viết nhận xét. Kết quả sẽ tự hiện ở đây.',
                )}
          </p>
        )}
      </div>
      {!stalled && (
        <div aria-hidden="true" className="h-1.5 overflow-hidden rounded-full bg-secondary">
          <div className="progress-sweep h-full w-1/3 rounded-full bg-primary" />
        </div>
      )}
    </section>
  );
}
