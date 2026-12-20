import { useT } from '@/lib/i18n';
import { audioNotice, voiceConsentText, type SpeechCapabilities } from '@/lib/speech';

/** Shown next to the button that turns the microphone on. */
export function VoiceConsent({ speech }: { speech: SpeechCapabilities }) {
  const t = useT();
  return (
    <div className="text-[13px] leading-relaxed text-muted">
      <p>{voiceConsentText(speech, t)}</p>
      <details className="mt-1">
        <summary className="w-fit cursor-pointer rounded font-medium text-primary underline-offset-4 hover:underline">
          {t('Xem chi tiết')}
        </summary>
        <p className="mt-1">{audioNotice(speech, t).detail}</p>
      </details>
    </div>
  );
}
