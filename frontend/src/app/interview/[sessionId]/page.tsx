'use client';

import { LanguageProvider, useRoomMessages, useTranslator, type Translate } from '@/lib/i18n';
import { use, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ContextStatusBadge } from '@/components/interview/ContextStatusBadge';
import Link from 'next/link';
import { AlertCircle, Award, Cpu, Eye, EyeOff, MessageSquareText } from 'lucide-react';
import { InterviewReport } from '@/components/interview/InterviewReport';
import { PlanChanges } from '@/components/interview/PlanChanges';
import { GradingPanel } from '@/components/interview/EndPanels';
import { PreparingPanel } from '@/components/interview/PreparingPanel';
import type { AnswerMode } from '@/components/interview/room/AnswerMode';
import { Conversation } from '@/components/interview/room/Conversation';
import { InterviewRoom } from '@/components/interview/room/InterviewRoom';
import { LiveCodeRoom } from '@/components/interview/room/LiveCodeRoom';
import { Lobby } from '@/components/interview/room/Lobby';
import { preloadRoom } from '@/components/interview/room/RoomView';
import { useCamera } from '@/components/interview/room/useCamera';
import { VoiceConsent } from '@/components/interview/room/VoiceConsent';
import { FlowSteps } from '@/components/candidate/FlowSteps';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { LanguageToggle } from '@/components/LanguageToggle';
import { ThemeToggle } from '@/components/ThemeToggle';
import { SiteHeader } from '@/components/SiteHeader';
import { readableReport, shortName } from '@/lib/wording';
import { foldEvents, mergeEvents, watchTurnTrace } from '@/lib/trace';
import { BROWSER_SPEECH, parseSpeechCapabilities, type SpeechCapabilities } from '@/lib/speech';
import { canSpeak } from '@/components/interview/AnswerAgain';
import { interviewerOf } from '@/lib/interviewers';
import { canTalk, VoiceCall } from '@/lib/voice/call';
import type { SpeechTiming } from '@/lib/voice/timing';
import type {
  AnswerInputMode,
  ChatMessage,
  CoreReport,
  CoreSessionView,
  TraceEvent,
} from '@/types/interview';

type SessionTab = 'chat' | 'report';

function syncMessagesFromView(sessionView: CoreSessionView, t: Translate): ChatMessage[] {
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
      timestamp: t('Lượt {0}', idx + 1),
      text: turn.text,
      spoken: turn.role === 'user' && turn.input_mode === 'voice',
      citations:
        turn.role === 'assistant' && idx === lastAssistantIdx ? sessionView.citations : undefined,
    }));
  }
  if (sessionView.utterance) {
    return [
      {
        id: `agent-${sessionView.revision}`,
        sender: 'agent',
        timestamp: t('Bây giờ'),
        text: sessionView.utterance,
        citations: sessionView.citations,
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
  const sessionLanguage = view?.language ?? view?.scenario_preview?.language ?? 'vi';
  // An interview in English has an English room, whatever the rest of the site uses.
  const messagesOfRoom = useRoomMessages(sessionLanguage);
  const t = useTranslator(messagesOfRoom);
  const [report, setReport] = useState<CoreReport | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [operation, setOperation] = useState<string | null>(null);
  // Grading starts with the request that ends the interview, long before its answer arrives.
  const ending = operation === 'finish';
  const interviewActive = (view?.status === 'ACTIVE' || view?.status === 'PAUSED') && !ending;
  const remainingSeconds = useCountdown(
    interviewActive ? view.remaining_seconds : null,
    view?.status === 'ACTIVE',
  );
  const kind = view?.kind ?? 'technical';
  const isLive = kind === 'live_code';
  const interviewer = interviewerOf(kind);
  /** Across the table from the interviewer, where the page is only what lies in front. */
  const atTable = interviewActive && !isLive;
  const saveCode = useRef<(() => Promise<unknown>) | null>(null);
  const over = ending || view?.status === 'FINISHING' || view?.status === 'COMPLETED';
  const busy = operation !== null;
  const paused = view?.status === 'PAUSED' || operation === 'pause';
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
  const [confirmingFinish, setConfirmingFinish] = useState(false);
  const [isAdmin, setIsAdmin] = useState(false);
  const [voiceAllowed, setVoiceAllowed] = useState(false);
  const [speech, setSpeech] = useState<SpeechCapabilities>(BROWSER_SPEECH);
  const [speechKnown, setSpeechKnown] = useState(false);
  const [voiceAvailable, setVoiceAvailable] = useState(false);
  const [mode, setMode] = useState<AnswerMode>('text');
  const [joining, setJoining] = useState(false);
  const [askingVoiceConsent, setAskingVoiceConsent] = useState(false);
  const [call] = useState(() => new VoiceCall());
  const camera = useCamera();
  const [activeTab, setActiveTab] = useState<SessionTab>('chat');
  const tabChosen = useRef(false);
  const chooseTab = (tab: SessionTab) => {
    tabChosen.current = true;
    setActiveTab(tab);
  };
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
  const autoFinishAttempts = useRef(0);
  const gradingInFlight = useRef(false);
  const [backgroundGrading, setBackgroundGrading] = useState(false);
  // All automatic grading retries are used and the interview is still FINISHING.
  const [gradingStalled, setGradingStalled] = useState(false);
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

  // Talking is the first choice wherever it works; a reload keeps what the candidate chose.
  const modeKey = `interview-mode-${sessionId}`;
  const loadedStatus = useRef(view?.status);
  loadedStatus.current ??= view?.status;
  const loaded = view !== null;
  useEffect(() => {
    if (!speechKnown || !loaded) return;
    const available = canTalk(speech, sessionLanguage);
    const before = ['PREPARING', 'READY'].includes(loadedStatus.current ?? '');
    const chosen = sessionStorage.getItem(modeKey) ?? (before ? 'voice' : 'text');
    setVoiceAvailable(available);
    setMode(isLive || (available && chosen === 'voice') ? 'voice' : 'text');
  }, [speechKnown, loaded, speech, sessionLanguage, modeKey, isLive]);

  const joinCall = useCallback(async () => {
    setJoining(true);
    setNotice(null);
    // The microphone opens inside the click; nothing is sent before the consent is recorded.
    const opened = call.enable({
      language: sessionLanguage,
      sessionId,
      speech,
      voice: interviewer.voice,
    });
    let allowed = voiceAllowed;
    if (!allowed) {
      const response = await fetch('/api/v1/interviews/consent', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ accepted: true, consent_speech_to_text: true }),
      }).catch(() => null);
      allowed = response?.ok ?? false;
      setVoiceAllowed(allowed);
      if (!allowed) setNotice(t('Không thể ghi nhận đồng ý.'));
    }
    if ((await opened) && allowed) call.prepare();
    if (!allowed) call.suspend();
    setJoining(false);
  }, [call, interviewer, sessionId, sessionLanguage, speech, t, voiceAllowed]);

  const { stop: stopCamera } = camera;
  const chooseMode = (next: AnswerMode) => {
    sessionStorage.setItem(modeKey, next);
    setMode(next);
    if (next === 'text') {
      call.suspend();
      stopCamera();
    } else if (view?.status === 'ACTIVE') void joinCall();
  };

  // The microphone and the camera are released when the interview is over or left.
  const inRoom = interviewActive || view?.status === 'READY';
  useEffect(() => {
    if (inRoom) return;
    call.suspend();
    stopCamera();
  }, [call, inRoom, stopCamera]);
  useEffect(() => () => call.suspend(), [call]);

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

  const visibleTabs = useMemo<{ key: SessionTab; label: string }[]>(() => {
    if (!view) return [];
    if (['ACTIVE', 'PAUSED', 'FINISHING', 'COMPLETED'].includes(view.status)) {
      return [
        { key: 'chat', label: t('Phỏng vấn') },
        ...(over ? [{ key: 'report' as const, label: t('Kết quả') }] : []),
      ];
    }
    return [];
  }, [view, over, t]);

  useEffect(() => {
    if (visibleTabs.length > 0 && !visibleTabs.some((t) => t.key === activeTab)) {
      setActiveTab(visibleTabs[0].key);
    }
  }, [visibleTabs, activeTab]);

  const completed = view?.status === 'COMPLETED';

  const loadReport = useCallback(
    async (signal: AbortSignal): Promise<CoreReport | null> => {
      try {
        const response = await fetch(`${base}/report`, { cache: 'no-store', signal });
        const data = await response.json();
        if (signal.aborted || response.status === 202) return null;
        if (!response.ok) throw new Error(t.server(data, 'Không thể tải kết quả.'));
        const next = readableReport(data as CoreReport);
        setReport(next);
        return next;
      } catch (error) {
        if (!signal.aborted)
          setNotice(error instanceof Error ? error.message : t('Không thể tải kết quả.'));
        return null;
      }
    },
    [base],
  );

  // The interview result opens by itself, unless the candidate is already reading something here.
  useEffect(() => {
    if (!completed || report || ending) return;
    const controller = new AbortController();
    void loadReport(controller.signal).then((next) => {
      if (next && !tabChosen.current) setActiveTab('report');
    });
    return () => controller.abort();
  }, [completed, report, ending, loadReport]);

  useEffect(() => {
    // The backend's record of the latest consent decides; it also refuses voice turns without it.
    void fetch('/api/v1/auth/me', { cache: 'no-store' })
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => {
        setVoiceAllowed(Boolean(data?.user?.speech_consent));
        setIsAdmin(data?.user?.role === 'admin');
      })
      .catch(() => setVoiceAllowed(false));
    void fetch('/api/v1/interviews/capabilities', { cache: 'no-store' })
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => setSpeech(parseSpeechCapabilities(data)))
      .catch(() => {})
      .finally(() => setSpeechKnown(true));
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
                ? t('Liên kết tiếp tục phiên đã hết hạn (quá 24 giờ).')
                : code === 'RESUME_LINK_FORBIDDEN' || code === 'RESUME_LINK_INVALID'
                  ? t('Liên kết tiếp tục không hợp lệ hoặc không thuộc tài khoản của bạn.')
                  : t.server(linkData, 'Không thể tiếp tục phiên qua liên kết.');
            setNotice(linkErr);
            const fallbackRes = await fetch(base, { cache: 'no-store' });
            if (!fallbackRes.ok) return;
            current = (await fallbackRes.json()) as CoreSessionView;
          }
        } else {
          const response = await fetch(base, { cache: 'no-store' });
          const data = await response.json();
          if (!response.ok) throw new Error(t.server(data, 'Không thể tải phiên.'));
          current = data as CoreSessionView;
        }
        setView(current);
        setMessages(syncMessagesFromView(current, t));
        if (current.status === 'FINISHING' || current.status === 'COMPLETED')
          setActiveTab('report');
      } catch (error) {
        setNotice(error instanceof Error ? error.message : t('Không thể tải phiên.'));
      }
    };
    void load();
  }, [base]);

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
      throw new Error(t.server(data, 'Không thể xử lý phiên.'));
    }
    delete pendingRequests.current[path];
    return data as CoreSessionView;
  };

  /** Live coding: answers of the backend can overtake each other. */
  const acceptView = (next: CoreSessionView) => {
    setView((current) => (!current || next.revision >= current.revision ? next : current));
    setMessages(syncMessagesFromView(next, t));
  };

  /** A new answer to one question of the finished interview; resolves with an error message or null. */
  const answerAgain = async (questionId: string, answer: string, mode: 'text' | 'voice') => {
    if (!view) return t('Không thể xử lý phiên.');
    try {
      const next = await post('retry', {
        question_id: questionId,
        answer,
        input_mode: mode,
        expected_revision: view.revision,
      });
      setView((current) => (!current || next.revision >= current.revision ? next : current));
      await loadReport(new AbortController().signal);
      return null;
    } catch (error) {
      return error instanceof Error ? error.message : t('Không thể xử lý phiên.');
    }
  };

  const control = async (
    action: 'prepare' | 'start' | 'pause' | 'resume' | 'finish' | 'hint' | 'redo',
  ) => {
    if (!view || busy) return;
    setOperation(action);
    setNotice(null);
    try {
      let next: CoreSessionView;
      if (saveCode.current && (action === 'pause' || action === 'finish'))
        await Promise.race([
          saveCode.current().catch(() => undefined),
          new Promise((resolve) => setTimeout(resolve, 5000)),
        ]);
      try {
        next = await post(action, {
          expected_revision: view.revision,
          ...(action === 'start' && view.scenario_preview
            ? { scenario_digest: view.scenario_preview.scenario_digest }
            : {}),
        });
      } catch (firstError) {
        // Background grading, or talking while coding, may bump the revision at the same moment.
        if (action === 'pause' || action === 'resume' || view.live) {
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
        setMessages(syncMessagesFromView(next, t));
      } else if (next.utterance && next.utterance !== view.utterance) {
        setMessages((current) => [
          ...current,
          {
            id: `agent-${next.revision}`,
            sender: 'agent',
            timestamp: t('Bây giờ'),
            text: next.utterance!,
            citations: next.citations,
          },
        ]);
      }
      if (action === 'pause' || action === 'resume') pauseChannel.current?.postMessage('refresh');
      if (action === 'resume') setResumeLink(null);
    } catch (error) {
      if (action === 'prepare') setPrepareNeedsRetry(true);
      setNotice(error instanceof Error ? error.message : t('Không thể xử lý phiên.'));
      await refreshView().catch(() => {});
    } finally {
      setOperation(null);
    }
  };

  // Grades the interview without holding up the page.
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
          // Revision moved (another request was committed meanwhile); retry promptly without penalty.
          autoFinishAttempts.current = Math.max(0, autoFinishAttempts.current - 1);
          await refreshView().catch(() => {});
        }
      } catch {
        // Silent in background; retry effect handles transient failures quietly.
      } finally {
        gradingInFlight.current = false;
        setBackgroundGrading(false);
      }
    },
    [base, refreshView],
  );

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
      <span>
        {t('Chưa chấm xong vì dịch vụ AI đang quá tải. Câu trả lời của bạn vẫn được lưu.')}
      </span>
      <button
        type="button"
        onClick={retryGrading}
        disabled={backgroundGrading}
        className="ui-btn ui-btn-secondary min-h-8 px-3 text-xs"
      >
        {t('Thử chấm lại')}
      </button>
    </span>
  );

  const sendMessage = async (
    answer: string,
    inputMode: AnswerInputMode = 'text',
    timing?: SpeechTiming | null,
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
              timestamp: t('Bây giờ'),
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
        ...(timing ? { timing } : {}),
      });
      await finishTrace();
      setView(next);
      pendingTurn.current = null;
      if (next.transcript && next.transcript.length > 0) {
        setMessages(syncMessagesFromView(next, t));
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
                  timestamp: t('Bây giờ'),
                  text: next.utterance,
                  citations: next.citations,
                  traceTurnId: turnId,
                },
              ]
            : []),
        ]);
      }
      if (next.blocked) {
        setGuardWarning(
          next.block_message ||
            t(
              'Câu trả lời chứa nội dung không phù hợp với quy tắc phỏng vấn. Vui lòng nhập lại câu trả lời chuyên môn.',
            ),
        );
        return false;
      }
      return true;
    } catch (error) {
      await finishTrace();
      setFailedTurnId(turnId);
      setMessages((current) => current.filter((message) => message.id !== turnId));
      setNotice(error instanceof Error ? error.message : t('Không thể gửi câu trả lời.'));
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
        throw new Error(t.server(data, 'Không thể tạo liên kết tiếp tục.'));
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
      setNotice(error instanceof Error ? error.message : t('Không thể tạo liên kết tiếp tục.'));
    } finally {
      setCreatingLink(false);
    }
  };

  const [clockHidden, setClockHidden] = useState(false);
  const expectRoom = view?.status === 'READY' && !isLive;
  useEffect(() => {
    if (expectRoom) preloadRoom();
  }, [expectRoom]);

  const timeLow = remainingSeconds !== null && remainingSeconds <= 60;

  const timer = (
    <span
      role="timer"
      aria-label={t('Thời gian phỏng vấn còn lại')}
      className={`whitespace-nowrap ${timeLow ? 'font-semibold text-danger' : 'font-semibold text-foreground'}`}
    >
      {t('Còn')}{' '}
      <span className="text-base tabular-nums">
        {remainingSeconds === null
          ? '—:—'
          : `${Math.floor(remainingSeconds / 60)}:${String(remainingSeconds % 60).padStart(2, '0')}`}
      </span>
    </span>
  );

  const pageWidth = interviewActive
    ? isLive
      ? 'max-w-[110rem]'
      : 'max-w-none'
    : view?.status === 'READY'
      ? 'max-w-5xl'
      : 'max-w-4xl';
  const brandClass =
    'inline-flex min-h-10 items-center gap-2 rounded-full pr-2 text-sm font-semibold text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary';
  const brand = (
    <>
      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary-light text-primary">
        <Cpu className="h-4 w-4" aria-hidden="true" />
      </span>
      <span className="hidden sm:inline">Interview Agent</span>
    </>
  );
  const topicNames = new Map(
    view?.scenario_preview?.sections.map((section) => [section.competency_id, section.topic]) ?? [],
  );
  const focusTopics = (view?.scenario_preview?.focused_weak_competencies ?? []).flatMap((id) => {
    const topic = topicNames.get(id);
    return topic ? [shortName(topic)] : [];
  });

  return (
    <LanguageProvider messages={messagesOfRoom}>
      <div lang={t.language} className="app-backdrop min-h-screen text-foreground">
        <ConfirmDialog
          open={confirmingFinish}
          title={t('Kết thúc phỏng vấn sớm?')}
          confirmLabel={t('Kết thúc và chấm điểm')}
          cancelLabel={t('Trả lời tiếp')}
          onCancel={() => setConfirmingFinish(false)}
          onConfirm={() => {
            setConfirmingFinish(false);
            setActiveTab('report');
            void control('finish');
          }}
        >
          {isLive && (
            <p>
              {t(
                'Code và những gì bạn đã nói tới lúc này sẽ được chấm, và bạn không làm tiếp buổi này được nữa.',
              )}
            </p>
          )}
          {view && !isLive && (
            <p>
              {t(
                'Bạn đang ở câu {0}/{1}. Các câu chưa trả lời sẽ không được chấm, và bạn không trả lời tiếp buổi này được nữa.',
                view.progress.asked,
                view.progress.total,
              )}
            </p>
          )}
          <p>{t('Nếu chỉ cần nghỉ, hãy chọn Tạm dừng ở góc trên.')}</p>
        </ConfirmDialog>
        <ConfirmDialog
          open={askingVoiceConsent}
          title={t('Chuyển sang nói chuyện?')}
          confirmLabel={t('Đồng ý và bật micro')}
          cancelLabel={t('Tiếp tục gõ chữ')}
          onCancel={() => setAskingVoiceConsent(false)}
          onConfirm={() => {
            setAskingVoiceConsent(false);
            chooseMode('voice');
          }}
        >
          {askingVoiceConsent && <VoiceConsent speech={speech} />}
        </ConfirmDialog>
        <dialog
          ref={pauseDialog}
          closedby="none"
          aria-labelledby="pause-title"
          aria-describedby="pause-description"
          onCancel={(event) => event.preventDefault()}
          className="m-auto w-[min(92vw,26rem)] rounded-2xl border border-border-strong bg-surface p-6 text-foreground shadow-lift backdrop:bg-background"
        >
          <h2 id="pause-title" className="text-lg font-semibold">
            {t('Đang tạm dừng')}
          </h2>
          <p id="pause-description" className="mt-2 text-sm leading-relaxed text-muted">
            {t(
              'Đồng hồ đã dừng và câu trả lời của bạn đã được lưu. Bạn có thể rời đi rồi mở lại từ trang Lịch sử.',
            )}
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
                  ? t('Đã sao chép liên kết tiếp tục (hiệu lực 24 giờ):')
                  : t('Liên kết tiếp tục phiên (hiệu lực 24 giờ):')}
              </p>
              <input
                type="text"
                readOnly
                value={resumeLink.url}
                aria-label={t('Liên kết tiếp tục phiên 24 giờ')}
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
              {operation === 'resume' ? t('Đang tiếp tục…') : t('Tiếp tục')}
            </button>
            {operation !== 'pause' && (
              <Link href="/interview/resume" className="ui-btn ui-btn-secondary">
                {t('Rời đi, làm tiếp sau')}
              </Link>
            )}
            {view?.status === 'PAUSED' && (
              <button
                type="button"
                disabled={busy || creatingLink}
                onClick={() => void createResumeLink()}
                className="min-h-9 rounded text-[13px] text-muted underline underline-offset-4 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
              >
                {creatingLink
                  ? t('Đang tạo liên kết…')
                  : t('Lấy liên kết để làm tiếp trên máy khác')}
              </button>
            )}
          </div>
        </dialog>
        {completed ? (
          // Over: the page is a result like any other, so the whole app is a click away.
          <SiteHeader active="resume" />
        ) : (
          <header
            data-site-header=""
            hidden={paused}
            inert={paused}
            className={`z-30 ${
              atTable
                ? 'dark room fixed inset-x-0 top-0 text-foreground'
                : 'relative border-b border-border-strong bg-surface sm:sticky sm:top-0'
            }`}
          >
            <div
              className={`mx-auto flex flex-wrap items-center justify-between gap-y-2 px-4 py-3 transition-[max-width] sm:px-6 ${
                atTable ? 'gap-x-2' : 'gap-x-4'
              } ${pageWidth}`}
            >
              {view?.status === 'ACTIVE' ? (
                // Leaving while the clock runs would cost time, so this pauses and offers the way out.
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void control('pause')}
                  className={`${brandClass} ${atTable ? 'room-glass px-1.5 sm:pr-4' : ''}`}
                  aria-label={t('Tạm dừng và rời phòng phỏng vấn')}
                >
                  {brand}
                </button>
              ) : (
                <Link
                  href="/"
                  className={brandClass}
                  aria-label={t('Interview Agent, về trang chủ')}
                >
                  {brand}
                </Link>
              )}
              <div
                className={`ml-auto flex flex-wrap items-center justify-end text-sm text-muted ${
                  atTable ? 'room-glass gap-2 rounded-3xl py-0.5 pl-4 pr-1 sm:gap-3' : 'gap-3'
                }`}
              >
                {view && atTable && (
                  <span className="tabular-nums">
                    {t('Câu {0}/{1}', view.progress.asked, view.progress.total)}
                    {(view.plan_change_count ?? 0) > 0 && (
                      <span className="hidden sm:inline">
                        {' '}
                        {t('· đã điều chỉnh theo câu trả lời')}
                      </span>
                    )}
                  </span>
                )}
                {interviewActive && (!clockHidden || timeLow) && timer}
                {atTable && !timeLow && (
                  <button
                    type="button"
                    aria-pressed={clockHidden}
                    aria-label={t('Ẩn đồng hồ')}
                    title={t('Ẩn đồng hồ')}
                    onClick={() => setClockHidden(!clockHidden)}
                    className="-mx-2 flex h-9 w-9 items-center justify-center rounded-full hover:bg-item-hover hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                  >
                    {clockHidden ? (
                      <EyeOff className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <Eye className="h-4 w-4" aria-hidden="true" />
                    )}
                  </button>
                )}
                {view?.status === 'ACTIVE' && !ending && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void control('pause')}
                    className="ui-btn ui-btn-secondary px-4"
                  >
                    {t('Tạm dừng')}
                  </button>
                )}
                {isAdmin && <ContextStatusBadge status={view?.context_status} />}
                {/* At the table only what the interview needs; the room has its own light. */}
                {!atTable && (
                  <>
                    {sessionLanguage === 'vi' && <LanguageToggle />}
                    <ThemeToggle variant="inline" />
                  </>
                )}
              </div>
            </div>
            {view && atTable && (
              <div aria-hidden="true" className="absolute inset-x-0 top-0 h-1 bg-black/30">
                <div
                  className="h-full bg-primary transition-[width] duration-500"
                  style={{
                    width: `${(100 * (view.progress.asked - 1)) / Math.max(1, view.progress.total)}%`,
                  }}
                />
              </div>
            )}
          </header>
        )}

        <main
          hidden={paused}
          inert={paused}
          className={`mx-auto space-y-4 px-4 sm:px-6 ${pageWidth} ${
            atTable
              ? 'dark room pb-3 pt-3 text-foreground'
              : `pt-5 transition-[max-width] ${interviewActive ? 'pb-5' : 'pb-28'}`
          }`}
        >
          {notice && (
            <p
              role="status"
              className={`relative z-10 flex items-start gap-2.5 rounded-xl border border-border-strong px-4 py-3 text-sm text-foreground [overflow-wrap:anywhere] ${
                atTable ? 'room-glass mt-[3.75rem]' : ''
              }`}
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
              {notice}
            </p>
          )}
          {!view && !notice && (
            <p className="text-sm text-muted">{t('Đang tải phiên phỏng vấn…')}</p>
          )}
          {view && ['PREPARING', 'READY'].includes(view.status) && <FlowSteps current={2} />}
          {view?.status === 'PREPARING' && (
            <PreparingPanel
              failed={prepareNeedsRetry}
              kind={kind}
              busy={busy}
              onRetry={() => {
                autoPrepareAttempts.current = 1;
                setPrepareNeedsRetry(false);
                void control('prepare');
              }}
            />
          )}
          {view?.status === 'READY' && (
            <Lobby
              view={view}
              focusTopics={focusTopics}
              mode={mode}
              onModeChange={chooseMode}
              voiceAvailable={voiceAvailable}
              voiceAllowed={voiceAllowed}
              speech={speech}
              call={call}
              camera={camera}
              joining={joining}
              onJoinCall={() => void joinCall()}
              starting={operation === 'start'}
              busy={busy}
              onStart={() => {
                sessionStorage.setItem(modeKey, mode);
                if (mode === 'voice') call.prepare();
                void control('start');
              }}
            />
          )}
          {view && visibleTabs.length > 0 && (
            <section aria-label={t('Không gian phỏng vấn')} className="space-y-4">
              <div
                role="tablist"
                aria-label={t('Các phần của buổi phỏng vấn')}
                className={`gap-1 rounded-xl border border-border-strong bg-surface p-1 ${
                  visibleTabs.length > 1 ? 'flex' : 'hidden'
                }`}
              >
                {visibleTabs.map((tab, index) => {
                  const icon =
                    tab.key === 'chat' ? (
                      <MessageSquareText className="h-4 w-4" aria-hidden="true" />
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
                      onClick={() => chooseTab(tab.key)}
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
                          chooseTab(nextTab);
                          tabRefs.current[nextTab]?.focus();
                        }
                      }}
                      className={`inline-flex min-h-11 flex-1 items-center justify-center gap-1.5 rounded-lg px-1.5 text-[13px] leading-tight transition-colors sm:gap-2 sm:px-3.5 sm:text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary sm:flex-auto ${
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
                    {interviewActive && view.live ? (
                      <LiveCodeRoom
                        view={view}
                        live={view.live}
                        messages={messages}
                        remainingSeconds={remainingSeconds}
                        paused={paused}
                        call={call}
                        joining={joining}
                        onJoinCall={joinCall}
                        post={post}
                        onView={acceptView}
                        saveCode={saveCode}
                        onLost={() => {
                          const reason = call.snapshot().notice;
                          void control('pause').then(() =>
                            setNotice(
                              t(reason ?? 'Cuộc gọi bị ngắt nên đồng hồ đã dừng. Code vẫn còn đủ.'),
                            ),
                          );
                        }}
                        onEnd={() => setConfirmingFinish(true)}
                      />
                    ) : interviewActive ? (
                      <InterviewRoom
                        messages={messages}
                        onSendMessage={sendMessage}
                        guardWarning={guardWarning}
                        onClearGuardWarning={() => setGuardWarning(null)}
                        isStreaming={operation === 'answer'}
                        disabled={view.status !== 'ACTIVE' || busy}
                        paused={paused}
                        sessionId={sessionId}
                        interviewer={interviewer}
                        language={sessionLanguage}
                        speech={speech}
                        voiceAvailable={voiceAvailable}
                        voiceAllowed={voiceAllowed}
                        mode={mode}
                        onModeChange={(next) =>
                          next === 'voice' && !voiceAllowed
                            ? setAskingVoiceConsent(true)
                            : chooseMode(next)
                        }
                        call={call}
                        camera={camera}
                        joining={joining}
                        onJoinCall={joinCall}
                        onEnd={() => setConfirmingFinish(true)}
                        traces={traces}
                        liveTurnId={liveTurnId}
                        failedTurnId={failedTurnId}
                        practice={
                          view.mode === 'practice'
                            ? {
                                hints: view.hints ?? [],
                                hintsLeft: view.hints_left ?? 0,
                                canRedo: !!view.can_redo,
                                loadingHint: operation === 'hint',
                                disabled: view.status !== 'ACTIVE' || busy,
                                onHint: () => void control('hint'),
                                onRedo: () => void control('redo'),
                              }
                            : null
                        }
                      />
                    ) : (
                      <div className="ui-card space-y-5 p-4 sm:p-6">
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <p className="text-sm font-medium text-foreground">
                            {t('Bạn đã xong phần phỏng vấn.')}
                          </p>
                          <button
                            type="button"
                            onClick={() => setActiveTab('report')}
                            className="ui-btn ui-btn-primary w-full sm:w-auto"
                          >
                            {t('Xem kết quả')}
                          </button>
                        </div>
                        <Conversation messages={messages} traces={traces} />
                      </div>
                    )}
                  </div>
                </>
              )}

              {over && (
                <div
                  id="report-panel"
                  role="tabpanel"
                  aria-labelledby="report-tab"
                  hidden={activeTab !== 'report'}
                  className="space-y-4"
                >
                  {report ? (
                    <>
                      <InterviewReport
                        report={report}
                        sessionId={sessionId}
                        onRegrade={() => {
                          setReport(null);
                          void control('finish');
                        }}
                        answerAgain={{
                          language: sessionLanguage,
                          sessionId,
                          speech,
                          canRecord: voiceAllowed && canSpeak(speech, sessionLanguage),
                          onSubmit: answerAgain,
                        }}
                      />
                      <PlanChanges changes={view?.plan_changes ?? []} />
                    </>
                  ) : (
                    <GradingPanel
                      stalled={gradingStalled ? gradingStalledNotice : null}
                      kind={kind}
                    />
                  )}
                </div>
              )}
            </section>
          )}
        </main>
      </div>
    </LanguageProvider>
  );
}
