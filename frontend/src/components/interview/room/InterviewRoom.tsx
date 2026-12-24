'use client';

import { useEffect, useRef, useState, type ComponentProps } from 'react';
import { AlertCircle, Captions, CaptionsOff, X } from 'lucide-react';
import { TraceDisclosure } from '@/components/interview/TraceDisclosure';
import { useT, type Message } from '@/lib/i18n';
import type { Interviewer } from '@/lib/interviewers';
import { BROWSER_SPEECH, type SpeechCapabilities } from '@/lib/speech';
import type { CallPhase, VoiceCall } from '@/lib/voice/call';
import type { SpeechTiming } from '@/lib/voice/timing';
import type { AnswerInputMode, ChatMessage, DesignView, TraceStep } from '@/types/interview';
import type { AnswerMode } from './AnswerMode';
import { AnswerPanel } from './AnswerPanel';
import { CameraView } from './CameraView';
import { ControlBar } from './ControlBar';
import { Conversation } from './Conversation';
import { DesignBoard } from './DesignBoard';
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

/** A light that says whose turn it is, and shows the candidate that they are heard. */
function PhaseDot({ call, phase }: { call: VoiceCall; phase: CallPhase }) {
  const ring = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (phase !== 'listening') return;
    const element = ring.current;
    let frame = 0;
    let level = 0;
    const draw = () => {
      level += (call.micLevel - level) * 0.25;
      if (element) element.style.transform = `scale(${(1 + level * 1.6).toFixed(2)})`;
      frame = requestAnimationFrame(draw);
    };
    draw();
    return () => {
      cancelAnimationFrame(frame);
      if (element) element.style.transform = '';
    };
  }, [call, phase]);
  const color =
    phase === 'listening' ? 'bg-success' : phase === 'speaking' ? 'bg-primary' : 'bg-muted';
  return (
    <span aria-hidden="true" className="relative h-2 w-2 shrink-0">
      <span ref={ring} className={`absolute inset-0 rounded-full opacity-40 ${color}`} />
      <span className={`absolute inset-0 rounded-full ${color}`} />
    </span>
  );
}

/**
 * The interview in a room: the interviewer sits across the table, with one question at a time, the
 * answer and a bar of controls in front. Candidates who type use the same room without the
 * microphone.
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
  interviewer,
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
  areaRef,
  traces,
  liveTurnId,
  failedTurnId,
  practice,
  design,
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
  interviewer: Interviewer;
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
  /** Gets the element in which the face of the interviewer is seen. */
  areaRef: (element: HTMLElement | null) => void;
  /** Folded trace steps by turn id. */
  traces: Record<string, TraceStep[]>;
  /** Turn whose POST is pending; its trace replaces the wait line. */
  liveTurnId: string | null;
  /** Last turn that failed, so its trace stays reachable next to the error. */
  failedTurnId: string | null;
  /** Hints and taking back an answer; null in the real mode. */
  practice: ComponentProps<typeof PracticeHelp> | null;
  /** The problem and the sketch of a system design interview. */
  design: DesignView | null;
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

  const [hideText, setHideText] = useState(false);
  const historyDialog = useRef<HTMLDialogElement>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  useEffect(() => {
    if (historyOpen) historyDialog.current?.showModal();
    else historyDialog.current?.close();
  }, [historyOpen]);

  const phase: CallPhase = isStreaming ? 'thinking' : state.phase;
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
        voice: interviewer.voice,
      });
  };

  // Listening without the text is closer to a real interview. Code and what was not read aloud stay.
  const hidden =
    hideText && talking && !state.notice && !question?.citations?.some((citation) => citation.code);

  return (
    <div className="flex min-h-[calc(100dvh-2.5rem)] flex-col gap-3">
      {/* The header of the page lies over the top of the room. */}
      <div className="relative flex min-h-[36dvh] flex-1 sm:min-h-[31dvh] flex-col pt-[3.75rem]">
        <div className="relative flex items-start justify-between gap-3 sm:absolute sm:inset-x-0">
          <div className="room-glass rounded-2xl px-4 py-2.5">
            <p className="flex flex-wrap items-center gap-x-2 text-sm font-semibold">
              {t('{0}, người phỏng vấn AI', interviewer.name)}
              {practice && (
                <span className="rounded-md bg-secondary px-1.5 py-0.5 text-[11px] font-medium text-muted">
                  {t('Luyện tập')}
                </span>
              )}
            </p>
            <p role="status" className="flex items-center gap-2 text-sm text-muted">
              <PhaseDot call={call} phase={phase} />
              {phase === 'listening' && state.muted ? t('Micro đang tắt') : t(PHASE_LABELS[phase])}
            </p>
          </div>
          {talking && camera.stream && (
            <CameraView
              stream={camera.stream}
              className="h-20 w-[6.5rem] shrink-0 rounded-2xl shadow-lift ring-1 ring-white/20 sm:h-36 sm:w-48"
            />
          )}
        </div>
        <div ref={areaRef} className="flex-1" />
      </div>

      <div
        className={
          design
            ? 'mx-auto grid w-full max-w-6xl items-start gap-3 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]'
            : 'mx-auto w-full max-w-3xl'
        }
      >
        <div className="room-glass relative rounded-3xl">
          <div className="space-y-3 px-4 py-4 sm:px-6">
            {question && (
              <div className="flex items-start justify-between gap-3">
                {hidden ? (
                  <p className="py-1 text-base text-muted">
                    {t('Bạn đang chỉ nghe, câu hỏi không hiện chữ.')}
                  </p>
                ) : (
                  <div aria-live="polite" className="min-w-0">
                    <Question key={question.id} message={question} />
                  </div>
                )}
                {talking && (
                  <button
                    type="button"
                    aria-pressed={hideText}
                    aria-label={t('Chỉ nghe, ẩn chữ của câu hỏi')}
                    title={t('Chỉ nghe, ẩn chữ của câu hỏi')}
                    onClick={() => setHideText(!hideText)}
                    className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full text-muted transition-colors hover:bg-item-hover hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                  >
                    {hideText ? (
                      <CaptionsOff className="h-5 w-5" aria-hidden="true" />
                    ) : (
                      <Captions className="h-5 w-5" aria-hidden="true" />
                    )}
                  </button>
                )}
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
            className="space-y-3 border-t border-white/10 px-4 py-4 sm:px-6"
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
        </div>
        {design && <DesignBoard design={design} />}
      </div>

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

      <dialog
        ref={historyDialog}
        aria-label={t('Đã hỏi')}
        onClose={() => setHistoryOpen(false)}
        onClick={(event) => {
          if (event.target === event.currentTarget) setHistoryOpen(false);
        }}
        className="mx-0 mb-0 mt-auto max-h-[85dvh] w-full max-w-none rounded-t-[1.75rem] border border-border-strong bg-surface p-0 text-foreground backdrop:bg-black/40 sm:my-0 sm:ml-auto sm:h-dvh sm:max-h-none sm:w-[26rem] sm:rounded-l-[1.75rem] sm:rounded-tr-none"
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
            {past.length ? (
              <Conversation messages={past} traces={traces} />
            ) : (
              <p className="text-sm leading-relaxed text-muted">
                {t('Các câu đã hỏi và câu trả lời của bạn sẽ nằm ở đây.')}
              </p>
            )}
          </div>
        )}
      </dialog>
    </div>
  );
}
