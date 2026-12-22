import { getT } from '@/lib/i18n/server';
import Link from 'next/link';
import { ArrowRight, CalendarDays, CheckCircle2, Circle } from 'lucide-react';
import {
  countdownWords,
  daysUntil,
  kindsToPractise,
  nextInterview,
  practiceHref,
  practiceLabel,
  readinessCounts,
} from '@/lib/readiness';
import type { InterviewKind } from '@/lib/interview-options';
import { interviewName, shortDate, UNFINISHED, type SessionSummary } from '@/lib/sessions';
import { Portrait, RoomPicture } from '@/components/ui/Room';
import { scoreWords } from '@/lib/wording';
import type { CoachResponse } from '@/types/coach';
import type { JobReadiness } from '@/types/interview';

const formatScore = (value: number, locale: string) =>
  value.toLocaleString(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 });

async function Step({
  title,
  text,
  href,
  action,
  kind,
  children,
}: {
  title: string;
  text: string;
  href: string;
  action: string;
  /** The interview this is about; its room is then shown. */
  kind?: InterviewKind;
  children?: React.ReactNode;
}) {
  const t = await getT();
  return (
    <section
      data-kind={kind}
      className={`ui-card h-full overflow-hidden ${kind ? 'sm:grid sm:grid-cols-[minmax(0,1fr)_minmax(0,14rem)]' : ''}`}
      aria-labelledby="next-step"
    >
      <div className="space-y-5 p-6 sm:p-8">
        <div>
          <p className="text-sm font-semibold text-primary">{t('Việc nên làm tiếp')}</p>
          <h2
            id="next-step"
            className="mt-1 text-balance text-2xl font-bold leading-snug sm:text-3xl"
          >
            {title}
          </h2>
          <p className="mt-2 max-w-xl leading-relaxed text-muted">{text}</p>
        </div>
        {children}
        <Link href={href} className="ui-btn ui-btn-primary w-full sm:w-auto">
          {action}
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Link>
      </div>
      {kind && <RoomPicture kind={kind} className="relative h-40 sm:h-auto" />}
    </section>
  );
}

/** The nearest real interview the candidate set, and what of its job description is still open. */
async function Countdown({ job, sessions }: { job: JobReadiness; sessions: SessionSummary[] }) {
  const t = await getT();
  const counts = readinessCounts(job);
  const [kind] = kindsToPractise(job);
  const practice = kind && practiceHref(job.jd_id, sessions, kind);
  return (
    <section className="flex flex-wrap items-center gap-x-4 gap-y-3 rounded-3xl bg-band px-5 py-5 text-band-foreground sm:px-6">
      <CalendarDays className="h-6 w-6 shrink-0" aria-hidden="true" />
      <p className="min-w-0 flex-1 basis-52 text-sm">
        <span className="block font-semibold">
          {countdownWords(daysUntil(job.interview_date as string), t)} · {job.role}
        </span>
        <span className="block">
          {counts.weak + counts.notAsked === 0
            ? t('Mọi yêu cầu của JD đã được chứng minh.')
            : t('{0} yêu cầu còn yếu, {1} chưa hỏi.', counts.weak, counts.notAsked)}
        </span>
      </p>
      <span className="flex flex-wrap gap-x-4 text-sm">
        <Link
          href="/memory"
          className="inline-flex min-h-9 items-center font-semibold underline underline-offset-4"
        >
          {t('Xem bản đồ')}
        </Link>
        {practice && (
          <Link
            href={practice}
            className="inline-flex min-h-9 items-center font-semibold underline underline-offset-4"
          >
            {t(practiceLabel(kind))}
          </Link>
        )}
      </span>
    </section>
  );
}

/** The home page of someone who has practised before: the one thing to do next, and the last result. */
export async function NextStep({
  sessions,
  coach,
  readiness,
}: {
  sessions: SessionSummary[];
  coach: CoachResponse | null;
  readiness: JobReadiness[];
}) {
  const t = await getT();
  const open = sessions.find((item) => UNFINISHED.has(item.status));
  const last = sessions.find((item) => item.status === 'COMPLETED');
  const weak = coach?.plan?.focuses.filter((focus) => focus.status === 'active') ?? [];
  const exercises = weak.flatMap((focus) => focus.exercises);
  const done = exercises.filter((exercise) => exercise.passed).length;
  const upcoming = nextInterview(readiness);

  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
      <div className="min-w-0">
        {open ? (
          <Step
            title={t('Buổi phỏng vấn {0} đang dở', interviewName(open, t))}
            text={t(
              'Bắt đầu ngày {0} · {1} phút. Câu trả lời của bạn đã được lưu.',
              shortDate(open.created_at, t.locale),
              open.duration_min,
            )}
            href={`/interview/${open.session_id}`}
            action={t('Làm tiếp')}
            kind={open.kind ?? 'technical'}
          />
        ) : weak.length > 0 && done < exercises.length ? (
          <Step
            title={t('Luyện {0} điểm yếu từ buổi trước', weak.length)}
            text={t(
              'Bạn đã xong {0}/{1} bài luyện. Buổi phỏng vấn sau sẽ hỏi lại đúng những điểm này.',
              done,
              exercises.length,
            )}
            href="/coach"
            action={t('Luyện tiếp')}
          >
            <ul className="space-y-2 text-sm leading-relaxed">
              {weak.map((focus) => {
                const passed = focus.exercises.every((exercise) => exercise.passed);
                const Icon = passed ? CheckCircle2 : Circle;
                return (
                  <li key={focus.focus_id} className="flex gap-2.5">
                    <Icon
                      className={`mt-0.5 h-4 w-4 shrink-0 ${passed ? 'text-success' : 'text-muted'}`}
                      aria-hidden="true"
                    />
                    <span className="min-w-0 [overflow-wrap:anywhere]">{focus.weak_point}</span>
                  </li>
                );
              })}
            </ul>
          </Step>
        ) : weak.length > 0 ? (
          <section className="ui-card h-full p-6 sm:p-8">
            <p className="text-sm font-semibold text-primary">{t('Việc nên làm tiếp')}</p>
            <h2 className="mt-1 text-balance text-2xl font-bold leading-snug sm:text-3xl">
              {t('Phỏng vấn lại để xem điểm yếu đã hết chưa')}
            </h2>
            <p className="mt-2 max-w-xl leading-relaxed text-muted">
              {t(
                'Bạn đã làm xong mọi bài luyện. Buổi mới sẽ mở đầu bằng câu hỏi về đúng những điểm đó. Chọn phiên luyện ở khung bên trên để bắt đầu.',
              )}
            </p>
          </section>
        ) : null}
      </div>
      <div className="grid content-start gap-5">
        {upcoming && <Countdown job={upcoming} sessions={sessions} />}

        {last && (
          <Link
            href={`/interview/${last.session_id}`}
            data-kind={last.kind ?? 'technical'}
            className="group flex items-end justify-between gap-4 rounded-3xl bg-field p-5 text-white transition-colors hover:bg-field-deep focus-visible:outline focus-visible:outline-[3px] focus-visible:outline-offset-2 focus-visible:outline-primary sm:p-6"
          >
            <span className="min-w-0">
              <span className="block text-sm">
                {t('Buổi gần nhất · {0}', shortDate(last.created_at, t.locale))}
              </span>
              <span className="mt-1 block font-display text-lg font-bold leading-snug">
                {interviewName(last, t)}
              </span>
              {last.average_score != null && (
                <span className="mt-3 block font-display text-5xl font-bold tabular-nums">
                  {formatScore(last.average_score, t.locale)}
                  <span className="text-xl">/5</span>
                </span>
              )}
              {last.average_score != null && (
                <span className="block text-sm">{t(scoreWords(last.average_score))}</span>
              )}
              <span className="mt-3 inline-block font-semibold underline underline-offset-4">
                {t('Xem kết quả')}
              </span>
            </span>
            <Portrait
              kind={last.kind ?? 'technical'}
              className="h-24 w-24 rounded-full sm:h-28 sm:w-28"
            />
          </Link>
        )}

        <p className="flex flex-wrap gap-x-5 gap-y-1 px-1 text-sm">
          <Link
            href="/interview/resume"
            className="inline-flex min-h-9 items-center font-medium text-primary underline-offset-4 hover:underline"
          >
            {t('Mọi buổi phỏng vấn')}
          </Link>
          <Link
            href="/memory"
            className="inline-flex min-h-9 items-center font-medium text-primary underline-offset-4 hover:underline"
          >
            {t('Tiến bộ của bạn')}
          </Link>
        </p>
      </div>
    </div>
  );
}
