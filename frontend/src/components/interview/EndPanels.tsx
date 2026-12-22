import { useT } from '@/lib/i18n';
import type { ReactNode } from 'react';
import { Loader2 } from 'lucide-react';

/** The result tab until the graders are done. */
export function GradingPanel({
  stalled,
  stories,
  onOpenCoding,
}: {
  /** Shown instead of the progress when every automatic retry was used. */
  stalled: ReactNode;
  /** A behavioural interview: there are no facts to check. */
  stories: boolean;
  /** Absent once the coding part is open. */
  onOpenCoding?: () => void;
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
      {onOpenCoding && (
        <p className="text-sm text-muted">
          {t('Trong lúc chờ, bạn có thể')}{' '}
          <button
            type="button"
            onClick={onOpenCoding}
            className="font-medium text-primary underline underline-offset-4"
          >
            {t('làm thêm bài lập trình')}
          </button>
          .
        </p>
      )}
    </section>
  );
}

/** Before the coding part: what it is and how long it takes. The clock starts with the button. */
export function CodingIntro({
  minutes,
  opening,
  disabled,
  onStart,
  onSkip,
}: {
  minutes?: number | null;
  opening: boolean;
  disabled: boolean;
  onStart: () => void;
  onSkip: () => void;
}) {
  const t = useT();
  return (
    <section className="ui-card mx-auto max-w-2xl space-y-3 p-5 sm:p-6">
      <h2 className="text-lg font-semibold">{t('Bài lập trình (không bắt buộc)')}</h2>
      <p className="text-sm leading-relaxed text-muted">
        {t(
          'Viết Python và chạy thử ngay trên trang, nộp bài rồi giải thích vài dòng mã của bạn. Điểm phỏng vấn không phụ thuộc phần này.',
        )}
      </p>
      <p className="text-sm">
        {minutes != null && (
          <>
            {t('Bạn có')} <span className="font-semibold">{t('{0} phút', minutes)}</span>.{' '}
          </>
        )}
        {t('Đồng hồ chỉ chạy khi bạn bấm “Bắt đầu làm bài”.')}
      </p>
      <div className="flex flex-col-reverse gap-2 pt-1 sm:flex-row sm:justify-end">
        <button type="button" onClick={onSkip} className="ui-btn ui-btn-secondary">
          {t('Bỏ qua, xem kết quả')}
        </button>
        <button
          type="button"
          disabled={disabled}
          onClick={onStart}
          className="ui-btn ui-btn-primary"
        >
          {opening ? t('Đang mở…') : t('Bắt đầu làm bài')}
        </button>
      </div>
    </section>
  );
}
