'use client';

import { useT, type Message } from '@/lib/i18n';
import Link from 'next/link';
import { useEffect, useState, type ReactNode } from 'react';
import { Activity, Library, LogOut } from 'lucide-react';

type AuthUser = {
  id: string;
  email: string;
  role?: 'member' | 'admin';
};

type NavLink = {
  key: string;
  href: string;
  label: Message;
  compactLabel?: Message;
};

type Props = {
  items: NavLink[];
  active?: string;
  /** Nằm cuối cụm tài khoản, ví dụ nút đổi giao diện. */
  children?: ReactNode;
};

const adminLink: NavLink = { key: 'observability', href: '/observability', label: 'Giám sát' };
// UC-11: hàng đợi duyệt câu hỏi và audit log của MCP server interview-kb.
const knowledgeLink: NavLink = {
  key: 'knowledge',
  href: '/admin/knowledge-base',
  label: 'Ngân hàng câu hỏi',
  compactLabel: 'Câu hỏi',
};

const pill =
  'flex min-h-10 items-center justify-center gap-1.5 whitespace-nowrap rounded-full px-1 text-center text-xs font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary min-[360px]:px-2 lg:text-sm';

const pillTone = (current: boolean) =>
  current
    ? 'bg-primary-light text-primary'
    : 'text-muted hover:bg-item-hover hover:text-foreground';

const activeDot = <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-current" />;

/**
 * Điều hướng và tài khoản của SiteHeader. Trả về hai ô của lưới header (nav và cụm tài khoản)
 * để trên điện thoại cụm tài khoản lên hàng trên, còn liên kết nằm ở hàng dưới.
 */
export function AuthStatusNav({ items, active, children }: Props) {
  const t = useT();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void fetch('/api/v1/auth/me', { cache: 'no-store' })
      .then(async (res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (!cancelled && data?.authenticated && data?.user?.email) {
          setUser(data.user);
        }
      })
      .catch(() => undefined);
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

  const links = user?.role === 'admin' ? [...items, adminLink, knowledgeLink] : items;

  return (
    <>
      <nav
        aria-label={t('Điều hướng chính')}
        className="col-span-2 col-start-1 row-start-2 flex items-center gap-0.5 overflow-x-auto min-[360px]:gap-1 md:col-span-1 md:col-start-2 md:row-start-1"
      >
        {links.map(({ key, href, label, compactLabel }) => (
          <Link
            key={key}
            href={href}
            aria-current={active === key ? 'page' : undefined}
            className={`${pill} flex-auto md:flex-none lg:px-3 xl:px-4 ${pillTone(active === key)}`}
          >
            {active === key && activeDot}
            {key === adminLink.key && (
              <Activity aria-hidden="true" className="hidden size-4 lg:block" />
            )}
            {key === knowledgeLink.key && (
              <Library aria-hidden="true" className="hidden size-4 lg:block" />
            )}
            <span className={compactLabel ? 'lg:hidden' : undefined}>
              {t(compactLabel ?? label)}
            </span>
            {compactLabel && <span className="hidden lg:inline">{t(label)}</span>}
          </Link>
        ))}
      </nav>
      <div className="col-start-2 row-start-1 flex min-w-0 items-center justify-end gap-1 md:col-start-3">
        {user ? (
          <>
            <span
              title={user.email}
              // Với admin, thanh đã đủ liên kết nên không còn chỗ cho email (nút đăng xuất vẫn ghi).
              className={`ui-chip hidden min-w-0 max-w-[170px] ${user.role === 'admin' ? '' : 'md:inline-flex'}`}
            >
              <span className="truncate">{user.email}</span>
            </span>
            <button
              type="button"
              disabled={busy}
              onClick={handleLogout}
              title={t('Đăng xuất ({0})', user.email)}
              className={`${pill} shrink-0 disabled:opacity-50 ${pillTone(false)}`}
            >
              <LogOut className="hidden h-3.5 w-3.5 shrink-0 lg:block" aria-hidden="true" />
              <span>{t('Đăng xuất')}</span>
            </button>
          </>
        ) : (
          <Link
            href="/login"
            aria-current={active === 'login' ? 'page' : undefined}
            className={`${pill} shrink-0 ${pillTone(active === 'login')}`}
          >
            {/* Dưới 375px bỏ chấm để tên ứng dụng không bị cắt; nền và aria-current vẫn báo trang. */}
            {active === 'login' && <span className="hidden min-[375px]:contents">{activeDot}</span>}
            {t('Đăng nhập')}
          </Link>
        )}
        {children}
      </div>
    </>
  );
}
