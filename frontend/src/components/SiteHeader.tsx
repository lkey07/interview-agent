'use client';

import { useT, type Message } from '@/lib/i18n';
import Link from 'next/link';
import { AccountMenu } from '@/components/AccountMenu';
import { LanguageToggle } from '@/components/LanguageToggle';
import { ThemeToggle } from '@/components/ThemeToggle';

const navItems: { key: string; href: string; label: Message }[] = [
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

export function SiteHeader({
  active,
}: {
  active?: 'home' | 'resume' | 'coach' | 'memory' | 'login' | 'observability' | 'knowledge';
}) {
  const t = useT();
  return (
    <header data-site-header="" className="sticky top-0 z-20 border-b border-border bg-surface">
      {/* On a phone the name and the account are above the links; from md on all is one row. */}
      <div className="mx-auto grid max-w-6xl grid-cols-[minmax(0,1fr)_auto] items-center gap-x-2 px-4 pt-2 sm:px-6 md:grid-cols-[auto_minmax(0,1fr)_auto] md:pt-0 lg:gap-x-8">
        <Link
          href="/"
          aria-label={t('Interview Agent, trang chủ')}
          className="inline-flex w-fit max-w-full items-center gap-2 whitespace-nowrap rounded-xl font-display text-[15px] font-bold tracking-tight text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary sm:gap-2.5 sm:text-lg"
        >
          <Logo />
          <span className="hidden truncate min-[375px]:inline">Interview Agent</span>
        </Link>
        <nav
          aria-label={t('Điều hướng chính')}
          className="order-last col-span-2 flex md:order-none md:col-span-1 lg:gap-1"
        >
          {navItems.map(({ key, href, label }) => (
            <Link
              key={key}
              href={href}
              aria-current={active === key ? 'page' : undefined}
              className={`flex min-h-11 flex-auto items-center justify-center whitespace-nowrap border-b-[3px] px-1 pt-[3px] text-[13px] font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary min-[360px]:px-2 md:min-h-[3.75rem] md:flex-none md:px-3 md:text-sm lg:px-4 ${
                active === key
                  ? 'border-sun text-foreground'
                  : 'border-transparent text-muted hover:border-border-strong hover:text-foreground'
              }`}
            >
              {t(label)}
            </Link>
          ))}
        </nav>
        <div className="flex items-center justify-end gap-1">
          <LanguageToggle />
          <ThemeToggle />
          <AccountMenu active={active} />
        </div>
      </div>
    </header>
  );
}
