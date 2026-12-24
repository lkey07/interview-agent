import type { InterviewKind } from '@/lib/interview-options';

export type TurnAction = 'follow_up' | 'next_question' | 'next_section' | 'clarify' | 'end';

export interface TranscriptTurn {
  turn_id: string;
  role: 'user' | 'assistant';
  question_id: string;
  text: string;
  /** A user turn asking what the question means; it is not graded. */
  kind?: 'answer' | 'clarification_request' | 'skip' | 'dont_know' | 'thinking';
  /** 'voice': spoken and transcribed by the browser. */
  input_mode?: AnswerInputMode;
}

export type AnswerInputMode = 'text' | 'voice';
export type InterviewMode = 'exam' | 'practice';

export interface Citation {
  kind: 'cv' | 'jd' | 'readme' | 'code';
  quote: string;
  label?: string | null;
  url?: string | null;
  /** The whole passage when the question is about the candidate's code. */
  code?: string | null;
}

/** One change the interviewer made to the approved question plan. */
export interface PlanChange {
  after_question_id: string;
  kind: 'add' | 'drop' | 'move';
  question_text: string;
  reason: string;
}

export type LiveStep = 'clarify' | 'approach' | 'code' | 'test' | 'follow_up';

/** The problem of a live-coding interview, as far as the candidate may see it. */
export interface LiveView {
  number: number;
  total: number;
  problem_id: string;
  title: string;
  statement: string;
  /** A call of the function to write, and what it returns. */
  example: string;
  result: string;
  starter: string;
  code: string;
  step: LiveStep;
  /** Answers to what the statement leaves out. */
  facts: string[];
  hints: string[];
  /** Until the interviewer wants the code to be finished; null when it is not being written. */
  code_seconds_left: number | null;
  /** What the last run printed. */
  output: string | null;
}

export interface LiveTaskReport {
  problem_id: string;
  title: string;
  statement: string;
  code: string;
  /** null when the code could not be run. */
  tests_passed: number | null;
  tests_total: number | null;
  /** false: right, but too slow for large inputs. */
  large_passed: boolean | null;
  seconds: Partial<Record<LiveStep, number>>;
  facts_asked: string[];
  facts_missed: string[];
  hints: number;
  runs: number;
  better: string;
}

export interface GradedSide {
  competency_id: string;
  comment: string;
  /** Why the application lowered the score. The last four belong to system design. */
  limit:
    | 'hints'
    | 'not_asked'
    | 'tests'
    | 'not_tested'
    | 'silent'
    | 'no_questions'
    | 'prompted'
    | 'mistakes'
    | 'not_reached'
    | null;
}

export type DesignStep = 'requirements' | 'design' | 'deep' | 'change';

/** A part of the system, as the candidate named it. */
export interface DesignPart {
  name: string;
  kind: 'client' | 'service' | 'database' | 'cache' | 'queue' | 'storage' | 'external' | 'other';
}

export interface DesignLink {
  source: string;
  target: string;
  label: string;
}

/** The problem of a system design interview and the design so far. */
export interface DesignView {
  title: string;
  statement: string;
  step: DesignStep;
  /** Answers to what the statement leaves out. */
  facts: string[];
  parts: DesignPart[];
  links: DesignLink[];
}

export interface DesignReport {
  sides: GradedSide[];
  title: string;
  statement: string;
  seconds: Partial<Record<DesignStep, number>>;
  facts_asked: string[];
  facts_missed: string[];
  open_needs: string[];
  topics: { question: string; said: string[]; missing: string[] }[];
  mistakes: { quote: string; turn_id: string; correction: string }[];
  parts: DesignPart[];
  links: DesignLink[];
  good: string;
  practise: string;
}

export interface LiveReport {
  sides: GradedSide[];
  tasks: LiveTaskReport[];
  practise: string;
}

export interface CoreSessionView {
  session_id: string;
  revision: number;
  status: 'PREPARING' | 'READY' | 'ACTIVE' | 'PAUSED' | 'FINISHING' | 'COMPLETED';
  /** Session language: picks speech recognition and the reading voice. */
  language?: 'vi' | 'en';
  remaining_seconds: number;
  question_id: string | null;
  bank_question_id?: string | null;
  /** 'practice' offers hints and taking back the last answer. */
  mode?: InterviewMode;
  /** 'behavioral' asks for stories of the candidate's own past, 'live_code' for code while talking,
   * 'system_design' for a system described in words. */
  kind?: InterviewKind;
  /** Practice: hints for the question being asked, how many more it may have, whether the last answer can be taken back. */
  hints?: string[];
  hints_left?: number;
  can_redo?: boolean;
  /** Only in a live-coding interview that is going on. */
  live?: LiveView | null;
  /** Only in a system design interview that is going on. */
  design?: DesignView | null;
  utterance: string | null;
  progress: { asked: number; total: number };
  warnings: string[];
  action: TurnAction | null;
  reason: string | null;
  scenario_preview: {
    scenario_digest: string;
    duration_min: number;
    language?: 'vi' | 'en';
    sections: { competency_id?: string | null; topic: string; question_count: number }[];
    focused_weak_competencies?: string[];
    code_repositories?: string[];
  } | null;
  citations: Citation[];
  transcript?: TranscriptTurn[];
  plan_change_count?: number;
  /** Filled once the interview is over. */
  plan_changes?: PlanChange[];
  blocked?: boolean;
  block_reason?: string | null;
  block_message?: string | null;
}

export interface CoreFeedbackItem {
  competency_id: string;
  text: string;
  evidence: { turn_id: string; quote: string }[];
  basis: 'answer_evidence' | 'rubric_validated';
  kind: 'strength' | 'improvement';
}

export interface CoreConclusion {
  status: 'scored' | 'insufficient_evidence' | 'unavailable';
  scored_count: number;
  total_count: number;
  insufficient_evidence_count: number;
  unavailable_count: number;
  average_score: number | null;
  strength: CoreFeedbackItem | null;
  improvement: CoreFeedbackItem | null;
}

export interface CodingReview {
  line: number;
  quote: string;
  question: string;
  quality: string;
  answer?: string;
  feedback?: string;
}

export interface CouncilGraderScore {
  grader_id: string;
  initial_score: number | null;
  final_score: number | null;
  insufficient_evidence: boolean;
  asked_to_justify: boolean;
  revised: boolean;
  rationale: string;
  justification: string | null;
  evidence: { turn_id: string; quote: string }[];
  signals_found: string[];
  signals_missing: string[];
  errors_found?: string[];
  confidence: number;
  /** Rubric v3: essential points per question and whether the answer covers them. */
  key_points?: {
    question_id: string;
    point: string;
    coverage: 'covered' | 'partial' | 'missing';
    quote: string | null;
  }[];
}

export interface CouncilCompetency {
  competency_id: string;
  grader_scores: CouncilGraderScore[];
  initial_spread: number | null;
  final_spread: number | null;
  justification_round: boolean;
  final_score: number | null;
  method: 'median' | 'insufficient_evidence' | 'no_valid_grader';
  needs_human_review: boolean;
  review_reasons: string[];
  moderator_note: string;
}

export interface CouncilSummary {
  council_version: string;
  rubric_version: string;
  graders: {
    grader_id: string;
    role: string;
    status: 'ok' | 'invalid_output' | 'unavailable';
    error_code: string | null;
    corrections: number;
    model?: string | null;
  }[];
  moderator_model?: string | null;
  competencies: CouncilCompetency[];
  justification_rounds: number;
  disagreement_threshold: number;
  usage: {
    agent_id: string;
    model_calls: number;
    input_tokens: number;
    output_tokens: number;
    latency_ms: number;
  }[];
  total_model_calls: number;
  total_input_tokens: number;
  total_output_tokens: number;
  wall_time_ms: number;
}

export interface FeedbackStrength {
  point: string;
  evidence: { turn_id: string; quote: string };
}

export interface MissingSignalItem {
  expected_signal: string;
  explanation: string;
}

export interface StarSampleAnswer {
  situation: string;
  task: string;
  action: string;
  result: string;
}

export interface QuestionFeedback {
  question_id: string;
  competency_id: string;
  question_type: 'technical' | 'behavioral' | 'situational';
  expected_signals: string[];
  strengths: FeedbackStrength[];
  missing_points: MissingSignalItem[];
  sample_answer: string;
  star_sample_answer?: StarSampleAnswer | null;
  /** Behavioural questions: the STAR parts the candidate's answers told; null when unknown. */
  star_parts?: (keyof StarSampleAnswer)[] | null;
}

export interface ImprovementAction {
  competency_id: string;
  goal: string;
  concrete_actions: string[];
  practice_focus: string;
}

export interface ImprovementPlan {
  summary: string;
  priority_competencies: string[];
  action_items: ImprovementAction[];
  next_session_focus: string;
}

export interface PracticeFeedback {
  skill_name: string;
  skill_version: string;
  question_feedbacks: QuestionFeedback[];
  improvement_plan: ImprovementPlan;
}

/** A technical statement of the candidate that was settled with evidence before grading. */
export interface FactCheck {
  question_id: string;
  turn_id: string;
  claim: string;
  verdict: 'correct' | 'incorrect';
  explanation: string;
  sources: { kind: 'docs' | 'code' | 'run'; title: string; url?: string | null; quote: string }[];
}

export interface AnswerRetry {
  retry_id: string;
  question_id: string;
  answer: string;
  input_mode: 'text' | 'voice';
  created_at: number;
  evaluation: CoreReport['question_evaluations'][number];
  /** How a spoken one was said. */
  delivery?: SpokenDelivery | null;
}

/** What to change about how an answer was spoken. */
export type DeliveryNote =
  'long_pauses' | 'slow_start' | 'fast' | 'slow' | 'fillers' | 'short' | 'long';

/** How the spoken answers to one question went. The timing is missing for answers without it. */
export interface SpokenDelivery {
  question_id: string;
  words: number;
  /** Filler sounds in the transcript, which leaves out most of them. */
  fillers: number;
  talk_seconds?: number;
  /** Words a minute, long pauses left out; null when there was too little speech. */
  pace?: number | null;
  /** Silences of 3 seconds or more. */
  pauses?: number;
  longest_pause_seconds?: number;
  wait_seconds?: number;
  notes: DeliveryNote[];
}

export interface CoreReport {
  fact_checks?: FactCheck[];
  coding?: {
    problem_id: string;
    title: string;
    review?: CodingReview | null;
    runtime_ms?: number | null;
    tests_passed: number;
    tests_total: number;
  }[];
  summary: string;
  conclusion?: CoreConclusion | null;
  competencies: {
    competency_id: string;
    status: 'scored' | 'insufficient_evidence' | 'unavailable';
    score: number | null;
    evidence: { turn_id: string; quote: string }[];
    rubric_version: string | null;
    rubric_level_matched?: string | null;
    confidence?: number;
    signals_found?: string[];
    signals_missing?: string[];
    needs_human_review?: boolean;
  }[];
  council?: CouncilSummary | null;
  /** competency_id -> readable title. */
  competency_titles?: Record<string, string>;
  /** Candidate turn IDs answered by voice (speech recognition), used to mark ASR quotes. */
  spoken_turn_ids?: string[];
  /** The candidate's own answers, per question. */
  answers?: {
    question_id: string;
    turn_id: string;
    text: string;
    input_mode: 'text' | 'voice';
    /** 'assistant' for a follow-up question that was asked about the answer. */
    role?: 'user' | 'assistant';
  }[];
  /** How each question with a spoken answer was spoken. */
  delivery?: SpokenDelivery[];
  mode?: InterviewMode;
  kind?: InterviewKind;
  role?: string;
  level?: string;
  language?: 'vi' | 'en';
  duration_min?: number;
  /** Practice: the hints given, and what they took from the average (already taken). */
  hints?: { question_id: string; text: string; created_at: number }[];
  hint_penalty?: number;
  /** Answers given again after the interview; they do not change its score. */
  retries?: AnswerRetry[];
  /** How often each question can be answered again. */
  max_retries?: number;
  question_evaluations: {
    question_id: string;
    competency_id: string;
    question_text: string;
    status: 'scored' | 'insufficient_evidence' | 'unavailable';
    accuracy: number | null;
    completeness: number | null;
    explanation: number | null;
    comment: string | null;
    reason: 'skipped' | 'not_answered' | 'grading_unavailable' | null;
    evidence: { turn_id: string; quote: string }[];
  }[];
  feedback: CoreFeedbackItem[];
  practice_feedback?: PracticeFeedback | null;
  live_code?: LiveReport | null;
  design?: DesignReport | null;
  warnings: string[];
}

export interface MemorySessionRecord {
  session_id: string;
  date: string;
  role: string;
  level: 'intern' | 'junior' | 'middle' | 'senior';
  scores: Record<string, number>;
  average_score: number | null;
  mode?: InterviewMode;
  kind?: InterviewKind;
}

/** Something the candidate said about their own work in an interview. */
export interface ToldNote {
  note_id: string;
  session_id: string;
  date: string;
  text: string;
}

export interface CandidateMemory {
  candidate_id: string;
  target_role: string;
  target_level: 'intern' | 'junior' | 'middle' | 'senior';
  weak_competencies: string[];
  sessions: MemorySessionRecord[];
  improvement_plan: string;
  /** The candidate's own request; interviews do not rewrite it. */
  candidate_note?: string;
  /** The job descriptions practised for. A line asked as a topic of its own has a title. */
  job_targets?: { requirements: { competency_id: string; title?: string; quote?: string }[] }[];
  told?: ToldNote[];
  retention_days: number;
  updated_at: string;
  expires_at: string;
}

export interface CompetencyProgressPoint {
  session_id: string;
  date: string;
  score: number;
}

export interface CompetencyProgressTrend {
  competency_id: string;
  latest_score: number;
  previous_score: number | null;
  delta: number | null;
  average_score: number;
  is_weak: boolean;
  history: CompetencyProgressPoint[];
}

export interface ProgressDashboard {
  candidate_id: string;
  target_role: string;
  target_level: 'intern' | 'junior' | 'middle' | 'senior';
  total_sessions: number;
  weak_competencies: string[];
  first_average: number | null;
  latest_average: number | null;
  average_delta: number | null;
  sessions: MemorySessionRecord[];
  competency_trends: CompetencyProgressTrend[];
  readiness?: JobReadiness[];
}

export type ReadinessStatus = 'proven' | 'weak' | 'not_asked';

/** One requirement of a job description and where the candidate stands on it. */
export interface ReadinessItem {
  /** null: a line of the job description itself, not one of the app's topics. */
  competency_id: string | null;
  /** The job description's own words for it; may be empty. */
  quotes: string[];
  status: ReadinessStatus;
  latest_score: number | null;
}

/** A job description practised for, newest first; what still needs work comes first. */
export interface JobReadiness {
  jd_id: string;
  role: string;
  level: 'intern' | 'junior' | 'middle' | 'senior';
  last_practiced: string;
  /** 'YYYY-MM-DD', set by the candidate. */
  interview_date: string | null;
  /** The kinds of interview done for this job description. */
  kinds?: InterviewKind[];
  items: ReadinessItem[];
}

export interface AvailableCompetency {
  competency_id: string;
  title: string;
  titles?: { vi?: string; en?: string };
  description: string;
  role: string;
  level: 'intern' | 'junior' | 'middle' | 'senior';
}

export interface MemoryResponse {
  exists: boolean;
  memory: CandidateMemory | null;
  dashboard: ProgressDashboard;
  sanitized_pii_types?: string[];
  available_competencies?: AvailableCompetency[];
  /** Topics of behavioural interviews. */
  story_topics?: {
    competency_id: string;
    titles: { vi: string; en: string };
    levels: AvailableCompetency['level'][];
  }[];
  /** What live-coding interviews are graded on. */
  live_topics?: { competency_id: string; titles: { vi: string; en: string } }[];
}

export type PracticeRecurrence = 'none' | 'daily' | 'weekly';

export interface PracticeScheduleResult {
  event_uid: string;
  filename: string;
  title: string;
  description: string;
  start_at_utc: string;
  end_at_utc: string;
  timezone: string;
  duration_min: number;
  recurrence: PracticeRecurrence;
  occurrences: number;
  rrule: string | null;
  reminder_minutes: number;
  focus_competencies: string[];
  ics_content: string;
  google_calendar_url: string;
  outlook_calendar_url: string;
  outlook_supports_recurrence: boolean;
  sanitized_pii_types: string[];
}

export interface ChatMessage {
  id: string;
  sender: 'agent' | 'candidate';
  timestamp: string;
  text: string;
  wordCount?: number;
  followUpCount?: number;
  referencedSpan?: string;
  guardPassed?: boolean;
  citations?: Citation[];
  /** Turn whose trace is shown under this agent reply. */
  traceTurnId?: string;
  /** A candidate answer given by voice. */
  spoken?: boolean;
}

export type TraceStatus = 'running' | 'ok' | 'error' | 'timeout' | 'cancelled';
export type TraceType = 'tool' | 'model' | 'workflow';

/** One raw start or end event as the trace API returns it. */
export interface TraceEvent {
  seq: number;
  span_id: string;
  parent_id: string | null;
  operation_id: string;
  name: string;
  type: TraceType;
  status: TraceStatus;
  duration_ms: number;
  attempt: number | null;
  error_code: string | null;
  timestamp: string;
}

export interface TraceResponse {
  events: TraceEvent[];
  next_cursor: number;
  has_more: boolean;
}

/** A start/end pair folded into the step the user sees. */
export interface TraceStep {
  spanId: string;
  parentId: string | null;
  operationId: string;
  /** 1-based position of the attempt (re-execution of the turn) this step belongs to. */
  attempt: number;
  name: string;
  type: TraceType;
  status: TraceStatus;
  durationMs: number | null;
  modelAttempt: number | null;
  depth: number;
}
