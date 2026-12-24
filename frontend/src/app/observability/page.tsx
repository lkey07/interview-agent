import type { Metadata } from 'next';
import { cookies } from 'next/headers';
import { notFound, redirect } from 'next/navigation';
import { SiteHeader } from '@/components/SiteHeader';
import { coreUrl } from '@/lib/core-api';
import { Monitoring } from './Monitoring';

export const metadata: Metadata = {
  title: 'Theo dõi hệ thống',
};

export default async function ObservabilityPage() {
  const token = (await cookies()).get('ia_access_token')?.value;
  if (!token) redirect('/login?next=%2Fobservability');

  const access = await fetch(`${coreUrl}/v1/observability/access`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: 'no-store',
  }).catch(() => null);

  if (access?.status === 401) redirect('/login?next=%2Fobservability');
  if (access?.status === 403) notFound();
  if (access?.status !== 204) {
    return (
      <>
        <SiteHeader />
        <main className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
          <p role="alert">
            Tạm thời chưa kiểm tra được quyền xem trang này. Hãy tải lại sau ít phút.
          </p>
        </main>
      </>
    );
  }

  return (
    <>
      <SiteHeader active="observability" />
      <Monitoring />
    </>
  );
}
