const steps = ['Đồng ý', 'Tài liệu', 'Duyệt kịch bản', 'Phỏng vấn'];

/** Chỉ dẫn vị trí, cố ý để mờ: không phải nút bấm. */
export function FlowSteps({ current }: { current: number }) {
  return (
    <ol
      aria-label="Các bước của phiên"
      className="grid grid-cols-4 gap-2 text-xs font-medium text-muted"
    >
      {steps.map((label, index) => {
        const done = index < current;
        const active = index === current;
        return (
          <li key={label} aria-current={active ? 'step' : undefined} className="min-w-0">
            <span
              aria-hidden="true"
              className={`block h-1 rounded-full transition-colors duration-500 ${
                done || active ? 'bg-primary' : 'bg-secondary'
              }`}
            />
            <span
              className={`mt-1.5 block truncate ${active ? 'font-semibold text-foreground' : ''}`}
            >
              {index + 1}. {label}
              {done && <span className="sr-only"> (đã xong)</span>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
