'use client';

import { useT, type Message } from '@/lib/i18n';
import type { InterviewKind } from '@/lib/interview-options';
import { useEffect, useState } from 'react';
import { AlertCircle, Lightbulb, Loader2 } from 'lucide-react';

const TIPS: Message[] = [
  'Chọn một dự án trong CV mà bạn hiểu rõ. Bạn đã chịu trách nhiệm phần nào và kết quả cụ thể là gì?',
  'Nghĩ về một quyết định kỹ thuật khó. Bạn đã cân nhắc những phương án nào trước khi chọn?',
  'Nhớ lại một lỗi bạn từng xử lý. Dấu hiệu nào đã giúp bạn tìm ra nguyên nhân?',
];
const USUAL_SECONDS = 60;

/** Waiting for the questions: what happens, how long it usually takes, how long it has taken. */
export function PreparingPanel({
  failed,
  kind,
  busy,
  onRetry,
}: {
  failed: boolean;
  kind: InterviewKind;
  busy: boolean;
  onRetry: () => void;
}) {
  const t = useT();
  const [tip, setTip] = useState(0);
  const [waited, setWaited] = useState(0);

  useEffect(() => {
    if (failed) return;
    setWaited(0);
    const started = Date.now();
    const timer = setInterval(() => setWaited(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => clearInterval(timer);
  }, [failed]);

  return (
    <section aria-labelledby="prepare-title" className="grid sm:grid-cols-[3fr_2fr]">
      <div className="space-y-4 p-5 sm:p-6">
        <div role="status">
          <h2
            id="prepare-title"
            className="flex items-center gap-3 text-balance text-2xl font-bold"
          >
            {failed ? (
              <AlertCircle className="h-5 w-5 shrink-0 text-warning" aria-hidden="true" />
            ) : (
              <Loader2
                className="h-5 w-5 shrink-0 text-primary motion-safe:animate-spin"
                aria-hidden="true"
              />
            )}
            {failed
              ? t('Chưa soạn được câu hỏi')
              : kind === 'live_code' || kind === 'system_design'
                ? t('AI đang chọn bài cho bạn')
                : t('AI đang soạn câu hỏi cho riêng bạn')}
          </h2>
          <p className="mt-2 leading-relaxed text-muted">
            {failed
              ? t('CV và mô tả công việc vẫn còn, bạn chỉ cần thử lại.')
              : kind === 'behavioral'
                ? t(
                    'AI đọc CV và các kỹ năng mềm trong mô tả công việc, rồi chọn chủ đề cần hỏi. Bạn được xem các chủ đề trước khi bắt đầu.',
                  )
                : kind === 'live_code'
                  ? t(
                      'AI chọn bài toán hợp với cấp độ của bạn và chưa làm lần nào, rồi xem mô tả công việc cần gì về thuật toán.',
                    )
                  : kind === 'system_design'
                    ? t(
                        'AI chọn bài thiết kế hợp với vai trò, cấp độ của bạn và chưa làm lần nào, rồi xem mô tả công việc cần gì về thiết kế hệ thống.',
                      )
                    : t(
                        'AI đọc CV, mô tả công việc và mã nguồn GitHub (nếu CV có liên kết), rồi chọn chủ đề cần hỏi. Bạn được xem các chủ đề trước khi bắt đầu.',
                      )}
          </p>
        </div>
        {failed ? (
          <button
            type="button"
            disabled={busy}
            onClick={onRetry}
            className="ui-btn ui-btn-primary px-7"
          >
            {t('Thử lại')}
          </button>
        ) : (
          <div>
            <div aria-hidden="true" className="h-1.5 overflow-hidden rounded-full bg-secondary">
              <div className="progress-sweep h-full w-1/3 rounded-full bg-primary" />
            </div>
            <p className="mt-2 text-[13px] tabular-nums text-muted">
              {waited <= USUAL_SECONDS
                ? t('Thường mất 15–60 giây · đã chờ {0} giây', waited)
                : t('Lâu hơn thường lệ, AI vẫn đang làm · đã chờ {0} giây', waited)}
            </p>
          </div>
        )}
      </div>
      <aside className="flex flex-col items-start justify-between gap-4 border-t border-white/10 p-5 sm:border-l sm:border-t-0 sm:p-6">
        <h3 className="flex items-center gap-2 text-sm font-semibold">
          <Lightbulb className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
          {t('Khởi động trong lúc chờ')}
        </h3>
        <p aria-live="polite" className="text-sm leading-relaxed">
          {t(TIPS[tip])}
        </p>
        <button
          type="button"
          onClick={() => setTip((i) => (i + 1) % TIPS.length)}
          className="min-h-9 rounded text-sm text-muted underline underline-offset-4 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          {t('Gợi ý khác')}
        </button>
      </aside>
    </section>
  );
}
