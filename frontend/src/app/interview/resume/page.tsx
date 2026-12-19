import Link from 'next/link';
import { cookies } from 'next/headers';
import { redirect } from 'next/navigation';
import { ArrowRight, Clock, History } from 'lucide-react';
import { SiteHeader } from '@/components/SiteHeader';
import { backendUrl } from '@/lib/core-api';

export const dynamic = 'force-dynamic';

type SessionSummary = {
  session_id: string;
  status: string;
  role: string;
  level: string;
  language?: 'vi' | 'en';
  duration_min: number;
  created_at: string;
  average_score: number | null;
};

const IN_PROGRESS_STATUSES = new Set(['PREPARING', 'READY', 'ACTIVE', 'PAUSED', 'FINISHING']);

const STATUS_LABELS: Record<string, string> = {
  PREPARING: 'Đang chuẩn bị',
  READY: 'Sẵn sàng bắt đầu',
  ACTIVE: 'Đang diễn ra',
  PAUSED: 'Đang tạm dừng',
  FINISHING: 'Đang chấm điểm',
  COMPLETED: 'Hoàn thành',
};

function formatCreatedAt(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' });
}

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

  const activeSession = sessions.find((item) => IN_PROGRESS_STATUSES.has(item.status)) ?? null;

  return (
    <div className="app-backdrop min-h-screen text-foreground">
      <SiteHeader active="resume" />
      <main className="mx-auto max-w-4xl space-y-4 px-4 py-6 sm:px-6">
        <section className="ui-card rise-in p-5 sm:p-6">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <h1 className="text-2xl font-bold tracking-tight text-foreground">
                Tiếp tục phỏng vấn
              </h1>
              <p className="mt-2 text-sm leading-relaxed text-muted">
                {loadError
                  ? 'Không thể tải danh sách phiên từ backend.'
                  : activeSession
                    ? `Phiên gần nhất đang dở: ${activeSession.role} (${activeSession.level.toUpperCase()} · ${activeSession.duration_min} phút).`
                    : sessions.length > 0
                      ? 'Bạn hiện không có phiên nào đang dở. Bạn có thể xem lại các phiên đã hoàn thành hoặc tạo phiên mới.'
                      : 'Bạn chưa có phiên nào. Hãy bắt đầu phiên luyện tập đầu tiên.'}
              </p>
            </div>
            <div className="flex shrink-0 flex-wrap gap-3">
              {activeSession ? (
                <Link
                  href={`/interview/${activeSession.session_id}`}
                  className="ui-btn ui-btn-primary group w-full px-6 sm:w-auto"
                >
                  <span>Tiếp tục phiên</span>
                  <ArrowRight
                    className="h-4 w-4 transition-transform group-hover:translate-x-1"
                    aria-hidden="true"
                  />
                </Link>
              ) : (
                <Link href="/" className="ui-btn ui-btn-primary group w-full px-6 sm:w-auto">
                  <span>Tạo phiên mới</span>
                  <ArrowRight
                    className="h-4 w-4 transition-transform group-hover:translate-x-1"
                    aria-hidden="true"
                  />
                </Link>
              )}
            </div>
          </div>
        </section>

        <section className="ui-card p-4 sm:p-5">
          <div className="flex items-center gap-2">
            <History className="h-4 w-4 shrink-0 text-muted" aria-hidden="true" />
            <h2 className="min-w-0 text-base font-semibold leading-snug text-foreground">
              Lịch sử phiên phỏng vấn
            </h2>
          </div>

          {sessions.length === 0 ? (
            <p className="mt-3 text-[13px] text-muted">
              Chưa có lịch sử phiên phỏng vấn nào được ghi nhận.
            </p>
          ) : (
            <ul className="mt-3 divide-y divide-border-strong border-t border-border-strong">
              {sessions.map((item) => {
                const inProgress = IN_PROGRESS_STATUSES.has(item.status);
                const statusLabel = STATUS_LABELS[item.status] ?? item.status;
                return (
                  <li
                    key={item.session_id}
                    className="flex flex-col gap-2 py-3 last:pb-0 sm:flex-row sm:items-center sm:justify-between sm:gap-3"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="min-w-0 break-words text-sm font-semibold text-foreground">
                          {item.role}
                        </span>
                        <span className="rounded-md bg-secondary px-2 py-0.5 text-xs font-medium uppercase text-foreground">
                          {item.level}
                        </span>
                        <span className="rounded-md bg-secondary px-2 py-0.5 text-xs font-medium uppercase text-foreground">
                          {(item.language ?? 'vi').toUpperCase()}
                        </span>
                        <span
                          className={`rounded-md px-2 py-0.5 text-xs font-medium ${
                            inProgress
                              ? 'bg-primary-light text-primary'
                              : 'bg-success-bg text-success'
                          }`}
                        >
                          {statusLabel}
                        </span>
                      </div>
                      <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs tabular-nums text-muted">
                        <span className="inline-flex items-center gap-1">
                          <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                          {item.duration_min} phút
                        </span>
                        <span>{formatCreatedAt(item.created_at)}</span>
                        {item.average_score != null && (
                          <span className="font-semibold text-foreground">
                            Điểm TB: {item.average_score}/5
                          </span>
                        )}
                      </p>
                    </div>

                    <Link
                      href={`/interview/${item.session_id}`}
                      className="ui-btn ui-btn-secondary min-h-10 w-fit shrink-0 gap-1.5 px-4 py-2 text-xs"
                    >
                      <span>{inProgress ? 'Mở phiên' : 'Xem lại / Báo cáo'}</span>
                      <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      </main>
    </div>
  );
}
