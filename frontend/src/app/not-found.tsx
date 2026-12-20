import { getT } from '@/lib/i18n/server';
import Link from 'next/link';
import { ArrowLeft, Compass } from 'lucide-react';
import { SiteHeader } from '@/components/SiteHeader';

export default async function NotFound() {
  const t = await getT();
  return (
    <div className="app-backdrop min-h-screen text-foreground">
      <SiteHeader />
      <main className="mx-auto flex max-w-2xl flex-col items-center px-4 py-20 text-center sm:px-6">
        <div className="ui-card rise-in w-full p-8 sm:p-10">
          <span className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-primary-light text-primary">
            <Compass className="h-7 w-7" aria-hidden="true" />
          </span>
          <p className="mt-5 text-xs font-semibold uppercase tracking-widest text-muted">404</p>
          <h1 className="mt-1 text-2xl font-bold tracking-tight text-foreground">
            {t('Không tìm thấy trang này')}
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-muted">
            {t('Liên kết không tồn tại hoặc bạn không có quyền truy cập vào trang được yêu cầu.')}
          </p>
          <div className="mt-6 flex justify-center">
            <Link href="/" className="ui-btn ui-btn-primary gap-2 px-6">
              <ArrowLeft className="h-4 w-4" aria-hidden="true" />
              {t('Quay về trang chủ')}
            </Link>
          </div>
        </div>
      </main>
    </div>
  );
}
