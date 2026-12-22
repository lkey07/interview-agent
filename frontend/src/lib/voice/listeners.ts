import { speechLocale } from '@/lib/interview-options';
import { CHUNK_MS, toBase64, toWav } from './audio';
import { openLive, type LiveConnection, type LiveContent, type LiveOptions } from './gemini-live';

/** Turns the speech of one answer into text. Three ways to do it, all used in the same manner. */
export interface Listener {
  /** Milliseconds from a word to its text. Null when text only comes after a pause. */
  delay: number | null;
  /** Failed connections so far; a listener that fails twice is not used again. */
  failures: number;
  /** Called a little before an answer is expected. */
  prepare: () => void;
  start: (events: ListenerEvents) => void;
  push: (chunk: Int16Array, speaking: boolean) => void;
  /** Speech was heard whose text is still on its way. */
  isBehind: () => boolean;
  /** Resolves when the text of everything said is there. */
  finish: (justSpoke: boolean) => Promise<void>;
  /** Forget the answer; nothing is reported any more. */
  stop: () => void;
  close: () => void;
}

export interface ListenerEvents {
  /** The whole answer as it is understood now. */
  onText: (text: string) => void;
  /** This listener gave up; `unheard` is audio that another one can still use. */
  onFail: (unheard: Int16Array[]) => void;
}

const join = (parts: string[]) =>
  parts
    .map((part) => part.trim())
    .filter(Boolean)
    .join(' ');
const letters = (text: string) => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/** Speech without any text after which a connection is dead, whatever it says; text takes about 1 s. */
const DEAF_CHUNKS = 2500 / CHUNK_MS;
/** While nobody speaks this much is kept, for words too quiet to be noticed. */
const QUIET_CHUNKS = 5000 / CHUNK_MS;
/** A final text comes long before this; without a limit, noise taken for speech would pile up. */
const KEPT_CHUNKS = 60_000 / CHUNK_MS;
/** A final text comes after a pause: what was said since then is at most this long. */
const AFTER_FINAL_CHUNKS = 500 / CHUNK_MS;
/** Text that was sent again comes in quick succession; after this long without any, it is all there. */
const CAUGHT_UP_MS = 3000;

/** Gemini Live: words appear about a second after they are spoken. */
export class LiveListener implements Listener {
  delay = 1000;
  failures = 0;
  private connection: LiveConnection | null = null;
  private opening = false;
  private events: ListenerEvents | null = null;
  private final: string[] = [];
  private interim = '';
  /** Audio without a final text. A connection can die with it, so the next one gets it again. */
  private unwritten: Int16Array[] = [];
  private loud = false;
  /** Chunks of speech since the last text. */
  private unanswered = 0;
  /** Reconnected because no text came. Not again before there is some: it may be a noisy room. */
  private retried = false;
  private behind = false;
  private textAt = 0;
  private gotFinal = false;

  constructor(private options: Omit<LiveOptions, 'kind'>) {}

  /** There are words in the unwritten audio; quiet ones show only in the text. */
  private hasWords = () => this.loud || this.interim !== '';

  prepare() {
    if (!this.connection?.isFresh()) void this.open();
  }

  private async open() {
    if (this.opening) return;
    this.opening = true;
    this.connection?.close();
    this.connection = null;
    try {
      this.connection = await openLive(
        { ...this.options, kind: 'listen' },
        (content) => this.receive(content),
        () => this.lost(),
      );
      this.unanswered = 0;
      this.behind = this.hasWords();
      this.textAt = performance.now();
      for (const chunk of this.unwritten) this.send(chunk);
    } catch {
      // Before an answer started this costs nothing: the next push() tries again.
      const { events } = this;
      events?.onText(join(this.final)); // The interim words are in the unwritten audio.
      this.events = null;
      events?.onFail(this.unwritten.splice(0));
    } finally {
      this.opening = false;
    }
  }

  /** Google closes every connection after some minutes. The next words open a new one. */
  private lost() {
    this.connection = null;
    this.gotFinal = true; // Nothing more to wait for.
  }

  private receive({ interimInputTranscription, inputTranscription }: LiveContent) {
    if (!this.events) return;
    const text = inputTranscription?.text ?? interimInputTranscription?.text;
    if (!text) return;
    this.textAt = performance.now();
    this.unanswered = 0;
    this.retried = false;
    if (inputTranscription?.text) {
      this.final.push(text);
      this.interim = '';
      this.gotFinal = true;
      this.unwritten = this.unwritten.slice(-AFTER_FINAL_CHUNKS);
      this.loud = false;
    } else {
      // An interim text can arrive after the final one that already contains it.
      const last = this.final[this.final.length - 1];
      if (last && letters(last).startsWith(letters(text))) return;
      // Words that are already on the screen stay there while they are written down again.
      if (this.behind && text.length < this.interim.length) return;
      this.interim = text;
    }
    this.events.onText(join([...this.final, this.interim]));
  }

  start(events: ListenerEvents) {
    this.events = events;
    this.final = [];
    this.interim = '';
    this.unwritten = [];
    this.loud = this.retried = this.behind = false;
    this.unanswered = 0;
    this.prepare();
  }

  push(chunk: Int16Array, speaking: boolean) {
    if (!this.events) return;
    this.unwritten.push(chunk);
    if (speaking) {
      this.loud = true;
      this.unanswered += 1;
    }
    if (this.unwritten.length > (this.hasWords() ? KEPT_CHUNKS : QUIET_CHUNKS))
      this.unwritten.shift();
    const deaf = this.unanswered >= DEAF_CHUNKS && !this.retried;
    if (this.connection?.isOpen() && !deaf) return this.send(chunk);
    if (!this.opening) this.retried = deaf;
    void this.open();
  }

  private send(chunk: Int16Array) {
    this.connection?.send({ audio: { data: toBase64(chunk), mimeType: 'audio/pcm;rate=16000' } });
  }

  isBehind = () => {
    if (performance.now() - this.textAt > CAUGHT_UP_MS) this.behind = false;
    return (this.opening && this.hasWords()) || this.behind;
  };

  async finish(justSpoke: boolean) {
    if (this.hasWords() && !this.connection?.isOpen()) void this.open();
    for (let waited = 0; this.opening && waited < 5000; waited += 100) await wait(100);
    // Always, or the end of this answer comes back at the beginning of the next one.
    this.connection?.send({ audioStreamEnd: true });
    const behind = this.isBehind();
    if (!justSpoke && !this.interim && !behind) return;
    this.gotFinal = false;
    this.textAt = performance.now();
    // Audio that was sent again can hold several pauses, each with its own final text.
    while ((behind || !this.gotFinal) && performance.now() - this.textAt < 2000) await wait(50);
  }

  stop() {
    this.events = null;
    this.unwritten = [];
    this.loud = false;
  }

  close() {
    this.stop();
    this.connection?.close();
    this.connection = null;
  }
}

const PAUSE_CHUNKS = 1000 / CHUNK_MS;
const LONGEST_CHUNKS = 25_000 / CHUNK_MS;

/** The transcription route of the backend: it gets one recording at every pause. */
export class RecordingListener implements Listener {
  delay = null;
  failures = 0;
  private events: ListenerEvents | null = null;
  private recording: Int16Array[] = [];
  private spoken = 0;
  private silent = 0;
  private open = 0;
  private texts: string[] = [];
  private sending: Promise<unknown> = Promise.resolve();

  constructor(
    private options: { language: 'vi' | 'en'; sessionId?: string; question: () => string },
  ) {}

  prepare() {}

  start(events: ListenerEvents) {
    this.stop();
    this.texts = [];
    this.events = events;
  }

  push(chunk: Int16Array, speaking: boolean) {
    if (!this.events) return;
    this.recording.push(chunk);
    if (speaking) this.spoken += 1;
    this.silent = speaking ? 0 : this.silent + 1;
    // Silence before the first word stays short.
    if (this.spoken === 0 && this.recording.length > 5) this.recording.shift();
    if (this.spoken > 0 && (this.silent >= PAUSE_CHUNKS || this.recording.length >= LONGEST_CHUNKS))
      this.cut();
  }

  private cut() {
    const recording = this.recording;
    const enough = this.spoken >= 3; // A cough or a click is shorter.
    this.recording = [];
    this.spoken = 0;
    if (!enough || !this.events) return;
    const { events, texts } = this;
    const index = texts.push('') - 1;
    this.open += 1;
    this.sending = Promise.all([
      this.sending,
      this.transcribe(recording)
        .then((text) => {
          texts[index] = text;
          if (events === this.events) events.onText(join(texts));
        })
        .catch(() => {
          if (events !== this.events) return;
          this.events = null;
          events.onFail(recording);
        })
        .finally(() => {
          this.open -= 1;
        }),
    ]);
  }

  private async transcribe(recording: Int16Array[]): Promise<string> {
    const params = new URLSearchParams({ language: this.options.language });
    if (this.options.sessionId) params.set('session_id', this.options.sessionId);
    // The question goes along as context for technical terms.
    const question = new TextEncoder().encode(this.options.question().slice(0, 1000));
    const response = await fetch(`/api/v1/interviews/speech/transcribe?${params}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'audio/wav',
        'X-Speech-Prompt': btoa(String.fromCharCode(...question)),
      },
      body: toWav(recording),
    });
    if (!response.ok) throw new Error(`Transcription failed (${response.status})`);
    const data = (await response.json()) as { text?: unknown };
    return typeof data.text === 'string' ? data.text : '';
  }

  isBehind = () => this.open > 0 || this.spoken > 0;

  async finish() {
    if (this.spoken > 0) this.cut();
    await this.sending;
  }

  stop() {
    this.events = null;
    this.recording = [];
    this.spoken = 0;
    this.silent = 0;
  }

  close = () => this.stop();
}

type RecognitionEvent = { results: ArrayLike<{ 0: { transcript: string } }> };
interface Recognition {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: RecognitionEvent) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}
type RecognitionClass = new () => Recognition;

export function browserRecognition(): RecognitionClass | undefined {
  const owner = window as Window & {
    SpeechRecognition?: RecognitionClass;
    webkitSpeechRecognition?: RecognitionClass;
  };
  return owner.SpeechRecognition ?? owner.webkitSpeechRecognition;
}

/** The speech recognition of the browser. It opens the microphone by itself. */
export class BrowserListener implements Listener {
  delay = 400;
  failures = 0;
  private events: ListenerEvents | null = null;
  private recognition: Recognition | null = null;
  private earlier = '';
  private current = '';

  constructor(private language: 'vi' | 'en') {}

  prepare() {}

  start(events: ListenerEvents) {
    this.stop();
    this.events = events;
    this.earlier = '';
    this.listen();
  }

  private listen() {
    const startedAt = performance.now();
    const recognition = new (browserRecognition()!)();
    this.recognition = recognition;
    this.current = '';
    recognition.lang = speechLocale(this.language);
    recognition.continuous = true;
    recognition.interimResults = true;
    let broken = false;
    recognition.onresult = ({ results }) => {
      this.current = join(Array.from(results, (result) => result[0].transcript));
      this.events?.onText(join([this.earlier, this.current]));
    };
    recognition.onerror = ({ error }) => {
      broken = error !== 'no-speech' && error !== 'aborted';
    };
    // Browsers end recognition on their own after a pause; the answer goes on.
    recognition.onend = () => {
      this.earlier = join([this.earlier, this.current]);
      this.current = '';
      if (this.recognition !== recognition) return;
      this.recognition = null;
      if (broken) this.fail();
      else setTimeout(() => this.restart(), Math.max(0, 500 - (performance.now() - startedAt)));
    };
    try {
      recognition.start();
    } catch {
      this.recognition = null;
      this.fail();
    }
  }

  private restart() {
    if (this.events && !this.recognition) this.listen();
  }

  private fail() {
    const { events } = this;
    this.events = null;
    events?.onFail([]);
  }

  push() {}
  isBehind = () => false;

  async finish() {
    const { recognition } = this;
    if (!recognition) return;
    this.recognition = null; // So that its end does not start it again.
    const ended = recognition.onend;
    await new Promise<void>((resolve) => {
      recognition.onend = () => {
        ended?.();
        resolve();
      };
      recognition.stop();
      setTimeout(resolve, 1500);
    });
  }

  stop() {
    this.events = null;
    const { recognition } = this;
    this.recognition = null;
    recognition?.abort();
  }

  close = () => this.stop();
}
