'use client';

import { useT } from '@/lib/i18n';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { Activity, Library, LogOut } from 'lucide-react';

type AuthUser = { id: string; email: string; role?: 'member' | 'admin' };

const adminLinks = [
  { key: 'observability', href: '/observability', label: 'Theo dõi hệ thống', icon: Activity },
  { key: 'knowledge', href: '/admin/knowledge-base', label: 'Ngân hàng câu hỏi', icon: Library },
] as const;

const row =
  'flex min-h-11 w-full items-center gap-3 rounded-xl px-3 text-left text-sm font-medium transition-colors hover:bg-item-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-50';

/** Who is signed in, the pages only an admin has, and the way out. */
export function AccountMenu({ active }: { active?: string }) {
  const t = useT();
  // undefined until the answer is in, so that a signed-in person never sees "Sign in" flash by.
  const [user, setUser] = useState<AuthUser | null>();
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void fetch('/api/v1/auth/me', { cache: 'no-store' })
      .then(async (res) => (res.ok ? res.json() : null))
      .catch(() => null)
      .then((data) => {
        if (!cancelled) setUser(data?.authenticated && data.user?.email ? data.user : null);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const handleLogout = async () => {
    setBusy(true);
    try {
      await fetch('/api/v1/auth/logout', { method: 'POST' });
    } finally {
      window.location.href = '/login';
    }
  };

  if (user === undefined) return <span className="h-9 w-9 shrink-0 sm:h-10 sm:w-10" />;
  if (!user)
    return (
      <Link
        href="/login"
        aria-current={active === 'login' ? 'page' : undefined}
        className="ui-btn ui-btn-secondary min-h-9 shrink-0 px-4 py-1.5 sm:min-h-10"
      >
        {t('Đăng nhập')}
      </Link>
    );
  return (
    <>
      <button
        type="button"
        popoverTarget="account-menu"
        aria-label={t('Tài khoản {0}', user.email)}
        title={user.email}
        className="ml-1 flex h-9 w-9 shrink-0 cursor-pointer items-center justify-center rounded-full bg-primary font-display font-bold uppercase text-primary-foreground transition-colors hover:bg-primary-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary sm:h-10 sm:w-10"
      >
        {user.email[0]}
      </button>
      {/* The header stays at the top of the window, so the menu has a fixed place under it. */}
      <div
        id="account-menu"
        popover="auto"
        className="inset-auto right-4 top-14 m-0 w-72 max-w-[calc(100vw-2rem)] rounded-2xl border border-border bg-surface p-2 text-foreground shadow-lift sm:right-[max(1.5rem,calc((100vw-72rem)/2+1.5rem))] md:top-16"
      >
        <p className="border-b border-border px-3 pb-3 pt-2 text-xs text-muted">
          {t('Đang đăng nhập bằng')}
          <span className="block text-sm font-semibold text-foreground [overflow-wrap:anywhere]">
            {user.email}
          </span>
        </p>
        <div className="pt-2">
          {user.role === 'admin' &&
            adminLinks.map(({ key, href, label, icon: Icon }) => (
              <Link
                key={key}
                href={href}
                aria-current={active === key ? 'page' : undefined}
                className={`${row} aria-[current=page]:bg-primary-light`}
              >
                <Icon aria-hidden="true" className="h-4 w-4 text-muted" />
                {t(label)}
              </Link>
            ))}
          <button type="button" disabled={busy} onClick={handleLogout} className={row}>
            <LogOut aria-hidden="true" className="h-4 w-4 text-muted" />
            {t('Đăng xuất')}
          </button>
        </div>
      </div>
    </>
  );
}
