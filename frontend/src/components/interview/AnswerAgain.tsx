'use client';

import { useEffect, useRef, useState } from 'react';
import { Mic, Square } from 'lucide-react';
import { useT } from '@/lib/i18n';
import { loudness, openMicrophone, type Microphone } from '@/lib/voice/audio';
import { serverHandles, type SpeechCapabilities } from '@/lib/speech';
import {
  BrowserListener,
  browserRecognition,
  LiveListener,
  RecordingListener,
  type Listener,
} from '@/lib/voice/listeners';
import { TimingMeter, type SpeechTiming } from '@/lib/voice/timing';
import { SpeechDetector } from '@/lib/voice/turn-taking';
import { dimensionsOf } from '@/lib/wording';
import { QuestionDelivery } from './SpeechDelivery';
import type { AnswerRetry, CoreReport } from '@/types/interview';

type Evaluation = CoreReport['question_evaluations'][number];

/** The way of turning speech into text that the interview itself would use, if any. */
function listenerFor(
  speech: SpeechCapabilities,
  language: 'vi' | 'en',
  sessionId: string,
  question: string,
): Listener | null {
  if (speech.live) return new LiveListener({ language, sessionId });
  if (serverHandles(speech.stt, language))
    return new RecordingListener({ language, sessionId, question: () => question });
  return browserRecognition() ? new BrowserListener(language) : null;
}

/** True when an answer can be spoken in this browser. */
export function canSpeak(speech: SpeechCapabilities, language: 'vi' | 'en'): boolean {
  return speech.live || serverHandles(speech.stt, language) || Boolean(browserRecognition());
}

/** Records an answer and turns it into text, while it is spoken. */
function useRecorder(
  speech: SpeechCapabilities,
  language: 'vi' | 'en',
  sessionId: string,
  question: string,
) {
  const [recording, setRecording] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const parts = useRef<{ microphone: Microphone; listener: Listener } | null>(null);
  /** The same answer can be recorded in several goes. */
  const meter = useRef(new TimingMeter());
  useEffect(
    () => () => {
      parts.current?.microphone.close();
      parts.current?.listener.close();
    },
    [],
  );

  const start = async (onText: (text: string) => void) => {
    setProblem(null);
    const listener = listenerFor(speech, language, sessionId, question);
    if (!listener) return setProblem('fail');
    const detector = new SpeechDetector();
    listener.start({ onText, onFail: () => setProblem('fail') });
    try {
      const microphone = await openMicrophone(
        (chunk) => {
          const { speaking } = detector.push(loudness(chunk));
          meter.current.push(speaking, performance.now());
          listener.push(chunk, speaking);
        },
        () => void stop(),
      );
      parts.current = { microphone, listener };
      meter.current.listen(performance.now());
      setRecording(true);
    } catch {
      listener.stop();
      setProblem('microphone');
    }
  };

  const stop = async () => {
    const current = parts.current;
    parts.current = null;
    if (!current) return;
    current.microphone.close();
    setRecording(false);
    await current.listener.finish(true);
    current.listener.close();
  };

  return { recording, problem, start, stop, meter };
}

function Scores({ evaluation, before }: { evaluation: Evaluation; before?: Evaluation }) {
  const t = useT();
  return (
    <p className="flex flex-wrap gap-x-3 gap-y-1 text-[13px] text-muted">
      {dimensionsOf(evaluation.competency_id).map(([key, label]) => {
        const value = evaluation[key];
        const old = before?.[key];
        const change = value !== null && old != null ? value - old : 0;
        return (
          <span key={key}>
            {t(label)} <span className="font-semibold text-foreground">{value ?? '—'}/5</span>
            {change !== 0 && (
              <span className={change > 0 ? 'text-success' : 'text-danger'}>
                {' '}
                ({change > 0 ? '+' : ''}
                {change})
              </span>
            )}
          </span>
        );
      })}
    </p>
  );
}

/** Practice: answer one question again and see its grade beside the first one. */
export function AnswerAgain({
  questionId,
  question,
  first,
  retries,
  maxRetries,
  language,
  sessionId,
  speech,
  canRecord,
  onSubmit,
}: {
  questionId: string;
  question: string;
  first: Evaluation;
  retries: AnswerRetry[];
  maxRetries: number;
  language: 'vi' | 'en';
  sessionId: string;
  speech: SpeechCapabilities;
  /** The candidate allowed speech for this interview and the browser can do it. */
  canRecord: boolean;
  /** Resolves with an error message, or null when the answer was graded. */
  onSubmit: (
    questionId: string,
    answer: string,
    mode: 'text' | 'voice',
    timing: SpeechTiming | null,
  ) => Promise<string | null>;
}) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState('');
  const [spoken, setSpoken] = useState(false);
  /** Typed before it was spoken: the words and the time do not belong together. */
  const [mixed, setMixed] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const recorder = useRecorder(speech, language, sessionId, question);
  const left = maxRetries - retries.length;

  const record = async () => {
    if (recorder.recording) return recorder.stop();
    const before = text.trim();
    if (before && !spoken) setMixed(true);
    setSpoken(true);
    await recorder.start((heard) => setText([before, heard].filter(Boolean).join(' ')));
  };

  const send = async () => {
    await recorder.stop();
    setSending(true);
    setError(null);
    const problem = await onSubmit(
      questionId,
      text.trim(),
      spoken ? 'voice' : 'text',
      spoken && !mixed ? recorder.meter.current.result() : null,
    );
    setSending(false);
    if (problem) return setError(problem);
    setText('');
    setSpoken(false);
    setMixed(false);
    recorder.meter.current.reset();
    setOpen(false);
  };

  return (
    <div className="mt-3 space-y-3 border-t border-border-strong pt-3">
      {retries.map((retry, index) => (
        <div
          key={retry.retry_id}
          className="rounded-xl border border-border-strong p-3 text-[13px]"
        >
          <p className="font-semibold">{t('Lần trả lời lại {0}', index + 1)}</p>
          <p className="mt-1 whitespace-pre-wrap leading-relaxed text-muted [overflow-wrap:anywhere]">
            {retry.answer}
          </p>
          <div className="mt-2">
            <Scores evaluation={retry.evaluation} before={first} />
          </div>
          {retry.evaluation.comment && (
            <p className="mt-1.5 leading-relaxed">{retry.evaluation.comment}</p>
          )}
          {retry.delivery && (
            <div className="mt-2">
              <QuestionDelivery item={retry.delivery} />
            </div>
          )}
        </div>
      ))}

      {left <= 0 ? (
        <p className="text-[13px] text-muted">
          {t('Bạn đã trả lời lại câu này {0} lần.', maxRetries)}
        </p>
      ) : !open ? (
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="ui-btn ui-btn-secondary w-full sm:w-auto"
        >
          {t('Trả lời lại câu này')}
        </button>
      ) : (
        <div className="space-y-2">
          <p className="text-[13px] text-muted">
            {t('Lần này chỉ để luyện: điểm của buổi phỏng vấn giữ nguyên. Còn {0} lượt.', left)}
          </p>
          <textarea
            value={text}
            onChange={(event) => setText(event.target.value)}
            rows={5}
            maxLength={12000}
            aria-label={t('Câu trả lời mới')}
            placeholder={canRecord ? t('Gõ hoặc bấm Ghi âm để nói.') : t('Gõ câu trả lời mới.')}
            className="ui-field block w-full resize-y rounded-xl px-3 py-2.5 text-sm leading-relaxed"
          />
          {recorder.problem && (
            <p className="text-[13px] text-warning">
              {recorder.problem === 'microphone'
                ? t('Không mở được micro. Bạn gõ câu trả lời nhé.')
                : t('Chưa chép được giọng nói. Bạn thử lại hoặc gõ nhé.')}
            </p>
          )}
          {error && <p className="text-[13px] text-danger">{error}</p>}
          <div className="flex flex-wrap gap-2">
            {canRecord && (
              <button
                type="button"
                onClick={() => void record()}
                disabled={sending}
                className="ui-btn ui-btn-secondary"
              >
                {recorder.recording ? (
                  <Square className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <Mic className="h-4 w-4" aria-hidden="true" />
                )}
                {recorder.recording ? t('Dừng ghi âm') : t('Ghi âm')}
              </button>
            )}
            <button
              type="button"
              onClick={() => void send()}
              disabled={sending || !text.trim()}
              className="ui-btn ui-btn-primary"
            >
              {sending ? t('AI đang chấm…') : t('Chấm câu trả lời này')}
            </button>
            <button
              type="button"
              onClick={() => {
                void recorder.stop();
                setOpen(false);
              }}
              disabled={sending}
              className="ui-btn text-muted hover:text-foreground"
            >
              {t('Huỷ')}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
