import type { Message } from '@/lib/i18n';

export const interviewRoles = [
  'AI Engineer',
  'Software Engineer',
  'Backend Engineer',
  'Frontend Engineer',
  'Fullstack Engineer',
  'DevOps Engineer',
  'Data Engineer',
  'Data Science',
  'QA Engineer',
] as const;
export type InterviewRole = (typeof interviewRoles)[number];
export const defaultInterviewRole: InterviewRole = 'AI Engineer';

export const interviewLevels = [
  { value: 'intern', label: 'Intern' },
  { value: 'junior', label: 'Junior' },
  { value: 'middle', label: 'Middle' },
  { value: 'senior', label: 'Senior' },
] as const;

/** Phút. */
export const durations = [30, 45, 60];

export type InterviewLevel = (typeof interviewLevels)[number]['value'];

export const interviewLanguages = [
  { value: 'vi', label: 'Tiếng Việt' },
  { value: 'en', label: 'English' },
] as const;

export const interviewModes = [
  { value: 'exam', label: 'Thi thật' },
  { value: 'practice', label: 'Luyện tập' },
] as const;

export type InterviewModeChoice = (typeof interviewModes)[number]['value'];

/** What a whole interview is about: the skills of the job, the candidate's own past, a problem in code, or a system. */
export const interviewKinds = [
  { value: 'technical', label: 'Kỹ thuật' },
  { value: 'behavioral', label: 'Hành vi' },
  { value: 'live_code', label: 'Live code' },
  { value: 'system_design', label: 'Thiết kế hệ thống' },
] as const;

export type InterviewKind = (typeof interviewKinds)[number]['value'];

export const interviewKind = (value: unknown): InterviewKind =>
  interviewKinds.find((item) => item.value === value)?.value ?? 'technical';

export const kindLabel = (kind: InterviewKind): Message =>
  interviewKinds.find((item) => item.value === kind)!.label;

/** The kind of interview a topic belongs to. Only technical topics differ between roles. */
export function kindOfTopic(competencyId: string): InterviewKind {
  if (competencyId.startsWith('BHV-')) return 'behavioral'; // story_topics.py
  if (competencyId.startsWith('DSN-')) return 'system_design'; // design_problems.py
  return competencyId.startsWith('LIVE-') ? 'live_code' : 'technical'; // live_problems.py
}

/** A topic answered with a story of one's own; the introduction of a behavioural interview is none. */
export const isStoryTopic = (competencyId: string): boolean =>
  kindOfTopic(competencyId) === 'behavioral' && competencyId !== 'BHV-INTRO';

export type InterviewLanguage = (typeof interviewLanguages)[number]['value'];
export const defaultInterviewLanguage: InterviewLanguage = 'vi';

export function languageLabel(language?: string | null): Message {
  return language === 'en' ? 'English' : 'Tiếng Việt';
}

export function speechLocale(language?: string | null): 'vi-VN' | 'en-US' {
  return language === 'en' ? 'en-US' : 'vi-VN';
}
