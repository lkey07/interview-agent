import { LABELS } from '@/lib/trace';
import type { RunRow, Step } from './data';

/** What somebody did that made the AI work. */
const ACTIONS: Record<string, string> = {
  prepare: 'Soạn buổi phỏng vấn',
  start: 'Bắt đầu phỏng vấn',
  answer: 'Trả lời câu hỏi',
  live: 'Nói và viết code',
  live_run: 'Chạy code',
  pause: 'Tạm dừng',
  resume: 'Làm tiếp',
  hint: 'Xin gợi ý',
  redo: 'Trả lời lại câu vừa rồi',
  retry: 'Trả lời lại sau buổi',
  finish: 'Chấm điểm',
  finish_close: 'Kết thúc buổi phỏng vấn',
  early_checks: 'Kiểm trước các câu đã trả lời',
  coach: 'Soạn lộ trình luyện tập',
  exercise: 'Chấm bài luyện',
};

/** The steps candidates never see; those they see are named in lib/trace.ts. */
const STEPS: Record<string, string> = {
  // Preparing an interview
  load_sources: 'Đọc CV và mô tả công việc',
  get_competencies: 'Lấy khung năng lực',
  memory_read: 'Đọc kết quả các buổi trước',
  earlier_questions: 'Đọc câu hỏi các buổi trước',
  coach_plan: 'Đọc lộ trình luyện tập',
  CompetencyProfileDraft: 'Đối chiếu CV với công việc',
  RequirementLines: 'Tách yêu cầu của công việc',
  live_requirements: 'Tách yêu cầu của công việc',
  design_requirements: 'Tách yêu cầu của công việc',
  story_requirements: 'Tách yêu cầu của công việc',
  search_questions: 'Tìm câu hỏi trong ngân hàng',
  select_readme: 'Chọn đoạn README liên quan',
  _Questions: 'Viết câu hỏi theo CV và công việc',
  question_rejected: 'Câu hỏi không đạt',
  _Verdicts: 'Soát câu hỏi vừa viết',
  check_questions: 'Soát câu hỏi vừa viết',
  _CvQuestions: 'Viết câu hỏi từ CV',
  story_questions: 'Viết câu hỏi từ CV',
  Scenario: 'Soạn kịch bản',
  OpeningTranslations: 'Dịch câu mở đầu',
  // Answering
  check_answer: 'Đọc lại câu trả lời',
  _StoryTurn: 'Đọc câu chuyện',
  LiveReading: 'Đọc lời nói và code',
  DesignReading: 'Đọc bản thiết kế',
  design_turn: 'Đọc bản thiết kế',
  _OwnQuestion: 'Soạn câu hỏi về code',
  _Hint: 'Soạn gợi ý',
  context_retrieval_fallback: 'Không tra được tài liệu, làm tiếp không có trích dẫn',
  // Checking facts and grading
  _Statements: 'Chọn ý cần kiểm chứng',
  _Reviews: 'Soát kết luận kiểm chứng',
  grade_interview: 'Hội đồng chấm điểm',
  grade_answer_again: 'Chấm câu trả lời lại',
  grader_technical: 'Người chấm kỹ thuật',
  grader_behavioral: 'Người chấm hành vi',
  grader_critic: 'Người chấm phản biện',
  moderator: 'Người tổng hợp điểm',
  reference_answers: 'Lấy đáp án mẫu',
  competency_rubrics: 'Lấy thang điểm',
  GraderDraft: 'Cho điểm',
  JustificationDraft: 'Bảo vệ điểm',
  ModeratorDraft: 'Tổng hợp điểm',
  grade_rejected: 'Bản chấm không đạt',
  justification_rejected: 'Phần bảo vệ điểm không đạt',
  moderation_rejected: 'Bản tổng hợp không đạt',
  check_parts: 'Soát từng ý của câu trả lời',
  _Parts: 'Soát từng ý của câu trả lời',
  check_stories: 'Soát các câu chuyện',
  _LiveGrade: 'Chấm bài live code',
  live_grade: 'Chấm bài live code',
  _DesignGrade: 'Chấm bài thiết kế',
  design_grade: 'Chấm bài thiết kế',
  write_feedback: 'Viết nhận xét',
  _PracticeFeedbackDraft: 'Viết nhận xét',
  feedback_rejected: 'Nhận xét không đạt',
  memory_write: 'Lưu kết quả vào bộ nhớ',
  // The coach
  read_history: 'Đọc lại các câu trả lời cũ',
  save_weak_point: 'Lưu điểm yếu và bài luyện',
  correct_weak_point: 'Sửa phần chưa đạt của điểm yếu',
  finish_plan: 'Chốt lộ trình',
  _Review: 'Soát bài luyện',
  _Checked: 'Chấm bài luyện',
  // Any model or agent
  invalid_output: 'Mô hình trả lời sai khuôn',
  unknown_tool: 'Gọi công cụ không có',
};

/** Why a model call failed: `failure_reason` in llm.py. */
const REASONS: Record<string, string> = {
  timeout: 'trả lời quá lâu',
  quota: 'hết lượt gọi',
  rate_limit: 'gọi quá dày',
  overloaded: 'mô hình quá tải',
  access_denied: 'khoá không dùng được',
  provider_error: 'lỗi phía nhà cung cấp',
  rejected: 'yêu cầu bị từ chối',
  connection: 'mất kết nối',
  invalid_output: 'trả lời sai khuôn',
  cancelled: 'bị dừng giữa chừng',
  unknown: 'lỗi khác',
};

/** The errors worth a sentence; any other is shown by its code alone. */
const ERRORS: Record<string, string> = {
  MODEL_UNAVAILABLE: 'không mô hình nào trả lời được',
  INVALID_MODEL_OUTPUT: 'mô hình trả lời sai khuôn nhiều lần',
  MODEL_BUDGET_EXCEEDED: 'hết số lần gọi mô hình cho phép',
  DEADLINE_EXCEEDED: 'quá thời gian cho phép',
  DEPENDENCY_UNAVAILABLE: 'một phần của hệ thống không trả lời',
  DEPENDENCY_TIMEOUT: 'một phần của hệ thống trả lời quá lâu',
  QUESTION_BANK_UNAVAILABLE: 'không lấy được ngân hàng câu hỏi',
  GRADING_UNAVAILABLE: 'hội đồng chưa chấm được',
  REQUEST_CANCELLED: 'bị dừng giữa chừng',
  INTERNAL_ERROR: 'lỗi trong mã nguồn',
};

export const BLOCKED_REASONS: Record<string, string> = {
  prompt_injection_rule: 'Khớp mẫu câu ra lệnh cho AI',
  prompt_injection: 'Bộ lọc nhận ra lời ra lệnh cho AI',
  empty_answer: 'Câu trả lời trống',
};

export const STATUSES: Record<RunRow['status'], string> = {
  success: 'Xong',
  error: 'Lỗi',
  pending: 'Chờ chấm tiếp',
  blocked: 'Bị chặn',
};

export const actionName = (action: string) => ACTIONS[action] ?? action;

/** A name without a label is shown as it is, so that a new step never breaks the page. */
export const stepName = (name: string) =>
  STEPS[name] ?? ACTIONS[name] ?? LABELS[name]?.done ?? name;

export const reasonName = (reason: string) => REASONS[reason] ?? reason;

export const errorName = (code: string) => (ERRORS[code] ? `${ERRORS[code]} (${code})` : code);

export const isProblem = (step: Step) => step.status === 'error' || step.status === 'timeout';
