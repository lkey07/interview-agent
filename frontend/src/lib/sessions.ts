import type { Translate } from '@/lib/i18n';
import { kindLabel, type InterviewKind } from '@/lib/interview-options';

/** One interview in the list of the signed-in user, newest first. */
export type SessionSummary = {
  session_id: string;
  status: string;
  role: string;
  level: string;
  language?: 'vi' | 'en';
  duration_min: number;
  mode?: 'exam' | 'practice';
  kind?: InterviewKind;
  created_at: string;
  average_score: number | null;
  /** The documents of that interview; a new one can use them again. */
  cv_id?: string;
  jd_id?: string;
};

/** Interviews the user still has something to do in. */
export const UNFINISHED = new Set(['PREPARING', 'READY', 'ACTIVE', 'PAUSED']);

export function shortDate(iso: string, locale: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleDateString(locale, {
    timeZone: 'Asia/Ho_Chi_Minh',
    day: 'numeric',
    month: 'numeric',
    year: 'numeric',
  });
}

/** "Backend Engineer", and for a behavioural interview "Backend Engineer · Hành vi". */
export function interviewName(session: SessionSummary, t: Translate): string {
  const kind = session.kind ?? 'technical';
  return kind === 'technical' ? session.role : `${session.role} · ${t(kindLabel(kind))}`;
}

export function startHref(config: {
  role: string;
  level: string;
  duration: number;
  language: string;
  mode?: string;
  kind?: InterviewKind;
  /** Offer the documents of the last interview with this job description. */
  jd?: string;
}): string {
  const { mode, kind, jd, ...rest } = config;
  const query = new URLSearchParams({ ...rest, duration: String(config.duration) });
  if (mode === 'practice') query.set('mode', mode);
  if (kind && kind !== 'technical') query.set('kind', kind);
  if (jd) query.set('jd', jd);
  return `/candidate/consent?${query}`;
}
