import type { Message, Translate } from '@/lib/i18n';
import { interviewKinds, kindOfTopic, type InterviewKind } from '@/lib/interview-options';
import { startHref, type SessionSummary } from '@/lib/sessions';
import type { JobReadiness } from '@/types/interview';

/** Whole days from today in Vietnam to a 'YYYY-MM-DD' date; negative once it has passed. */
export function daysUntil(day: string, now = new Date()): number {
  const today = now.toLocaleDateString('en-CA', { timeZone: 'Asia/Ho_Chi_Minh' });
  return Math.round((Date.parse(day) - Date.parse(today)) / 86_400_000);
}

export function countdownWords(days: number, t: Translate): string {
  if (days > 0) return t('Còn {0} ngày tới buổi phỏng vấn', days);
  return days === 0 ? t('Phỏng vấn hôm nay') : t('Ngày phỏng vấn đã qua');
}

export function readinessCounts(job: JobReadiness) {
  const count = (status: string) => job.items.filter((item) => item.status === status).length;
  return { proven: count('proven'), weak: count('weak'), notAsked: count('not_asked') };
}

/** The job description whose interview is the nearest one still ahead. */
export function nextInterview(readiness: JobReadiness[], now = new Date()) {
  return readiness
    .filter((job) => job.interview_date && daysUntil(job.interview_date, now) >= 0)
    .sort((a, b) => (a.interview_date as string).localeCompare(b.interview_date as string))[0];
}

/** The kinds of interview already done for a job description. */
function kindsDone(job: JobReadiness): InterviewKind[] {
  return job.kinds?.length ? job.kinds : ['technical'];
}

/** The kinds of interview that can still settle an open requirement of a job description. */
export function kindsToPractise(job: JobReadiness): InterviewKind[] {
  const open = job.items.filter((item) => item.status !== 'proven');
  return interviewKinds
    .map((item) => item.value)
    .filter((kind) =>
      open.some((item) =>
        item.competency_id
          ? kindOfTopic(item.competency_id) === kind
          : // Every technical interview asks some more lines of the job description itself.
            kind === 'technical' || (item.status === 'not_asked' && !kindsDone(job).includes(kind)),
      ),
    );
}

const PRACTICE_LABELS: Record<InterviewKind, Message> = {
  technical: 'Luyện kỹ thuật với JD này',
  behavioral: 'Luyện hành vi với JD này',
  live_code: 'Luyện live code với JD này',
  system_design: 'Luyện thiết kế hệ thống với JD này',
};
export const practiceLabel = (kind: InterviewKind): Message => PRACTICE_LABELS[kind];

/** A new interview with the documents of the last one for this job description, while they are kept. */
export function practiceHref(
  jdId: string,
  sessions: SessionSummary[],
  kind: InterviewKind,
): string | null {
  const last = sessions.find((item) => item.jd_id === jdId && item.cv_id);
  if (!last) return null;
  return startHref({
    role: last.role,
    level: last.level,
    duration: last.duration_min,
    language: last.language ?? 'vi',
    mode: last.mode,
    kind,
    jd: jdId,
  });
}
