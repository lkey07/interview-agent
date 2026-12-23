import { useEffect, useState } from 'react';
import dynamic from 'next/dynamic';
import type { VoiceCall } from '@/lib/voice/call';
import type { Interviewer } from '@/lib/interviewers';
import type { FreeArea } from './RoomScene';
import { STILLS } from './stills';
import { useCallState } from './useCallState';

// The interview goes on in front of the picture when the 3D room cannot be fetched.
const RoomScene = dynamic(() => import('./RoomScene').catch(() => ({ default: () => null })), {
  ssr: false,
});

/** How far down the face is in these pictures. */
const FACE_AT = 0.384;

function timeOfDay(): 'day' | 'dusk' | 'night' {
  const hour = new Date().getHours();
  if (hour >= 6 && hour < 17) return 'day';
  return hour === 17 || hour === 18 ? 'dusk' : 'night';
}

/** The part of the window that the question and the answer leave free, at the top of the page. */
function useFreeArea(element: HTMLElement | null): FreeArea {
  const [free, setFree] = useState<FreeArea>({ top: 0, height: 0 });
  useEffect(() => {
    if (!element) return;
    const measure = () => {
      const { top, height } = element.getBoundingClientRect();
      if (height) setFree({ top: top + window.scrollY, height });
    };
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [element]);
  return free;
}

/**
 * The room behind everything: a picture at first, and the same room in 3D once it is loaded. It
 * stays a picture for people who want less motion and on computers that cannot draw it.
 */
export function RoomView({
  call,
  thinking = false,
  paused,
  interviewer,
  area,
}: {
  call: VoiceCall;
  /** The interviewer is busy with something other than the call. */
  thinking?: boolean;
  paused: boolean;
  interviewer: Interviewer;
  /**
   * The element that nothing else covers; the face of the interviewer belongs there. Left out when
   * the room is not behind the page but fills the box it is in.
   */
  area?: HTMLElement | null;
}) {
  const state = useCallState(call);
  const phase = thinking ? 'thinking' : state.phase;
  const framed = area === undefined;
  const [when] = useState(timeOfDay);
  const [still, setStill] = useState(
    () => window.matchMedia('(prefers-reduced-motion: reduce)').matches,
  );
  const [ready, setReady] = useState(false);
  const free = useFreeArea(area ?? null);
  const up = free.height
    ? Math.max(0, window.innerHeight * FACE_AT - (free.top + free.height * 0.46))
    : 0;
  return (
    <div
      aria-hidden="true"
      data-room={still ? 'still' : ready ? '3d' : 'loading'}
      className={`inset-0 overflow-hidden bg-field ${framed ? 'absolute' : 'fixed'}`}
    >
      {/* A small frame shows less of the room, so that the face is not lost in it. */}
      <div className={`absolute ${framed ? '-left-[32%] -top-1/4 h-[170%] w-[170%]' : 'inset-0'}`}>
        <img
          src={STILLS[interviewer.id][when]}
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
    </div>
  );
}
