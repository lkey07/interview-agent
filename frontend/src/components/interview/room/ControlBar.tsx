import type { LucideIcon } from 'lucide-react';
import {
  Camera as CameraIcon,
  CameraOff,
  History,
  Keyboard,
  Mic,
  MicOff,
  PhoneOff,
  Square,
  Volume2,
} from 'lucide-react';
import { useT } from '@/lib/i18n';
import type { CallPhase, CallState, VoiceCall } from '@/lib/voice/call';
import type { AnswerMode } from './AnswerMode';
import type { Camera } from './useCamera';

function Control({
  icon: Icon,
  label,
  onClick,
  disabled = false,
  alert = false,
  className = '',
}: {
  icon: LucideIcon;
  label: string;
  onClick: () => void;
  disabled?: boolean;
  alert?: boolean;
  className?: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className={`group flex min-w-0 flex-1 flex-col items-center gap-1 text-center text-[11px] leading-tight text-muted focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-45 sm:w-20 sm:flex-none sm:text-xs ${className}`}
    >
      <span
        className={`flex h-12 w-12 items-center justify-center rounded-full transition-colors group-focus-visible:ring-2 group-focus-visible:ring-primary group-focus-visible:ring-offset-2 group-focus-visible:ring-offset-surface ${
          alert
            ? 'bg-danger-bg text-danger'
            : 'bg-secondary text-foreground group-hover:bg-secondary-hover'
        }`}
      >
        <Icon className="h-5 w-5" aria-hidden="true" />
      </span>
      {label}
    </button>
  );
}

export function ControlBar({
  call,
  state,
  phase,
  talking,
  voiceAvailable,
  camera,
  disabled,
  onModeChange,
  onReadQuestion,
  onShowHistory,
  onEnd,
}: {
  call: VoiceCall;
  state: CallState;
  phase: CallPhase;
  talking: boolean;
  voiceAvailable: boolean;
  camera: Camera;
  disabled: boolean;
  onModeChange: (mode: AnswerMode) => void;
  /** Reads the question again, or stops reading it. */
  onReadQuestion: () => void;
  onShowHistory: () => void;
  onEnd: () => void;
}) {
  const t = useT();
  return (
    <div
      role="group"
      aria-label={t('Điều khiển cuộc gọi')}
      className="sticky bottom-0 z-10 flex items-start justify-center gap-1 rounded-b-[1.75rem] border-t border-border-strong bg-surface px-2 py-3 sm:gap-2"
    >
      {talking ? (
        <>
          <Control
            icon={state.muted ? MicOff : Mic}
            label={state.muted ? t('Bật micro') : t('Tắt micro')}
            disabled={!state.inCall}
            onClick={() => call.setMuted(!state.muted)}
            alert={state.muted}
          />
          <Control
            icon={camera.stream ? CameraIcon : CameraOff}
            label={camera.stream ? t('Tắt camera') : t('Bật camera')}
            onClick={camera.toggle}
          />
        </>
      ) : (
        voiceAvailable && (
          <Control
            icon={Mic}
            label={t('Nói chuyện')}
            disabled={disabled}
            onClick={() => onModeChange('voice')}
          />
        )
      )}
      <Control
        icon={phase === 'speaking' ? Square : Volume2}
        label={phase === 'speaking' ? t('Dừng đọc') : t('Nghe câu hỏi')}
        disabled={phase === 'thinking' || (talking && !state.inCall)}
        onClick={onReadQuestion}
      />
      {talking && (
        <Control
          icon={Keyboard}
          label={t('Gõ chữ')}
          disabled={phase === 'thinking'}
          onClick={() => onModeChange('text')}
        />
      )}
      <Control icon={History} label={t('Đã hỏi')} onClick={onShowHistory} className="lg:hidden" />
      <Control
        icon={PhoneOff}
        label={t('Kết thúc sớm')}
        disabled={disabled}
        onClick={onEnd}
        alert
      />
    </div>
  );
}
