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

export type InterviewLanguage = (typeof interviewLanguages)[number]['value'];
export const defaultInterviewLanguage: InterviewLanguage = 'vi';

export function languageLabel(language?: string | null): Message {
  return language === 'en' ? 'English' : 'Tiếng Việt';
}

export function speechLocale(language?: string | null): 'vi-VN' | 'en-US' {
  return language === 'en' ? 'en-US' : 'vi-VN';
}
