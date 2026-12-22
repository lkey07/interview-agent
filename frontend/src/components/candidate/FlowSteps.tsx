import { useT, type Message } from '@/lib/i18n';

const steps: Message[] = ['Đồng ý', 'Tài liệu', 'Duyệt kịch bản', 'Phỏng vấn'];

/** Chỉ dẫn vị trí, cố ý để mờ: không phải nút bấm. */
export function FlowSteps({ current }: { current: number }) {
  const t = useT();
  return (
    <ol
      aria-label={t('Các bước của phiên')}
      className="grid grid-cols-4 gap-2 text-xs sm:text-sm font-medium text-muted"
    >
      {steps.map((label, index) => {
        const done = index < current;
        const active = index === current;
        return (
          <li key={label} aria-current={active ? 'step' : undefined} className="min-w-0">
            <span
              aria-hidden="true"
              className={`block h-1.5 rounded-full transition-colors duration-500 ${
                done || active ? 'bg-primary' : 'bg-secondary'
              }`}
            />
            <span
              className={`mt-1.5 block truncate ${active ? 'font-semibold text-foreground' : ''}`}
            >
              {index + 1}. {t(label)}
              {done && <span className="sr-only"> {t('(đã xong)')}</span>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
