import type { Metadata } from 'next';
import { cookies } from 'next/headers';
import { notFound, redirect } from 'next/navigation';
import { SiteHeader } from '@/components/SiteHeader';
import { backendUrl } from '@/lib/core-api';
import { KnowledgeBaseAdmin } from './KnowledgeBaseAdmin';

export const metadata: Metadata = {
  title: 'Ngân hàng câu hỏi | Interview Agent',
};

export default async function KnowledgeBasePage() {
  const token = (await cookies()).get('ia_access_token')?.value;
  if (!token) redirect('/login?next=%2Fadmin%2Fknowledge-base');

  const access = await fetch(`${backendUrl}/api/v1/admin/kb/clients`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: 'no-store',
  }).catch(() => null);

  if (access?.status === 401) redirect('/login?next=%2Fadmin%2Fknowledge-base');
  if (access?.status === 403) notFound();
  if (!access?.ok) {
    return (
      <>
        <SiteHeader />
        <main className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
          <p role="alert">Tạm thời chưa tải được thông tin MCP server interview-kb.</p>
        </main>
      </>
    );
  }

  return (
    <>
      <SiteHeader active="knowledge" />
      <KnowledgeBaseAdmin initialClients={await access.json()} />
    </>
  );
}
