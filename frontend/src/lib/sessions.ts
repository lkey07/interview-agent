/** One interview in the list of the signed-in user, newest first. */
export type SessionSummary = {
  session_id: string;
  status: string;
  role: string;
  level: string;
  language?: 'vi' | 'en';
  duration_min: number;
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

export function startHref(config: {
  role: string;
  level: string;
  duration: number;
  language: string;
}): string {
  const query = new URLSearchParams({ ...config, duration: String(config.duration) });
  return `/candidate/consent?${query}`;
}
