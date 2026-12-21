'use client';

import { useEffect, useRef, useState, type ComponentProps } from 'react';
import { AlertCircle, X } from 'lucide-react';
import { TraceDisclosure } from '@/components/interview/TraceDisclosure';
import { useT, type Message } from '@/lib/i18n';
import { BROWSER_SPEECH, type SpeechCapabilities } from '@/lib/speech';
import type { CallPhase, VoiceCall } from '@/lib/voice/call';
import type { SpeechTiming } from '@/lib/voice/timing';
import type { AnswerInputMode, ChatMessage, TraceStep } from '@/types/interview';
import type { AnswerMode } from './AnswerMode';
import { AnswerPanel } from './AnswerPanel';
import { CameraView } from './CameraView';
import { ControlBar } from './ControlBar';
import { Conversation } from './Conversation';
import { InterviewerFace } from './InterviewerFace';
import { PracticeHelp } from './PracticeHelp';
import { Question } from './Question';
import type { Camera } from './useCamera';
import { useCallState } from './useCallState';

const PHASE_LABELS: Record<CallPhase, Message> = {
  off: 'Chờ câu trả lời của bạn',
  speaking: 'Đang hỏi',
  listening: 'Đang nghe bạn',
  editing: 'Chờ bạn xem lại và gửi',
  thinking: 'Đang suy nghĩ',
};

/**
 * The interview as a call: one question at a time, the interviewer and the candidate, and a bar of
 * controls. Candidates who type use the same room without the microphone.
 */
export function InterviewRoom({
  messages,
  onSendMessage,
  guardWarning,
  onClearGuardWarning,
  isStreaming,
  disabled,
  paused,
  sessionId,
  language,
  speech,
  voiceAvailable,
  voiceAllowed,
  mode,
  onModeChange,
  call,
  camera,
  joining,
  onJoinCall,
  onEnd,
  traces,
  liveTurnId,
  failedTurnId,
  practice,
}: {
  messages: ChatMessage[];
  /** inputMode is 'voice' when any part of the answer was spoken; timing says how it was spoken. */
  onSendMessage: (
    text: string,
    inputMode: AnswerInputMode,
    timing?: SpeechTiming | null,
  ) => Promise<boolean>;
  guardWarning: string | null;
  onClearGuardWarning: () => void;
  isStreaming: boolean;
  disabled: boolean;
  paused: boolean;
  sessionId: string;
  language: 'vi' | 'en';
  /** Where speech runs (backend capabilities). */
  speech: SpeechCapabilities;
  voiceAvailable: boolean;
  voiceAllowed: boolean;
  mode: AnswerMode;
  onModeChange: (mode: AnswerMode) => void;
  call: VoiceCall;
  camera: Camera;
  joining: boolean;
  onJoinCall: () => void;
  onEnd: () => void;
  /** Folded trace steps by turn id. */
  traces: Record<string, TraceStep[]>;
  /** Turn whose POST is pending; its trace replaces the wait line. */
  liveTurnId: string | null;
  /** Last turn that failed, so its trace stays reachable next to the error. */
  failedTurnId: string | null;
  /** Hints and taking back an answer; null in the real mode. */
  practice: ComponentProps<typeof PracticeHelp> | null;
}) {
  const t = useT();
  const state = useCallState(call);
  const talking = mode === 'voice';
  const questionIndex = messages.map((message) => message.sender).lastIndexOf('agent');
  const question = questionIndex < 0 ? null : messages[questionIndex];
  const past = messages.slice(0, Math.max(0, questionIndex));
  const sentAnswer = messages[questionIndex + 1]?.text;

  // The answer in progress, typed or spoken. It survives a reload or a closed tab's "reopen".
  const [input, setInput] = useState('');
  const [draftRead, setDraftRead] = useState(false);
  const draftKey = `interview-draft-${sessionId}`;
  useEffect(() => {
    setInput(sessionStorage.getItem(draftKey) ?? '');
    setDraftRead(true);
  }, [draftKey]);
  useEffect(() => {
    if (!draftRead) return;
    if (input) sessionStorage.setItem(draftKey, input);
    else sessionStorage.removeItem(draftKey);
  }, [draftRead, draftKey, input]);

  const spoken = useRef(false);
  useEffect(() => {
    if (state.phase !== 'listening' && state.phase !== 'editing') return;
    setInput(state.text);
    if (state.text) spoken.current = true;
  }, [state.phase, state.text]);

  const send = async (text: string) => {
    const answer = text.trim();
    if (!answer) return;
    if (isStreaming || disabled) {
      if (state.inCall) call.edit(answer);
      return;
    }
    onClearGuardWarning();
    const timing = spoken.current ? call.timing() : null;
    if (state.inCall) call.think();
    else call.suspend(); // Stops a question that is being read to someone who types.
    setInput('');
    if (await onSendMessage(answer, spoken.current ? 'voice' : 'text', timing)) {
      spoken.current = false;
      return;
    }
    setInput(answer);
    if (call.snapshot().phase === 'thinking') call.edit(answer);
  };
  useEffect(() => {
    call.onAnswer = (text) => void send(text);
  });

  // The call follows the interview: a new question is read aloud, a break frees the microphone.
  useEffect(() => {
    if (paused || !talking) call.suspend();
  }, [call, paused, talking]);
  const wasPaused = useRef(paused);
  useEffect(() => {
    if (wasPaused.current && !paused && talking) onJoinCall();
    wasPaused.current = paused;
  }, [paused, talking, onJoinCall]);
  const asked = useRef<string | null>(null);
  useEffect(() => {
    if (!draftRead || !state.inCall || paused || isStreaming || !question) return;
    if (asked.current !== question.id) {
      asked.current = question.id;
      void call.ask(question.text, input);
    } else if (state.phase === 'off') call.listen(input);
  }, [call, draftRead, input, isStreaming, paused, question, state.inCall, state.phase]);

  // Every question starts at the top of the room, however far down the last answer was.
  const questionId = question?.id;
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'instant' });
  }, [questionId]);

  const historyDialog = useRef<HTMLDialogElement>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  useEffect(() => {
    if (historyOpen) historyDialog.current?.showModal();
    else historyDialog.current?.close();
  }, [historyOpen]);

  const phase: CallPhase = isStreaming ? 'thinking' : state.phase;
  const history = past.length ? (
    <Conversation messages={past} traces={traces} />
  ) : (
    <p className="text-sm leading-relaxed text-muted">
      {t('Các câu đã hỏi và câu trả lời của bạn sẽ nằm ở đây.')}
    </p>
  );

  const readQuestion = () => {
    if (!question) return;
    if (talking) {
      if (phase === 'speaking') call.listen();
      else void call.ask(question.text, input.trim());
    } else if (phase === 'speaking') call.suspend();
    else
      void call.read(question.text, {
        language,
        sessionId,
        // Without the speech consent only the voices of the browser may read.
        speech: voiceAllowed ? speech : BROWSER_SPEECH,
      });
  };

  return (
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <div className="ui-card rise-in flex flex-col lg:min-h-[calc(100dvh-8.5rem)]">
        <div className="flex items-center gap-4 border-b border-border-strong px-4 py-4 sm:px-6">
          <InterviewerFace
            call={call}
            phase={phase}
            className={`shrink-0 ${talking ? 'h-20 w-20 sm:h-28 sm:w-28' : 'h-14 w-14'}`}
          />
          <div className="min-w-0 flex-1">
            <p className="flex flex-wrap items-center gap-2 text-sm font-semibold">
              {t('Người phỏng vấn AI')}
              {practice && (
                <span className="rounded-md bg-secondary px-1.5 py-0.5 text-[11px] font-medium text-muted">
                  {t('Luyện tập')}
                </span>
              )}
            </p>
            <p role="status" className="text-sm text-muted">
              {phase === 'listening' && state.muted ? t('Micro đang tắt') : t(PHASE_LABELS[phase])}
            </p>
          </div>
          {talking && camera.stream && (
            <CameraView
              stream={camera.stream}
              className="h-20 w-[6.5rem] shrink-0 rounded-xl sm:h-28 sm:w-36"
            />
          )}
        </div>

        <div className="flex-1 space-y-3 px-4 py-5 sm:px-6 sm:py-6">
          {question && (
            <div aria-live="polite" className="max-w-[62ch]">
              <Question key={question.id} message={question} />
            </div>
          )}
          {question?.traceTurnId && traces[question.traceTurnId] && (
            <TraceDisclosure steps={traces[question.traceTurnId]} />
          )}
          {practice && question && !isStreaming && <PracticeHelp {...practice} />}
        </div>

        {guardWarning && (
          <div
            role="alert"
            className="mx-4 mb-3 flex items-start gap-2.5 rounded-xl border border-danger bg-danger-bg px-3.5 py-2.5 text-sm text-danger sm:mx-6"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{guardWarning}</span>
          </div>
        )}

        <section
          aria-label={t('Phần trả lời của bạn')}
          className="space-y-3 border-t border-border-strong px-4 py-4 sm:px-6"
        >
          {!isStreaming && failedTurnId && traces[failedTurnId] && (
            <TraceDisclosure steps={traces[failedTurnId]} failed />
          )}
          {(state.notice || (talking && camera.problem)) && (
            <p role="alert" className="text-sm leading-relaxed text-warning">
              {t((state.notice ?? camera.problem)!)}
            </p>
          )}
          <AnswerPanel
            call={call}
            state={state}
            phase={phase}
            talking={talking}
            input={input}
            onInputChange={(text) => {
              setInput(text);
              if (!text.trim()) spoken.current = false;
              if (guardWarning) onClearGuardWarning();
            }}
            onSend={() => void send(input)}
            sentAnswer={sentAnswer}
            liveSteps={isStreaming ? (liveTurnId && traces[liveTurnId]) || [] : null}
            disabled={disabled}
            joining={joining}
            onJoinCall={onJoinCall}
          />
        </section>

        <ControlBar
          call={call}
          state={state}
          phase={phase}
          talking={talking}
          voiceAvailable={voiceAvailable}
          camera={camera}
          disabled={disabled || joining}
          onModeChange={onModeChange}
          onReadQuestion={readQuestion}
          onShowHistory={() => setHistoryOpen(true)}
          onEnd={onEnd}
        />
      </div>

      <aside
        aria-label={t('Đã hỏi')}
        tabIndex={0}
        className="ui-card hidden max-h-[calc(100dvh-8.5rem)] overflow-y-auto p-5 lg:sticky lg:top-24 lg:block"
      >
        <h2 className="mb-3 text-sm font-semibold">{t('Đã hỏi')}</h2>
        {history}
      </aside>
      <dialog
        ref={historyDialog}
        aria-label={t('Đã hỏi')}
        onClose={() => setHistoryOpen(false)}
        onClick={(event) => {
          if (event.target === event.currentTarget) setHistoryOpen(false);
        }}
        className="mx-0 mb-0 mt-auto max-h-[85dvh] w-full max-w-none rounded-t-[1.75rem] border border-border-strong bg-surface p-0 text-foreground backdrop:bg-black/40"
      >
        {historyOpen && (
          <div className="p-5">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-base font-semibold">{t('Đã hỏi')}</h2>
              <button
                type="button"
                aria-label={t('Đóng')}
                onClick={() => setHistoryOpen(false)}
                className="flex h-10 w-10 items-center justify-center rounded-full hover:bg-item-hover"
              >
                <X className="h-5 w-5" aria-hidden="true" />
              </button>
            </div>
            {history}
          </div>
        )}
      </dialog>
    </div>
  );
}
