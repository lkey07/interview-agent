'use client';

import { useT, type Message } from '@/lib/i18n';
import { FormEvent, useState } from 'react';
import Link from 'next/link';
import {
  ArrowRight,
  CalendarDays,
  CheckCircle2,
  ChevronDown,
  Circle,
  CircleAlert,
} from 'lucide-react';
import { interviewLevels, type InterviewKind } from '@/lib/interview-options';
import {
  countdownWords,
  daysUntil,
  kindsToPractise,
  practiceLabel,
  readinessCounts,
} from '@/lib/readiness';
import { shortDate } from '@/lib/sessions';
import type { JobReadiness, ProgressDashboard, ReadinessStatus } from '@/types/interview';

const STATUS: Record<
  ReadinessStatus,
  { label: Message; icon: typeof Circle; tone: string; bar: string }
> = {
  proven: { label: 'Đã chứng minh', icon: CheckCircle2, tone: 'text-success', bar: 'bg-success' },
  weak: { label: 'Còn yếu', icon: CircleAlert, tone: 'text-warning', bar: 'bg-warning' },
  not_asked: { label: 'Chưa hỏi', icon: Circle, tone: 'text-muted', bar: 'bg-border-strong' },
};

function InterviewDate({
  job,
  onSaved,
}: {
  job: JobReadiness;
  onSaved: (dashboard: ProgressDashboard) => void;
}) {
  const t = useT();
  const [value, setValue] = useState(job.interview_date ?? '');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const response = await fetch(
        `/api/v1/interviews/memory/job-targets/${encodeURIComponent(job.jd_id)}`,
        {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ interview_date: value || null }),
        },
      );
      const payload = await response.json();
      if (!response.ok) throw new Error(t.server(payload, 'Không lưu được ngày phỏng vấn.'));
      onSaved(payload as ProgressDashboard);
    } catch (err) {
      setError(err instanceof Error ? err.message : t('Không lưu được ngày phỏng vấn.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={save} className="flex flex-wrap items-end gap-2">
      <label className="block text-sm font-medium">
        {t('Ngày phỏng vấn thật')}
        <input
          type="date"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          className="ui-field mt-1.5 block rounded-xl px-3 py-2 font-normal"
        />
      </label>
      <button
        type="submit"
        disabled={saving || value === (job.interview_date ?? '')}
        className="ui-btn ui-btn-secondary min-h-10"
      >
        {saving ? t('Đang lưu…') : t('Lưu ngày')}
      </button>
      {error && (
        <p role="alert" className="basis-full text-sm font-medium text-danger">
          {error}
        </p>
      )}
    </form>
  );
}

/** Takes the job description off the map, after a second click. */
function Forget({
  job,
  onSaved,
}: {
  job: JobReadiness;
  onSaved: (dashboard: ProgressDashboard) => void;
}) {
  const t = useT();
  const [asked, setAsked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const forget = async () => {
    setBusy(true);
    setError(null);
    try {
      const response = await fetch(
        `/api/v1/interviews/memory/job-targets/${encodeURIComponent(job.jd_id)}`,
        { method: 'DELETE' },
      );
      const payload = await response.json();
      if (!response.ok) throw new Error(t.server(payload, 'Không bỏ được JD này.'));
      onSaved(payload as ProgressDashboard);
    } catch (err) {
      setError(err instanceof Error ? err.message : t('Không bỏ được JD này.'));
      setBusy(false);
    }
  };

  if (!asked)
    return (
      <button
        type="button"
        onClick={() => setAsked(true)}
        className="inline-flex min-h-9 items-center text-sm text-muted underline-offset-4 hover:text-foreground hover:underline"
      >
        {t('Bỏ JD này khỏi danh sách')}
      </button>
    );
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-2xl bg-inset p-3.5 text-sm">
      <p className="min-w-0 flex-1 basis-56">
        {t('Bỏ JD này? Các buổi đã làm và điểm vẫn còn. Luyện lại JD này thì nó hiện trở lại.')}
      </p>
      <button
        type="button"
        className="ui-btn ui-btn-secondary min-h-10"
        onClick={() => setAsked(false)}
      >
        {t('Giữ lại')}
      </button>
      <button
        type="button"
        autoFocus
        disabled={busy}
        className="ui-btn ui-btn-danger min-h-10"
        onClick={forget}
      >
        {t('Bỏ JD')}
      </button>
      {error && (
        <p role="alert" className="basis-full font-medium text-danger">
          {error}
        </p>
      )}
    </div>
  );
}

function Job({
  job,
  open,
  nameOf,
  practiceLink,
  onSaved,
}: {
  job: JobReadiness;
  open: boolean;
  nameOf: (id: string) => string;
  practiceLink: (jdId: string, kind: InterviewKind) => string | null;
  onSaved: (dashboard: ProgressDashboard) => void;
}) {
  const t = useT();
  const counts = readinessCounts(job);
  const total = job.items.length;
  const links = kindsToPractise(job).flatMap((kind) => {
    const href = practiceLink(job.jd_id, kind);
    return href ? [{ kind, href }] : [];
  });
  const days = job.interview_date ? daysUntil(job.interview_date) : null;
  const level = interviewLevels.find((item) => item.value === job.level)?.label ?? job.level;

  return (
    <details open={open} className="group/job border-t border-border-strong first:border-t-0">
      <summary className="flex min-h-14 cursor-pointer list-none flex-wrap items-center gap-x-3 gap-y-1 py-3 [&::-webkit-details-marker]:hidden">
        <span className="min-w-0 flex-1 basis-48">
          <span className="block font-semibold">
            {job.role} · {level}
          </span>
          <span className="block text-sm text-muted">
            {t('{0}/{1} yêu cầu đã chứng minh', counts.proven, total)}
          </span>
        </span>
        {days !== null && (
          <span
            className={`ui-chip ${days >= 0 && days <= 7 ? 'text-warning' : days < 0 ? 'text-muted' : 'text-primary'}`}
          >
            <CalendarDays className="h-4 w-4" aria-hidden="true" />
            {countdownWords(days, t)}
          </span>
        )}
        <ChevronDown
          className="h-4 w-4 shrink-0 text-muted transition-transform group-open/job:rotate-180"
          aria-hidden="true"
        />
      </summary>

      <div className="space-y-4 pb-5">
        <div>
          <div aria-hidden="true" className="flex h-3 gap-0.5 overflow-hidden rounded-full">
            {(['proven', 'weak', 'not_asked'] as const).map((status) => {
              const count = status === 'not_asked' ? counts.notAsked : counts[status];
              return count > 0 ? (
                <span
                  key={status}
                  className={STATUS[status].bar}
                  style={{ width: `${(count / total) * 100}%` }}
                />
              ) : null;
            })}
          </div>
          <p className="mt-2 text-sm text-muted">
            {t(
              '{0} đã chứng minh · {1} còn yếu · {2} chưa hỏi. Luyện lần cuối ngày {3}.',
              counts.proven,
              counts.weak,
              counts.notAsked,
              shortDate(job.last_practiced, t.locale),
            )}
          </p>
        </div>

        <ul className="divide-y divide-border rounded-2xl bg-inset">
          {job.items.map((item, index) => {
            const status = STATUS[item.status];
            const Icon = status.icon;
            return (
              <li key={index} className="flex gap-3 px-3.5 py-3">
                <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${status.tone}`} aria-hidden="true" />
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-baseline justify-between gap-x-3 text-sm">
                    <span className="min-w-0 font-medium [overflow-wrap:anywhere]">
                      {item.competency_id ? nameOf(item.competency_id) : `“${item.quotes[0]}”`}
                    </span>
                    <span className={`font-semibold ${status.tone}`}>
                      {t(status.label)}
                      {item.latest_score != null && ` · ${item.latest_score}/5`}
                    </span>
                  </p>
                  {item.competency_id
                    ? item.quotes.map((quote) => (
                        <p
                          key={quote}
                          className="mt-0.5 text-sm italic leading-relaxed text-muted [overflow-wrap:anywhere]"
                        >
                          “{quote}”
                        </p>
                      ))
                    : item.status === 'not_asked' && (
                        <p className="mt-0.5 text-sm leading-relaxed text-muted">
                          {t('Các buổi sau cho JD này có thể hỏi tới.')}
                        </p>
                      )}
                </div>
              </li>
            );
          })}
        </ul>

        <div className="flex flex-wrap items-end justify-between gap-3">
          <InterviewDate key={job.interview_date ?? ''} job={job} onSaved={onSaved} />
          <div className="flex w-full flex-wrap gap-2 sm:w-auto">
            {links.map(({ kind, href }, index) => (
              <Link
                key={kind}
                href={href}
                className={`ui-btn ${index === 0 ? 'ui-btn-primary' : 'ui-btn-secondary'} w-full sm:w-auto`}
              >
                {t(practiceLabel(kind))}
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            ))}
          </div>
        </div>
        <Forget job={job} onSaved={onSaved} />
      </div>
    </details>
  );
}

/** Each requirement of every job description practised for: proven, weak or not asked yet. */
export function ReadinessMap({
  readiness,
  nameOf,
  practiceLink,
  onSaved,
}: {
  readiness: JobReadiness[];
  nameOf: (id: string) => string;
  practiceLink: (jdId: string, kind: InterviewKind) => string | null;
  onSaved: (dashboard: ProgressDashboard) => void;
}) {
  const t = useT();
  if (readiness.length === 0) return null;
  return (
    <section className="ui-card px-5 pt-5 sm:px-6 sm:pt-6" aria-labelledby="readiness">
      <h2 id="readiness" className="text-xl font-bold">
        {t('Bạn đã sẵn sàng cho JD tới đâu')}
      </h2>
      <p className="mt-0.5 text-sm text-muted">
        {t(
          'Mỗi yêu cầu trong mô tả công việc: đã chứng minh (từ 4 điểm), còn yếu, hay chưa được hỏi. Các dòng cùng một chủ đề có chung một điểm.',
        )}
      </p>
      <div className="mt-3">
        {readiness.map((job, index) => (
          <Job
            key={job.jd_id}
            job={job}
            open={index === 0}
            nameOf={nameOf}
            practiceLink={practiceLink}
            onSaved={onSaved}
          />
        ))}
      </div>
    </section>
  );
}
