import { useEffect, useRef } from 'react';
import { Check, Mic, Send } from 'lucide-react';
import { LiveTrace } from '@/components/interview/TraceDisclosure';
import { useT } from '@/lib/i18n';
import type { CallPhase, CallState, VoiceCall } from '@/lib/voice/call';
import { patience } from '@/lib/voice/turn-taking';
import type { TraceStep } from '@/types/interview';

/** The candidate's side of the room: live words, a text box, or the way back into the call. */
export function AnswerPanel({
  call,
  state,
  phase,
  talking,
  input,
  onInputChange,
  onSend,
  sentAnswer,
  liveSteps,
  disabled,
  joining,
  onJoinCall,
}: {
  call: VoiceCall;
  state: CallState;
  phase: CallPhase;
  talking: boolean;
  input: string;
  onInputChange: (text: string) => void;
  onSend: () => void;
  /** The answer the agent is working on. */
  sentAnswer?: string;
  /** Steps of the agent so far; null when it is not working. */
  liveSteps: TraceStep[] | null;
  disabled: boolean;
  joining: boolean;
  onJoinCall: () => void;
}) {
  const t = useT();
  const answerBox = useRef<HTMLTextAreaElement>(null);
  // With a keyboard at hand, the answer can be typed right away. On a phone this would open the
  // on-screen keyboard over the question.
  const canType = !disabled && (!talking || phase === 'editing');
  useEffect(() => {
    if (canType && matchMedia('(pointer: fine)').matches)
      answerBox.current?.focus({ preventScroll: true });
  }, [canType]);

  // A long answer scrolls inside its own part, so that the buttons below stay in sight.
  const caption = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (caption.current) caption.current.scrollTop = caption.current.scrollHeight;
  }, [state.text]);

  if (phase === 'thinking') {
    const answer = sentAnswer ?? state.text;
    return (
      <div className="space-y-3">
        {answer && (
          <p className="line-clamp-4 text-base leading-relaxed text-muted [overflow-wrap:anywhere]">
            {answer}
          </p>
        )}
        {liveSteps && (
          <ul>
            <LiveTrace steps={liveSteps} />
          </ul>
        )}
      </div>
    );
  }

  if (!talking || phase === 'editing')
    return (
      <div className="space-y-3">
        <textarea
          ref={answerBox}
          value={input}
          onChange={(event) => onInputChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey) {
              event.preventDefault();
              onSend();
            }
          }}
          rows={3}
          readOnly={disabled}
          aria-label={t('Câu trả lời')}
          placeholder={t('Nhập câu trả lời của bạn…')}
          className="ui-field block max-h-[40dvh] min-h-[5rem] resize-none bg-background [field-sizing:content] text-base leading-relaxed focus:bg-surface"
        />
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-end">
          <span className="text-xs text-muted sm:mr-auto">
            {t('Enter để gửi · Shift + Enter để xuống dòng')}
          </span>
          {talking && (
            <button
              type="button"
              onClick={() => call.listen(input.trim())}
              className="ui-btn ui-btn-secondary"
            >
              <Mic className="h-4 w-4" aria-hidden="true" />
              {t('Nói tiếp')}
            </button>
          )}
          <button
            type="button"
            disabled={!input.trim() || disabled}
            onClick={onSend}
            className="ui-btn ui-btn-primary px-6"
          >
            {t('Gửi câu trả lời')}
            <Send className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      </div>
    );

  if (phase === 'off')
    return (
      <div className="flex flex-col items-start gap-3">
        <p className="text-sm leading-relaxed text-muted">
          {t('Bạn chưa ở trong cuộc gọi. Đồng hồ vẫn đang chạy.')}
        </p>
        <button
          type="button"
          disabled={joining}
          onClick={onJoinCall}
          className="ui-btn ui-btn-primary px-6"
        >
          <Mic className="h-4 w-4" aria-hidden="true" />
          {joining ? t('Đang mở micro…') : t('Vào lại cuộc gọi')}
        </button>
      </div>
    );

  if (phase === 'speaking')
    return (
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" onClick={() => call.listen()} className="ui-btn ui-btn-secondary">
          {t('Trả lời luôn')}
        </button>
        {state.interruptible && (
          <p className="text-sm text-muted">{t('Bạn có thể nói chen vào bất cứ lúc nào.')}</p>
        )}
      </div>
    );

  return (
    <div className="space-y-3">
      <p
        ref={caption}
        data-testid="caption"
        tabIndex={0}
        className={`max-h-[26dvh] min-h-20 overflow-y-auto whitespace-pre-wrap text-lg leading-relaxed [overflow-wrap:anywhere] ${
          state.text ? 'text-foreground' : 'text-muted'
        }`}
      >
        {state.text ||
          (state.muted
            ? t('Bật lại micro khi bạn muốn trả lời.')
            : t('Cứ từ từ suy nghĩ rồi nói. Lời bạn nói sẽ hiện ở đây.'))}
      </p>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <button
          type="button"
          disabled={!state.text}
          onClick={() => void call.finishAnswer()}
          className="ui-btn ui-btn-primary px-6"
        >
          <Check className="h-4 w-4" aria-hidden="true" />
          {t('Xong')}
          {state.sendsIn !== null && (
            <span
              aria-hidden="true"
              className="absolute inset-0 origin-left bg-primary-foreground opacity-20"
              style={{
                transform: `scaleX(${Math.min(1, state.sendsIn / patience(state.text))})`,
              }}
            />
          )}
        </button>
        {state.sendsIn !== null ? (
          <p data-testid="countdown" className="text-sm font-medium">
            {t(
              'Tự gửi sau {0} giây, nói tiếp nếu chưa xong',
              Math.max(1, Math.ceil(state.sendsIn / 1000)),
            )}
          </p>
        ) : (
          <label className="flex min-h-11 cursor-pointer items-center gap-2 text-sm text-muted">
            <input
              type="checkbox"
              checked={state.autoSend}
              onChange={(event) => call.setAutoSend(event.target.checked)}
              className="h-4 w-4 accent-primary"
            />
            {t('Tự gửi khi tôi ngừng nói')}
          </label>
        )}
      </div>
    </div>
  );
}
