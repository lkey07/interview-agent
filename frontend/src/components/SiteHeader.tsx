'use client';

import { useT, type Message } from '@/lib/i18n';
import Link from 'next/link';
import { Cpu } from 'lucide-react';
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

export function SiteHeader({ active, secondary }: Props) {
  const t = useT();
  return (
    <header data-site-header="" className="sticky top-0 z-20 px-3 pt-3 sm:px-4">
      <div className="glass mx-auto max-w-6xl rounded-3xl border border-border-strong shadow-soft md:rounded-[2.5rem]">
        {/* Điện thoại: hàng trên là tên và tài khoản, hàng dưới là điều hướng. Từ md: một hàng. */}
        <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-1 px-2.5 py-2 sm:gap-2 sm:px-3 md:grid-cols-[auto_auto_minmax(0,1fr)] md:pr-2 lg:gap-4">
          <Link
            href="/"
            aria-label={t('Interview Agent, trang chủ')}
            className="group col-start-1 row-start-1 inline-flex w-fit max-w-full items-center gap-2 whitespace-nowrap rounded-full font-display text-[15px] sm:gap-2.5 sm:text-base font-bold tracking-tight text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-ink sm:h-10 sm:w-10 text-accent transition-transform duration-500 group-hover:rotate-[90deg]">
              <Cpu className="h-5 w-5" aria-hidden="true" />
            </span>
            <span className="hidden truncate min-[375px]:inline">Interview Agent</span>
          </Link>
          <AuthStatusNav items={navItems} active={active}>
            <LanguageToggle />
            <ThemeToggle />
          </AuthStatusNav>
        </div>
        {secondary && (
          <div className="flex flex-wrap items-center justify-end gap-3 border-t border-border-strong px-4 py-2 text-sm text-muted">
            {secondary}
          </div>
        )}
      </div>
    </header>
  );
}
