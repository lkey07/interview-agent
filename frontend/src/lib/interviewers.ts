import type { InterviewKind } from './interview-options';
import type { VoiceGender } from './voice/gemini-live';

export interface Interviewer {
  id: 'linh' | 'minh';
  name: string;
  voice: VoiceGender;
}

const LINH: Interviewer = { id: 'linh', name: 'Linh', voice: 'female' };
const MINH: Interviewer = { id: 'minh', name: 'Minh', voice: 'male' };

/** Who asks the questions: someone from the team, or from HR when it is about the person. */
export const interviewerOf = (kind: InterviewKind): Interviewer =>
  kind === 'behavioral' ? LINH : MINH;
