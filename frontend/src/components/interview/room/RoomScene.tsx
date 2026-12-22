'use client';

import { useEffect, useRef } from 'react';
import type { CallPhase, VoiceCall } from '@/lib/voice/call';
import { wordCount } from '@/lib/voice/turn-taking';
import { Lips } from './scene/lips';
import type { Mood, Person } from './scene/person';
import type { TimeOfDay } from './scene/props';
import { Stage, type InterviewerId } from './scene/stage';

export interface FreeArea {
  top: number;
  height: number;
}

const MOODS: Record<CallPhase, Mood> = {
  off: 'listening',
  speaking: 'speaking',
  listening: 'listening',
  editing: 'listening',
  thinking: 'thinking',
};
/** Words after which someone who listens nods, once the speaker takes a breath. */
const NOD_AFTER_WORDS = 7;
const BREATH_S = 0.5;

/** What the interviewer does while the candidate talks, from what the call knows anyway. */
class Attention {
  private phase: CallPhase = 'off';
  private words = 0;
  private quiet = 0;
  private nods = 0;

  constructor(
    private call: VoiceCall,
    private person: Person,
  ) {}

  update(phase: CallPhase, seconds: number) {
    const { call, person } = this;
    if (phase !== this.phase) {
      if (phase === 'thinking') {
        person.nod();
        person.write(2);
      }
      this.phase = phase;
      this.words = 0;
    }
    person.mood = MOODS[phase];
    person.loudness = call.voiceLevel();
    if (phase !== 'listening') return;
    this.quiet = call.micLevel > 0.3 ? 0 : this.quiet + seconds;
    const words = wordCount(call.snapshot().text);
    if (words < this.words) this.words = words; // Another answer.
    if (words - this.words < NOD_AFTER_WORDS || this.quiet < BREATH_S) return;
    this.words = words;
    this.nods += 1;
    if (this.nods % 3) person.nod();
    else person.write();
  }
}

/** The room in 3D. Loaded on its own, because three.js is larger than the rest of the page. */
export default function RoomScene({
  call,
  phase,
  paused,
  who,
  when,
  free,
  onReady,
  onGiveUp,
}: {
  call: VoiceCall;
  phase: CallPhase;
  paused: boolean;
  who: InterviewerId;
  when: TimeOfDay;
  free: FreeArea;
  onReady: () => void;
  onGiveUp: () => void;
}) {
  const holder = useRef<HTMLDivElement>(null);
  const stage = useRef<Stage | null>(null);
  const latest = useRef({ phase, paused, free, onReady, onGiveUp });
  useEffect(() => {
    latest.current = { phase, paused, free, onReady, onGiveUp };
  });

  useEffect(() => {
    const box = holder.current!;
    const canvas = document.createElement('canvas');
    canvas.className = 'block h-full w-full';
    let current: Stage;
    try {
      current = new Stage(canvas, who, when);
    } catch {
      latest.current.onGiveUp(); // No WebGL.
      return;
    }
    box.append(canvas);
    const lips = new Lips((name, amount) => current.person.sound(name, amount));
    const attention = new Attention(call, current.person);
    current.onGiveUp = () => latest.current.onGiveUp();
    current.onFrame = (seconds) => {
      const { voiceOutput } = call;
      // Without the lips the mouth still follows the loudness.
      if (voiceOutput) lips.follow(voiceOutput).catch(() => {});
      lips.update(seconds);
      attention.update(latest.current.phase, seconds);
    };
    const resize = () => current.resize(box.clientWidth, box.clientHeight);
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(box);
    let left = false;
    void current.prepare().then(() => {
      if (left) return;
      stage.current = current;
      // Measured while the room was loading.
      current.show(latest.current.free.top, latest.current.free.height);
      current.draw(0);
      if (!latest.current.paused) current.start();
      latest.current.onReady();
    });
    return () => {
      left = true;
      stage.current = null;
      observer.disconnect();
      lips.close();
      current.dispose();
      canvas.remove();
    };
  }, [call, who, when]);

  useEffect(() => stage.current?.show(free.top, free.height), [free]);
  useEffect(() => {
    if (paused) stage.current?.stop();
    else stage.current?.start();
  }, [paused]);

  return <div ref={holder} className="h-full w-full" />;
}
