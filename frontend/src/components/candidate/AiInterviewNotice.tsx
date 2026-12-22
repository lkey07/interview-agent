'use client';

import { useT } from '@/lib/i18n';
import Link from 'next/link';
import { useEffect, useRef, type ReactNode } from 'react';
import { processing, purposes, recordedText, retention } from '@/lib/data-notice';
import { audioNotice, BROWSER_SPEECH, type SpeechCapabilities } from '@/lib/speech';

function useHeadingFocus() {
  const ref = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'instant' });
    ref.current?.focus({ preventScroll: true });
  }, []);
  return ref;
}

function Term({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id}>
      <h2 id={id} className="font-sans text-sm font-semibold text-foreground">
        {title}
      </h2>
      <div className="mt-1.5 space-y-1.5">{children}</div>
    </section>
  );
}

const list = 'list-disc space-y-1 pl-5';

type NoticeProps = {
  /** Where speech runs (backend capabilities): the audio terms depend on it. */
  speech?: SpeechCapabilities;
  /** Đã có tài liệu được gửi lên trong lần này, không được nói là "chưa lưu gì". */
  alreadySent: boolean;
  agreeDisabled?: boolean;
  onAgree: () => void;
  onDecline: () => void;
};

export function AiInterviewNotice({
  speech = BROWSER_SPEECH,
  alreadySent,
  agreeDisabled = false,
  onAgree,
  onDecline,
}: NoticeProps) {
  const t = useT();
  const heading = useHeadingFocus();
  const audio = audioNotice(speech, t);

  return (
    <article className="rise-in">
      <h1
        ref={heading}
        tabIndex={-1}
        className="text-balance text-3xl font-bold leading-tight text-foreground outline-none sm:text-4xl sm:leading-tight"
      >
        {t('Bạn sẽ được phỏng vấn bởi AI')}
      </h1>
      <p className="mt-3 leading-relaxed text-muted">
        {t(
          'Không có người phỏng vấn thật. Mô hình AI đặt câu hỏi, hỏi tiếp theo câu trả lời của bạn và chấm điểm. Điểm số và nhận xét có thể sai, hãy xem đó là gợi ý để luyện tập.',
        )}
      </p>
      {/* Bốn ý bắt buộc hiện ngay, không cần cuộn trong khung bên dưới. */}
      <dl className="ui-card mt-5 grid gap-x-8 gap-y-3 p-5 text-sm leading-relaxed text-muted sm:grid-cols-2 sm:p-6">
        {[
          [
            t('Ghi lại'),
            t(
              'nội dung chữ và số liệu sử dụng, gắn với tài khoản email của bạn, {0}.',
              audio.summary.trim().replace(/[;,.]$/, ''),
            ),
          ],
          [t('Dùng để'), t('soạn câu hỏi, phỏng vấn, chấm điểm, theo dõi tiến bộ và vận hành.')],
          [t('Gửi tới'), t('nhà cung cấp AI bên thứ ba.')],
          [t('Lưu bao lâu'), t('tuỳ loại dữ liệu, phần lớn 90 ngày; một số chưa tự xoá.')],
        ].map(([term, text]) => (
          <div key={term}>
            <dt className="font-semibold text-foreground">{term}</dt>
            <dd>{text}</dd>
          </div>
        ))}
      </dl>

      <div
        role="region"
        tabIndex={0}
        aria-label={t('Điều khoản dữ liệu')}
        className="mt-4 h-[30vh] min-h-40 space-y-4 overflow-y-auto rounded-3xl border-2 border-border-strong p-5 text-sm leading-relaxed text-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
      >
        <Term id="notice-data" title={t('1. Dữ liệu được ghi lại')}>
          <p>{t('Văn bản và số liệu:')}</p>
          <ul className={list}>
            {recordedText.map((item) => (
              <li key={item}>{t(item)}</li>
            ))}
          </ul>
          <p>{audio.detail}</p>
        </Term>

        <Term id="notice-purpose" title={t('2. Dùng vào việc gì')}>
          <ul className={list}>
            {purposes.map(({ title, text }) => (
              <li key={title}>
                {t(title)}: {t(text)}
              </li>
            ))}
          </ul>
        </Term>

        <Term id="notice-retention" title={t('3. Lưu bao lâu')}>
          <ul className={list}>
            {retention.map(({ data, period, detail }) => (
              <li key={data}>
                {t(data)}: {t(period).toLowerCase()}
                {detail ? ` (${t(detail)})` : ''}.
              </li>
            ))}
          </ul>
          <p>
            {t(
              'Đăng nhập rồi vào trang Tiến bộ, bạn xoá được hồ sơ tiến bộ, hoặc xoá tài khoản (cần mật khẩu). Xoá tài khoản sẽ xoá các phiên, bài lập trình, chữ trích từ tài liệu và dữ liệu trong cơ sở dữ liệu gắn với tài khoản; không xoá tệp nhật ký trên máy chủ, bản nháp trên thiết bị hay bản bên thứ ba đang giữ. Chưa xoá riêng được từng phiên hoặc tài liệu, và chưa rút riêng được đồng ý đã ghi.',
            )}
          </p>
        </Term>

        <Term id="notice-processing" title={t('4. Ai xử lý và xem dữ liệu')}>
          <ul className={list}>
            {processing.map((item) => (
              <li key={item}>{t(item)}</li>
            ))}
          </ul>
        </Term>
      </div>

      <p className="mt-4 text-sm text-foreground">
        {t('Ở bước sau bạn chọn nói chuyện hoặc gõ chữ; micro chỉ bật khi bạn cho phép.')}
      </p>

      <p className="mt-2 text-sm text-muted">
        {alreadySent
          ? t(
              'Tài liệu đã gửi và đồng ý đã ghi ở lần này có thể vẫn được lưu, kể cả khi bạn từ chối.',
            )
          : t(
              'Nếu từ chối, không có dữ liệu nào của lần này được lưu. Dữ liệu từ trước vẫn giữ nguyên.',
            )}
      </p>
      <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <button type="button" onClick={onDecline} className="ui-btn ui-btn-secondary">
          {t('Từ chối')}
        </button>
        <button
          type="button"
          onClick={onAgree}
          disabled={agreeDisabled}
          className="ui-btn ui-btn-primary px-7 font-bold"
        >
          {t('Đồng ý và tiếp tục')}
        </button>
      </div>
    </article>
  );
}

export function DeclinedNotice({
  alreadySent,
  onReview,
}: {
  alreadySent: boolean;
  onReview: () => void;
}) {
  const t = useT();
  const heading = useHeadingFocus();

  return (
    <section className="rise-in max-w-xl">
      <h1
        ref={heading}
        tabIndex={-1}
        className="text-balance text-3xl font-bold leading-tight text-foreground outline-none sm:text-4xl sm:leading-tight"
      >
        {t('Bạn đã từ chối')}
      </h1>
      <p className="mt-3 leading-relaxed text-muted">
        {alreadySent
          ? t(
              'Phiên phỏng vấn không được tạo. Tài liệu bạn đã gửi và đồng ý đã ghi trong lần này có thể vẫn được lưu; hiện chỉ xoá được bằng cách xoá tài khoản tại trang Tiến bộ.',
            )
          : t(
              'Phiên phỏng vấn không được tạo. Không có dữ liệu nào của lần này được gửi đi hay được lưu. Tài khoản và dữ liệu từ trước vẫn giữ nguyên.',
            )}
      </p>
      <div className="mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <button type="button" onClick={onReview} className="ui-btn ui-btn-secondary">
          {t('Đọc lại thông báo')}
        </button>
        <Link href="/" className="ui-btn ui-btn-primary">
          {t('Về trang chủ')}
        </Link>
      </div>
    </section>
  );
}
