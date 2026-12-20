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

/** Gemini Live: words appear about a second after they are spoken. */
export class LiveListener implements Listener {
  delay = 1000;
  failures = 0;
  private connection: LiveConnection | null = null;
  private opening = false;
  private waiting: Int16Array[] = [];
  private events: ListenerEvents | null = null;
  private final: string[] = [];
  private interim = '';
  private onFinal: (() => void) | null = null;

  constructor(private options: Omit<LiveOptions, 'kind'>) {}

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
      for (const chunk of this.waiting.splice(0)) this.send(chunk);
    } catch {
      // Before an answer started this costs nothing: the next push() tries again.
      const { events } = this;
      this.events = null;
      events?.onFail(this.waiting.splice(0));
    } finally {
      this.opening = false;
    }
  }

  /** Google closes every connection after some minutes. The next words open a new one. */
  private lost() {
    this.connection = null;
    if (this.interim) this.final.push(this.interim);
    this.interim = '';
    this.onFinal?.();
  }

  private receive({ interimInputTranscription, inputTranscription }: LiveContent) {
    if (!this.events) return;
    if (inputTranscription?.text) {
      this.final.push(inputTranscription.text);
      this.interim = '';
    } else if (interimInputTranscription?.text) {
      const { text } = interimInputTranscription;
      // An interim text can arrive after the final one that already contains it.
      const last = this.final[this.final.length - 1];
      if (last && letters(last).startsWith(letters(text))) return;
      this.interim = text;
    } else return;
    this.events.onText(join([...this.final, this.interim]));
    if (!this.interim) this.onFinal?.();
  }

  start(events: ListenerEvents) {
    this.events = events;
    this.final = [];
    this.interim = '';
    this.waiting = [];
    this.prepare();
  }

  push(chunk: Int16Array) {
    if (!this.events) return;
    if (this.connection?.isOpen()) return this.send(chunk);
    this.waiting.push(chunk);
    void this.open();
  }

  private send(chunk: Int16Array) {
    this.connection?.send({ audio: { data: toBase64(chunk), mimeType: 'audio/pcm;rate=16000' } });
  }

  isBehind = () => this.waiting.length > 0;

  async finish(justSpoke: boolean) {
    for (let waited = 0; this.opening && waited < 5000; waited += 100) await wait(100);
    const final = new Promise<void>((resolve) => (this.onFinal = resolve));
    // Always, or the end of this answer comes back at the beginning of the next one.
    this.connection?.send({ audioStreamEnd: true });
    if (!justSpoke && !this.interim) return;
    await Promise.race([final, wait(2000)]);
    this.onFinal = null;
  }

  stop() {
    this.events = null;
    this.waiting = [];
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
