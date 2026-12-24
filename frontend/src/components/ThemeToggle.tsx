'use client';

import { useT } from '@/lib/i18n';
import { useEffect, useState } from 'react';
import { Moon, Sun } from 'lucide-react';

type Props = {
  variant?: 'floating' | 'inline';
  className?: string;
};

export function ThemeToggle({ variant = 'inline', className = '' }: Props) {
  const t = useT();
  const [dark, setDark] = useState(false);

  // Có thể có nhiều nút cùng lúc, nên đọc trạng thái từ <html> thay vì giữ riêng.
  useEffect(() => {
    const root = document.documentElement;
    const sync = () => setDark(root.classList.contains('dark'));
    sync();
    const observer = new MutationObserver(sync);
    observer.observe(root, { attributes: true, attributeFilter: ['class'] });
    return () => observer.disconnect();
  }, []);

  const toggle = () => {
    const next = !document.documentElement.classList.contains('dark');
    document.documentElement.classList.toggle('dark', next);
    try {
      localStorage.setItem('interview_agent_theme', next ? 'dark' : 'light');
    } catch {}
  };

  const floating = variant === 'floating';
  const Icon = dark ? Sun : Moon;

  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={dark ? t('Chuyển sang giao diện sáng') : t('Chuyển sang giao diện tối')}
      title={dark ? t('Giao diện sáng') : t('Giao diện tối')}
      data-theme-floating={floating ? '' : undefined}
      className={`inline-flex items-center justify-center gap-2 rounded-full text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
        floating
          ? 'fixed bottom-5 right-5 z-40 h-11 bg-secondary px-4 text-foreground shadow-soft hover:bg-secondary-hover'
          : 'h-9 w-9 shrink-0 text-muted hover:bg-item-hover hover:text-foreground sm:h-10 sm:w-10'
      } ${className}`}
    >
      {/* key đổi theo giao diện để biểu tượng mới bật ra có hiệu ứng. */}
      <Icon key={dark ? 'sun' : 'moon'} className="pop-in h-4 w-4" aria-hidden="true" />
      {floating && <span className="hidden sm:inline">{dark ? t('Sáng') : t('Tối')}</span>}
    </button>
  );
}
