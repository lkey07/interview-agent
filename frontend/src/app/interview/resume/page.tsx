import type { Message, Translate } from '@/lib/i18n';
import { getT } from '@/lib/i18n/server';
import Link from 'next/link';
import { cookies } from 'next/headers';
import { redirect } from 'next/navigation';
import { ArrowRight } from 'lucide-react';
import { SiteHeader } from '@/components/SiteHeader';
import { PageHeader } from '@/components/ui/PageHeader';
import { NothingYet, Portrait } from '@/components/ui/Room';
import { backendUrl } from '@/lib/core-api';
import { interviewLevels, languageLabel } from '@/lib/interview-options';
import { interviewName, shortDate, UNFINISHED, type SessionSummary } from '@/lib/sessions';

export const dynamic = 'force-dynamic';
export const generateMetadata = async () => ({ title: (await getT())('Lịch sử') });

const STATUS_LABELS: Record<string, Message> = {
  PREPARING: 'Đang chuẩn bị',
  READY: 'Chưa bắt đầu',
  ACTIVE: 'Đang dở',
  PAUSED: 'Đang dở',
  FINISHING: 'Đang chấm điểm',
  COMPLETED: 'Hoàn thành',
};

/** One interview, in the colour of its room. */
function Row({ item, t }: { item: SessionSummary; t: Translate }) {
  const kind = item.kind ?? 'technical';
  const status = STATUS_LABELS[item.status];
  return (
    <li data-kind={kind}>
      <Link
        href={`/interview/${item.session_id}`}
        className="flex items-center gap-4 rounded-3xl bg-card p-3 pr-4 text-foreground transition-colors hover:bg-primary-light focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary sm:gap-5 sm:pr-6"
      >
        <Portrait kind={kind} className="h-16 w-16 rounded-2xl sm:h-20 sm:w-20" />
        <span className="min-w-0 flex-1">
          <span className="block font-display text-base font-bold leading-snug sm:text-lg">
            {interviewName(item, t)}
          </span>
          <span className="mt-0.5 block text-sm text-muted">
            {t(
              '{0} · {1} · {2} phút · {3}',
              shortDate(item.created_at, t.locale),
              interviewLevels.find((level) => level.value === item.level)?.label ?? item.level,
              item.duration_min,
              t(languageLabel(item.language)),
            )}
            {item.mode === 'practice' && ` · ${t('Luyện tập')}`}
          </span>
          {item.status !== 'COMPLETED' && (
            <span className="mt-1 block text-sm font-semibold text-primary">
              {status ? t(status) : item.status}
            </span>
          )}
        </span>
        {item.average_score != null ? (
          <span
            role="img"
            aria-label={t('Điểm trung bình {0} trên 5', item.average_score)}
            className="shrink-0 font-display text-3xl font-bold tabular-nums text-primary sm:text-4xl"
          >
            {item.average_score.toLocaleString(t.locale, {
              minimumFractionDigits: 1,
              maximumFractionDigits: 1,
            })}
          </span>
        ) : (
          <ArrowRight className="h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
        )}
      </Link>
    </li>
  );
}

export default async function ResumeInterviewPage() {
  const t = await getT();
  const token = (await cookies()).get('ia_access_token')?.value;
  if (!token) {
    redirect('/login?next=/interview/resume');
  }

  let sessions: SessionSummary[] = [];
  let loadError = false;
  try {
    const response = await fetch(`${backendUrl}/api/v1/sessions`, {
      method: 'GET',
      headers: { Authorization: `Bearer ${token}` },
      cache: 'no-store',
    });
    if (response.status === 401) {
      redirect('/login?next=/interview/resume');
    }
    if (response.ok) {
      const data = await response.json();
      if (Array.isArray(data?.sessions)) {
        sessions = data.sessions;
      }
    } else {
      loadError = true;
    }
  } catch {
    loadError = true;
  }

  const groups = [
    { title: 'Đang dở' as const, items: sessions.filter((item) => UNFINISHED.has(item.status)) },
    { title: 'Đã xong' as const, items: sessions.filter((item) => !UNFINISHED.has(item.status)) },
  ].filter((group) => group.items.length > 0);

  return (
    <div className="app-backdrop min-h-screen text-foreground">
      <SiteHeader active="resume" />
      <main>
        <PageHeader
          title={t('Các buổi phỏng vấn')}
          description={t('Làm tiếp buổi đang dở hoặc xem lại kết quả các buổi trước.')}
          actions={
            <Link href="/" className="ui-btn ui-btn-band">
              {t('Phỏng vấn mới')}
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
          }
        />
        <div className="mx-auto max-w-5xl space-y-5 px-4 pb-20 pt-8 sm:px-6 sm:pt-10">
          {loadError ? (
            <section role="alert" className="ui-card p-5 text-sm">
              <p>{t('Chưa tải được danh sách. Máy chủ có thể đang khởi động.')}</p>
              <a href="/interview/resume" className="ui-btn ui-btn-secondary mt-3">
                {t('Thử lại')}
              </a>
            </section>
          ) : sessions.length === 0 ? (
            <NothingYet
              title={t('Chưa có buổi nào')}
              text={t('Chọn vị trí, tải CV và mô tả công việc. Buổi đầu mất khoảng 30 phút.')}
              href="/"
              action={t('Bắt đầu buổi đầu tiên')}
            />
          ) : (
            groups.map(({ title, items }) => (
              <section key={title} aria-label={t(title)}>
                {groups.length > 1 && <h2 className="mb-3 text-2xl font-bold">{t(title)}</h2>}
                <ul className="grid gap-3">
                  {items.map((item) => (
                    <Row key={item.session_id} item={item} t={t} />
                  ))}
                </ul>
              </section>
            ))
          )}
        </div>
      </main>
    </div>
  );
}
