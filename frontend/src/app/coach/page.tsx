'use client';

import { useT, type Translate } from '@/lib/i18n';
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { ArrowRight, CalendarDays } from 'lucide-react';
import { SiteHeader } from '@/components/SiteHeader';
import { NothingYet } from '@/components/ui/Room';
import { PageHeader } from '@/components/ui/PageHeader';
import { DoneFocus, FocusCard } from '@/components/coach/FocusCard';
import { startHref } from '@/lib/sessions';
import { shortName } from '@/lib/wording';
import type { CoachPlan, CoachResponse } from '@/types/coach';

const POLL_MS = 3000;

function nextInterview(plan: CoachPlan, t: Translate): string | null {
  if (plan.next_interview_in_days === null) return null;
  const date = new Date(plan.updated_at);
  date.setDate(date.getDate() + plan.next_interview_in_days);
  return date <= new Date()
    ? t('Đã đến lúc phỏng vấn lại.')
    : t(
        'Nên phỏng vấn lại vào khoảng {0}.',
        date.toLocaleDateString(t.locale, { weekday: 'long', day: 'numeric', month: 'numeric' }),
      );
}

export default function CoachPage() {
  const t = useT();
  const [data, setData] = useState<CoachResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (retry = false) => {
    try {
      const response = await fetch(
        retry ? '/api/v1/coach/review' : '/api/v1/coach',
        retry ? { method: 'POST' } : { cache: 'no-store' },
      );
      const payload = await response.json();
      if (!response.ok) throw new Error(t.server(payload, 'Không tải được lộ trình.'));
      setError(null);
      setData(payload as CoachResponse);
    } catch (err) {
      setError(err instanceof Error ? err.message : t('Không tải được lộ trình.'));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (data?.status !== 'working') return;
    const timer = setTimeout(() => void load(), POLL_MS);
    return () => clearTimeout(timer);
  }, [data, load]);

  const plan = data?.plan ?? null;
  const working = data?.status === 'working';
  const active = plan?.focuses.filter((focus) => focus.status === 'active') ?? [];
  const done = plan?.focuses.filter((focus) => focus.status !== 'active') ?? [];
  const when = plan && nextInterview(plan, t);

  return (
    <div className="app-backdrop min-h-screen text-foreground">
      <SiteHeader active="coach" />
      <main>
        <PageHeader
          title={t('Lộ trình luyện tập')}
          description={t(
            'Sau mỗi buổi phỏng vấn, huấn luyện viên AI chọn điểm yếu cần xử lý, giao bài luyện và hỏi lại ở buổi sau. Nếu chưa tiến bộ, bạn sẽ luyện theo cách khác.',
          )}
          actions={
            <Link
              href={
                plan
                  ? startHref({
                      role: plan.role,
                      level: plan.level,
                      duration: 30,
                      language: plan.language,
                    })
                  : '/'
              }
              className="ui-btn ui-btn-band"
            >
              {t('Phỏng vấn lại')}
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
          }
        />
        <div className="mx-auto max-w-6xl space-y-5 px-4 pb-20 pt-6 sm:px-6 sm:pt-8">
          {error && (
            <div
              role="alert"
              className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-danger bg-danger-bg p-4 text-sm text-danger"
            >
              {error}
              <button type="button" className="ui-btn ui-btn-secondary" onClick={() => void load()}>
                {t('Thử lại')}
              </button>
            </div>
          )}

          {(working || (!data && !error)) && (
            <div role="status" className="ui-card p-5 text-sm">
              <p className="font-medium">
                {working
                  ? t('Huấn luyện viên đang xem lại buổi phỏng vấn mới nhất và soạn bài luyện…')
                  : t('Đang tải lộ trình…')}
              </p>
              {working && (
                <p className="mt-1 text-muted">
                  {t(
                    'Thường mất dưới hai phút. Bạn có thể rời trang này, việc soạn bài vẫn tiếp tục.',
                  )}
                </p>
              )}
              <div
                aria-hidden="true"
                className="mt-3 h-1 overflow-hidden rounded-full bg-secondary"
              >
                <div className="progress-sweep h-full w-1/3 rounded-full bg-primary" />
              </div>
            </div>
          )}

          {data?.status === 'failed' && (
            <div className="ui-card flex flex-wrap items-center justify-between gap-3 p-5 text-sm">
              <p>{t('Chưa soạn được lộ trình từ buổi phỏng vấn mới nhất.')}</p>
              <button
                type="button"
                className="ui-btn ui-btn-secondary"
                onClick={() => void load(true)}
              >
                {t('Soạn lại')}
              </button>
            </div>
          )}

          {data?.status === 'empty' && (
            <NothingYet
              title={t('Chưa có lộ trình')}
              text={t(
                'Hoàn thành một buổi phỏng vấn, huấn luyện viên sẽ dựa vào câu trả lời của bạn để lập lộ trình.',
              )}
              href="/"
              action={t('Bắt đầu buổi đầu tiên')}
            />
          )}

          {/* While a newer interview is being reviewed the old exercises are about to be replaced. */}
          {plan && !working && (
            <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
              <div className="grid min-w-0 gap-5">
                {active.length > 0 ? (
                  <>
                    {active.map((focus) => (
                      <FocusCard key={focus.focus_id} focus={focus} onChecked={setData} />
                    ))}
                  </>
                ) : (
                  data?.status === 'ready' && (
                    <NothingYet
                      title={t('Không còn điểm yếu nào đang mở')}
                      text={t(
                        'Thử một buổi phỏng vấn khó hơn hoặc một vị trí khác để tìm ra điều cần luyện tiếp.',
                      )}
                      href="/"
                      action={t('Phỏng vấn mới')}
                    />
                  )
                )}
              </div>
              <div className="grid min-w-0 gap-5">
                {active.length > 0 && (plan.summary || when) && (
                  <section className="ui-card space-y-3 p-5 text-sm leading-relaxed sm:p-6">
                    {plan.summary && <p className="whitespace-pre-line">{plan.summary}</p>}
                    {when && (
                      <p className="flex items-start gap-2 font-semibold">
                        <CalendarDays
                          className="mt-0.5 h-4 w-4 shrink-0 text-primary"
                          aria-hidden="true"
                        />
                        {when}
                      </p>
                    )}
                  </section>
                )}
                {plan.queue.length > 0 && (
                  <section className="ui-card p-5 sm:p-6" aria-labelledby="coach-queue">
                    <h2 id="coach-queue" className="text-xl font-bold">
                      {t('Luyện sau')}
                    </h2>
                    <ol className="mt-3 list-decimal space-y-3 pl-5 text-sm leading-relaxed">
                      {plan.queue.map((topic) => (
                        <li key={topic.competency_id}>
                          <p className="font-medium">{shortName(topic.title)}</p>
                          <p className="text-muted">{topic.reason}</p>
                        </li>
                      ))}
                    </ol>
                  </section>
                )}

                {done.length > 0 && (
                  <section className="ui-card p-5 sm:p-6" aria-labelledby="coach-done">
                    <h2 id="coach-done" className="text-xl font-bold">
                      {t('Đã xong')}
                    </h2>
                    <ul className="mt-2 divide-y divide-border">
                      {done.map((focus) => (
                        <DoneFocus key={focus.focus_id} focus={focus} />
                      ))}
                    </ul>
                  </section>
                )}
              </div>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
