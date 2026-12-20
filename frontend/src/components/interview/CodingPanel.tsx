'use client';

import { useT, type Message, type Translate } from '@/lib/i18n';
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  Clock,
  CloudUpload,
  Code2,
  FileCode2,
  History,
  Lightbulb,
  Loader2,
  MessageSquareText,
  Play,
  Plus,
  RotateCcw,
  Send,
  Sparkles,
  Terminal,
  Trash2,
  XCircle,
} from 'lucide-react';
import { SandboxDraftPanel } from './SandboxDraftPanel';

type Difficulty = 'easy' | 'medium' | 'hard';

type PublicCase = {
  input: Record<string, unknown>;
  expected: unknown;
  explanation: string;
};

type Problem = {
  id: string;
  leetcode_number: number;
  title: string;
  difficulty: Difficulty;
  topics: string[];
  method_name: string;
  params: string[];
  statement: string;
  constraints: string[];
  hints: string[];
  starter: string;
  public: PublicCase[];
  private_count: number;
  total_count: number;
};

type CaseResult = {
  index: number;
  is_public?: boolean;
  verdict: string;
  input: Record<string, unknown>;
  expected: unknown;
  output: unknown;
  stdout?: string;
  runtime_ms?: number;
  error?: string;
};

type CodingReview = import('@/types/interview').CodingReview;

type Verdict = {
  public_compile_error?: string;
  verdict: string;
  passed?: number;
  total?: number;
  public_total?: number;
  private_total?: number;
  runtime_ms?: number;
  error?: string;
  cases?: CaseResult[];
  failed_case?: CaseResult | null;
};

type Attempt = {
  id: string;
  problem_id: string;
  version?: number;
  mode: 'run' | 'submit';
  result: Verdict | null;
  source?: string | null;
  review?: CodingReview | null;
  created_at: string;
};

type Workspace = {
  problems: Problem[];
  solved_ids: string[];
  submissions: Record<string, Attempt>;
  version: number;
  history: Attempt[];
};

type EditableCase = {
  id: string;
  values: Record<string, string>;
};

const VERDICT_LABELS: Record<string, string> = {
  Accepted: 'Accepted',
  'Wrong Answer': 'Wrong Answer',
  'Compile Error': 'Compile Error',
  'Runtime Error': 'Runtime Error',
  'Time Limit Exceeded': 'Time Limit Exceeded',
  'Memory Limit Exceeded': 'Memory Limit Exceeded',
  'Output Limit Exceeded': 'Output Limit Exceeded',
  'Invalid Testcase': 'Invalid Testcase',
  'Judge Error': 'Judge Error',
};

const VERDICT_SUBTITLES: Record<string, Message | undefined> = {
  Accepted: 'Chính xác trên tất cả testcase',
  'Wrong Answer': 'Kết quả trả về không khớp đáp án mong đợi',
  'Compile Error': 'Lỗi cú pháp Python',
  'Runtime Error': 'Chương trình phát sinh lỗi khi thực thi',
  'Time Limit Exceeded': 'Vượt quá giới hạn thời gian thực thi',
  'Memory Limit Exceeded': 'Vượt quá giới hạn bộ nhớ 48 MiB',
  'Output Limit Exceeded': 'Đầu ra vượt quá dung lượng cho phép',
  'Invalid Testcase': 'Đầu vào testcase tùy chỉnh không hợp lệ',
  'Judge Error': 'Lỗi nội bộ từ hệ thống chấm bài',
};

const DIFFICULTY_META: Record<
  Difficulty,
  { label: Message; badgeClass: string; dotClass: string }
> = {
  easy: {
    label: 'Dễ',
    badgeClass: 'border border-border-strong text-success',
    dotClass: 'bg-success',
  },
  medium: {
    label: 'Trung bình',
    badgeClass: 'border border-border-strong text-warning',
    dotClass: 'bg-warning',
  },
  hard: {
    label: 'Khó',
    badgeClass: 'border border-border-strong text-danger',
    dotClass: 'bg-danger',
  },
};

// Kiểu dùng chung cho tab của hai khung và nút chọn testcase.
const TAB_CLASS =
  'inline-flex min-h-8 items-center gap-1.5 rounded-full px-3 py-1 text-[13px] font-medium transition-colors';
const TAB_ON = 'bg-secondary text-foreground';
const TAB_OFF = 'text-muted hover:bg-item-hover hover:text-foreground';
const CASE_CLASS =
  'pop-in inline-flex min-h-8 items-center gap-1.5 rounded-full border px-3 py-1 text-[13px] font-medium transition-colors';
const CASE_ON = 'border-border-strong bg-secondary text-foreground';
const CASE_OFF = 'border-transparent text-muted hover:bg-item-hover hover:text-foreground';

function formatJson(value: unknown): string {
  if (typeof value === 'string') return JSON.stringify(value);
  return JSON.stringify(value);
}

function formatDisplayValue(value: unknown): string {
  if (value === undefined) return 'undefined';
  if (value === null) return 'null';
  if (typeof value === 'string') return value.endsWith('…') ? value : JSON.stringify(value);
  return JSON.stringify(value);
}

function buildEditableCases(problem: Problem): EditableCase[] {
  return problem.public.map((sample, idx) => ({
    id: `public-${idx}`,
    values: Object.fromEntries(
      problem.params.map((param) => [param, formatJson(sample.input[param])]),
    ),
  }));
}

function renderInlineCode(text: string) {
  const parts = text.split(/(`[^`]+`)/g);
  return parts.map((part, idx) =>
    part.startsWith('`') && part.endsWith('`') ? (
      <code
        key={idx}
        className="rounded bg-secondary px-1.5 py-0.5 font-mono text-[0.85em] text-foreground"
      >
        {part.slice(1, -1)}
      </code>
    ) : (
      <Fragment key={idx}>{part}</Fragment>
    ),
  );
}

class RequestError extends Error {
  code?: string;
  status: number;
  constructor(message: string, status: number, code?: string) {
    super(message);
    this.name = 'RequestError';
    this.status = status;
    this.code = code;
  }
}

async function request<T>(t: Translate, url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, { cache: 'no-store', ...options });
  let payload: { message?: string; code?: string } | null = null;
  try {
    payload = (await response.json()) as { message?: string; code?: string };
  } catch {
    payload = null;
  }
  if (!response.ok) {
    if (response.status === 429)
      throw new RequestError(
        t('Hàng chấm đang bận. Vui lòng thử lại sau vài giây.'),
        429,
        payload?.code,
      );
    if (payload?.code === 'PROBLEM_ALREADY_SUBMITTED')
      throw new RequestError(t('Bài này đã được nộp chính thức.'), response.status, payload.code);
    if (payload?.code === 'EXPLANATION_ALREADY_SAVED')
      throw new RequestError(
        t('Câu trả lời đã được ghi nhận. Hãy tải lại trang để xem.'),
        response.status,
        payload.code,
      );
    throw new RequestError(
      t.server(payload, 'Không thể kết nối với dịch vụ chấm bài.'),
      response.status,
      payload?.code,
    );
  }
  return payload as T;
}

export function CodingPanel({
  sessionId,
  paused,
  remainingSeconds,
  timer,
  onViewReport,
}: {
  sessionId: string;
  paused: boolean;
  remainingSeconds: number | null;
  timer: React.ReactNode;
  onViewReport: () => void;
}) {
  const t = useT();
  const url = '/api/v1/interviews/session/' + encodeURIComponent(sessionId) + '/coding';
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [selectedId, setSelectedId] = useState('');
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  const [sending, setSending] = useState(false);
  const [focusAttemptId, setFocusAttemptId] = useState('');

  // UI state (LeetCode layout)
  const [leftTab, setLeftTab] = useState<'description' | 'submissions'>('description');
  const [consoleTab, setConsoleTab] = useState<'testcase' | 'result'>('testcase');
  const [openHints, setOpenHints] = useState<Record<number, boolean>>({});
  const [showScratchpad, setShowScratchpad] = useState(false);
  const [activeResultCaseIdx, setActiveResultCaseIdx] = useState(0);

  // Per-problem editor source & editable testcases
  const [source, setSource] = useState('');
  const [saveState, setSaveState] = useState<'saved' | 'memory'>('saved');
  const [editableCases, setEditableCases] = useState<EditableCase[]>([]);
  const [activeCaseIdx, setActiveCaseIdx] = useState(0);
  const [testcaseError, setTestcaseError] = useState('');
  const [isCustomModified, setIsCustomModified] = useState(false);

  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const gutterRef = useRef<HTMLDivElement>(null);

  const loadedRevision = useRef<number | null>(null);
  useEffect(() => {
    if (paused || loadedRevision.current === reload) return;
    let live = true;
    request<Workspace>(t, url)
      .then((data) => {
        if (!live) return;
        const isInitialLoad = loadedRevision.current === null;
        loadedRevision.current = reload;
        setWorkspace(data);
        setSelectedId((prev) =>
          prev && data.problems.some((p) => p.id === prev) ? prev : (data.problems[0]?.id ?? ''),
        );
        if (isInitialLoad) setError('');
      })
      .catch((e) => {
        if (live) setError(e instanceof Error ? e.message : t('Không thể tải bài tập.'));
      });
    return () => {
      live = false;
    };
  }, [url, reload, paused]);

  const problem = useMemo(
    () => workspace?.problems.find((p) => p.id === selectedId) ?? null,
    [workspace, selectedId],
  );

  const official = workspace?.submissions?.[selectedId];
  const locked = Boolean(official) || remainingSeconds === 0;
  const storageKey =
    problem && workspace ? `coding:${sessionId}:${workspace.version}:${problem.id}` : '';

  useEffect(() => {
    if (!problem || !storageKey) return;
    try {
      const saved = localStorage.getItem(storageKey);
      setSource(saved ?? problem.starter);
      setSaveState('saved');
    } catch {
      setSource(problem.starter);
      setSaveState('memory');
    }
    setEditableCases(buildEditableCases(problem));
    setActiveCaseIdx(0);
    setIsCustomModified(false);
    setTestcaseError('');
    setOpenHints({});
    setActiveResultCaseIdx(0);
  }, [problem, storageKey]);

  const updateSource = useCallback(
    (nextValue: string) => {
      setSource(nextValue);
      if (!storageKey) return;
      try {
        localStorage.setItem(storageKey, nextValue);
        setSaveState('saved');
      } catch {
        setSaveState('memory');
      }
    },
    [storageKey],
  );

  const pendingId = workspace?.history.find((row) => !row.result)?.id;

  useEffect(() => {
    if (paused || !pendingId) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const row = await request<Attempt>(t, url + '?attempt=' + pendingId);
        if (!live) return;
        if (row.result) {
          setWorkspace(
            (w) =>
              w && {
                ...w,
                solved_ids:
                  row.mode === 'submit' && row.result?.verdict === 'Accepted'
                    ? [...new Set([...w.solved_ids, row.problem_id])]
                    : w.solved_ids,
                submissions:
                  row.mode === 'submit'
                    ? { ...w.submissions, [row.problem_id]: row }
                    : w.submissions,
                history: w.history.map((r) => (r.id === row.id ? row : r)),
              },
          );
          setError('');
          setActiveResultCaseIdx(0);
          return;
        }
      } catch {
        if (live) setError(t('Đang kết nối lại với bộ chấm…'));
      }
      if (live) timer = setTimeout(poll, 900);
    }
    timer = setTimeout(poll, 400);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [pendingId, url, paused]);

  const problemHistory = useMemo(
    () => (workspace?.history ?? []).filter((row) => row.problem_id === selectedId),
    [workspace?.history, selectedId],
  );

  const focusedAttempt = useMemo(
    () => problemHistory.find((row) => row.id === focusAttemptId) ?? problemHistory[0] ?? null,
    [problemHistory, focusAttemptId],
  );

  const parseCustomCases = useCallback((): Record<string, unknown>[] | null => {
    if (!problem) return null;
    const parsed: Record<string, unknown>[] = [];
    for (let i = 0; i < editableCases.length; i++) {
      const tc = editableCases[i];
      const obj: Record<string, unknown> = {};
      for (const param of problem.params) {
        const raw = (tc.values[param] ?? '').trim();
        if (!raw) {
          setTestcaseError(t('Case {0}: tham số "{1}" không được để trống.', i + 1, param));
          setActiveCaseIdx(i);
          setConsoleTab('testcase');
          return null;
        }
        try {
          obj[param] = JSON.parse(raw);
        } catch {
          setTestcaseError(
            t(
              'Case {0}: tham số "{1}" không đúng định dạng JSON (ví dụ mảng [1, 2], chuỗi "abc", số 5).',
              i + 1,
              param,
            ),
          );
          setActiveCaseIdx(i);
          setConsoleTab('testcase');
          return null;
        }
      }
      parsed.push(obj);
    }
    setTestcaseError('');
    return parsed;
  }, [editableCases, problem, t]);

  const canExecute =
    !locked &&
    !paused &&
    (remainingSeconds ?? 0) > 0 &&
    !sending &&
    !pendingId &&
    Boolean(source.trim());

  const sendAttempt = useCallback(
    async (mode: 'run' | 'submit') => {
      if (!canExecute || !problem) return;
      if (
        mode === 'submit' &&
        !window.confirm(
          t('Bạn chỉ được nộp bài này một lần. Nộp chính thức phiên bản mã hiện tại?'),
        )
      )
        return;
      let customCases: Record<string, unknown>[] | undefined;
      if (mode === 'run' && isCustomModified) {
        const parsed = parseCustomCases();
        if (!parsed) return;
        customCases = parsed;
      }

      const id = crypto.randomUUID();
      setSending(true);
      setError('');
      setTestcaseError('');
      setConsoleTab('result');
      try {
        await request(t, url, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            id,
            problem_id: problem.id,
            source,
            mode,
            ...(customCases ? { custom_cases: customCases } : {}),
          }),
        });
        const optimistic: Attempt = {
          id,
          problem_id: problem.id,
          version: workspace?.version,
          mode,
          result: null,
          source,
          created_at: new Date().toISOString(),
        };
        setWorkspace(
          (w) =>
            w && {
              ...w,
              submissions:
                mode === 'submit' ? { ...w.submissions, [problem.id]: optimistic } : w.submissions,
              history: [optimistic, ...w.history].slice(0, 30),
            },
        );
        setFocusAttemptId(id);
        setActiveResultCaseIdx(0);
      } catch (e) {
        if (e instanceof RequestError && e.code === 'INVALID_TESTCASE') {
          setTestcaseError(e.message);
          setConsoleTab('testcase');
          return;
        }
        setError(e instanceof Error ? e.message : t('Lỗi gửi bài.'));
        if (e instanceof RequestError && e.status === 409) {
          setReload((n) => n + 1);
        }
      } finally {
        setSending(false);
      }
    },
    [canExecute, isCustomModified, parseCustomCases, problem, source, t, url, workspace?.version],
  );

  const selectProblem = (id: string) => {
    setSelectedId(id);
    setFocusAttemptId('');
    setLeftTab('description');
    setConsoleTab('testcase');
    setError('');
  };

  const lineCount = Math.max(16, source.split('\n').length);

  const handleEditorKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      e.preventDefault();
      void sendAttempt(e.shiftKey ? 'submit' : 'run');
      return;
    }
    const el = e.currentTarget;
    const start = el.selectionStart;
    const end = el.selectionEnd;

    if (e.key === 'Tab') {
      e.preventDefault();
      if (e.shiftKey) {
        const lineStart = source.lastIndexOf('\n', start - 1) + 1;
        const linePrefix = source.slice(lineStart, start);
        const spacesToRemove = linePrefix.startsWith('    ')
          ? 4
          : (linePrefix.match(/^ +/)?.[0].length ?? 0);
        if (spacesToRemove > 0) {
          const next = source.slice(0, lineStart) + source.slice(lineStart + spacesToRemove);
          updateSource(next);
          requestAnimationFrame(() =>
            el.setSelectionRange(
              Math.max(lineStart, start - spacesToRemove),
              Math.max(lineStart, end - spacesToRemove),
            ),
          );
        }
      } else {
        const next = source.slice(0, start) + '    ' + source.slice(end);
        updateSource(next);
        requestAnimationFrame(() => el.setSelectionRange(start + 4, start + 4));
      }
      return;
    }

    if (e.key === 'Enter') {
      e.preventDefault();
      const lineStart = source.lastIndexOf('\n', start - 1) + 1;
      const currentLine = source.slice(lineStart, start);
      const indent = currentLine.match(/^ */)?.[0] ?? '';
      const extra = currentLine.trimEnd().endsWith(':') ? '    ' : '';
      const insertion = '\n' + indent + extra;
      const next = source.slice(0, start) + insertion + source.slice(end);
      updateSource(next);
      const caret = start + insertion.length;
      requestAnimationFrame(() => el.setSelectionRange(caret, caret));
    }
  };

  return (
    <section aria-label={t('Không gian lập trình LeetCode')} className="relative space-y-3">
      {/* Top LeetCode-style Toolbar */}
      <header className="ui-card space-y-2 rounded-2xl p-2.5 sm:px-3">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          {/* Assigned Problems for this Interview Session */}
          <nav
            aria-label={t('Bài tập của phiên phỏng vấn')}
            className="flex flex-wrap items-center gap-2"
          >
            {workspace?.problems.map((item, idx) => {
              const isSelected = item.id === selectedId;
              const isSolved = workspace.solved_ids.includes(item.id);
              const meta = DIFFICULTY_META[item.difficulty];
              return (
                <button
                  key={item.id}
                  type="button"
                  aria-pressed={isSelected}
                  onClick={() => selectProblem(item.id)}
                  className={`inline-flex min-h-10 items-center gap-2 rounded-full border px-3 py-1.5 text-[13px] font-medium transition-all hover:-translate-y-0.5 ${
                    isSelected
                      ? 'border-primary bg-secondary text-foreground'
                      : 'border-border-strong bg-surface text-muted hover:bg-item-hover hover:text-foreground'
                  }`}
                >
                  {isSolved ? (
                    <CheckCircle2
                      className="pop-in h-4 w-4 shrink-0 text-success"
                      aria-label={t('Đã giải')}
                    />
                  ) : (
                    <span
                      className={`h-2.5 w-2.5 shrink-0 rounded-full ${meta.dotClass}`}
                      aria-hidden="true"
                    />
                  )}
                  <span>{t('Bài {0}', idx + 1)}</span>
                  <span
                    className={`rounded-full bg-surface px-1.5 py-0.5 text-[11px] font-medium ${meta.badgeClass}`}
                  >
                    {t(meta.label)}
                  </span>
                </button>
              );
            })}
          </nav>

          {timer && (
            <div className="flex flex-1 items-center justify-center gap-1.5 whitespace-nowrap text-[13px] tabular-nums">
              <Clock aria-hidden="true" className="h-4 w-4 text-muted" />
              {timer}
            </div>
          )}
          {/* Run & Submit Actions */}
          <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
            <button
              type="button"
              disabled={!canExecute}
              onClick={() => void sendAttempt('run')}
              title={t('Chạy thử trên các test công khai (Ctrl + Enter)')}
              className="ui-btn ui-btn-secondary min-h-10 grow px-4 py-2 sm:grow-0"
            >
              {sending || pendingId ? (
                <Loader2 className="h-4 w-4 animate-spin text-primary" aria-hidden="true" />
              ) : (
                <Play className="h-4 w-4 text-primary" aria-hidden="true" />
              )}
              <span>{t('Chạy thử')}</span>
              <span className="font-mono text-[11px] font-medium text-muted">
                {editableCases.length || 3} test
              </span>
            </button>

            <button
              type="button"
              disabled={!canExecute}
              onClick={() => void sendAttempt('submit')}
              title={t('Nộp bài chấm toàn bộ 3 test công khai + 25 test ẩn (Ctrl + Shift + Enter)')}
              className="ui-btn ui-btn-primary min-h-10 grow px-4 py-2 sm:grow-0"
            >
              {sending || pendingId ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <CloudUpload className="h-4 w-4" aria-hidden="true" />
              )}
              <span>{official ? t('Đã nộp chính thức') : t('Nộp bài chính thức')}</span>
              <span className="font-mono text-[11px] font-medium">
                {problem?.total_count ?? 28} test
              </span>
            </button>
          </div>
        </div>

        {workspace && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border-strong pt-2 text-[13px]">
            <span className="text-muted" role="status">
              {t(
                'Đã nộp {0}/{1} bài',
                Object.keys(workspace.submissions ?? {}).length,
                workspace.problems.length,
              )}
            </span>
            {(remainingSeconds === 0 ||
              workspace.problems.every((item) => workspace.submissions?.[item.id]?.result)) && (
              <button
                type="button"
                onClick={onViewReport}
                className="ui-btn ui-btn-accent pop-in min-h-10 px-4 py-2"
              >
                {t('Xem kết quả tổng hợp')}
              </button>
            )}
          </div>
        )}
      </header>

      {official?.review && official.result && (
        <ExplanationPanel
          key={official.id}
          review={official.review}
          source={official.source ?? source}
          verdict={official.result}
          url={url}
          attemptId={official.id}
          disabled={paused}
          nextProblem={
            workspace?.problems.find(
              (item) => item.id !== selectedId && !workspace.submissions?.[item.id]?.result,
            ) ?? null
          }
          canViewReport={Boolean(
            workspace &&
            (remainingSeconds === 0 ||
              workspace.problems.every((item) => workspace.submissions?.[item.id]?.result)),
          )}
          onSelectProblem={(pid) => setSelectedId(pid)}
          onViewReport={onViewReport}
          onSaved={(review) =>
            setWorkspace(
              (w) =>
                w && {
                  ...w,
                  submissions: { ...w.submissions, [selectedId]: { ...official, review } },
                  history: w.history.map((r) => (r.id === official.id ? { ...r, review } : r)),
                },
            )
          }
        />
      )}
      {remainingSeconds === 0 && (
        <p
          role="status"
          className="flex items-start gap-2 rounded-xl border border-border-strong px-3 py-2 text-[13px] leading-relaxed text-warning"
        >
          <Clock className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>
            {t(
              'Đã hết thời gian lập trình. {0}',
              workspace?.history.some((attempt) => attempt.mode === 'submit' && !attempt.result)
                ? t('Đang chờ bộ chấm hoàn tất lượt nộp.')
                : t(
                    'Bạn có thể gửi giải thích ngay tại bài đã nộp trước khi xem kết quả tổng hợp.',
                  ),
            )}
          </span>
        </p>
      )}
      {error && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[color:color-mix(in_srgb,var(--danger)_35%,transparent)] bg-danger-bg px-3 py-2 text-[13px] text-danger"
        >
          <span className="flex min-w-0 items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
            {error}
          </span>
          <button
            type="button"
            className="min-h-9 rounded-full px-3 font-semibold underline underline-offset-4"
            onClick={() => setReload((n) => n + 1)}
          >
            {t('Tải lại')}
          </button>
        </div>
      )}

      {!workspace && !error && (
        <div
          role="status"
          className="ui-card flex items-center justify-center gap-2 rounded-2xl px-4 py-10 text-[13px] text-muted"
        >
          <Loader2 className="h-4 w-4 animate-spin text-primary" aria-hidden="true" />
          {t('Đang tải bài tập…')}
        </div>
      )}

      {/* Main LeetCode Two-Column Split Layout */}
      {problem && workspace && (
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-[minmax(360px,44%)_minmax(0,1fr)]">
          {/* LEFT PANE: Description & Submissions */}
          <div className="ui-card flex min-w-0 flex-col overflow-hidden rounded-2xl lg:h-[76vh] lg:min-h-[640px]">
            {/* Left Sub-tabs */}
            <div className="flex flex-wrap items-center gap-1 border-b border-border-strong px-2.5 py-1.5">
              <button
                type="button"
                onClick={() => setLeftTab('description')}
                className={`${TAB_CLASS} ${leftTab === 'description' ? TAB_ON : TAB_OFF}`}
              >
                <FileCode2 className="h-4 w-4" aria-hidden="true" />
                {t('Đề bài')}
              </button>
              <button
                type="button"
                onClick={() => setLeftTab('submissions')}
                className={`${TAB_CLASS} ${leftTab === 'submissions' ? TAB_ON : TAB_OFF}`}
              >
                <History className="h-4 w-4" aria-hidden="true" />
                {t('Lịch sử nộp')}
                {problemHistory.length > 0 && (
                  <span className="rounded-full border border-border-strong px-1.5 font-mono text-[11px]">
                    {problemHistory.length}
                  </span>
                )}
              </button>
            </div>

            {leftTab === 'description' ? (
              <article className="flex-1 space-y-5 overflow-y-auto p-4">
                {/* Title & Badges */}
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-balance text-lg font-bold leading-snug tracking-tight text-foreground">
                      {problem.title}
                    </h3>
                    {workspace.solved_ids.includes(problem.id) && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-success-bg px-2.5 py-0.5 text-xs font-semibold text-success">
                        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                        {t('Đã giải')}
                      </span>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5 text-xs">
                    <span
                      className={`rounded-full px-2.5 py-0.5 font-medium ${DIFFICULTY_META[problem.difficulty].badgeClass}`}
                    >
                      {t(DIFFICULTY_META[problem.difficulty].label)}
                    </span>
                    <span className="rounded-full border border-border-strong px-2.5 py-0.5 font-mono text-[11px] text-muted">
                      {problem.public.length} public · {problem.private_count} private
                    </span>
                  </div>

                  <div className="flex flex-wrap gap-1.5">
                    {problem.topics.map((topic) => (
                      <span
                        key={topic}
                        className="rounded-md bg-secondary px-2 py-0.5 text-[11px] font-medium text-muted"
                      >
                        {topic}
                      </span>
                    ))}
                  </div>
                </div>

                {/* Statement */}
                <div className="space-y-3 text-sm leading-relaxed text-foreground [overflow-wrap:anywhere]">
                  {problem.statement.split('\n\n').map((paragraph, idx) => (
                    <p key={idx} className="whitespace-pre-line">
                      {renderInlineCode(paragraph)}
                    </p>
                  ))}
                </div>

                {/* 3 Public Examples (LeetCode style) */}
                <div className="space-y-2">
                  <h4 className="text-[13px] font-semibold text-foreground">
                    {t('Ví dụ công khai ({0})', problem.public.length)}
                  </h4>
                  {problem.public.map((example, idx) => (
                    <div
                      key={idx}
                      className="space-y-1.5 rounded-xl border border-border-strong p-3 text-[13px]"
                    >
                      <p className="font-semibold text-foreground">{t('Ví dụ {0}:', idx + 1)}</p>
                      <div className="space-y-1 border-l-2 border-border-strong pl-3 font-mono text-[13px] leading-6">
                        <p className="[overflow-wrap:anywhere]">
                          <span className="font-semibold text-muted">Input: </span>
                          {problem.params.map((param, pIdx) => (
                            <span key={param}>
                              {pIdx > 0 ? ', ' : ''}
                              <span className="text-primary">{param}</span> ={' '}
                              <span className="text-foreground">
                                {formatJson(example.input[param])}
                              </span>
                            </span>
                          ))}
                        </p>
                        <p className="[overflow-wrap:anywhere]">
                          <span className="font-semibold text-muted">Output: </span>
                          <span className="font-semibold text-foreground">
                            {formatJson(example.expected)}
                          </span>
                        </p>
                        {example.explanation && (
                          <p className="font-sans text-[13px] leading-relaxed text-muted">
                            <span className="font-semibold text-foreground">
                              {t('Giải thích:')}{' '}
                            </span>
                            {example.explanation}
                          </p>
                        )}
                      </div>
                    </div>
                  ))}
                </div>

                {/* Constraints */}
                <div className="space-y-2">
                  <h4 className="text-[13px] font-semibold text-foreground">
                    {t('Ràng buộc (Constraints)')}
                  </h4>
                  <ul className="list-disc space-y-1.5 pl-5 text-[13px] text-foreground marker:text-muted">
                    {problem.constraints.map((rule, idx) => (
                      <li key={idx}>
                        <code className="rounded bg-secondary px-1.5 py-0.5 font-mono text-foreground [overflow-wrap:anywhere]">
                          {rule}
                        </code>
                      </li>
                    ))}
                  </ul>
                </div>

                {/* Collapsible Hints */}
                {problem.hints.length > 0 && (
                  <div className="space-y-2 border-t border-border-strong pt-4">
                    {problem.hints.map((hint, idx) => {
                      const isOpen = Boolean(openHints[idx]);
                      return (
                        <div
                          key={idx}
                          className="overflow-hidden rounded-xl border border-border-strong"
                        >
                          <button
                            type="button"
                            onClick={() => setOpenHints((prev) => ({ ...prev, [idx]: !prev[idx] }))}
                            aria-expanded={isOpen}
                            className="flex min-h-9 w-full items-center justify-between gap-3 px-3 py-2 text-left text-[13px] font-medium text-foreground transition-colors hover:bg-item-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary"
                          >
                            <span className="inline-flex items-center gap-1.5">
                              <Lightbulb className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
                              {t('Gợi ý {0}', idx + 1)}
                            </span>
                            <ChevronDown
                              className={`h-3.5 w-3.5 text-muted transition-transform duration-300 ${isOpen ? 'rotate-180' : ''}`}
                              aria-hidden="true"
                            />
                          </button>
                          {isOpen && (
                            <p className="border-t border-border-strong px-3 py-2.5 text-[13px] leading-relaxed text-muted">
                              {renderInlineCode(hint)}
                            </p>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </article>
            ) : (
              /* Submissions History Tab */
              <div className="flex-1 overflow-y-auto p-3">
                {problemHistory.length === 0 ? (
                  <div className="flex h-full flex-col items-center justify-center gap-2 py-8 text-center text-[13px] text-muted">
                    <History className="h-6 w-6 opacity-40" aria-hidden="true" />
                    <p>{t('Chưa có lượt chạy thử hoặc nộp bài nào cho câu này.')}</p>
                  </div>
                ) : (
                  <ul className="space-y-2">
                    {problemHistory.map((row, rowIdx) => {
                      const v = row.result?.verdict;
                      const isOk = v === 'Accepted';
                      const isSelected = focusedAttempt?.id === row.id;
                      return (
                        <li
                          key={row.id}
                          className="rise-in"
                          style={{ animationDelay: `${Math.min(rowIdx, 6) * 60}ms` }}
                        >
                          <button
                            type="button"
                            onClick={() => {
                              setFocusAttemptId(row.id);
                              setConsoleTab('result');
                              setActiveResultCaseIdx(0);
                            }}
                            className={`flex w-full items-center justify-between gap-3 rounded-xl border px-3 py-2 text-left transition-all hover:-translate-y-0.5 hover:shadow-soft ${
                              isSelected
                                ? 'border-primary bg-surface-hover'
                                : 'border-border-strong bg-surface hover:bg-item-hover'
                            }`}
                          >
                            <div className="min-w-0 space-y-1">
                              <div className="flex flex-wrap items-center gap-2">
                                <span
                                  className={`text-[13px] font-semibold ${
                                    !row.result
                                      ? 'text-primary'
                                      : isOk
                                        ? 'text-success'
                                        : 'text-danger'
                                  }`}
                                >
                                  {row.result ? (VERDICT_LABELS[v!] ?? v) : t('Đang chấm…')}
                                </span>
                                <span className="rounded-full bg-secondary px-2 py-0.5 text-[11px] font-medium text-muted">
                                  {row.mode === 'submit' ? t('Nộp bài') : t('Chạy thử')}
                                </span>
                              </div>
                              <p className="text-xs text-muted">
                                {new Date(row.created_at).toLocaleTimeString(t.locale)}
                                {row.result?.total !== undefined &&
                                  ` · ${row.result.passed ?? 0}/${row.result.total} test`}
                              </p>
                            </div>
                            {row.result?.runtime_ms !== undefined && (
                              <span className="inline-flex shrink-0 items-center gap-1 font-mono text-xs text-muted">
                                <Clock className="h-3 w-3" aria-hidden="true" />
                                {Math.round(row.result.runtime_ms)} ms
                              </span>
                            )}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            )}
          </div>

          {/* RIGHT PANE: Stacked Code Editor + Testcase/Result Console */}
          <div className="flex min-w-0 flex-col gap-3 lg:h-[76vh] lg:min-h-[640px]">
            {/* Code Editor Card */}
            <div className="ui-ink flex h-[26rem] min-h-[300px] flex-col overflow-hidden rounded-2xl focus-within:ring-2 focus-within:ring-primary lg:h-auto lg:flex-[1.2]">
              {/* Editor Header */}
              <div className="flex flex-wrap items-center justify-between gap-1.5 border-b border-ink-line bg-ink-raised px-3 py-1 text-xs text-ink-muted">
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-ink-foreground">
                    <Code2 className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                    Python 3.12
                  </span>
                  <span className="hidden font-mono text-[11px] [overflow-wrap:anywhere] sm:inline">
                    Solution.{problem.method_name}({problem.params.join(', ')})
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    disabled={locked || sending}
                    onClick={() => updateSource(problem.starter)}
                    className="ui-btn ui-btn-secondary min-h-7 gap-1.5 px-2.5 py-0.5 text-xs font-medium"
                    title={t('Khôi phục khung code ban đầu')}
                  >
                    <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>{t('Code mẫu')}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowScratchpad((s) => !s)}
                    className={`ui-btn ui-btn-secondary min-h-7 px-2.5 py-0.5 text-xs font-medium ${
                      showScratchpad ? 'border-primary text-primary' : ''
                    }`}
                  >
                    <span>{t('Ghi chú tự do')}</span>
                  </button>
                </div>
              </div>

              {/* Line-numbered Editor Body */}
              <div className="relative flex min-h-0 flex-1 overflow-hidden">
                {/* Số dòng và ô soạn mã phải cùng cỡ chữ, leading-6 và pt-3 thì mới thẳng hàng. */}
                <div
                  ref={gutterRef}
                  aria-hidden="true"
                  className="shrink-0 select-none overflow-hidden border-r border-ink-line px-3 pb-8 pt-3 text-right font-mono text-sm leading-6 text-ink-muted"
                >
                  {Array.from({ length: lineCount }, (_, idx) => (
                    <div key={idx}>{idx + 1}</div>
                  ))}
                </div>
                <label htmlFor="coding-source" className="sr-only">
                  {t('Trình soạn mã Python 3.12')}
                </label>
                <textarea
                  ref={textareaRef}
                  id="coding-source"
                  value={official?.source ?? source}
                  readOnly={locked || sending}
                  maxLength={24000}
                  spellCheck={false}
                  autoCapitalize="off"
                  autoCorrect="off"
                  onChange={(e) => updateSource(e.target.value)}
                  onKeyDown={locked || sending ? undefined : handleEditorKeyDown}
                  onScroll={(e) => {
                    if (gutterRef.current) {
                      gutterRef.current.scrollTop = e.currentTarget.scrollTop;
                    }
                  }}
                  className="h-full w-full min-w-0 flex-1 resize-none overflow-auto whitespace-pre bg-transparent p-3 font-mono text-sm leading-6 text-ink-foreground caret-accent outline-none placeholder:text-ink-muted"
                />
              </div>

              {/* Editor Status Footer */}
              <div className="flex flex-wrap items-center justify-between gap-x-2 border-t border-ink-line bg-ink-raised px-3 py-0.5 text-[11px] text-ink-muted">
                <span className="inline-flex items-center gap-1.5">
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${saveState === 'saved' ? 'bg-success' : 'bg-warning'}`}
                    aria-hidden="true"
                  />
                  {saveState === 'saved'
                    ? t('Đã tự động lưu trên trình duyệt')
                    : t('Lưu tạm trong phiên')}
                </span>
                <span className="hidden font-mono sm:inline">
                  {t('Ctrl+Enter: Chạy thử · Ctrl+Shift+Enter: Nộp bài')}
                </span>
              </div>
            </div>

            {/* Bottom Console Card: Testcase & Test Result (LeetCode style) */}
            <div className="ui-card flex min-h-[250px] min-w-0 flex-col overflow-hidden rounded-2xl lg:flex-1">
              {/* Console Tabs */}
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-strong px-2.5 py-1.5">
                <div className="flex flex-wrap items-center gap-1">
                  <button
                    type="button"
                    onClick={() => setConsoleTab('testcase')}
                    className={`${TAB_CLASS} ${consoleTab === 'testcase' ? TAB_ON : TAB_OFF}`}
                  >
                    <Terminal className="h-4 w-4" aria-hidden="true" />
                    Testcase
                  </button>
                  <button
                    type="button"
                    onClick={() => setConsoleTab('result')}
                    className={`${TAB_CLASS} ${consoleTab === 'result' ? TAB_ON : TAB_OFF}`}
                  >
                    {pendingId ? (
                      <Loader2 className="h-4 w-4 animate-spin text-primary" aria-hidden="true" />
                    ) : focusedAttempt?.result ? (
                      focusedAttempt.result.verdict === 'Accepted' ? (
                        <CheckCircle2 className="pop-in h-4 w-4 text-success" aria-hidden="true" />
                      ) : (
                        <XCircle className="pop-in h-4 w-4 text-danger" aria-hidden="true" />
                      )
                    ) : null}
                    {t('Kết quả chấm')}
                  </button>
                </div>

                {consoleTab === 'testcase' && isCustomModified && (
                  <button
                    type="button"
                    onClick={() => {
                      setEditableCases(buildEditableCases(problem));
                      setActiveCaseIdx(0);
                      setIsCustomModified(false);
                      setTestcaseError('');
                    }}
                    className="ui-btn ui-btn-secondary min-h-8 gap-1.5 px-2.5 py-1 text-xs font-medium"
                  >
                    <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                    {t('Khôi phục 3 test mẫu')}
                  </button>
                )}
              </div>

              {/* Console Body */}
              <div className="flex-1 overflow-y-auto p-3">
                {consoleTab === 'testcase' ? (
                  <div className="space-y-3">
                    {/* Case Selector Pills */}
                    <div className="flex flex-wrap items-center gap-1.5">
                      {editableCases.map((tc, idx) => (
                        <div key={tc.id} className="inline-flex items-center">
                          <button
                            type="button"
                            onClick={() => setActiveCaseIdx(idx)}
                            className={`${CASE_CLASS} ${activeCaseIdx === idx ? CASE_ON : CASE_OFF}`}
                          >
                            <span>Case {idx + 1}</span>
                            {editableCases.length > 1 && idx >= 3 && (
                              <span
                                role="button"
                                tabIndex={0}
                                aria-label={t('Xóa Case {0}', idx + 1)}
                                onClick={(ev) => {
                                  ev.stopPropagation();
                                  const next = editableCases.filter((_, i) => i !== idx);
                                  setEditableCases(next);
                                  setActiveCaseIdx(Math.min(activeCaseIdx, next.length - 1));
                                  setIsCustomModified(true);
                                }}
                                onKeyDown={(ev) => {
                                  if (ev.key === 'Enter' || ev.key === ' ') {
                                    ev.preventDefault();
                                    ev.stopPropagation();
                                    const next = editableCases.filter((_, i) => i !== idx);
                                    setEditableCases(next);
                                    setActiveCaseIdx(Math.min(activeCaseIdx, next.length - 1));
                                    setIsCustomModified(true);
                                  }
                                }}
                                className="-mr-1.5 rounded-full p-1 transition-colors hover:bg-danger-bg hover:text-danger"
                              >
                                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                              </span>
                            )}
                          </button>
                        </div>
                      ))}
                      {editableCases.length < 8 && (
                        <button
                          type="button"
                          onClick={() => {
                            const base = editableCases[activeCaseIdx] ?? editableCases[0];
                            const next: EditableCase = {
                              id: `custom-${Date.now()}`,
                              values: { ...(base?.values ?? {}) },
                            };
                            setEditableCases([...editableCases, next]);
                            setActiveCaseIdx(editableCases.length);
                            setIsCustomModified(true);
                          }}
                          title={t('Thêm testcase tùy chỉnh để chạy thử')}
                          className="inline-flex min-h-8 items-center gap-1 rounded-full border border-dashed border-border-strong px-3 py-1 text-[13px] text-muted transition-colors hover:border-primary hover:text-foreground"
                        >
                          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                          {t('Thêm')}
                        </button>
                      )}
                    </div>

                    {testcaseError && (
                      <p
                        role="alert"
                        className="rounded-lg bg-danger-bg px-3 py-2 text-[13px] text-danger"
                      >
                        {testcaseError}
                      </p>
                    )}

                    {/* Parameter Inputs */}
                    {editableCases[activeCaseIdx] && (
                      <div className="space-y-2.5">
                        {problem.params.map((param) => (
                          <div key={param} className="space-y-1">
                            <label
                              htmlFor={`tc-param-${param}`}
                              className="block font-mono text-xs font-semibold text-muted"
                            >
                              {param} =
                            </label>
                            <input
                              id={`tc-param-${param}`}
                              type="text"
                              value={editableCases[activeCaseIdx].values[param] ?? ''}
                              onChange={(e) => {
                                const val = e.target.value;
                                setEditableCases((prev) =>
                                  prev.map((item, i) =>
                                    i === activeCaseIdx
                                      ? { ...item, values: { ...item.values, [param]: val } }
                                      : item,
                                  ),
                                );
                                setIsCustomModified(true);
                                if (testcaseError) setTestcaseError('');
                              }}
                              className="ui-field rounded-lg bg-background px-3 py-2 font-mono text-[13px]"
                            />
                          </div>
                        ))}
                      </div>
                    )}

                    <p className="text-xs leading-relaxed text-muted">
                      {t(
                        'Nhập testcase bằng JSON để chạy thử. Khi nộp bài, hệ thống chấm cả test công khai và test ẩn.',
                      )}
                    </p>
                  </div>
                ) : (
                  <ResultView
                    attempt={focusedAttempt}
                    params={problem.params}
                    activeCaseIdx={activeResultCaseIdx}
                    onSelectCase={setActiveResultCaseIdx}
                  />
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Optional Multi-language Scratchpad */}
      {showScratchpad && (
        <div>
          <SandboxDraftPanel sessionId={sessionId} />
        </div>
      )}
    </section>
  );
}

const REVIEW_CATEGORY_LABELS: Record<string, Message | undefined> = {
  complexity: 'Độ phức tạp & Tối ưu',
  memory_tradeoff: 'Đánh đổi Bộ nhớ & Thời gian',
  edge_case: 'Trường hợp biên & Tính đúng đắn',
  invariant: 'Bất biến & Điều kiện dừng',
  recursion: 'Đệ quy & Ngăn xếp gọi hàm',
  scale_followup: 'Mở rộng ràng buộc bài toán',
  correctness: 'Tính đúng đắn thuật toán',
  syntax: 'Cú pháp Python',
};

function parseReviewFeedback(
  raw: string,
  t: Translate,
): {
  ratingLabel: string;
  ratingTone: 'success' | 'warning' | 'danger' | 'neutral';
  citedQuote: string | null;
  body: string;
  suggestion: string | null;
} {
  const lines = raw
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean);
  const first = lines[0] ?? '';
  let ratingTone: 'success' | 'warning' | 'danger' | 'neutral' = 'neutral';
  if (first.includes('Giải thích thuyết phục') || first.includes('Well-supported explanation'))
    ratingTone = 'success';
  else if (first.includes('Đúng một phần') || first.includes('Partially correct'))
    ratingTone = 'warning';
  else if (first.includes('Chưa khớp') || first.includes('Inconsistent with code'))
    ratingTone = 'danger';

  const hasKnownHeader =
    ratingTone !== 'neutral' ||
    first.includes('Chưa đủ thông tin') ||
    first.includes('Insufficient detail');
  const rest = hasKnownHeader ? lines.slice(1) : lines;
  let citedQuote: string | null = null;
  let suggestion: string | null = null;
  const bodyLines: string[] = [];

  for (const line of rest) {
    if (
      !citedQuote &&
      (line.startsWith('Trong câu trả lời của bạn:') || line.startsWith('In your answer:'))
    ) {
      citedQuote = line.replace(/^(?:Trong câu trả lời của bạn:|In your answer:)\s*/, '');
    } else if (!suggestion && (line.startsWith('Gợi ý:') || line.startsWith('Suggestion:'))) {
      suggestion = line.replace(/^(?:Gợi ý:|Suggestion:)\s*/, '');
    } else {
      bodyLines.push(line);
    }
  }

  return {
    ratingLabel: hasKnownHeader ? first : t('Đánh giá từ AI'),
    ratingTone,
    citedQuote,
    body: bodyLines.join('\n'),
    suggestion,
  };
}

function ExplanationPanel({
  review,
  source,
  verdict,
  url,
  attemptId,
  onSaved,
  disabled,
  nextProblem,
  canViewReport,
  onSelectProblem,
  onViewReport,
}: {
  review: CodingReview;
  source: string;
  verdict: Verdict;
  url: string;
  attemptId: string;
  onSaved: (review: CodingReview) => void;
  disabled: boolean;
  nextProblem: Problem | null;
  canViewReport: boolean;
  onSelectProblem: (problemId: string) => void;
  onViewReport: () => void;
}) {
  const t = useT();
  const draftKey = 'coding-explanation:' + attemptId;
  const [answer, setAnswer] = useState(review.answer ?? '');
  const [collapsed, setCollapsed] = useState(false);
  useEffect(() => {
    if (!review.answer) {
      try {
        setAnswer(sessionStorage.getItem(draftKey) ?? '');
      } catch {}
    }
  }, [draftKey, review.answer]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const focusLabel =
    review.focus_label ??
    t((review.category && REVIEW_CATEGORY_LABELS[review.category]) || 'Phân tích lời giải');
  const isAnswered = Boolean(review.answer);
  const isAccepted = verdict.verdict === 'Accepted';

  // Extract a compact ±2-line code window around review.line so the candidate sees full context.
  const snippetLines = useMemo(() => {
    const all = source.split('\n');
    if (all.length === 0 || !source.trim()) {
      return [{ number: review.line, text: review.quote, highlight: true }];
    }
    const start = Math.max(1, review.line - 2);
    const end = Math.min(all.length, review.line + 2);
    const out: { number: number; text: string; highlight: boolean }[] = [];
    for (let n = start; n <= end; n += 1) {
      out.push({ number: n, text: all[n - 1] ?? '', highlight: n === review.line });
    }
    return out;
  }, [source, review.line, review.quote]);

  const parsedFeedback = useMemo(
    () => (review.feedback ? parseReviewFeedback(review.feedback, t) : null),
    [review.feedback, t],
  );

  const submitAnswer = async () => {
    if (!answer.trim() || busy || disabled || review.answer) return;
    setBusy(true);
    setError('');
    try {
      const updated = await request<CodingReview>(t, url + '?attempt=' + attemptId, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ answer }),
      });
      if (updated.blocked) {
        setError(
          updated.block_message ||
            t(
              'Câu giải thích chứa nội dung không phù hợp với quy tắc phỏng vấn. Vui lòng nhập lại.',
            ),
        );
        return;
      }
      onSaved(updated);
      if (updated.answer) {
        try {
          sessionStorage.removeItem(draftKey);
        } catch {}
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : t('Chưa lưu được câu trả lời. Vui lòng thử lại.'));
    } finally {
      setBusy(false);
    }
  };

  const feedbackToneStyles = {
    success: 'border-success/40 bg-success-bg text-success',
    warning: 'border-warning/40 bg-warning-bg text-warning',
    danger: 'border-danger/40 bg-danger-bg text-danger',
    neutral: 'border-border-strong bg-secondary text-foreground',
  };

  return (
    <section
      aria-label={t('Phỏng vấn nhanh về bài giải')}
      className="rise-in overflow-hidden rounded-2xl border border-border-strong bg-surface shadow-soft"
    >
      {/* Compact Header Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-strong bg-surface-hover px-4 py-2.5">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ${
              isAnswered ? 'bg-success-bg text-success' : 'bg-primary-light text-primary'
            }`}
          >
            {isAnswered ? (
              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
            ) : (
              <MessageSquareText className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            {isAnswered ? t('Đã trả lời giải thích') : t('Câu hỏi sau khi nộp bài')}
          </span>

          <span className="inline-flex items-center gap-1 rounded-full border border-border-strong bg-surface px-2.5 py-0.5 text-xs font-medium text-foreground">
            {review.source_type === 'llm' && (
              <Sparkles className="h-3 w-3 text-primary" aria-hidden="true" />
            )}
            {focusLabel}
          </span>

          <span
            className={`rounded-full px-2 py-0.5 font-mono text-[11px] font-semibold ${
              isAccepted ? 'bg-success-bg text-success' : 'bg-danger-bg text-danger'
            }`}
          >
            {verdict.verdict}
            {verdict.passed !== undefined && verdict.total !== undefined
              ? ` · ${verdict.passed}/${verdict.total}`
              : ''}
          </span>
        </div>

        <button
          type="button"
          onClick={() => setCollapsed((v) => !v)}
          aria-expanded={!collapsed}
          className="inline-flex min-h-8 items-center gap-1 rounded-lg px-2 text-xs font-semibold text-muted hover:bg-item-hover hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          {collapsed ? t('Mở câu hỏi') : t('Thu gọn')}
          <ChevronDown
            className={`h-4 w-4 transition-transform ${collapsed ? '' : 'rotate-180'}`}
            aria-hidden="true"
          />
        </button>
      </div>

      {/* Balanced 2-Column Body */}
      {!collapsed && (
        <div className="grid grid-cols-1 gap-4 p-4 lg:grid-cols-2 lg:gap-5">
          {/* Left: Contextual Code Window + AI Interviewer Question */}
          <div className="flex min-w-0 flex-col justify-between gap-3">
            <div className="space-y-3">
              {/* Contextual ±2-line code snippet */}
              <div className="overflow-hidden rounded-xl border border-border-strong bg-background">
                <div className="flex items-center justify-between border-b border-border px-3 py-1.5 text-[11px] font-medium text-muted">
                  <span className="inline-flex items-center gap-1.5">
                    <FileCode2 className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                    {t('Trích đoạn bài nộp · Trọng tâm dòng {0}', review.line)}
                  </span>
                </div>
                <div
                  tabIndex={0}
                  role="region"
                  aria-label={t('Đoạn mã được hỏi')}
                  className="overflow-x-auto py-1.5 font-mono text-[12.5px] leading-6"
                >
                  {snippetLines.map((item) => (
                    <div
                      key={item.number}
                      className={`flex gap-3 px-3 ${
                        item.highlight
                          ? 'border-l-[3px] border-primary bg-primary-light/60 font-semibold text-foreground'
                          : 'border-l-[3px] border-transparent text-muted'
                      }`}
                    >
                      <span className="w-6 shrink-0 select-none text-right text-[11px] opacity-70">
                        {item.number}
                      </span>
                      <span className="whitespace-pre">{item.text || ' '}</span>
                    </div>
                  ))}
                </div>
              </div>

              {/* Observation */}
              {review.quality && (
                <p className="text-[13px] leading-relaxed text-muted">{review.quality}</p>
              )}

              {/* Highlighted Interview Question */}
              <div className="rounded-xl border border-primary/30 bg-primary-light/40 p-3.5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-primary">
                  {t('Câu hỏi từ AI Interviewer')}
                </p>
                <p className="mt-1 text-sm font-semibold leading-relaxed text-foreground">
                  {renderInlineCode(review.question)}
                </p>
              </div>
            </div>
          </div>

          {/* Right: Candidate Answer Form OR Saved Answer + Structured AI Feedback */}
          <div className="flex min-w-0 flex-col justify-between gap-3">
            {!isAnswered ? (
              <form
                className="flex h-full flex-col justify-between gap-3"
                onSubmit={(event) => {
                  event.preventDefault();
                  void submitAnswer();
                }}
              >
                <div className="flex flex-1 flex-col gap-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <label
                      htmlFor={`explanation-input-${attemptId}`}
                      className="font-semibold text-foreground"
                    >
                      {t('Câu trả lời của bạn')}
                    </label>
                    <span className="tabular-nums text-muted">{answer.length}/3000</span>
                  </div>
                  <textarea
                    id={`explanation-input-${attemptId}`}
                    className="ui-field min-h-[124px] flex-1 resize-y rounded-xl bg-background px-3.5 py-2.5 text-sm leading-relaxed disabled:cursor-not-allowed disabled:opacity-70"
                    maxLength={3000}
                    disabled={disabled || busy}
                    placeholder={t(
                      'Giải thích ngắn gọn, bám sát dòng code được đánh dấu (ví dụ: độ phức tạp thời gian/bộ nhớ, trường hợp biên, hoặc cách tối ưu)…',
                    )}
                    value={answer}
                    onKeyDown={(event) => {
                      if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
                        event.preventDefault();
                        void submitAnswer();
                      }
                    }}
                    onChange={(event) => {
                      setAnswer(event.target.value);
                      try {
                        sessionStorage.setItem(draftKey, event.target.value);
                      } catch {}
                    }}
                  />
                  <p className="text-[11px] text-muted">
                    {t('Mỗi bài chỉ gửi giải thích 1 lần · Nhấn')}{' '}
                    <kbd className="font-mono">Ctrl + Enter</kbd> {t('để gửi nhanh.')}
                  </p>
                </div>

                {review.help && (
                  <p
                    role="status"
                    className="rounded-xl border border-border-strong bg-background px-3 py-2 text-xs text-foreground"
                  >
                    {review.help}
                  </p>
                )}

                {error && (
                  <p role="alert" className="rounded-xl bg-danger-bg px-3 py-2 text-xs text-danger">
                    {error}
                  </p>
                )}

                <div className="flex flex-wrap items-center justify-end gap-2">
                  <button
                    type="submit"
                    className="ui-btn ui-btn-primary min-h-10 px-5 py-2"
                    disabled={!answer.trim() || disabled || busy}
                  >
                    {busy ? (
                      <>
                        <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                        {t('AI đang đánh giá…')}
                      </>
                    ) : (
                      <>
                        <Send className="h-4 w-4" aria-hidden="true" />
                        {t('Gửi câu trả lời')}
                      </>
                    )}
                  </button>
                </div>
              </form>
            ) : (
              <div className="flex h-full flex-col justify-between gap-3">
                <div className="space-y-3">
                  {/* Saved answer summary */}
                  <div className="rounded-xl border border-border-strong bg-background p-3">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-muted">
                      {t('Câu trả lời của bạn')}
                    </p>
                    <p className="mt-1 whitespace-pre-wrap text-[13px] leading-relaxed text-foreground">
                      {review.answer}
                    </p>
                  </div>

                  {/* Structured AI Evaluation */}
                  {parsedFeedback && (
                    <div
                      role="status"
                      className="space-y-2 rounded-xl border border-border-strong bg-surface-hover p-3.5 text-[13px]"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${feedbackToneStyles[parsedFeedback.ratingTone]}`}
                        >
                          {parsedFeedback.ratingLabel}
                        </span>
                      </div>
                      {parsedFeedback.citedQuote && (
                        <blockquote className="border-l-2 border-border-strong pl-2.5 text-xs italic text-muted">
                          {parsedFeedback.citedQuote}
                        </blockquote>
                      )}
                      {parsedFeedback.body && (
                        <p className="whitespace-pre-line leading-relaxed text-foreground">
                          {parsedFeedback.body}
                        </p>
                      )}
                      {parsedFeedback.suggestion && (
                        <p className="rounded-lg border border-border bg-surface px-2.5 py-2 text-xs text-muted">
                          <strong className="text-foreground">{t('Gợi ý:')} </strong>
                          {parsedFeedback.suggestion}
                        </p>
                      )}
                    </div>
                  )}
                </div>

                {/* Clear Next Step CTA */}
                {(nextProblem || canViewReport) && (
                  <div className="flex flex-wrap items-center justify-end gap-2 border-t border-border pt-2.5">
                    {nextProblem ? (
                      <button
                        type="button"
                        onClick={() => onSelectProblem(nextProblem.id)}
                        className="ui-btn ui-btn-primary min-h-9 px-4 py-1.5 text-xs"
                      >
                        {t('Làm bài tiếp theo: {0}', nextProblem.title)}
                        <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    ) : canViewReport ? (
                      <button
                        type="button"
                        onClick={onViewReport}
                        className="ui-btn ui-btn-accent min-h-9 px-4 py-1.5 text-xs"
                      >
                        {t('Xem kết quả tổng hợp')}
                        <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    ) : null}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

function ResultView({
  attempt,
  params,
  activeCaseIdx,
  onSelectCase,
}: {
  attempt: Attempt | null;
  params: string[];
  activeCaseIdx: number;
  onSelectCase: (index: number) => void;
}) {
  const t = useT();
  if (!attempt) {
    return (
      <div className="flex min-h-full flex-col items-center justify-center gap-2 py-4 text-center text-[13px] leading-relaxed text-muted">
        <Terminal className="h-6 w-6 opacity-40" aria-hidden="true" />
        <p className="max-w-md">
          {t('Nhấn')} <strong className="text-foreground">{t('Chạy thử')}</strong>{' '}
          {t('để kiểm tra trên các ví dụ công khai, hoặc')}{' '}
          <strong className="text-foreground">{t('Nộp bài')}</strong>{' '}
          {t('để chấm đầy đủ 28 testcase (3 công khai + 25 ẩn).')}
        </p>
      </div>
    );
  }

  if (!attempt.result) {
    return (
      <div
        role="status"
        className="flex min-h-full flex-col items-center justify-center gap-2 py-6 text-center text-[13px] text-muted"
      >
        <Loader2 className="h-5 w-5 animate-spin text-primary" aria-hidden="true" />
        <p>
          {attempt.mode === 'submit'
            ? t('Đang chấm bài trên 3 test công khai và 25 test ẩn…')
            : t('Đang chạy thử mã Python trong sandbox WebAssembly…')}
        </p>
      </div>
    );
  }

  const res = attempt.result;
  const isAccepted = res.verdict === 'Accepted';
  const verdictLabel = VERDICT_LABELS[res.verdict] ?? res.verdict;
  const subtitle = VERDICT_SUBTITLES[res.verdict];
  const verdictSubtitle = subtitle ? t(subtitle) : '';

  if (res.verdict === 'Judge Error') {
    return (
      <p
        role="status"
        className="rounded-lg border border-border-strong px-3 py-2 text-[13px] leading-relaxed text-warning"
      >
        {t('Bộ chấm gặp sự cố. Lượt này được loại khỏi điểm lập trình.')}
      </p>
    );
  }

  if (res.verdict === 'Compile Error' || res.verdict === 'Invalid Testcase') {
    return (
      <div className="space-y-2.5" aria-live="polite">
        <div className="flex items-center gap-2 text-danger">
          <XCircle className="h-5 w-5 shrink-0" aria-hidden="true" />
          <div>
            <p className="text-sm font-bold">{verdictLabel}</p>
            <p className="text-xs text-muted">{verdictSubtitle}</p>
          </div>
        </div>
        {res.error && (
          <pre className="overflow-x-auto whitespace-pre-wrap break-words rounded-lg border border-[color:color-mix(in_srgb,var(--danger)_35%,transparent)] p-3 font-mono text-[13px] leading-6 text-danger">
            {attempt.mode === 'submit'
              ? (res.public_compile_error ?? t('Hãy chạy thử để xem lỗi trên test công khai.'))
              : res.error}
          </pre>
        )}
      </div>
    );
  }

  if (attempt.mode === 'submit') {
    const passed = res.passed ?? 0;
    const total = res.total ?? 28;
    const pct = total > 0 ? Math.round((passed / total) * 100) : 0;
    const failed = res.failed_case?.is_public === true ? res.failed_case : null;

    return (
      <div className="space-y-3" aria-live="polite">
        <div
          className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 ${
            isAccepted
              ? 'border-[color:color-mix(in_srgb,var(--success)_40%,transparent)]'
              : 'border-[color:color-mix(in_srgb,var(--danger)_35%,transparent)]'
          }`}
        >
          <div className="flex items-center gap-2">
            {isAccepted ? (
              <CheckCircle2 className="h-5 w-5 shrink-0 text-success" aria-hidden="true" />
            ) : (
              <XCircle className="h-5 w-5 shrink-0 text-danger" aria-hidden="true" />
            )}
            <div>
              <p
                className={`text-sm font-bold leading-tight ${isAccepted ? 'text-success' : 'text-danger'}`}
              >
                {verdictLabel}
              </p>
              <p className="text-[13px] text-foreground">
                {t(
                  '{0} / {1} testcase đạt{2}',
                  passed,
                  total,
                  res.public_total !== undefined && res.private_total !== undefined
                    ? t(' ({0} công khai + {1} ẩn)', res.public_total, res.private_total)
                    : '',
                )}
              </p>
            </div>
          </div>

          {res.runtime_ms !== undefined && (
            <div className="text-right">
              <p className="text-[11px] uppercase tracking-wide text-muted">Runtime</p>
              <p className="font-mono text-[13px] font-semibold text-foreground">
                {Math.round(res.runtime_ms)} ms
              </p>
            </div>
          )}
        </div>

        <div className="h-1.5 w-full overflow-hidden rounded-full bg-secondary">
          <div
            className={`h-full rounded-full transition-all duration-700 ${isAccepted ? 'bg-success' : 'bg-danger'}`}
            style={{ width: `${pct}%` }}
          />
        </div>

        {isAccepted && (
          <p className="text-[13px] leading-relaxed text-muted">
            {t(
              'Lời giải của bạn đã vượt qua toàn bộ 3 testcase công khai và 25 testcase ẩn (bao gồm các trường hợp biên và hiệu năng).',
            )}
          </p>
        )}

        {failed && (
          <div className="space-y-2.5 rounded-lg border border-border-strong p-3">
            <div className="flex flex-wrap items-center justify-between gap-2 text-[13px]">
              <span className="font-semibold text-foreground">
                {t('Testcase lỗi đầu tiên · Test #{0} / {1}', failed.index, total)}
              </span>
              <span className="rounded-full bg-secondary px-2 py-0.5 text-[11px] font-medium text-muted">
                {t('Test công khai')}
              </span>
            </div>
            <CaseDetailBoxes item={failed} params={params} />
          </div>
        )}

        {!failed && !isAccepted && (
          <p className="text-[13px] leading-relaxed text-muted">
            {t('Bạn có thể thêm trường hợp biên vào bộ test chạy thử để kiểm tra lời giải.')}
          </p>
        )}
      </div>
    );
  }

  const caseResults = res.cases ?? [];
  const safeIdx = Math.min(activeCaseIdx, Math.max(0, caseResults.length - 1));
  const current = caseResults[safeIdx];

  return (
    <div className="space-y-2.5" aria-live="polite">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`rounded-full px-2.5 py-0.5 text-[13px] font-semibold ${
              isAccepted ? 'bg-success-bg text-success' : 'bg-danger-bg text-danger'
            }`}
          >
            {verdictLabel}
          </span>
          {res.runtime_ms !== undefined && (
            <span className="font-mono text-xs text-muted">
              Runtime: {Math.round(res.runtime_ms)} ms
            </span>
          )}
        </div>
        {res.total !== undefined && (
          <span className="font-mono text-xs text-muted">
            {t('{0}/{1} test đạt', res.passed ?? 0, res.total)}
          </span>
        )}
      </div>

      {caseResults.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {caseResults.map((item, idx) => {
            const pass = item.verdict === 'Accepted';
            return (
              <button
                key={item.index}
                type="button"
                onClick={() => onSelectCase(idx)}
                className={`${CASE_CLASS} ${idx === safeIdx ? CASE_ON : CASE_OFF}`}
              >
                <span
                  className={`h-2.5 w-2.5 rounded-full ${pass ? 'bg-success' : 'bg-danger'}`}
                  aria-hidden="true"
                />
                Case {item.index}
              </button>
            );
          })}
        </div>
      )}

      {current && <CaseDetailBoxes item={current} params={params} />}
    </div>
  );
}

function CaseDetailBoxes({ item, params }: { item: CaseResult; params: string[] }) {
  const t = useT();
  const pass = item.verdict === 'Accepted';
  return (
    <div className="space-y-2.5 text-[13px]">
      <div className="space-y-1">
        <p className="text-xs font-semibold text-muted">Input</p>
        <div className="space-y-1.5">
          {params.map((param) => (
            <div
              key={param}
              className="flex flex-wrap items-baseline gap-x-2 rounded-lg border border-border-strong px-3 py-1.5 font-mono"
            >
              <span className="text-xs text-muted">{param} =</span>
              <span className="min-w-0 break-all text-foreground">
                {formatDisplayValue(item.input?.[param])}
              </span>
            </div>
          ))}
        </div>
      </div>

      {item.stdout && item.stdout.trim() && (
        <div className="space-y-1">
          <p className="text-xs font-semibold text-muted">Stdout</p>
          <pre className="overflow-x-auto whitespace-pre-wrap break-words rounded-lg border border-border-strong px-3 py-2 font-mono text-foreground">
            {item.stdout}
          </pre>
        </div>
      )}

      {item.error && (
        <div className="space-y-1">
          <p className="text-xs font-semibold text-danger">
            {t('Chi tiết lỗi ({0})', item.verdict)}
          </p>
          <pre className="overflow-x-auto whitespace-pre-wrap break-words rounded-lg border border-[color:color-mix(in_srgb,var(--danger)_35%,transparent)] px-3 py-2 font-mono text-danger">
            {item.error}
          </pre>
        </div>
      )}

      {item.verdict !== 'Runtime Error' &&
        item.verdict !== 'Time Limit Exceeded' &&
        item.verdict !== 'Memory Limit Exceeded' && (
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <div className="space-y-1">
              <p className="text-xs font-semibold text-muted">Output</p>
              <div
                className={`break-all rounded-lg border px-3 py-1.5 font-mono ${
                  pass
                    ? 'border-[color:color-mix(in_srgb,var(--success)_35%,transparent)] text-success'
                    : 'border-[color:color-mix(in_srgb,var(--danger)_35%,transparent)] text-danger'
                }`}
              >
                {formatDisplayValue(item.output)}
              </div>
            </div>
            <div className="space-y-1">
              <p className="text-xs font-semibold text-muted">Expected</p>
              <div className="break-all rounded-lg border border-border-strong px-3 py-1.5 font-mono text-foreground">
                {formatDisplayValue(item.expected)}
              </div>
            </div>
          </div>
        )}
    </div>
  );
}
