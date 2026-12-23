'use client';

import { useT, type Message } from '@/lib/i18n';
import Link from 'next/link';
import type { ReactNode } from 'react';
import { AuthStatusNav } from '@/components/AuthStatusNav';
import { LanguageToggle } from '@/components/LanguageToggle';
import { ThemeToggle } from '@/components/ThemeToggle';

type NavItem = 'home' | 'resume' | 'coach' | 'memory' | 'login' | 'observability' | 'knowledge';

type Props = {
  active?: NavItem;
  secondary?: ReactNode;
};

const navItems: {
  key: Exclude<NavItem, 'login' | 'observability' | 'knowledge'>;
  href: string;
  label: Message;
  compactLabel?: Message;
}[] = [
  { key: 'home', href: '/', label: 'Trang chủ' },
  { key: 'resume', href: '/interview/resume', label: 'Lịch sử' },
  { key: 'coach', href: '/coach', label: 'Luyện tập' },
  { key: 'memory', href: '/memory', label: 'Tiến bộ' },
];

/** An open door with the light on: someone is waiting in the room behind it. */
export function Logo() {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true" className="h-9 w-9 shrink-0">
      <path d="M4 30V14a12 12 0 0 1 24 0v16z" className="fill-primary" />
      <path d="M9 30V14.5a7 7 0 0 1 14 0V30z" className="fill-sun" />
      <path d="M9 30V14.5a7 7 0 0 1 4.5-6.5V30z" className="fill-primary" />
      <circle cx="11.7" cy="20" r="1" className="fill-sun" />
    </svg>
  );
}

export function SiteHeader({ active, secondary }: Props) {
  const t = useT();
  return (
    <header data-site-header="" className="sticky top-0 z-20 bg-surface">
      <div className="mx-auto max-w-6xl">
        {/* Điện thoại: hàng trên là tên và tài khoản, hàng dưới là điều hướng. Từ md: một hàng. */}
        <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-1 px-4 pb-1 pt-2 sm:gap-x-2 sm:px-6 md:grid-cols-[auto_auto_minmax(0,1fr)] md:py-2.5 lg:gap-x-6">
          <Link
            href="/"
            aria-label={t('Interview Agent, trang chủ')}
            className="col-start-1 row-start-1 inline-flex w-fit max-w-full items-center gap-2 whitespace-nowrap rounded-xl font-display text-[15px] font-bold sm:gap-2.5 sm:text-lg tracking-tight text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            <Logo />
            <span className="hidden truncate min-[375px]:inline">Interview Agent</span>
          </Link>
          <AuthStatusNav items={navItems} active={active}>
            <LanguageToggle />
            <ThemeToggle />
          </AuthStatusNav>
        </div>
        {secondary && (
          <div className="flex flex-wrap items-center justify-end gap-3 border-t border-border px-4 py-2 sm:px-6 text-sm text-muted">
            {secondary}
          </div>
        )}
      </div>
    </header>
  );
}
