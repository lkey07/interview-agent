import { Keyboard, Mic } from 'lucide-react';
import { useT } from '@/lib/i18n';

export type AnswerMode = 'voice' | 'text';

/** The first choice of the lobby: talk as in a call, or type. */
export function AnswerModeChoice({
  mode,
  voiceAvailable,
  onChange,
}: {
  mode: AnswerMode;
  voiceAvailable: boolean;
  onChange: (mode: AnswerMode) => void;
}) {
  const t = useT();
  const options = [
    {
      value: 'voice' as const,
      icon: Mic,
      title: t('Nói chuyện'),
      text: voiceAvailable
        ? t('AI đọc câu hỏi, bạn trả lời bằng giọng nói như một cuộc gọi.')
        : t('Trình duyệt này chưa dùng được. Hãy thử Chrome hoặc Edge, qua HTTPS.'),
      disabled: !voiceAvailable,
    },
    {
      value: 'text' as const,
      icon: Keyboard,
      title: t('Gõ chữ'),
      text: t('Đọc câu hỏi trên màn hình và gõ câu trả lời.'),
      disabled: false,
    },
  ];
  return (
    <fieldset>
      <legend className="text-sm font-semibold">{t('Bạn muốn trả lời bằng cách nào?')}</legend>
      <div className="mt-2 grid gap-2 sm:grid-cols-2">
        {options.map(({ value, icon: Icon, title, text, disabled }) => (
          <label
            key={value}
            className={`flex gap-3 rounded-2xl border p-4 transition-colors has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-primary ${
              mode === value
                ? 'border-primary bg-primary-light'
                : 'border-border-strong hover:bg-item-hover'
            } ${disabled ? 'cursor-not-allowed' : 'cursor-pointer'}`}
          >
            <input
              type="radio"
              name="answer-mode"
              value={value}
              checked={mode === value}
              disabled={disabled}
              onChange={() => onChange(value)}
              className="sr-only"
            />
            <Icon className="mt-0.5 h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
            <span>
              <span className="block text-sm font-semibold">{title}</span>
              <span className="mt-0.5 block text-[13px] leading-relaxed text-muted">{text}</span>
            </span>
          </label>
        ))}
      </div>
      <p className="mt-2 text-[13px] text-muted">{t('Đổi được bất cứ lúc nào trong buổi.')}</p>
    </fieldset>
  );
}
