import { useT } from '@/lib/i18n';
import type { InterviewKind } from '@/lib/interview-options';
import { RoomPicture } from '@/components/ui/Room';
import type { ReactNode } from 'react';
import { Loader2 } from 'lucide-react';

/** The result tab until the graders are done. */
export function GradingPanel({
  stalled,
  kind,
}: {
  /** Shown instead of the progress when every automatic retry was used. */
  stalled: ReactNode;
  kind: InterviewKind;
}) {
  const t = useT();
  return (
    <div className="px-4 sm:px-6">
      <RoomPicture kind={kind} className="relative -mx-4 h-[42vh] min-h-64 sm:-mx-6" />
      <section className="relative mx-auto -mt-16 max-w-2xl space-y-3 rounded-3xl bg-surface p-6 shadow-lift sm:p-8">
        <h2 className="flex items-center gap-3 text-2xl font-bold">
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
              {kind === 'behavioral'
                ? t(
                    'Thường mất dưới một phút: nhiều giám khảo AI chấm từng câu chuyện rồi viết nhận xét. Kết quả sẽ tự hiện ở đây.',
                  )
                : kind === 'live_code'
                  ? t(
                      'Thường mất dưới một phút: code của bạn được chạy với các test ẩn, rồi AI đọc lại cả buổi và viết nhận xét. Kết quả sẽ tự hiện ở đây.',
                    )
                  : kind === 'system_design'
                    ? t(
                        'Thường mất dưới một phút: AI đọc lại cả buổi, tìm chỗ nói sai rồi chấm bốn mặt. Kết quả sẽ tự hiện ở đây.',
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
    </div>
  );
}
