import { useEffect, useState, type RefObject } from 'react';
import dynamic from 'next/dynamic';
import type { CallPhase, VoiceCall } from '@/lib/voice/call';
import type { Interviewer } from '@/lib/interviewers';
import type { FreeArea } from './RoomScene';
import linhDay from './scene/stills/linh-day.webp';
import linhDusk from './scene/stills/linh-dusk.webp';
import linhNight from './scene/stills/linh-night.webp';
import minhDay from './scene/stills/minh-day.webp';
import minhDusk from './scene/stills/minh-dusk.webp';
import minhNight from './scene/stills/minh-night.webp';

const load = () => import('./RoomScene');
// The interview goes on in front of the picture when the 3D room cannot be fetched.
const RoomScene = dynamic(() => load().catch(() => ({ default: () => null })), { ssr: false });
/** Fetches the 3D room while the candidate is still outside of it. */
export const preloadRoom = () => void load().catch(() => {});

const STILLS = {
  linh: { day: linhDay, dusk: linhDusk, night: linhNight },
  minh: { day: minhDay, dusk: minhDusk, night: minhNight },
};
/** How far down the face is in these pictures. */
const FACE_AT = 0.384;

function timeOfDay(): 'day' | 'dusk' | 'night' {
  const hour = new Date().getHours();
  if (hour >= 6 && hour < 17) return 'day';
  return hour === 17 || hour === 18 ? 'dusk' : 'night';
}

/** The part of the window that the question and the answer leave free, at the top of the page. */
function useFreeArea(area: RefObject<HTMLElement | null>): FreeArea {
  const [free, setFree] = useState<FreeArea>({ top: 0, height: 0 });
  useEffect(() => {
    const element = area.current;
    if (!element) return;
    const measure = () => {
      const { top, height } = element.getBoundingClientRect();
      if (height) setFree({ top: top + window.scrollY, height });
    };
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [area]);
  return free;
}

/**
 * The room behind everything: a picture at first, and the same room in 3D once it is loaded. It
 * stays a picture for people who want less motion and on computers that cannot draw it.
 */
export function RoomView({
  call,
  phase,
  paused,
  interviewer,
  area,
}: {
  call: VoiceCall;
  phase: CallPhase;
  paused: boolean;
  interviewer: Interviewer;
  /** The element that nothing else covers; the face of the interviewer belongs there. */
  area: RefObject<HTMLElement | null>;
}) {
  const [when] = useState(timeOfDay);
  const [still, setStill] = useState(
    () => window.matchMedia('(prefers-reduced-motion: reduce)').matches,
  );
  const [ready, setReady] = useState(false);
  const free = useFreeArea(area);
  const up = free.height
    ? Math.max(0, window.innerHeight * FACE_AT - (free.top + free.height * 0.46))
    : 0;
  return (
    <div
      aria-hidden="true"
      data-room={still ? 'still' : ready ? '3d' : 'loading'}
      className="fixed inset-0 overflow-hidden bg-[#2b2420]"
    >
      <img
        src={STILLS[interviewer.id][when].src}
        alt=""
        className="absolute inset-x-0 w-full max-w-none object-cover"
        style={{ top: -up, height: `calc(100% + ${up}px)` }}
      />
      {!still && (
        <div
          className={`absolute inset-0 transition-opacity duration-700 ${ready ? '' : 'opacity-0'}`}
        >
          <RoomScene
            call={call}
            phase={phase}
            paused={paused}
            who={interviewer.id}
            when={when}
            free={free}
            onReady={() => setReady(true)}
            onGiveUp={() => setStill(true)}
          />
        </div>
      )}
    </div>
  );
}
