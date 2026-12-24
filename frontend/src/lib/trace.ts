import type { Message, Translate } from '@/lib/i18n';
import type {
  TraceEvent,
  TraceResponse,
  TraceStatus,
  TraceStep,
  TraceType,
} from '@/types/interview';

const LABELS: Record<string, { running: Message; done: Message }> = {
  answer: { running: 'Đang xử lý câu trả lời…', done: 'Xử lý câu trả lời' },
  guard: { running: 'Đang kiểm tra câu trả lời…', done: 'Kiểm tra câu trả lời' },
  speech_to_text: {
    running: 'Đang nhận bản chép giọng nói…',
    done: 'Chép giọng nói thành chữ',
  },
  read_story: { running: 'Đang nghe câu chuyện của bạn…', done: 'Đọc câu chuyện' },
  compact_context: {
    running: 'Đang chuẩn bị ngữ cảnh hội thoại…',
    done: 'Chuẩn bị ngữ cảnh hội thoại',
  },
  compaction: { running: 'Đang tóm tắt phần hội thoại cũ…', done: 'Tóm tắt phần hội thoại cũ' },
  retrieve_context: { running: 'Đang truy xuất ngữ cảnh…', done: 'Truy xuất ngữ cảnh' },
  build_context: { running: 'Đang dựng lịch sử hội thoại…', done: 'Dựng lịch sử hội thoại' },
  verify_claim: { running: 'Đang đối chiếu với CV/JD…', done: 'Đối chiếu với CV/JD' },
  search_profile_evidence: {
    running: 'Đang tìm bằng chứng trong CV/JD…',
    done: 'Tìm bằng chứng trong CV/JD',
  },
  decide: { running: 'Đang chọn bước tiếp theo…', done: 'Chọn bước tiếp theo' },
  // Agent loop: its graph nodes, its model call and the tools it may pick.
  agent_reason: { running: 'Đang cân nhắc cách xử lý…', done: 'Cân nhắc cách xử lý' },
  agent_tools: { running: 'Đang dùng công cụ hỗ trợ…', done: 'Dùng công cụ hỗ trợ' },
  fallback_decide: {
    running: 'Đang chọn bước tiếp theo (dự phòng)…',
    done: 'Chọn bước tiếp theo (dự phòng)',
  },
  finalize: { running: 'Đang chốt câu hỏi tiếp theo…', done: 'Chốt câu hỏi tiếp theo' },
  agent_model: { running: 'Đang suy luận…', done: 'Suy luận' },
  search_cv_jd: { running: 'Đang tìm trong CV/JD…', done: 'Tìm trong CV/JD' },
  search_question_bank: {
    running: 'Đang tìm trong ngân hàng câu hỏi…',
    done: 'Tìm trong ngân hàng câu hỏi',
  },
  investigate_code: { running: 'Đang đọc mã nguồn GitHub…', done: 'Đọc mã nguồn GitHub' },
  check_facts: { running: 'Đang kiểm chứng câu trả lời…', done: 'Kiểm chứng câu trả lời' },
  search_docs: { running: 'Đang tra tài liệu kỹ thuật…', done: 'Tra tài liệu kỹ thuật' },
  run_python: { running: 'Đang chạy thử Python…', done: 'Chạy thử Python' },
  report_fact_checks: { running: 'Đang chốt phần kiểm chứng…', done: 'Chốt phần kiểm chứng' },
  list_files: { running: 'Đang xem cấu trúc kho mã…', done: 'Xem cấu trúc kho mã' },
  read_file: { running: 'Đang mở tệp mã nguồn…', done: 'Mở tệp mã nguồn' },
  search_code: { running: 'Đang tìm trong mã nguồn…', done: 'Tìm trong mã nguồn' },
  report_findings: { running: 'Đang chọn đoạn mã đáng hỏi…', done: 'Chọn đoạn mã đáng hỏi' },
  revise_plan: {
    running: 'Đang điều chỉnh kế hoạch phỏng vấn…',
    done: 'Điều chỉnh kế hoạch phỏng vấn',
  },
  read_candidate_memory: { running: 'Đang đọc hồ sơ tiến bộ…', done: 'Đọc hồ sơ tiến bộ' },
  ClaimProbe: { running: 'Đang phân tích câu trả lời…', done: 'Phân tích câu trả lời' },
  ClaimCheck: { running: 'Đang kiểm chứng nhận định…', done: 'Kiểm chứng nhận định' },
  AnswerCheck: { running: 'Đang đọc lại câu trả lời…', done: 'Đọc lại câu trả lời' },
  TurnDecision: { running: 'Đang tạo câu hỏi tiếp theo…', done: 'Tạo câu hỏi tiếp theo' },
  SoftCheckpointSchema: { running: 'Đang tóm tắt hội thoại…', done: 'Tóm tắt hội thoại' },
};

const FALLBACK: Record<TraceType, { running: Message; done: Message }> = {
  tool: { running: 'Đang gọi công cụ…', done: 'Gọi công cụ' },
  model: { running: 'Đang gọi mô hình…', done: 'Gọi mô hình' },
  workflow: { running: 'Đang xử lý…', done: 'Xử lý' },
};

export const TYPE_LABELS: Record<TraceType, Message> = {
  tool: 'Công cụ',
  model: 'Mô hình',
  workflow: 'Quy trình',
};

export const STATUS_LABELS: Record<TraceStatus, Message> = {
  running: 'Đang chạy',
  ok: 'Hoàn tất',
  error: 'Lỗi',
  timeout: 'Hết thời gian',
  cancelled: 'Đã hủy',
};

export function stepLabel(step: TraceStep, form: 'running' | 'done', t: Translate): string {
  const label = t((LABELS[step.name] ?? FALLBACK[step.type])[form]);
  return step.modelAttempt && step.modelAttempt > 1
    ? t(
        '{0} (lần {1}){2}',
        label.replace(/…$/, ''),
        step.modelAttempt,
        form === 'running' ? '…' : '',
      )
    : label;
}

export function formatDuration(ms: number | null): string {
  if (ms === null) return '';
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
}

/** Merge events by `seq`, so overlapping reads (retries, final read) never duplicate a step. */
export function mergeEvents(current: TraceEvent[], incoming: TraceEvent[]): TraceEvent[] {
  const known = new Set(current.map((event) => event.seq));
  const fresh = incoming.filter((event) => !known.has(event.seq));
  return fresh.length ? [...current, ...fresh].sort((a, b) => a.seq - b.seq) : current;
}

/**
 * Fold raw start/end events into steps. A start and its end share a span id; steps keep the
 * order in which they started; attempts are the distinct operations that ran the same turn.
 * With `settled`, a step that never reported an end is shown as cancelled, not running.
 */
export function foldEvents(events: TraceEvent[], settled = false): TraceStep[] {
  const operations: string[] = [];
  const steps = new Map<string, TraceStep>();
  for (const event of [...events].sort((a, b) => a.seq - b.seq)) {
    if (!operations.includes(event.operation_id)) operations.push(event.operation_id);
    const previous = steps.get(event.span_id);
    steps.set(event.span_id, {
      spanId: event.span_id,
      parentId: event.parent_id,
      operationId: event.operation_id,
      attempt: operations.indexOf(event.operation_id) + 1,
      name: event.name,
      type: event.type,
      status: event.status,
      durationMs: event.status === 'running' ? null : event.duration_ms,
      modelAttempt: event.attempt ?? previous?.modelAttempt ?? null,
      depth: 0,
    });
  }
  const result = [...steps.values()];
  for (const step of result) {
    let depth = 0;
    for (
      let parent = step.parentId;
      parent && depth < 4;
      parent = steps.get(parent)?.parentId ?? null
    )
      depth += 1;
    step.depth = depth;
    if (settled && step.status === 'running') step.status = 'cancelled';
  }
  return result;
}

/** Label of the operation running right now: the latest step that started and has not ended. */
export function currentLabel(steps: TraceStep[], t: Translate): string | null {
  const running = [...steps].reverse().find((step) => step.status === 'running');
  return running ? stepLabel(running, 'running', t) : null;
}

/** Total time of the turn: its root step in the latest attempt. */
export function turnDuration(steps: TraceStep[]): number | null {
  const lastAttempt = Math.max(0, ...steps.map((step) => step.attempt));
  return steps.find((step) => step.attempt === lastAttempt && step.depth === 0)?.durationMs ?? null;
}

const sleep = (ms: number, ...signals: AbortSignal[]) =>
  new Promise<void>((resolve) => {
    if (signals.some((signal) => signal.aborted)) return resolve();
    const done = () => {
      window.clearTimeout(timer);
      signals.forEach((signal) => signal.removeEventListener('abort', done));
      resolve();
    };
    const timer = window.setTimeout(done, ms);
    signals.forEach((signal) => signal.addEventListener('abort', done));
  });

/**
 * Poll one turn's trace by cursor while its POST is pending. `finish()` stops the loop and does
 * one last read; aborting `signal` (page left) stops everything without further requests.
 */
export function watchTurnTrace(options: {
  url: (after: number) => string;
  after?: number;
  onEvents: (events: TraceEvent[]) => void;
  signal: AbortSignal;
  intervalMs?: number;
}) {
  const { signal, intervalMs = 400 } = options;
  const wake = new AbortController();
  let cursor = options.after ?? 0;
  let stopped = false;

  const drain = async () => {
    for (;;) {
      const response = await fetch(options.url(cursor), { cache: 'no-store', signal });
      if (!response.ok) return;
      const data = (await response.json()) as TraceResponse;
      if (signal.aborted) return;
      if (data.events.length) {
        cursor = data.next_cursor;
        options.onEvents(data.events);
      }
      if (!data.has_more) return;
    }
  };
  // The trace is a courtesy: a failed read must never surface as a turn failure.
  const safeDrain = () => drain().catch(() => undefined);

  const loop = (async () => {
    while (!stopped && !signal.aborted) {
      await safeDrain();
      if (!stopped) await sleep(intervalMs, signal, wake.signal);
    }
  })();

  return {
    async finish() {
      stopped = true;
      wake.abort();
      await loop;
      if (!signal.aborted) await safeDrain();
    },
  };
}
