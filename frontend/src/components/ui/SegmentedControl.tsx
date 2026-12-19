type Props<T extends string | number> = {
  label: string;
  options: readonly { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
  /** "ink" khi đặt trên khối tối. */
  tone?: 'light' | 'ink';
  disabled?: boolean;
};

/** Nhóm nút chọn một, ô được chọn trượt sang vị trí mới. */
export function SegmentedControl<T extends string | number>({
  label,
  options,
  value,
  onChange,
  tone = 'light',
  disabled,
}: Props<T>) {
  const index = options.findIndex((option) => option.value === value);
  const ink = tone === 'ink';

  return (
    <div
      role="group"
      aria-label={label}
      className={`relative grid rounded-full p-1 ${ink ? 'bg-ink-raised' : 'bg-secondary'}`}
      style={{ gridTemplateColumns: `repeat(${options.length}, minmax(0, 1fr))` }}
    >
      <span
        aria-hidden="true"
        className="absolute bottom-1 left-1 top-1 rounded-full border-2 border-primary bg-surface transition-transform duration-300 ease-out"
        style={{
          width: `calc((100% - 0.5rem) / ${options.length})`,
          transform: `translateX(${Math.max(index, 0) * 100}%)`,
        }}
      />
      {options.map((option) => {
        const selected = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            aria-pressed={selected}
            disabled={disabled}
            onClick={() => onChange(option.value)}
            className={`relative z-10 min-h-10 cursor-pointer whitespace-nowrap rounded-full px-1 text-xs font-semibold transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 disabled:cursor-not-allowed sm:text-sm forced-colors:aria-pressed:bg-[Highlight] forced-colors:aria-pressed:text-[HighlightText] forced-colors:aria-pressed:[forced-color-adjust:none] ${
              ink ? 'focus-visible:outline-accent' : 'focus-visible:outline-primary'
            } ${
              selected
                ? 'text-primary'
                : ink
                  ? 'text-ink-muted hover:text-ink-foreground'
                  : 'text-muted hover:text-foreground'
            }`}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
