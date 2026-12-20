import { useEffect, useRef, useState } from 'react';
import { useT } from '@/lib/i18n';
import type { VoiceCall } from '@/lib/voice/call';

/** Shows that the microphone works: bars that follow the voice, and words once it was heard. */
export function MicMeter({ call }: { call: VoiceCall }) {
  const t = useT();
  const bars = useRef<HTMLDivElement>(null);
  const [heard, setHeard] = useState(false);

  useEffect(() => {
    let frame = 0;
    let level = 0;
    let loudFrames = 0;
    const draw = () => {
      level += (call.micLevel - level) * 0.3;
      const items = bars.current?.children ?? [];
      for (let index = 0; index < items.length; index += 1)
        (items[index] as HTMLElement).style.opacity = level * items.length > index ? '1' : '0.2';
      loudFrames = level > 0.4 ? loudFrames + 1 : 0;
      if (loudFrames > 12) setHeard(true);
      frame = requestAnimationFrame(draw);
    };
    draw();
    return () => cancelAnimationFrame(frame);
  }, [call]);

  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
      <div ref={bars} aria-hidden="true" className="flex h-7 items-center gap-1">
        {Array.from({ length: 14 }, (_, index) => (
          <span key={index} className="h-full w-1.5 rounded-full bg-success" />
        ))}
      </div>
      <p role="status" className={`text-sm ${heard ? 'font-medium text-success' : 'text-muted'}`}>
        {heard ? t('Micro nghe rõ bạn.') : t('Hãy nói thử một câu.')}
      </p>
    </div>
  );
}
