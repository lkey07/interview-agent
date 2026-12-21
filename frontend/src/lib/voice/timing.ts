import { CHUNK_MS } from './audio';

/** Silences this long between words are reported; shorter ones are breaths. */
const PAUSE_MS = 2000;

/** How a spoken answer went, as the backend takes it. */
export interface SpeechTiming {
  /** From the first word to the last, short pauses included. */
  talk_ms: number;
  /** Silence before the first word. */
  wait_ms: number;
  /** Silences of PAUSE_MS or more between words. */
  pauses_ms: number[];
}

/**
 * Times one answer from the loudness of the microphone: the silence before the first word, the time
 * from the first word to the last and the long silences in between. Words are not needed for it.
 */
export class TimingMeter {
  private listenedAt: number | null = null;
  private wait: number | null = null;
  private talk = 0;
  private pauses: number[] = [];
  /** The last speech since listening went on; null before the first. */
  private lastSpeech: number | null = null;

  reset() {
    this.listenedAt = this.wait = this.lastSpeech = null;
    this.talk = 0;
    this.pauses = [];
  }

  /** Listening starts, or goes on after a break in which silence does not count. */
  listen(now: number) {
    this.listenedAt ??= now;
    this.lastSpeech = null;
  }

  push(speaking: boolean, now: number) {
    if (!speaking || this.listenedAt === null) return;
    this.wait ??= Math.max(0, now - this.listenedAt);
    if (this.lastSpeech === null) this.talk += CHUNK_MS;
    else {
      this.talk += now - this.lastSpeech;
      const silence = now - this.lastSpeech - CHUNK_MS;
      if (silence >= PAUSE_MS) this.pauses.push(Math.round(silence));
    }
    this.lastSpeech = now;
  }

  /** Null when nothing was said. */
  result(): SpeechTiming | null {
    if (this.wait === null) return null;
    return {
      talk_ms: Math.round(this.talk),
      wait_ms: Math.round(this.wait),
      pauses_ms: this.pauses.slice(0, 500),
    };
  }

  copy(): TimingMeter {
    return Object.assign(new TimingMeter(), this, { pauses: [...this.pauses] });
  }
}
