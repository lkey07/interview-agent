'use client';

import { use, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ContextStatusBadge } from '@/components/interview/ContextStatusBadge';
import Link from 'next/link';
import { AlertCircle, Loader2, Lightbulb, Award, Code2, MessageSquareText } from 'lucide-react';
import { ChatInterviewerPanel } from '@/components/interview/ChatInterviewerPanel';
import { CodingPanel } from '@/components/interview/CodingPanel';
import { InterviewReport } from '@/components/interview/InterviewReport';
import { PlanChanges } from '@/components/interview/PlanChanges';
import { ThemeToggle } from '@/components/ThemeToggle';
import { languageLabel } from '@/lib/interview-options';
import { foldEvents, mergeEvents, watchTurnTrace } from '@/lib/trace';
import { BROWSER_SPEECH, parseSpeechCapabilities, type SpeechCapabilities } from '@/lib/speech';
import type {
  AnswerInputMode,
  ChatMessage,
  CoreReport,
  CoreSessionView,
  TraceEvent,
} from '@/types/interview';

type SessionTab = 'chat' | 'sandbox' | 'report';

function syncMessagesFromView(sessionView: CoreSessionView): ChatMessage[] {
  if (sessionView.transcript && sessionView.transcript.length > 0) {
    let lastAssistantIdx = -1;
    sessionView.transcript.forEach((turn, idx) => {
      if (turn.role === 'assistant') lastAssistantIdx = idx;
    });
    return sessionView.transcript.map((turn, idx, turns) => ({
      id: turn.turn_id,
      // A reply's trace is keyed by the candidate turn that came right before it.
      traceTurnId:
        turn.role === 'assistant' && turns[idx - 1]?.role === 'user'
          ? turns[idx - 1].turn_id
          : undefined,
      sender: turn.role === 'user' ? 'candidate' : 'agent',
      timestamp: `Lượt ${idx + 1}`,
      text: turn.text,
      spoken: turn.role === 'user' && turn.input_mode === 'voice',
      citations:
        turn.role === 'assistant' && idx === lastAssistantIdx ? sessionView.citations : undefined,
      bankQuestionId:
        turn.role === 'assistant' && idx === lastAssistantIdx
          ? sessionView.bank_question_id
          : undefined,
    }));
  }
  if (sessionView.utterance) {
    return [
      {
        id: `agent-${sessionView.revision}`,
        sender: 'agent',
        timestamp: 'Bây giờ',
        text: sessionView.utterance,
        citations: sessionView.citations,
        bankQuestionId: sessionView.bank_question_id,
      },
    ];
  }
  return [];
}

function useCountdown(seconds: number | null, running: boolean) {
  const [remaining, setRemaining] = useState<number | null>(null);
  useEffect(() => {
    if (seconds === null) {
      setRemaining(null);
      return;
    }
    const receivedAt = performance.now();
    const update = () => {
      const elapsed = running ? (performance.now() - receivedAt) / 1000 : 0;
      setRemaining(Math.max(0, Math.ceil(seconds - elapsed)));
    };
    update();
    if (!running || seconds === 0) return;
    const timer = window.setInterval(update, 250);
    return () => window.clearInterval(timer);
  }, [seconds, running]);
  return remaining;
}

// Automatic grading retries after the interview ends (10 s, 20 s, 40 s, then 60 s apart).
const MAX_AUTO_FINISH_ATTEMPTS = 6;

export default function InterviewSessionPage({
  params,
}: {
  params: Promise<{ sessionId: string }>;
}) {
  const { sessionId } = use(params);
  const base = `/api/v1/interviews/session/${encodeURIComponent(sessionId)}`;
  const [view, setView] = useState<CoreSessionView | null>(null);
  const [report, setReport] = useState<CoreReport | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const interviewActive = view?.status === 'ACTIVE' || view?.status === 'PAUSED';
  const remainingSeconds = useCountdown(
    interviewActive ? view.remaining_seconds : null,
    view?.status === 'ACTIVE',
  );
  const codingPhase = view?.status === 'FINISHING' || view?.status === 'COMPLETED';
  const codingRemainingSeconds = useCountdown(
    view?.coding_remaining_seconds ?? null,
    codingPhase && !view?.coding_paused,
  );
  const [operation, setOperation] = useState<string | null>(null);
  const busy = operation !== null;
  const paused = view?.status === 'PAUSED' || !!view?.coding_paused || operation === 'pause';
  const pauseDialog = useRef<HTMLDialogElement>(null);
  const pauseChannel = useRef<BroadcastChannel | null>(null);
  useEffect(() => {
    const dialog = pauseDialog.current;
    if (paused) dialog?.showModal();
    else dialog?.close();
  }, [paused]);
  const [notice, setNotice] = useState<string | null>(null);
  const [resumeLink, setResumeLink] = useState<{
    url: string;
    expiresAt?: string;
    copied: boolean;
  } | null>(null);
  const [creatingLink, setCreatingLink] = useState(false);
  const [guardWarning, setGuardWarning] = useState<string | null>(null);
  const [voiceInputAllowed, setVoiceInputAllowed] = useState(false);
  const [speech, setSpeech] = useState<SpeechCapabilities>(BROWSER_SPEECH);
  const [activeTab, setActiveTab] = useState<SessionTab>('chat');
  const tabRefs = useRef<Partial<Record<SessionTab, HTMLButtonElement | null>>>({});
  const pendingRequests = useRef<Record<string, { body: string; key: string }>>({});
  const pendingTurn = useRef<{
    answer: string;
    questionId: string;
    revision: number;
    id: string;
  } | null>(null);
  const autoPrepareAttempts = useRef(0);
  const [prepareNeedsRetry, setPrepareNeedsRetry] = useState(false);
  const [tip, setTip] = useState(0);
  const tips = [
    'Chọn một dự án trong CV mà bạn hiểu rõ. Bạn đã chịu trách nhiệm phần nào và kết quả cụ thể là gì?',
    'Nghĩ về một quyết định kỹ thuật khó. Bạn đã cân nhắc những phương án nào trước khi chọn?',
    'Nhớ lại một lỗi bạn từng xử lý. Dấu hiệu nào đã giúp bạn tìm ra nguyên nhân?',
  ];
  const autoFinishAttempts = useRef(0);
  const gradingInFlight = useRef(false);
  const [backgroundGrading, setBackgroundGrading] = useState(false);
  // All automatic grading retries are used and the interview is still FINISHING.
  const [gradingStalled, setGradingStalled] = useState(false);
  const [waitingForReport, setWaitingForReport] = useState(false);
  const [traceEvents, setTraceEvents] = useState<Record<string, TraceEvent[]>>({});
  const [liveTurnId, setLiveTurnId] = useState<string | null>(null);
  const [failedTurnId, setFailedTurnId] = useState<string | null>(null);
  const traceCursors = useRef<Record<string, number>>({});
  const leavingPage = useRef<AbortController | null>(null);

  // Leaving the page aborts every trace poll in flight and prevents new ones.
  useEffect(() => {
    const controller = new AbortController();
    leavingPage.current = controller;
    return () => controller.abort();
  }, []);

  const traces = useMemo(
    () =>
      Object.fromEntries(
        Object.entries(traceEvents).map(([turnId, events]) => [
          turnId,
          foldEvents(events, turnId !== liveTurnId),
        ]),
      ),
    [traceEvents, liveTurnId],
  );

  const sessionLanguage = view?.language ?? view?.scenario_preview?.language ?? 'vi';

  const visibleTabs = useMemo<{ key: SessionTab; label: string }[]>(() => {
    if (!view) return [];
    if (['ACTIVE', 'PAUSED', 'FINISHING', 'COMPLETED'].includes(view.status)) {
      return [
        { key: 'chat', label: 'Phỏng vấn' },
        ...(view.status === 'FINISHING' || view.status === 'COMPLETED'
          ? [{ key: 'sandbox' as const, label: 'Bài lập trình' }]
          : []),
        ...(report ? [{ key: 'report' as const, label: 'Kết quả tổng hợp' }] : []),
      ];
    }
    return [];
  }, [view, report]);

  useEffect(() => {
    if (visibleTabs.length > 0 && !visibleTabs.some((t) => t.key === activeTab)) {
      setActiveTab(visibleTabs[0].key);
    }
  }, [visibleTabs, activeTab]);

  const codingExpired = codingPhase && codingRemainingSeconds === 0;

  const loadReport = useCallback(
    async (signal?: AbortSignal, automatic = false) => {
      try {
        const response = await fetch(`${base}/report`, { cache: 'no-store', signal });
        const data = await response.json();
        if (signal?.aborted) return false;
        if (response.status === 202) {
          if (!automatic) {
            setWaitingForReport(true);
            setNotice(
              data.status === 'CODING_PENDING'
                ? 'Đang chờ chấm xong bài lập trình. Báo cáo tổng hợp sẽ tự mở ngay khi sẵn sàng.'
                : 'Hội đồng AI đang hoàn tất chấm điểm phần phỏng vấn. Báo cáo tổng hợp sẽ tự mở ngay khi sẵn sàng.',
            );
          }
          return false;
        }
        if (!response.ok) throw new Error(data.message || 'Không thể tải kết quả tổng hợp.');
        const next = data as CoreReport;
        // Let the candidate finish the explanation while coding time remains; always unlock on timeout or manual open.
        if (
          automatic &&
          !codingExpired &&
          next.coding?.some((item) => item.review && !item.review.answer)
        )
          return true;
        setReport(next);
        setWaitingForReport(false);
        setActiveTab('report');
        setNotice(null);
        return true;
      } catch (error) {
        if (!signal?.aborted) {
          setWaitingForReport(false);
          setNotice(error instanceof Error ? error.message : 'Không thể tải kết quả tổng hợp.');
        }
        return false;
      }
    },
    [base, codingExpired],
  );

  useEffect(() => {
    if ((!codingExpired && !waitingForReport) || paused || report) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const checkReport = async () => {
      const ready = await loadReport(controller.signal, !waitingForReport);
      if (!ready && !controller.signal.aborted) timer = setTimeout(checkReport, 2000);
    };
    void checkReport();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [codingExpired, waitingForReport, loadReport, paused, report]);

  useEffect(() => {
    // The backend's record of the latest consent decides; it also refuses voice turns without it.
    void fetch('/api/v1/auth/me', { cache: 'no-store' })
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => setVoiceInputAllowed(Boolean(data?.user?.speech_consent)))
      .catch(() => setVoiceInputAllowed(false));
    void fetch('/api/v1/interviews/capabilities', { cache: 'no-store' })
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => setSpeech(parseSpeechCapabilities(data)))
      .catch(() => setSpeech(BROWSER_SPEECH));
    const load = async () => {
      try {
        const resumeToken = new URLSearchParams(window.location.search).get('resume_token');
        let current: CoreSessionView | null = null;
        if (resumeToken) {
          const linkRes = await fetch(`${base}/resume-via-link`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ resume_token: resumeToken, expected_revision: 0 }),
            cache: 'no-store',
          });
          const linkData = await linkRes.json();
          window.history.replaceState({}, '', window.location.pathname);
          if (linkRes.ok) {
            current = linkData as CoreSessionView;
          } else {
            const code = typeof linkData?.code === 'string' ? linkData.code : '';
            const linkErr =
              code === 'RESUME_LINK_EXPIRED'
                ? 'Liên kết tiếp tục phiên đã hết hạn (quá 24 giờ).'
                : code === 'RESUME_LINK_FORBIDDEN' || code === 'RESUME_LINK_INVALID'
                  ? 'Liên kết tiếp tục không hợp lệ hoặc không thuộc tài khoản của bạn.'
                  : linkData?.message || code || 'Không thể tiếp tục phiên qua liên kết.';
            setNotice(linkErr);
            const fallbackRes = await fetch(base, { cache: 'no-store' });
            if (!fallbackRes.ok) return;
            current = (await fallbackRes.json()) as CoreSessionView;
          }
        } else {
          const response = await fetch(base, { cache: 'no-store' });
          const data = await response.json();
          if (!response.ok) throw new Error(data.message || data.code || 'Không thể tải phiên.');
          current = data as CoreSessionView;
        }
        setView(current);
        setMessages(syncMessagesFromView(current));
        if (current.status === 'FINISHING' || current.status === 'COMPLETED') {
          if (current.coding_remaining_seconds != null) setActiveTab('sandbox');
          if (
            current.status === 'COMPLETED' &&
            !current.coding_paused &&
            current.coding_remaining_seconds !== 0
          ) {
            await loadReport(undefined, true);
          }
        }
      } catch (error) {
        setNotice(error instanceof Error ? error.message : 'Không thể tải phiên.');
      }
    };
    void load();
  }, [base, loadReport]);

  const refreshView = useCallback(async () => {
    const response = await fetch(base, { cache: 'no-store' });
    if (!response.ok) return;
    const next = (await response.json()) as CoreSessionView;
    setView((current) => (!current || next.revision >= current.revision ? next : current));
  }, [base]);

  useEffect(() => {
    const channel =
      typeof BroadcastChannel === 'undefined'
        ? null
        : new BroadcastChannel(`interview-pause-${sessionId}`);
    pauseChannel.current = channel;
    const refresh = () => {
      void refreshView().catch(() => {});
    };
    if (channel) channel.onmessage = refresh;
    window.addEventListener('focus', refresh);
    return () => {
      window.removeEventListener('focus', refresh);
      channel?.close();
      pauseChannel.current = null;
    };
  }, [sessionId, refreshView]);

  const post = async (path: string, body: unknown): Promise<CoreSessionView> => {
    const serialized = JSON.stringify(body);
    const previous = pendingRequests.current[path];
    const key = previous?.body === serialized ? previous.key : crypto.randomUUID();
    pendingRequests.current[path] = { body: serialized, key };
    const response = await fetch(`${base}/${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
      body: serialized,
    });
    const data = await response.json();
    if (response.status >= 400) {
      if (response.status < 500) delete pendingRequests.current[path];
      throw new Error(data.message || data.code || 'Không thể xử lý phiên.');
    }
    delete pendingRequests.current[path];
    return data as CoreSessionView;
  };

  const control = async (
    action: 'prepare' | 'start' | 'pause' | 'resume' | 'finish' | 'start_coding',
  ) => {
    if (!view || busy) return;
    setOperation(action);
    setNotice(null);
    try {
      let next: CoreSessionView;
      try {
        next = await post(action, {
          expected_revision: view.revision,
          ...(action === 'start' && view.scenario_preview
            ? { scenario_digest: view.scenario_preview.scenario_digest }
            : {}),
        });
      } catch (firstError) {
        // Background grading may bump revision right as the candidate clicks start_coding/pause/resume.
        if (action === 'start_coding' || action === 'pause' || action === 'resume') {
          const freshRes = await fetch(base, { cache: 'no-store' });
          if (freshRes.ok) {
            const fresh = (await freshRes.json()) as CoreSessionView;
            setView(fresh);
            if (fresh.revision !== view.revision) {
              next = await post(action, { expected_revision: fresh.revision });
            } else {
              throw firstError;
            }
          } else {
            throw firstError;
          }
        } else {
          throw firstError;
        }
      }
      if (action === 'prepare' && next.status === 'PREPARING' && autoPrepareAttempts.current >= 3)
        setPrepareNeedsRetry(true);
      setView((current) => (!current || next.revision >= current.revision ? next : current));
      if (next.transcript && next.transcript.length > 0) {
        setMessages(syncMessagesFromView(next));
      } else if (next.utterance && next.utterance !== view.utterance) {
        setMessages((current) => [
          ...current,
          {
            id: `agent-${next.revision}`,
            sender: 'agent',
            timestamp: 'Bây giờ',
            text: next.utterance!,
            citations: next.citations,
            bankQuestionId: next.bank_question_id,
          },
        ]);
      }
      if (action === 'pause' || action === 'resume') pauseChannel.current?.postMessage('refresh');
      if (action === 'resume') setResumeLink(null);
      if (action === 'start_coding') setActiveTab('sandbox');
      if (action === 'finish' && next.status === 'COMPLETED' && view.status !== 'FINISHING') {
        setActiveTab('chat');
      }
    } catch (error) {
      if (action === 'prepare') setPrepareNeedsRetry(true);
      setNotice(error instanceof Error ? error.message : 'Không thể xử lý phiên.');
      await refreshView().catch(() => {});
    } finally {
      setOperation(null);
    }
  };

  // Run interview grading in the background while the candidate codes in the sandbox.
  const runBackgroundFinish = useCallback(
    async (expectedRevision: number) => {
      if (gradingInFlight.current) return;
      gradingInFlight.current = true;
      setBackgroundGrading(true);
      try {
        const key = crypto.randomUUID();
        const response = await fetch(`${base}/finish`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
          body: JSON.stringify({ expected_revision: expectedRevision }),
          signal: leavingPage.current?.signal,
        });
        if (response.ok || response.status === 202) {
          const next = (await response.json()) as CoreSessionView;
          setView((current) => (!current || next.revision >= current.revision ? next : current));
        } else if (response.status === 409) {
          // Revision moved (e.g. start_coding/pause committed concurrently); retry promptly without penalty.
          autoFinishAttempts.current = Math.max(0, autoFinishAttempts.current - 1);
          await refreshView().catch(() => {});
        }
      } catch {
        // Silent in background; retry effect handles transient failures without interrupting coding.
      } finally {
        gradingInFlight.current = false;
        setBackgroundGrading(false);
      }
    },
    [base, refreshView],
  );

  const selectTab = (tab: SessionTab) => {
    if (tab === 'report') {
      void loadReport();
    } else if (tab === 'sandbox' && view?.coding_remaining_seconds == null) {
      void control('start_coding');
    } else {
      setActiveTab(tab);
    }
  };

  useEffect(() => {
    if (
      view?.status !== 'PREPARING' ||
      busy ||
      prepareNeedsRetry ||
      autoPrepareAttempts.current >= 3
    )
      return;
    const timer = window.setTimeout(() => {
      autoPrepareAttempts.current += 1;
      void control('prepare');
    }, 500);
    return () => window.clearTimeout(timer);
  }, [view?.status, view?.revision, busy, prepareNeedsRetry]);

  // Start grading immediately in the background as soon as the interview enters FINISHING,
  // and retry with growing backoff if the provider is temporarily overloaded (GRADING_PENDING).
  useEffect(() => {
    if (view?.status !== 'FINISHING') {
      setGradingStalled(false);
      return;
    }
    if (gradingInFlight.current) return;
    if (autoFinishAttempts.current >= MAX_AUTO_FINISH_ATTEMPTS) {
      setGradingStalled(true);
      return;
    }
    const delay =
      autoFinishAttempts.current === 0
        ? 400
        : Math.min(60_000, 10_000 * 2 ** (autoFinishAttempts.current - 1));
    const rev = view.revision;
    const timer = window.setTimeout(() => {
      autoFinishAttempts.current += 1;
      void runBackgroundFinish(rev);
    }, delay);
    return () => window.clearTimeout(timer);
  }, [view?.status, view?.revision, backgroundGrading, runBackgroundFinish]);

  const retryGrading = () => {
    if (!view || view.status !== 'FINISHING' || gradingInFlight.current) return;
    autoFinishAttempts.current = 0;
    setGradingStalled(false);
    autoFinishAttempts.current += 1;
    void runBackgroundFinish(view.revision);
  };

  const gradingStalledNotice = (
    <span className="flex flex-wrap items-center gap-2">
      <span>Chưa chấm xong vì dịch vụ AI đang quá tải. Câu trả lời của bạn vẫn được lưu.</span>
      <button
        type="button"
        onClick={retryGrading}
        disabled={backgroundGrading}
        className="ui-btn ui-btn-secondary min-h-8 px-3 text-xs"
      >
        Thử chấm lại
      </button>
    </span>
  );

  const sendMessage = async (
    answer: string,
    inputMode: AnswerInputMode = 'text',
  ): Promise<boolean> => {
    if (!view || view.status !== 'ACTIVE' || !view.question_id || busy) return false;
    const existing = pendingTurn.current;
    const turnId =
      existing?.answer === answer &&
      existing.questionId === view.question_id &&
      existing.revision === view.revision
        ? existing.id
        : crypto.randomUUID();
    pendingTurn.current = {
      answer,
      questionId: view.question_id,
      revision: view.revision,
      id: turnId,
    };
    setMessages((current) =>
      current.some((message) => message.id === turnId)
        ? current
        : [
            ...current,
            {
              id: turnId,
              sender: 'candidate',
              timestamp: 'Bây giờ',
              text: answer,
              spoken: inputMode === 'voice',
            },
          ],
    );
    setOperation('answer');
    setNotice(null);
    setGuardWarning(null);
    setFailedTurnId(null);
    setLiveTurnId(turnId);
    // Poll this turn's trace while the POST is pending; events are keyed by the turn id, so a
    // second tab on the same session reads its own turn and never this one.
    const leaving = leavingPage.current?.signal ?? new AbortController().signal;
    const watcher = watchTurnTrace({
      url: (after) => `${base}/trace?turn_id=${encodeURIComponent(turnId)}&after=${after}`,
      after: traceCursors.current[turnId] ?? 0,
      signal: leaving,
      onEvents: (events) => {
        traceCursors.current[turnId] = Math.max(
          traceCursors.current[turnId] ?? 0,
          ...events.map((event) => event.seq),
        );
        setTraceEvents((current) => ({
          ...current,
          [turnId]: mergeEvents(current[turnId] ?? [], events),
        }));
      },
    });
    // Last read once the turn is over. It is capped so a slow trace never delays the reply.
    const finishTrace = () =>
      Promise.race([watcher.finish(), new Promise<void>((resolve) => setTimeout(resolve, 1500))]);
    try {
      const next = await post('turn', {
        answer,
        answer_to_question_id: view.question_id,
        client_turn_id: turnId,
        expected_revision: view.revision,
        input_mode: inputMode,
      });
      await finishTrace();
      setView(next);
      pendingTurn.current = null;
      if (next.transcript && next.transcript.length > 0) {
        setMessages(syncMessagesFromView(next));
      } else if (next.blocked) {
        setMessages((current) => current.filter((message) => message.id !== turnId));
      } else {
        setMessages((current) => [
          ...current,
          ...(next.utterance
            ? [
                {
                  id: `agent-${next.revision}`,
                  sender: 'agent' as const,
                  timestamp: 'Bây giờ',
                  text: next.utterance,
                  citations: next.citations,
                  bankQuestionId: next.bank_question_id,
                  traceTurnId: turnId,
                },
              ]
            : []),
        ]);
      }
      if (next.blocked) {
        setGuardWarning(
          next.block_message ||
            'Câu trả lời chứa nội dung không phù hợp với quy tắc phỏng vấn. Vui lòng nhập lại câu trả lời chuyên môn.',
        );
        return false;
      }
      return true;
    } catch (error) {
      await finishTrace();
      setFailedTurnId(turnId);
      setMessages((current) => current.filter((message) => message.id !== turnId));
      setNotice(error instanceof Error ? error.message : 'Không thể gửi câu trả lời.');
      return false;
    } finally {
      setLiveTurnId(null);
      setOperation(null);
    }
  };

  const createResumeLink = async () => {
    if (creatingLink) return;
    setCreatingLink(true);
    setNotice(null);
    try {
      const response = await fetch(`${base}/resume-link`, { method: 'POST' });
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.message || data.code || 'Không thể tạo liên kết tiếp tục.');
      }
      const fullUrl = `${window.location.origin}${data.resume_url}`;
      let copied = false;
      try {
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(fullUrl);
          copied = true;
        }
      } catch {
        copied = false;
      }
      setResumeLink({
        url: fullUrl,
        expiresAt: typeof data.expires_at === 'string' ? data.expires_at : undefined,
        copied,
      });
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Không thể tạo liên kết tiếp tục.');
    } finally {
      setCreatingLink(false);
    }
  };

  const codingActive = codingPhase && activeTab === 'sandbox' && !report;
  const displayedSeconds = codingActive ? codingRemainingSeconds : remainingSeconds;
  const codingPassed = report?.coding?.reduce((sum, item) => sum + item.tests_passed, 0) ?? 0;
  const codingTotal =
    report?.coding?.reduce((sum, item) => sum + (item.tests_total ?? item.tests_passed), 0) ?? 0;
  const timerLabel = codingActive ? 'Thời gian lập trình' : 'Thời gian phỏng vấn';

  const timeLow = displayedSeconds !== null && displayedSeconds <= 60;

  const timer = (
    <span
      role="timer"
      aria-label={timerLabel}
      className={`whitespace-nowrap ${timeLow ? 'font-semibold text-danger' : 'font-semibold text-foreground'}`}
    >
      {timerLabel}{' '}
      <span className="text-base tabular-nums">
        {displayedSeconds === null
          ? '—:—'
          : `${Math.floor(displayedSeconds / 60)}:${String(displayedSeconds % 60).padStart(2, '0')}`}
      </span>
    </span>
  );

  return (
    <div className="app-backdrop min-h-screen text-foreground">
      <dialog
        ref={pauseDialog}
        closedby="none"
        aria-labelledby="pause-title"
        aria-describedby="pause-description"
        onCancel={(event) => event.preventDefault()}
        className="m-auto w-[min(92vw,26rem)] rounded-2xl border border-border-strong bg-surface p-6 text-foreground shadow-lift backdrop:bg-background"
      >
        <h2 id="pause-title" className="text-lg font-semibold">
          Phiên đang tạm ngừng
        </h2>
        <p id="pause-description" className="mt-2 text-sm text-muted">
          Chọn Tiếp tục để quay lại bài đang làm.
        </p>
        {notice && (
          <p role="alert" className="mt-3 text-sm text-danger">
            {notice}
          </p>
        )}
        {resumeLink && (
          <div className="mt-3 space-y-1.5 rounded-xl border border-border-strong bg-background p-3 text-xs">
            <p className="font-medium text-foreground">
              {resumeLink.copied
                ? 'Đã sao chép liên kết tiếp tục (hiệu lực 24 giờ):'
                : 'Liên kết tiếp tục phiên (hiệu lực 24 giờ):'}
            </p>
            <input
              type="text"
              readOnly
              value={resumeLink.url}
              aria-label="Liên kết tiếp tục phiên 24 giờ"
              onFocus={(event) => event.currentTarget.select()}
              className="w-full rounded-lg border border-border-strong bg-surface px-2.5 py-1.5 font-mono text-[11px] text-foreground"
            />
          </div>
        )}
        <div className="mt-5 flex flex-wrap gap-2">
          <button
            type="button"
            autoFocus
            disabled={busy}
            onClick={() => void control('resume')}
            className="ui-btn ui-btn-primary px-7"
          >
            {operation === 'resume' ? 'Đang tiếp tục…' : 'Tiếp tục'}
          </button>
          {view?.status === 'PAUSED' && (
            <button
              type="button"
              disabled={busy || creatingLink}
              onClick={() => void createResumeLink()}
              className="ui-btn ui-btn-secondary px-4 text-xs"
            >
              {creatingLink ? 'Đang tạo liên kết…' : 'Tạo liên kết tiếp tục (24h)'}
            </button>
          )}
        </div>
      </dialog>
      <header
        data-site-header=""
        hidden={paused}
        inert={paused}
        className="relative z-30 border-b border-border-strong bg-surface sm:sticky sm:top-0"
      >
        <div
          className={`mx-auto flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 py-3 transition-[max-width] sm:px-6 ${
            activeTab === 'sandbox' ? 'max-w-[1440px]' : 'max-w-4xl'
          }`}
        >
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold text-foreground">Interview Agent</span>
            {view && (
              <span className="rounded-md bg-secondary px-2 py-0.5 text-xs font-medium text-foreground">
                {languageLabel(sessionLanguage)}
              </span>
            )}
          </div>
          <div className="ml-auto flex flex-wrap items-center justify-end gap-3 text-sm text-muted">
            {view && ['ACTIVE', 'PAUSED'].includes(view.status) && (
              <span className="tabular-nums">
                {`Câu ${view.progress.asked}/${view.progress.total}`}
                {(view.plan_change_count ?? 0) > 0 && ' · đã điều chỉnh theo câu trả lời'}
              </span>
            )}
            {interviewActive && timer}
            {(view?.status === 'ACTIVE' || (codingActive && (codingRemainingSeconds ?? 0) > 0)) && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void control('pause')}
                className="ui-btn ui-btn-secondary px-4"
              >
                Tạm dừng
              </button>
            )}
            <ContextStatusBadge status={view?.context_status} />
            <ThemeToggle variant="inline" />
          </div>
        </div>
      </header>

      <main
        hidden={paused}
        inert={paused}
        className={`mx-auto space-y-4 px-4 pb-28 pt-5 transition-[max-width] sm:px-6 ${
          activeTab === 'sandbox' ? 'max-w-[1440px]' : 'max-w-4xl'
        }`}
      >
        {notice && (
          <p
            role="status"
            className="flex items-start gap-2.5 rounded-xl border border-border-strong px-4 py-3 text-sm text-foreground [overflow-wrap:anywhere]"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
            {notice}
          </p>
        )}
        {!view && !notice && <p className="text-sm text-muted">Đang tải phiên phỏng vấn…</p>}
        {view?.status === 'PREPARING' && (
          <section aria-labelledby="prepare-title" className="ui-card rise-in overflow-hidden">
            <div className="grid sm:grid-cols-[3fr_2fr]">
              <div className="space-y-4 p-5 sm:p-6">
                <span
                  className={`inline-flex ${prepareNeedsRetry ? 'text-warning' : 'text-primary'}`}
                >
                  {prepareNeedsRetry ? (
                    <AlertCircle className="h-5 w-5" aria-hidden="true" />
                  ) : (
                    <Loader2 aria-hidden="true" className="h-5 w-5 motion-safe:animate-spin" />
                  )}
                </span>
                <div role="status">
                  <h2 id="prepare-title" className="text-lg font-semibold tracking-tight">
                    {prepareNeedsRetry
                      ? 'Kịch bản chưa sẵn sàng'
                      : 'Đang chuẩn bị kịch bản phỏng vấn'}
                  </h2>
                  <p className="mt-2 text-sm leading-relaxed text-muted">
                    {prepareNeedsRetry
                      ? 'Bạn có thể thử chuẩn bị lại với CV và JD đã tải lên.'
                      : 'Hệ thống đang chuẩn bị câu hỏi dựa trên CV và mô tả công việc. Bạn sẽ được xem kịch bản trước khi bắt đầu.'}
                  </p>
                </div>
                {prepareNeedsRetry && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      autoPrepareAttempts.current = 1;
                      setPrepareNeedsRetry(false);
                      void control('prepare');
                    }}
                    className="ui-btn ui-btn-primary px-7"
                  >
                    Thử lại
                  </button>
                )}
              </div>
              <aside className="flex flex-col items-start justify-between gap-4 border-t border-border-strong p-5 sm:border-l sm:border-t-0 sm:p-6">
                <h3 className="flex items-center gap-2 text-sm font-semibold">
                  <Lightbulb className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
                  Khởi động trước phỏng vấn
                </h3>
                <p aria-live="polite" className="text-sm leading-relaxed">
                  {tips[tip]}
                </p>
                <button
                  type="button"
                  onClick={() => setTip((i) => (i + 1) % tips.length)}
                  className="min-h-9 rounded text-sm text-muted underline underline-offset-4 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                >
                  Gợi ý khác
                </button>
              </aside>
            </div>
          </section>
        )}
        {view?.status === 'READY' && (
          <section className="ui-card rise-in space-y-4 p-5 sm:p-6">
            <div>
              <h2 className="text-lg font-semibold">Duyệt kịch bản phỏng vấn</h2>
              <p className="mt-1 text-sm text-muted">
                {view.scenario_preview?.duration_min ?? 0} phút ·{' '}
                {view.scenario_preview?.sections.reduce(
                  (sum, item) => sum + item.question_count,
                  0,
                ) ?? 0}{' '}
                câu hỏi chính · {languageLabel(sessionLanguage)}
              </p>
              <p className="mt-1 text-sm text-muted">
                AI có thể thêm, bỏ hoặc đổi thứ tự câu hỏi tùy theo câu trả lời của bạn.
              </p>
            </div>
            {view.scenario_preview?.focused_weak_competencies &&
              view.scenario_preview.focused_weak_competencies.length > 0 && (
                <p className="rounded-lg border border-border-strong px-3.5 py-2.5 text-[13px] leading-relaxed text-muted [overflow-wrap:anywhere]">
                  Kịch bản ưu tiên từ bộ nhớ dài hạn (≥ 60% câu hỏi):{' '}
                  <span className="font-mono font-semibold text-foreground">
                    {view.scenario_preview.focused_weak_competencies.join(', ')}
                  </span>
                </p>
              )}
            {(view.scenario_preview?.code_repositories?.length ?? 0) > 0 && (
              <p className="rounded-lg border border-border-strong px-3.5 py-2.5 text-[13px] leading-relaxed text-muted [overflow-wrap:anywhere]">
                AI đã đọc mã nguồn và có thể hỏi về code trong:{' '}
                <span className="font-mono font-semibold text-foreground">
                  {view.scenario_preview?.code_repositories?.join(', ')}
                </span>
              </p>
            )}
            {view.scenario_preview?.sections.length ? (
              <ol className="divide-y divide-border-strong rounded-lg border border-border-strong">
                {view.scenario_preview.sections.map((section, index) => (
                  <li key={`${section.topic}-${index}`} className="flex gap-3 px-4 py-3 text-sm">
                    <span className="w-6 shrink-0 text-muted">{index + 1}</span>
                    <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">
                      {section.topic}
                      {section.competency_id &&
                        view.warnings.includes(
                          `QUESTION_BANK_MISSING:${section.competency_id}`,
                        ) && (
                          <span className="mt-1 block text-[13px] text-warning">
                            Ngân hàng chưa có câu phù hợp. Phần này dùng câu hỏi do AI tạo.
                          </span>
                        )}
                    </span>
                    <span className="shrink-0 text-muted">{section.question_count} câu</span>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="text-sm text-warning">Kịch bản chưa sẵn sàng.</p>
            )}
            <div className="flex justify-end">
              <button
                type="button"
                disabled={busy || !view.scenario_preview}
                onClick={() => void control('start')}
                className="ui-btn ui-btn-primary w-full px-7 sm:w-auto"
              >
                Xác nhận và bắt đầu
              </button>
            </div>
          </section>
        )}
        {view && visibleTabs.length > 0 && (
          <section aria-label="Không gian phỏng vấn" className="space-y-4">
            <div
              role="tablist"
              aria-label="Chế độ phỏng vấn"
              className="flex flex-wrap gap-1 rounded-xl border border-border-strong bg-surface p-1"
            >
              {visibleTabs.map((tab, index) => {
                const icon =
                  tab.key === 'chat' ? (
                    <MessageSquareText className="h-4 w-4" aria-hidden="true" />
                  ) : tab.key === 'sandbox' ? (
                    <Code2 className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <Award className="h-4 w-4" aria-hidden="true" />
                  );
                return (
                  <button
                    key={tab.key}
                    ref={(el) => {
                      tabRefs.current[tab.key] = el;
                    }}
                    id={`${tab.key}-tab`}
                    type="button"
                    role="tab"
                    aria-controls={`${tab.key}-panel`}
                    aria-selected={activeTab === tab.key}
                    tabIndex={activeTab === tab.key ? 0 : -1}
                    onClick={() => selectTab(tab.key)}
                    onKeyDown={(event) => {
                      let nextIdx = -1;
                      if (event.key === 'ArrowRight') nextIdx = (index + 1) % visibleTabs.length;
                      else if (event.key === 'ArrowLeft')
                        nextIdx = (index - 1 + visibleTabs.length) % visibleTabs.length;
                      else if (event.key === 'Home') nextIdx = 0;
                      else if (event.key === 'End') nextIdx = visibleTabs.length - 1;
                      if (nextIdx >= 0) {
                        event.preventDefault();
                        const nextTab = visibleTabs[nextIdx].key;
                        selectTab(nextTab);
                        tabRefs.current[nextTab]?.focus();
                      }
                    }}
                    className={`inline-flex min-h-11 flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-lg px-3.5 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary sm:flex-auto ${
                      activeTab === tab.key
                        ? 'bg-primary-light font-semibold text-primary'
                        : 'text-muted hover:bg-item-hover hover:text-foreground'
                    }`}
                  >
                    {icon} {tab.label}
                  </button>
                );
              })}
            </div>

            {['ACTIVE', 'PAUSED', 'FINISHING', 'COMPLETED'].includes(view.status) && (
              <>
                <div
                  id="chat-panel"
                  role="tabpanel"
                  aria-labelledby="chat-tab"
                  hidden={activeTab !== 'chat'}
                >
                  <ChatInterviewerPanel
                    messages={messages}
                    onSendMessage={sendMessage}
                    language={sessionLanguage}
                    guardWarning={guardWarning}
                    onClearGuardWarning={() => setGuardWarning(null)}
                    paused={paused}
                    isStreaming={operation === 'answer'}
                    voiceInputAllowed={voiceInputAllowed}
                    speech={speech}
                    sessionId={sessionId}
                    active={activeTab === 'chat'}
                    disabled={view.status !== 'ACTIVE' || busy}
                    traces={traces}
                    liveTurnId={liveTurnId}
                    failedTurnId={failedTurnId}
                  >
                    {['FINISHING', 'COMPLETED'].includes(view.status) && (
                      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border-strong p-3 sm:p-4">
                        <div>
                          <p className="text-sm font-medium text-foreground">
                            Đã kết thúc phần phỏng vấn
                          </p>
                          {view.status === 'FINISHING' &&
                            (gradingStalled ? (
                              <div role="status" className="mt-0.5 text-xs text-warning">
                                {gradingStalledNotice}
                              </div>
                            ) : (
                              <p className="mt-0.5 flex items-center gap-1.5 text-xs text-muted">
                                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                                Hệ thống đang chấm điểm phần phỏng vấn ở nền — bạn có thể làm bài
                                lập trình ngay.
                              </p>
                            ))}
                        </div>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => selectTab('sandbox')}
                          className="ui-btn ui-btn-primary w-full sm:w-auto"
                        >
                          {operation === 'start_coding'
                            ? 'Đang mở bài lập trình…'
                            : 'Chuyển sang bài lập trình'}
                        </button>
                      </div>
                    )}
                  </ChatInterviewerPanel>
                </div>
              </>
            )}

            {codingPhase && activeTab === 'sandbox' && (
              <div
                id="sandbox-panel"
                role="tabpanel"
                aria-labelledby="sandbox-tab"
                className="space-y-3"
              >
                {view.status === 'FINISHING' &&
                  (gradingStalled ? (
                    <div
                      role="status"
                      className="rounded-xl border border-border-strong bg-surface px-4 py-2.5 text-xs text-warning"
                    >
                      {gradingStalledNotice}
                    </div>
                  ) : (
                    <p
                      role="status"
                      className="flex items-center gap-2 rounded-xl border border-border-strong bg-surface px-4 py-2.5 text-xs text-muted"
                    >
                      <Loader2
                        className="h-3.5 w-3.5 shrink-0 animate-spin text-primary"
                        aria-hidden="true"
                      />
                      <span>
                        Hội đồng AI đang chấm điểm phần phỏng vấn ở nền. Bạn có thể làm bài lập
                        trình bình thường; kết quả sẽ tự động gộp vào báo cáo tổng hợp.
                      </span>
                    </p>
                  ))}
                <CodingPanel
                  key={sessionId}
                  sessionId={sessionId}
                  paused={paused}
                  remainingSeconds={codingRemainingSeconds}
                  timer={codingActive ? timer : null}
                  onViewReport={() => {
                    void loadReport();
                  }}
                />
              </div>
            )}

            {report && (
              <div
                id="report-panel"
                role="tabpanel"
                aria-labelledby="report-tab"
                hidden={activeTab !== 'report'}
              >
                <PlanChanges changes={view?.plan_changes ?? []} />
                <InterviewReport
                  report={report}
                  sessionId={sessionId}
                  codingPassed={codingPassed}
                  codingTotal={codingTotal}
                />
              </div>
            )}
          </section>
        )}

        {view && ['ACTIVE', 'PAUSED'].includes(view.status) && (
          <div className="flex justify-end">
            <button
              type="button"
              disabled={busy}
              onClick={() => void control('finish')}
              className="ui-btn ui-btn-secondary"
            >
              Kết thúc phần phỏng vấn
            </button>
          </div>
        )}

        {view?.status === 'COMPLETED' && (
          <div className="flex flex-wrap justify-end gap-3">
            {!report && codingExpired && (
              <button
                type="button"
                onClick={() => void loadReport(undefined, false)}
                className="ui-btn ui-btn-primary px-6"
              >
                Xem kết quả tổng hợp
              </button>
            )}
            <Link href="/memory" className="ui-btn ui-btn-secondary text-primary">
              Xem Tiến bộ & Bộ nhớ
            </Link>
            {report && (
              <Link href="/coach" className="ui-btn ui-btn-primary px-6">
                Luyện điểm yếu
              </Link>
            )}
          </div>
        )}

        {report && activeTab === 'report' && (
          <div className="flex justify-end">
            <Link href="/" className="ui-btn ui-btn-primary px-7">
              Tạo phiên mới
            </Link>
          </div>
        )}
      </main>
    </div>
  );
}
