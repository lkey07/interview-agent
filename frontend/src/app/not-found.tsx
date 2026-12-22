import { getT } from '@/lib/i18n/server';
import Link from 'next/link';
import { ArrowLeft } from 'lucide-react';
import { SiteHeader } from '@/components/SiteHeader';

export default async function NotFound() {
  const t = await getT();
  return (
    <div className="app-backdrop min-h-screen text-foreground">
      <SiteHeader />
      <main className="mx-auto flex max-w-2xl flex-col items-center px-4 py-20 text-center sm:px-6">
        <div className="w-full">
          <p className="font-display text-8xl font-bold text-primary sm:text-9xl">404</p>
          <h1 className="mt-4 text-3xl font-bold">{t('Không tìm thấy trang này')}</h1>
          <p className="mt-2 leading-relaxed text-muted">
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
