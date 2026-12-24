import type { Message, Translate } from '@/lib/i18n';
import { getT } from '@/lib/i18n/server';
import Link from 'next/link';
import { cookies } from 'next/headers';
import { redirect } from 'next/navigation';
import { ArrowRight, ChevronRight } from 'lucide-react';
import { SiteHeader } from '@/components/SiteHeader';
import { PageHeader } from '@/components/ui/PageHeader';
import { NothingYet, Portrait } from '@/components/ui/Room';
import { backendUrl } from '@/lib/core-api';
import { interviewKinds, interviewLevels, kindLabel, languageLabel } from '@/lib/interview-options';
import { shortDate, UNFINISHED, type SessionSummary } from '@/lib/sessions';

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
        className="flex min-h-[4.5rem] items-center gap-4 px-4 py-3 text-foreground transition-colors hover:bg-item-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary sm:px-5"
      >
        <Portrait kind={kind} className="h-12 w-12 rounded-xl" />
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
            <span className="font-semibold leading-snug">{item.role}</span>
            <span className="rounded-md bg-primary-light px-2 py-0.5 text-xs font-medium">
              {t(kindLabel(kind))}
            </span>
            {item.mode === 'practice' && (
              <span className="rounded-md border border-border-strong px-2 py-0.5 text-xs font-medium text-muted">
                {t('Luyện tập')}
              </span>
            )}
          </span>
          <span className="mt-0.5 block text-sm text-muted">
            {t(
              '{0} · {1} · {2} phút · {3}',
              shortDate(item.created_at, t.locale),
              interviewLevels.find((level) => level.value === item.level)?.label ?? item.level,
              item.duration_min,
              t(languageLabel(item.language)),
              // On a phone the line breaks between two facts, not inside "45 phút".
            ).replace(/(?<!·) /g, '\u00a0')}
          </span>
        </span>
        {item.average_score != null ? (
          <span
            role="img"
            aria-label={t('Điểm trung bình {0} trên 5', item.average_score)}
            className="shrink-0 font-display text-2xl font-bold tabular-nums"
          >
            {item.average_score.toLocaleString(t.locale, {
              minimumFractionDigits: 1,
              maximumFractionDigits: 1,
            })}
            <span className="text-sm font-semibold text-muted">/5</span>
          </span>
        ) : (
          item.status !== 'FINISHING' && (
            <span className="max-w-20 shrink-0 text-right text-sm font-semibold text-primary sm:max-w-none">
              {status ? t(status) : item.status}
            </span>
          )
        )}
        <ChevronRight className="h-4 w-4 shrink-0 text-muted" aria-hidden="true" />
      </Link>
    </li>
  );
}

/** "Tháng 12 năm 2026" */
function monthOf(item: SessionSummary, locale: string): string {
  const month = new Date(item.created_at).toLocaleDateString(locale, {
    timeZone: 'Asia/Ho_Chi_Minh',
    month: 'long',
    year: 'numeric',
  });
  return month.charAt(0).toUpperCase() + month.slice(1);
}

export default async function ResumeInterviewPage({
  searchParams,
}: {
  searchParams: Promise<{ kind?: string }>;
}) {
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

  const kinds = interviewKinds.filter(({ value }) =>
    sessions.some((item) => (item.kind ?? 'technical') === value),
  );
  const asked = (await searchParams).kind;
  const chosen = kinds.find(({ value }) => value === asked)?.value;
  const groups = new Map<string, SessionSummary[]>();
  // What is still open first, then the finished ones by month.
  const place = (item: SessionSummary) =>
    UNFINISHED.has(item.status) ? 0 : item.status === 'FINISHING' ? 1 : 2;
  for (const item of sessions
    .filter((item) => !chosen || (item.kind ?? 'technical') === chosen)
    .sort((a, b) => place(a) - place(b))) {
    const title = [t('Đang dở'), t('Đang chấm điểm'), monthOf(item, t.locale)][place(item)];
    groups.set(title, [...(groups.get(title) ?? []), item]);
  }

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
        <div className="mx-auto max-w-6xl space-y-5 px-4 pb-20 pt-6 sm:px-6 sm:pt-8">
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
            <>
              {kinds.length > 1 && (
                <nav aria-label={t('Loại phỏng vấn')} className="flex flex-wrap gap-2">
                  {[{ value: undefined, label: 'Tất cả' as const }, ...kinds].map(
                    ({ value, label }) => (
                      <Link
                        key={label}
                        href={value ? `/interview/resume?kind=${value}` : '/interview/resume'}
                        aria-current={value === chosen ? 'page' : undefined}
                        className={`inline-flex min-h-10 items-center rounded-full border px-4 text-sm font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                          value === chosen
                            ? 'border-primary bg-primary text-primary-foreground'
                            : 'border-border-strong bg-surface hover:bg-item-hover'
                        }`}
                      >
                        {t(label)}
                      </Link>
                    ),
                  )}
                </nav>
              )}
              {[...groups].map(([title, items]) => (
                <section key={title} aria-label={title}>
                  <h2 className="mb-2.5 text-lg font-bold">
                    {title}{' '}
                    <span className="text-sm font-semibold text-muted">({items.length})</span>
                  </h2>
                  <ul className="ui-card divide-y divide-border overflow-hidden">
                    {items.map((item) => (
                      <Row key={item.session_id} item={item} t={t} />
                    ))}
                  </ul>
                </section>
              ))}
            </>
          )}
        </div>
      </main>
    </div>
  );
}
