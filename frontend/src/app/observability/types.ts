import type { ContextStatusView } from '@/types/interview';

export const actions = {
  prepare: 'Chuẩn bị kịch bản',
  answer: 'Xử lý câu trả lời',
  finish: 'Chấm cuối phiên',
  coding_review: 'Hỏi đáp sau code',
  live: 'Đáp trong live code',
} as const;

export const shortActions: Record<keyof typeof actions, string> = {
  prepare: 'Chuẩn bị',
  answer: 'Trả lời',
  finish: 'Chấm điểm',
  coding_review: 'Hỏi đáp code',
  live: 'Live code',
};

export const codingReviewCategoryLabels: Record<string, string> = {
  complexity: 'Độ phức tạp & Tối ưu',
  memory_tradeoff: 'Đánh đổi Bộ nhớ',
  edge_case: 'Trường hợp biên',
  invariant: 'Bất biến & Dừng',
  recursion: 'Đệ quy & Stack',
  scale_followup: 'Mở rộng ràng buộc',
  correctness: 'Tính đúng đắn',
  syntax: 'Cú pháp',
};

export type Action = keyof typeof actions;
export const actionKeys = Object.keys(actions) as Action[];

export const statusLabels = {
  success: 'Thành công',
  error: 'Thất bại',
  pending: 'Đang chờ kết quả',
  blocked: 'Bị chặn',
} as const;

export type Status = keyof typeof statusLabels;

export const statusStyles: Record<Status, string> = {
  success: 'bg-success-bg text-success',
  error: 'bg-danger-bg text-danger',
  pending: 'bg-warning-bg text-warning',
  blocked: 'bg-warning-bg text-warning',
};

export const sessionStatusLabels: Record<string, string> = {
  PREPARING: 'Đang chuẩn bị',
  READY: 'Chờ duyệt kịch bản',
  ACTIVE: 'Đang phỏng vấn',
  PAUSED: 'Tạm dừng',
  FINISHING: 'Đang chấm điểm',
  COMPLETED: 'Hoàn thành',
};

export const sessionStatusStyles: Record<string, string> = {
  PREPARING: 'bg-secondary text-muted',
  READY: 'bg-warning-bg text-warning',
  ACTIVE: 'bg-primary-light text-primary',
  PAUSED: 'bg-secondary text-foreground',
  FINISHING: 'bg-warning-bg text-warning',
  COMPLETED: 'bg-success-bg text-success',
};

export const levels: Record<string, string> = {
  intern: 'Thực tập',
  junior: 'Junior',
  middle: 'Middle',
  senior: 'Senior',
};

export const focusLabels = {
  all: 'Tất cả lượt chạy',
  error: 'Thất bại',
  pending: 'Đang chờ kết quả',
  success_with_issues: 'Hoàn tất có sự cố',
  model_errors: 'Có lỗi model',
  tool_errors: 'Có lỗi tool',
  tokens: 'Token xác nhận cao nhất',
  incomplete_tokens: 'Thiếu số liệu token',
  over_budget: 'Vượt ngân sách token',
  no_model: 'Không gọi model',
  latency: 'Xử lý lâu nhất',
  blocked: 'Backend chặn',
} as const;

export type Focus = keyof typeof focusLabels;

export const focusGroups = [
  {
    label: 'Kết quả & Kiểm soát',
    options: ['error', 'pending', 'success_with_issues', 'blocked'] as Focus[],
  },
  {
    label: 'Hiệu năng & Lỗi',
    options: ['model_errors', 'tool_errors', 'latency'] as Focus[],
  },
  {
    label: 'Chi phí Token',
    options: ['over_budget', 'tokens', 'incomplete_tokens', 'no_model'] as Focus[],
  },
] as const;

export const modelFailureReasons: Record<string, string> = {
  timeout: 'Hết thời gian chờ',
  quota: 'Chạm hạn mức sử dụng',
  overloaded: 'Model quá tải',
  rate_limit: 'Bị giới hạn tần suất',
  unavailable: 'Dịch vụ tạm gián đoạn',
  access_denied: 'Lỗi xác thực hoặc quyền truy cập',
  not_found: 'Thiếu model hoặc tài nguyên',
  provider_error: 'Lỗi dịch vụ model',
  request_rejected: 'Yêu cầu bị từ chối',
  connection: 'Lỗi kết nối',
  cancelled: 'Lượt gọi bị hủy khi đang chờ phản hồi',
  setup: 'Lỗi trước khi gửi yêu cầu',
  invalid_output: 'Phản hồi sai định dạng',
  unknown: 'Chưa phân loại được nguyên nhân',
};

export const guardFlagLabels: Record<string, string> = {
  prompt_injection: 'Phát hiện prompt injection (ONNX)',
  prompt_injection_rule: 'Phát hiện prompt injection (Rule VI)',
  possible_injection: 'Nghi vấn prompt injection',
  empty_answer: 'Câu trả lời rỗng',
};

export type GuardDetail = {
  blocked?: boolean | null;
  session_id?: string | null;
  user_id?: string | null;
  detected_at?: string | null;
  blocked_text?: string | null;
  malicious_score?: number | null;
  threshold?: number | null;
  reason?: string | null;
  question_id?: string | null;
  model_id?: string | null;
};

export type TokenStatus = 'no_model' | 'within_budget' | 'over_budget' | 'unknown';

export type Tool = {
  name: string;
  calls: number;
  errors: number;
  error_codes: Record<string, number>;
};

export type ToolMetric = Tool & {
  affected_runs: number;
  error_rate: number;
  duration_samples: number;
  avg_duration_ms: number | null;
  p95_duration_ms: number | null;
};

export type ModelCallFailure = {
  model: string;
  attempt: number;
  reason: string;
  http_status?: number | null;
  retryable: boolean;
  exception_type?: string | null;
  step?: string | null;
  provider?: string | null;
  provider_code?: string | null;
  provider_hint?: string | null;
  request_id?: string | null;
  occurred_at?: string | null;
  duration_ms?: number | null;
  response_model?: string | null;
  response_provider?: string | null;
  response_attempt?: number | null;
};

export type ModelCallRecord = {
  invocation_id: string;
  attempt: number;
  started_at: number;
  duration_ms: number;
  model: string;
  provider_model?: string;
  provider?: string;
  step?: string;
  status: 'ok' | 'error';
  attempted: boolean;
  reason?: string;
  validation_error?: string;
  request_id?: string;
  generation_id?: string;
  input_tokens?: number;
  output_tokens?: number;
  reasoning_tokens?: number;
  cached_tokens?: number;
  estimated_input: boolean;
  estimated_output: boolean;
  reconciliation?: 'pending' | 'confirmed' | 'unavailable';
};

export type TraceSpan = {
  run_id: string;
  span_id: string;
  parent_id: string | null;
  operation_id: string;
  turn_id: string | null;
  name: string;
  type: 'tool' | 'model' | 'workflow';
  status: 'running' | 'ok' | 'error' | 'timeout' | 'cancelled';
  duration_ms: number;
  attempt: number | null;
  error_code: string | null;
  timestamp: string;
};

export type Run = {
  id: string;
  action: Action;
  started_at: number;
  ended_at?: number;
  status: Status;
  error_code: string | null;
  guard_flag?: string | null;
  guard_detail?: GuardDetail | null;
  duration_ms: number | null;
  attempts: number;
  input_tokens: number;
  output_tokens: number;
  confirmed_input_tokens: number;
  confirmed_output_tokens: number;
  confirmed_total_tokens?: number;
  confirmed_reasoning_tokens?: number;
  confirmed_cached_tokens?: number;
  cache_hit_rate?: number | null;
  tokens_fully_confirmed: boolean;
  model_calls: number;
  model_call_errors: number;
  model_call_failures?: ModelCallFailure[];
  model_call_records?: ModelCallRecord[];
  model_output_errors?: number;
  usage_calls: number;
  confirmed_usage_calls: number;
  pending_usage_calls?: number;
  success_with_issues?: boolean;
  recovered?: boolean;
  previous_error_codes?: string[];
  token_budget: number | null;
  budget_is_current: boolean;
  token_status: TokenStatus;
  missing_usage: boolean;
  token_source?: 'estimated' | 'unknown' | 'reported';
  guard_source: 'backend' | null;
  coding_review_meta?: Record<string, string> | null;
  tools: Tool[];
  sequence?: number;
  turn_number?: number | null;
  spans?: TraceSpan[];
};

export type LatencyDetail = {
  samples: number;
  p50_ms: number | null;
  p95_ms: number | null;
  min_ms: number | null;
  max_ms: number | null;
  avg_ms: number | null;
};

export type ActionTokenStats = {
  budget: number;
  runs: number;
  samples: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_cached_tokens?: number;
  cache_hit_rate?: number | null;
  avg_input_tokens: number | null;
  avg_output_tokens: number | null;
  avg_total_tokens: number | null;
  p95_total_tokens: number | null;
  max_total_tokens: number | null;
  over_budget: number;
};

export type TimelineBucket = {
  bucket_start: number;
  label: string;
  total: number;
  success: number;
  error: number;
  blocked: number;
  pending: number;
  confirmed_input_tokens: number;
  confirmed_output_tokens: number;
  latency_p95_ms: number | null;
  latency_samples: number;
};

export type RecentTokenPoint = {
  id: string;
  action: Action;
  started_at: number;
  status: Status;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  cached_tokens?: number;
  cache_hit_rate?: number | null;
  total_tokens: number;
  fully_confirmed: boolean;
  token_budget: number | null;
  over_budget: boolean;
  duration_ms: number | null;
};

export type Approval = {
  role: string;
  level: string;
  created_at: number;
  ready_at: number | null;
};

export type SummaryMetrics = {
  total: number;
  success: number;
  error: number;
  pending: number;
  blocked: number;
  awaiting_approval: number;
  success_with_issues: number;
  model_error_runs: number;
  success_rate: number | null;
  average_tokens: number | null;
  avg_input_tokens: number | null;
  avg_output_tokens: number | null;
  p95_tokens: number | null;
  max_tokens: number | null;
  confirmed_input_tokens: number;
  confirmed_output_tokens: number;
  confirmed_total_tokens?: number;
  confirmed_reasoning_tokens: number;
  confirmed_cached_tokens: number;
  cache_hit_rate?: number | null;
  token_samples: number;
  estimated_token_samples: number;
  unknown_source_token_samples: number;
  usage_calls: number;
  confirmed_usage_calls: number;
  pending_usage_calls: number;
  over_budget: number;
  no_model: number;
  incomplete_tokens: number;
  unknown_tokens: number;
  latency_p95_ms: number | null;
  latency_p50_ms: number | null;
  latency_min_ms: number | null;
  latency_max_ms: number | null;
  latency_avg_ms: number | null;
  latency_samples: number;
  total_tool_calls: number;
  total_tool_errors: number;
  tool_error_rate: number | null;
};

export type Snapshot = {
  updated_at: number;
  summary: SummaryMetrics;
  token_budgets: Record<Action, number>;
  latency_by_action: Record<Action, { p95_ms: number | null; samples: number }>;
  latency_breakdown: {
    overall: LatencyDetail;
    by_action: Record<Action, LatencyDetail>;
  };
  token_by_action: Record<Action, ActionTokenStats>;
  guard_breakdown: {
    backend_blocked: number;
    awaiting_approval: number;
    flags: Record<string, number>;
  };
  coding_review_stats?: {
    questions_llm: number;
    questions_ast: number;
    explanations_graded: number;
    categories: Record<string, number>;
  };
  timeline: TimelineBucket[];
  recent_token_series: RecentTokenPoint[];
  approvals: Approval[];
  model_error_filters: { models: string[]; reasons: string[] };
  tools: (Tool & { affected_runs: number })[];
  tool_metrics: ToolMetric[];
  runs: Run[];
  matching_runs: number;
  page: number;
  page_count: number;
};

export type UserSummary = {
  owner_id: string;
  email: string | null;
  is_verified: boolean | null;
  session_count: number;
  active_sessions: number;
  awaiting_approval_sessions: number;
  completed_sessions: number;
  run_count: number;
  success_count: number;
  error_count: number;
  pending_count: number;
  blocked_count: number;
  success_with_issues: number;
  success_rate: number | null;
  confirmed_input_tokens: number;
  confirmed_output_tokens: number;
  confirmed_total_tokens?: number;
  confirmed_reasoning_tokens: number;
  confirmed_cached_tokens?: number;
  cache_hit_rate?: number | null;
  confirmed_runs: number;
  usage_calls: number;
  confirmed_usage_calls: number;
  over_budget_runs: number;
  latency_p95_ms: number | null;
  latency_p50_ms: number | null;
  latency_samples: number;
  tool_calls: number;
  tool_errors: number;
  model_errors: number;
  last_active_at: number | null;
};

export type SessionSummary = {
  session_id: string;
  owner_id: string;
  owner_email: string | null;
  role: string;
  level: string;
  duration_min: number | null;
  language: string;
  session_status: string;
  awaiting_approval: boolean;
  created_at: number;
  ready_at: number | null;
  prepare_runs: number;
  answer_runs: number;
  finish_runs: number;
  coding_review_runs?: number;
  run_count: number;
  success_count: number;
  error_count: number;
  pending_count: number;
  blocked_count: number;
  success_with_issues: number;
  success_rate: number | null;
  confirmed_input_tokens: number;
  confirmed_output_tokens: number;
  confirmed_total_tokens?: number;
  confirmed_reasoning_tokens: number;
  confirmed_cached_tokens?: number;
  cache_hit_rate?: number | null;
  confirmed_runs: number;
  usage_calls: number;
  confirmed_usage_calls: number;
  over_budget_runs: number;
  latency_p95_ms: number | null;
  latency_p50_ms: number | null;
  latency_samples: number;
  tool_calls: number;
  tool_errors: number;
  model_errors: number;
  last_active_at: number | null;
};

export type SessionDetail = {
  updated_at: number;
  session: {
    session_id: string;
    owner_id: string;
    owner_email: string | null;
    owner_verified: boolean | null;
    role: string;
    level: string;
    duration_min: number | null;
    language: string;
    session_status: string;
    awaiting_approval: boolean;
    created_at: number;
    ready_at: number | null;
  };
  summary: SummaryMetrics;
  token_budgets: Record<Action, number>;
  latency_breakdown: {
    overall: LatencyDetail;
    by_action: Record<Action, LatencyDetail>;
  };
  token_by_action: Record<Action, ActionTokenStats>;
  tool_metrics: ToolMetric[];
  guard_breakdown: {
    backend_blocked: number;
    awaiting_approval: number;
    flags: Record<string, number>;
  };
  coding_review_stats?: {
    questions_llm: number;
    questions_ast: number;
    explanations_graded: number;
    categories: Record<string, number>;
  };
  runs: Run[];
  context_status?: ContextStatusView | null;
};
