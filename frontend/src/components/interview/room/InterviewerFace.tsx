import { useEffect, useRef } from 'react';
import type { CallPhase, VoiceCall } from '@/lib/voice/call';

/**
 * A drawn face, clearly not a person: its mouth follows the voice of the interviewer and the ring
 * around it the voice of the candidate, so that both can see that they are heard.
 */
export function InterviewerFace({
  call,
  phase,
  className = '',
}: {
  call: VoiceCall;
  phase: CallPhase;
  className?: string;
}) {
  const mouth = useRef<SVGRectElement>(null);
  const ring = useRef<SVGCircleElement>(null);
  const moving = phase === 'speaking' || phase === 'listening';

  useEffect(() => {
    if (!moving) return;
    let frame = 0;
    let voice = 0;
    let mic = 0;
    const draw = () => {
      voice += (call.voiceLevel() - voice) * 0.45;
      mic += ((phase === 'listening' ? call.micLevel : 0) - mic) * 0.25;
      const height = 4 + voice * 20;
      mouth.current?.setAttribute('height', height.toFixed(1));
      mouth.current?.setAttribute('rx', Math.min(9, height / 2).toFixed(1));
      mouth.current?.setAttribute('y', (76 - height / 2).toFixed(1));
      ring.current?.setAttribute('r', (49 + mic * 9).toFixed(1));
      frame = requestAnimationFrame(draw);
    };
    draw();
    return () => {
      cancelAnimationFrame(frame);
      mouth.current?.setAttribute('height', '4');
      mouth.current?.setAttribute('rx', '2');
      mouth.current?.setAttribute('y', '74');
      ring.current?.setAttribute('r', '49');
    };
  }, [call, moving, phase]);

  return (
    <svg viewBox="0 0 120 120" aria-hidden="true" data-phase={phase} className={className}>
      <circle
        ref={ring}
        cx="60"
        cy="60"
        r="49"
        className={phase === 'listening' ? 'fill-success-bg stroke-success' : 'fill-primary-light'}
        strokeWidth="2"
      />
      <circle cx="60" cy="60" r="44" className="fill-primary" />
      <g
        className={`face-eyes fill-primary-foreground ${phase === 'thinking' ? 'face-think' : ''}`}
      >
        <rect x="41" y="44" width="9" height="15" rx="4.5" />
        <rect x="70" y="44" width="9" height="15" rx="4.5" />
      </g>
      <rect
        ref={mouth}
        x="49"
        y="74"
        width="22"
        height="4"
        rx="2"
        className="fill-primary-foreground"
      />
    </svg>
  );
}
