'use client';

import { useT } from '@/lib/i18n';
import { useEffect, useState } from 'react';
import { Code2, Info } from 'lucide-react';

type Language = 'python' | 'javascript' | 'typescript' | 'java' | 'sql';

const languages: { value: Language; label: string }[] = [
  { value: 'python', label: 'Python' },
  { value: 'javascript', label: 'JavaScript' },
  { value: 'typescript', label: 'TypeScript' },
  { value: 'java', label: 'Java' },
  { value: 'sql', label: 'SQL' },
];

export function SandboxDraftPanel({ sessionId }: { sessionId: string }) {
  const t = useT();
  const [language, setLanguage] = useState<Language>('python');
  const [code, setCode] = useState('');
  const [loadedKey, setLoadedKey] = useState<string | null>(null);
  const [canSave, setCanSave] = useState(true);
  const storageKey = `interview-sandbox-draft:${sessionId}`;

  useEffect(() => {
    setCode('');
    setLanguage('python');
    setCanSave(true);
    try {
      const saved = window.localStorage.getItem(storageKey);
      if (saved) {
        const draft: unknown = JSON.parse(saved);
        if (draft && typeof draft === 'object') {
          const stored = draft as { language?: string; code?: string };
          if (languages.some((item) => item.value === stored.language))
            setLanguage(stored.language as Language);
          if (typeof stored.code === 'string') setCode(stored.code);
        }
      }
    } catch {
      setCanSave(false);
    }
    setLoadedKey(storageKey);
  }, [storageKey]);

  useEffect(() => {
    if (loadedKey !== storageKey || !canSave) return;
    try {
      window.localStorage.setItem(storageKey, JSON.stringify({ language, code }));
    } catch {
      setCanSave(false);
    }
  }, [canSave, code, language, loadedKey, storageKey]);

  return (
    <section aria-label={t('Sandbox soạn mã')} className="ui-card overflow-hidden rounded-2xl">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-strong px-4 py-2">
        <div className="flex items-center gap-2">
          <Code2 className="h-4 w-4 text-muted" aria-hidden="true" />
          <h2 className="font-sans text-sm font-semibold text-foreground">{t('Bản nháp mã')}</h2>
        </div>
        <label className="flex items-center gap-2 text-[13px] text-muted">
          {t('Ngôn ngữ')}
          <select
            value={language}
            onChange={(event) => setLanguage(event.target.value as Language)}
            className="ui-field min-h-9 w-auto cursor-pointer rounded-lg px-2 py-1 text-[13px]"
          >
            {languages.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="flex items-start gap-2 border-b border-border-strong px-4 py-2 text-[13px] leading-relaxed text-muted">
        <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <p>
          {t(
            'Đây là nơi soạn mã tham khảo. Sandbox chưa chạy mã và nội dung ở đây chưa được gửi cho AI. Nếu muốn AI xem lời giải, hãy gửi mã qua tab Chat.',
          )}
        </p>
      </div>

      <div className="bg-ink p-2 text-ink-foreground sm:p-3">
        <label htmlFor="sandbox-draft-code" className="sr-only">
          {t('Nhập bản nháp mã')}
        </label>
        <textarea
          id="sandbox-draft-code"
          value={code}
          onChange={(event) => setCode(event.target.value)}
          spellCheck={false}
          placeholder={t('Viết mã của bạn tại đây…')}
          className="block h-[min(58vh,600px)] min-h-[340px] w-full resize-y rounded-lg bg-transparent p-2 font-mono text-sm leading-6 text-ink-foreground caret-accent outline-none placeholder:text-ink-muted focus-visible:ring-2 focus-visible:ring-accent"
        />
      </div>
      <div className="flex items-center gap-1.5 border-t border-border-strong px-4 py-1.5 text-xs text-muted">
        <span
          className={`h-1.5 w-1.5 shrink-0 rounded-full ${canSave ? 'bg-success' : 'bg-warning'}`}
          aria-hidden="true"
        />
        {canSave
          ? t('Bản nháp được lưu trên trình duyệt này.')
          : t('Bản nháp chỉ giữ trong trang hiện tại.')}
      </div>
    </section>
  );
}
