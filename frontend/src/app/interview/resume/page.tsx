import Link from 'next/link';
import { cookies } from 'next/headers';
import { redirect } from 'next/navigation';
import { ArrowRight } from 'lucide-react';
import { SiteHeader } from '@/components/SiteHeader';
import { PageHeader } from '@/components/ui/PageHeader';
import { backendUrl } from '@/lib/core-api';
import { interviewLevels, languageLabel } from '@/lib/interview-options';
import { shortDate, UNFINISHED, type SessionSummary } from '@/lib/sessions';

export const dynamic = 'force-dynamic';
export const metadata = { title: 'Lịch sử' };

const STATUS_LABELS: Record<string, string> = {
  PREPARING: 'Đang chuẩn bị',
  READY: 'Chưa bắt đầu',
  ACTIVE: 'Đang dở',
  PAUSED: 'Đang dở',
  FINISHING: 'Đang chấm điểm',
  COMPLETED: 'Hoàn thành',
};

export default async function ResumeInterviewPage() {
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

  return (
    <div className="app-backdrop min-h-screen text-foreground">
      <SiteHeader active="resume" />
      <main className="mx-auto max-w-4xl space-y-4 px-4 py-6 sm:px-6">
        <PageHeader
          eyebrow="Lịch sử"
          title="Các buổi phỏng vấn"
          description="Làm tiếp buổi đang dở hoặc xem lại kết quả các buổi trước."
          actions={
            <Link href="/" className="ui-btn ui-btn-primary">
              Phỏng vấn mới
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
          }
        />

        {loadError ? (
          <section role="alert" className="ui-card p-5 text-sm">
            <p>Chưa tải được danh sách. Máy chủ có thể đang khởi động.</p>
            <a href="/interview/resume" className="ui-btn ui-btn-secondary mt-3">
              Thử lại
            </a>
          </section>
        ) : sessions.length === 0 ? (
          <section className="ui-card px-5 py-8 text-center">
            <h2 className="text-base font-semibold">Chưa có buổi nào</h2>
            <p className="mx-auto mt-1 max-w-md text-sm leading-relaxed text-muted">
              Chọn vị trí, tải CV và mô tả công việc. Buổi đầu mất khoảng 30 phút.
            </p>
            <Link href="/" className="ui-btn ui-btn-primary mt-4">
              Bắt đầu buổi đầu tiên
            </Link>
          </section>
        ) : (
          <ul className="space-y-2.5">
            {sessions.map((item) => {
              const open = UNFINISHED.has(item.status);
              return (
                <li key={item.session_id}>
                  <Link
                    href={`/interview/${item.session_id}`}
                    className="flex items-center gap-4 rounded-2xl border border-border-strong bg-surface px-4 py-3.5 transition-colors hover:bg-item-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary sm:px-5"
                  >
                    <span
                      className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-xl text-base font-bold tabular-nums ${
                        item.average_score == null
                          ? 'bg-secondary text-muted'
                          : item.average_score >= 4
                            ? 'bg-success-bg text-success'
                            : item.average_score >= 3
                              ? 'bg-warning-bg text-warning'
                              : 'bg-danger-bg text-danger'
                      }`}
                      aria-label={
                        item.average_score == null
                          ? 'Chưa có điểm'
                          : `Điểm trung bình ${item.average_score} trên 5`
                      }
                    >
                      {item.average_score == null
                        ? '–'
                        : item.average_score.toLocaleString('vi-VN', { maximumFractionDigits: 1 })}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                        <span className="font-semibold">{item.role}</span>
                        {item.status !== 'COMPLETED' && (
                          <span className="rounded-md bg-primary-light px-2 py-0.5 text-xs font-medium text-primary">
                            {STATUS_LABELS[item.status] ?? item.status}
                          </span>
                        )}
                      </span>
                      <span className="mt-0.5 block text-[13px] text-muted">
                        {shortDate(item.created_at)} ·{' '}
                        {interviewLevels.find((level) => level.value === item.level)?.label ??
                          item.level}{' '}
                        · {item.duration_min} phút · {languageLabel(item.language)}
                      </span>
                    </span>
                    <span className="hidden shrink-0 text-sm font-medium text-primary sm:inline">
                      {open ? 'Làm tiếp' : 'Xem kết quả'}
                    </span>
                    <ArrowRight className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </main>
    </div>
  );
}
