import type { InterviewKind } from './interview-options';
import type { VoiceGender } from './voice/gemini-live';

export interface Interviewer {
  id: 'linh' | 'minh' | 'an';
  name: string;
  voice: VoiceGender;
}

/** Who asks the questions: every kind of interview has its own person, in a room of their own. */
const INTERVIEWERS: Record<InterviewKind, Interviewer> = {
  technical: { id: 'minh', name: 'Minh', voice: 'male' },
  behavioral: { id: 'linh', name: 'Linh', voice: 'female' },
  live_code: { id: 'an', name: 'An', voice: 'female' },
};

export const interviewerOf = (kind: InterviewKind): Interviewer => INTERVIEWERS[kind];
