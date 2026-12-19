export type CoachApproach =
  'foundations' | 'worked_example' | 'contrast' | 'hands_on' | 'scenario' | 'teach_back';

export interface ExerciseAttempt {
  at: string;
  answer: string;
  passed: boolean;
  /** For code: what the tests printed. */
  feedback: string;
  missing: string[];
}

export interface CoachExercise {
  exercise_id: string;
  kind: 'explain' | 'code';
  task: string;
  minutes: number;
  starter_code: string;
  tests: string;
  attempts: ExerciseAttempt[];
  passed: boolean;
  attempts_left: number;
  /** Null until the exercise is passed or was tried twice. */
  solution: string | null;
}

export interface RecheckResult {
  session_id: string;
  at: string;
  question: string;
  score: number;
  outcome: 'solved' | 'improved' | 'stuck';
  approach: CoachApproach;
}

export interface CoachFocus {
  focus_id: string;
  competency_id: string;
  title: string;
  weak_point: string;
  quote: string;
  baseline: number;
  approach: CoachApproach;
  reason: string;
  reading: { title: string; url: string }[];
  exercises: CoachExercise[];
  rechecks: RecheckResult[];
  status: 'active' | 'solved' | 'closed';
}

export interface CoachPlan {
  role: string;
  level: string;
  language: 'vi' | 'en';
  summary: string;
  focuses: CoachFocus[];
  queue: { competency_id: string; title: string; reason: string }[];
  next_interview_in_days: number | null;
  updated_at: string;
  interviews: number;
}

export interface CoachResponse {
  status: 'empty' | 'working' | 'failed' | 'ready';
  plan: CoachPlan | null;
}
