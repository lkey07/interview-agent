'use client';

import { useRouter } from 'next/navigation';
import { useT } from '@/lib/i18n';
import { LANGUAGE_COOKIE } from '@/lib/i18n/translate';

/** Switches the interface between Vietnamese and English; what is typed on the page stays. */
export function LanguageToggle() {
  const t = useT();
  const router = useRouter();
  const next = t.language === 'en' ? 'vi' : 'en';

  return (
    <button
      type="button"
      lang={next}
      onClick={() => {
        document.cookie = `${LANGUAGE_COOKIE}=${next}; path=/; max-age=31536000; samesite=lax`;
        router.refresh();
      }}
      aria-label={next === 'en' ? 'Switch to English' : 'Chuyển sang tiếng Việt'}
      title={next === 'en' ? 'English' : 'Tiếng Việt'}
      className="inline-flex h-9 w-9 shrink-0 sm:h-10 sm:w-10 items-center justify-center rounded-full border border-border-strong bg-surface text-xs font-bold text-foreground transition-colors hover:bg-item-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
    >
      {next.toUpperCase()}
    </button>
  );
}
