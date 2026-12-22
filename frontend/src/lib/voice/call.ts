import type { Message } from '@/lib/i18n';
import type { VoiceGender } from './gemini-live';
import { canUseMicrophone, serverHandles, type SpeechCapabilities } from '@/lib/speech';
import { CHUNK_MS, loudness, meter, openMicrophone, Player, type Microphone } from './audio';
import {
  BrowserListener,
  browserRecognition,
  LiveListener,
  RecordingListener,
  type Listener,
} from './listeners';
import { BrowserSpeaker, LiveSpeaker, ServerSpeaker, SpeakerError, type Speaker } from './speakers';
import { TimingMeter } from './timing';
import { isEcho, patience, SpeechDetector, wordCount } from './turn-taking';

/** Speech this long interrupts the interviewer; a cough is shorter. */
const INTERRUPT_CHUNKS = Math.ceil(450 / CHUNK_MS);
/** Audio kept so that the first words of an interruption are not lost. */
const KEPT_CHUNKS = 1200 / CHUNK_MS;
/** An answer whose text stays the same this long is over, even in a room that is never silent. */
const UNCHANGED_MS = 6000;
/** The countdown appears after this much silence, so that it does not flicker between words. */
const COUNTDOWN_AFTER_MS = 800;
const MAX_FAILURES = 2;
/** Someone who thinks aloud is not kept waiting for longer than this before their words are used. */
const THOUGHT_MS = 5000;
/** A key is as loud as a word; what is said while typing still shows in the text. */
const KEY_NOISE_MS = 400;

export type CallPhase =
  /** Not in a call: before it, during a break, or when the candidate types. */
  | 'off'
  | 'speaking'
  | 'listening'
  /** The text of the answer waits for the candidate to correct and send it. */
  | 'editing'
  | 'thinking';

export interface CallState {
  phase: CallPhase;
  /** What the candidate has said so far. */
  text: string;
  /** Milliseconds until the answer is sent; null while there is no countdown. */
  sendsIn: number | null;
  muted: boolean;
  /** Send when the candidate stops speaking, without a look at the text first. */
  autoSend: boolean;
  /** The interviewer can be interrupted by speaking. */
  interruptible: boolean;
  /** Everything said is handed over piece by piece while listening goes on: nobody waits for a reply. */
  thinkingAloud: boolean;
  /** The microphone is open for this interview. */
  inCall: boolean;
  notice: Message | null;
}

export interface CallOptions {
  language: 'vi' | 'en';
  sessionId: string;
  speech: SpeechCapabilities;
  voice: VoiceGender;
}

const INITIAL: CallState = {
  phase: 'off',
  text: '',
  sendsIn: null,
  muted: false,
  autoSend: true,
  interruptible: false,
  thinkingAloud: false,
  inCall: false,
  notice: null,
};

/** True when this browser can hold a spoken interview in this language. */
export function canTalk(speech: SpeechCapabilities, language: 'vi' | 'en'): boolean {
  return (
    canUseMicrophone() &&
    (speech.live || serverHandles(speech.stt, language) || Boolean(browserRecognition()))
  );
}

function microphoneProblem(error: unknown): Message {
  const name = error instanceof DOMException ? error.name : '';
  if (name === 'NotAllowedError')
    return 'Chưa được cấp quyền dùng micro. Hãy cho phép micro trong cài đặt trình duyệt.';
  if (name === 'NotReadableError')
    return 'Micro đang được ứng dụng khác dùng. Hãy đóng ứng dụng đó rồi thử lại.';
  return 'Không tìm thấy micro trên thiết bị này.';
}

/**
 * The spoken side of an interview: reads a question aloud, listens, decides when the answer is
 * over and hands its text to onAnswer. What to ask and how to grade stays with the backend agent.
 */
export class VoiceCall {
  onAnswer: (text: string) => void = () => {};
  /** Something said while thinking aloud. */
  onThought: (text: string) => void = () => {};
  /** Loudness of the candidate from 0 to 1, for meters that draw every frame. */
  micLevel = 0;

  private state = INITIAL;
  private observers = new Set<() => void>();
  private options: CallOptions | null = null;
  private listeners: Listener[] = [];
  private speakers: Speaker[] = [];
  private player: Player | null = null;
  private microphone: Microphone | null = null;
  private detector = new SpeechDetector();
  private meter = new TimingMeter();
  /** The meter before an interruption that may turn out to be none. */
  private meterBeforeHold: TimingMeter | null = null;

  /** Grows with every new step, so that what an earlier step was waiting for is ignored. */
  private step = 0;
  private enabling = 0;
  private question = '';
  private voice: AbortController | null = null;
  private speaker: Speaker | null = null;
  private listener: Listener | null = null;
  /** The answer before the current listener took over. */
  private base = '';
  private heard = '';
  /** Words of `heard` that were handed over as thoughts. */
  private given = 0;
  private typedAt = -Infinity;
  private spokeAt = 0;
  private changedAt = 0;
  private kept: Int16Array[] = [];
  private loudChunks = 0;
  /** The interviewer is paused because someone seems to interrupt. */
  private held = false;
  private clock: ReturnType<typeof setInterval> | undefined;

  subscribe = (observer: () => void) => {
    this.observers.add(observer);
    return () => void this.observers.delete(observer);
  };
  snapshot = () => this.state;

  private set(patch: Partial<CallState>) {
    this.state = { ...this.state, ...patch };
    this.observers.forEach((observer) => observer());
  }

  voiceLevel = () => (this.state.phase === 'speaking' ? meter(this.speaker?.level() ?? 0) : 0);

  /** The sound of the interviewer, for lips that follow it; null before there is any. */
  get voiceOutput(): AudioNode | null {
    return this.player?.output ?? null;
  }

  /** Opens the microphone and unlocks sound. Must be called from a click. */
  async enable(options: CallOptions): Promise<boolean> {
    const attempt = ++this.enabling;
    this.set({ notice: null });
    this.player ??= new Player();
    const unlocked = this.player.unlock();
    if (!this.microphone) {
      try {
        const microphone = await openMicrophone(this.hear, this.loseMicrophone);
        if (attempt !== this.enabling) {
          microphone.close();
          return false;
        }
        this.microphone = microphone;
      } catch (error) {
        if (attempt === this.enabling) this.set({ notice: microphoneProblem(error) });
        return false;
      }
    }
    if (!(await unlocked) && attempt === this.enabling) {
      this.suspend();
      this.set({ notice: 'Trình duyệt đang chặn âm thanh. Hãy bấm lại để vào cuộc gọi.' });
    }
    if (attempt !== this.enabling) return false;
    this.choose(options);
    this.set({ inCall: true });
    return true;
  }

  /** The ways to listen and to speak, best first. */
  private choose(options: CallOptions) {
    const { language, sessionId, speech, voice } = options;
    const before = this.options;
    if (before?.speech === speech && before.language === language) return;
    this.closeConnections();
    this.options = options;
    const session = { language, sessionId };
    this.listeners = [
      ...(speech.live ? [new LiveListener(session)] : []),
      ...(serverHandles(speech.stt, language)
        ? [new RecordingListener({ ...session, question: () => this.question })]
        : []),
      ...(browserRecognition() ? [new BrowserListener(language)] : []),
    ];
    this.speakers = [
      ...(speech.live ? [new LiveSpeaker(this.player!, { ...session, voice })] : []),
      ...(serverHandles(speech.tts, language) ? [new ServerSpeaker(this.player!, session)] : []),
      ...('speechSynthesis' in window ? [new BrowserSpeaker(language)] : []),
    ];
  }

  /** Connects a little before there is a question to read and an answer to hear. */
  prepare() {
    this.usable(this.speakers)[0]?.prepare();
    this.usable(this.listeners)[0]?.prepare();
  }

  private loseMicrophone = () => {
    this.suspend();
    this.set({ notice: 'Micro vừa bị ngắt. Hãy kiểm tra rồi vào lại cuộc gọi.' });
  };

  /** Reads a question, then listens. `answer` is text the candidate already had. */
  async ask(question: string, answer = '') {
    if (!answer) this.meter.reset();
    const { done, notice } = await this.say(question, answer);
    if (!done) return;
    this.listen(answer);
    this.set({ notice });
  }

  /** Reads a question to a candidate who types. */
  async read(question: string, options: CallOptions) {
    this.player ??= new Player();
    void this.player.unlock();
    this.choose(options);
    const { done, notice } = await this.say(question, '');
    if (done) this.set({ phase: 'off', notice });
  }

  private async say(question: string, answer: string) {
    this.question = question.replaceAll('`', '');
    const step = this.begin();
    this.set({ phase: 'speaking', text: answer, notice: null });
    if (this.state.inCall) this.prepare();
    let notice: Message | null = null;
    for (const speaker of this.usable(this.speakers)) {
      this.speaker = speaker;
      this.set({ interruptible: speaker.interruptible && this.state.inCall });
      this.voice = new AbortController();
      try {
        await speaker.speak(this.question, this.voice.signal);
        notice = null;
        break;
      } catch (error) {
        speaker.failures += 1;
        notice =
          error instanceof SpeakerError
            ? error.reason
            : 'Không thể đọc câu hỏi thành tiếng. Bạn đọc câu hỏi trên màn hình nhé.';
      }
      if (step !== this.step) break;
    }
    return { done: step === this.step, notice };
  }

  private usable = <T extends { failures: number }>(items: T[]) =>
    items.filter((item) => item.failures < MAX_FAILURES);

  /** Ends whatever was going on. */
  private begin(): number {
    this.step += 1;
    clearInterval(this.clock);
    this.held = false;
    this.loudChunks = 0;
    this.voice?.abort();
    this.voice = null;
    this.player?.stop();
    this.listener?.stop();
    this.listener = null;
    this.set({ sendsIn: null });
    return this.step;
  }

  /** Waits for the answer, or for the rest of it. */
  listen(answer = this.state.text) {
    this.begin();
    this.meter.listen(performance.now());
    this.set({ phase: 'listening', text: answer, notice: null });
    this.startListening(answer, []);
  }

  private startListening(base: string, audio: Int16Array[]) {
    const listener = this.usable(this.listeners)[0];
    if (!listener) {
      this.begin();
      this.set({
        phase: 'editing',
        notice: 'Không nhận dạng được giọng nói lúc này. Bạn gõ câu trả lời giúp nhé.',
      });
      return;
    }
    // Phones give the microphone to one user at a time, and this recognition opens its own.
    if (listener instanceof BrowserListener && /Android|iPhone|iPad/.test(navigator.userAgent)) {
      this.microphone?.close();
      this.microphone = null;
      this.micLevel = 0;
      this.listeners = [listener];
    }
    this.listener = listener;
    this.base = base;
    this.heard = '';
    this.given = 0;
    this.spokeAt = this.changedAt = performance.now();
    const current = () => this.listener === listener;
    listener.start({
      onText: (text) => {
        if (!current() || text === this.heard) return;
        this.heard = text;
        this.changedAt = performance.now();
        if (this.held) this.judgeInterruption();
        else this.set({ text: this.unsent() });
      },
      onFail: (unheard) => {
        if (!current()) return;
        listener.failures += 1;
        if (this.held) this.resumeVoice();
        else {
          // finishAnswer() may be waiting for the last words, which the next listener writes down.
          this.step += 1;
          this.set({ phase: 'listening' });
          this.startListening(this.state.text, unheard);
        }
      },
    });
    audio.forEach((chunk) => listener.push(chunk, true));
    clearInterval(this.clock);
    this.clock = setInterval(() => this.tick(), CHUNK_MS);
  }

  private unsent(): string {
    const words = this.heard.split(/\s+/).filter(Boolean).slice(this.given);
    return [this.base, ...words].filter(Boolean).join(' ');
  }

  /** A key was pressed. */
  typed = () => {
    this.typedAt = performance.now();
  };

  setThinkingAloud(thinkingAloud: boolean) {
    if (thinkingAloud !== this.state.thinkingAloud) this.set({ thinkingAloud, sendsIn: null });
  }

  private handOver() {
    const { text } = this.state;
    this.base = '';
    this.given = this.heard.split(/\s+/).filter(Boolean).length;
    this.set({ text: '' });
    this.onThought(text);
  }

  private hear = (chunk: Int16Array) => {
    if (this.state.muted) return;
    const level = loudness(chunk);
    this.micLevel = meter(level);
    const sound = this.detector.push(level);
    const typing = performance.now() - this.typedAt < KEY_NOISE_MS;
    const speaking = sound.speaking && !typing;
    const loud = sound.loud && !typing;
    this.kept.push(chunk);
    if (this.kept.length > KEPT_CHUNKS) this.kept.shift();
    if (this.state.phase === 'listening') {
      if (speaking) this.spokeAt = performance.now();
      this.meter.push(speaking, performance.now());
      this.listener?.push(chunk, speaking);
    } else if (this.state.phase === 'speaking' && this.state.interruptible) {
      this.loudChunks = Math.max(0, this.loudChunks + (loud ? 1 : -1));
      if (this.loudChunks >= INTERRUPT_CHUNKS) this.holdVoice();
    }
  };

  /** Someone talks while the interviewer does: wait and see whether it is an answer. */
  private holdVoice() {
    this.player?.pause();
    this.held = true;
    this.loudChunks = 0;
    this.meterBeforeHold = this.meter.copy();
    this.meter.listen(performance.now());
    this.set({ phase: 'listening' });
    this.startListening(this.state.text, this.kept.splice(0));
  }

  private judgeInterruption() {
    // "Yes", "mhm" and the like do not ask the interviewer to stop.
    if (wordCount(this.heard) < 3) return;
    if (isEcho(this.heard, this.question)) {
      this.set({ interruptible: false });
      this.resumeVoice();
      return;
    }
    this.held = false;
    this.step += 1; // ask() must not go on when its voice ends now.
    this.voice?.abort();
    this.voice = null;
    this.player?.stop();
    this.set({ text: this.unsent() });
  }

  private resumeVoice() {
    clearInterval(this.clock);
    this.held = false;
    // It was no answer, so its speech does not count.
    if (this.meterBeforeHold) this.meter = this.meterBeforeHold;
    this.listener?.stop();
    this.listener = null;
    this.set({ phase: 'speaking' });
    this.player?.resume();
  }

  private tick() {
    if (this.state.phase !== 'listening' || !this.listener || this.state.muted) return;
    const now = performance.now();
    const { delay } = this.listener;
    // New words prove that the candidate spoke, also when they were too quiet to notice.
    const quiet = now - Math.max(this.spokeAt, delay === null ? 0 : this.changedAt - delay);
    if (this.held) {
      const over = quiet > 2000 || now - this.changedAt > UNCHANGED_MS;
      if (over && !this.listener.isBehind()) this.resumeVoice();
      return;
    }
    if (this.state.thinkingAloud) {
      // The loudness says little next to a keyboard, so only the text counts.
      const { text } = this.state;
      const over = now - this.changedAt + (delay ?? 0) >= Math.min(patience(text), THOUGHT_MS);
      if (text && over && !this.listener.isBehind()) this.handOver();
      return;
    }
    let sendsIn: number | null = null;
    if (this.heard && this.state.text && this.state.autoSend && !this.listener.isBehind()) {
      const needed = patience(this.state.text);
      const unchanged = delay === null ? 0 : now - this.changedAt;
      const left = Math.min(needed - quiet, Math.max(UNCHANGED_MS, needed) - unchanged);
      if (left <= 0) return void this.finishAnswer();
      if (needed < Infinity && (quiet >= COUNTDOWN_AFTER_MS || left < 2000)) sendsIn = left;
    }
    if (sendsIn !== this.state.sendsIn) this.set({ sendsIn });
  }

  /** The candidate is done, or the silence says so. */
  async finishAnswer() {
    const { listener } = this;
    if (this.state.phase !== 'listening' || !listener) return;
    const step = (this.step += 1);
    clearInterval(this.clock);
    if (this.held) {
      this.held = false;
      this.voice?.abort();
      this.player?.stop();
      this.set({ text: this.unsent() });
    }
    this.set({ phase: 'thinking', sendsIn: null });
    await listener.finish(performance.now() - this.spokeAt < 2000);
    if (step !== this.step) return;
    listener.stop();
    this.listener = null;
    const text = this.state.text.trim();
    if (!text) {
      this.listen();
      this.set({ notice: 'Chưa nghe được câu trả lời nào. Bạn nói lại nhé.' });
    } else if (this.state.autoSend) this.onAnswer(text);
    else this.set({ phase: 'editing' });
  }

  /** The answer is on its way to the agent, whose next question will be read aloud. */
  think() {
    this.begin();
    this.set({ phase: 'thinking', text: '', notice: null });
    this.prepare();
  }

  /** The answer was not accepted, or the candidate wants to correct it. */
  edit(text = this.state.text) {
    this.begin();
    this.set({ phase: 'editing', text });
  }

  setMuted(muted: boolean) {
    if (this.held) this.resumeVoice(); // Nothing more will be heard that could decide it.
    this.micLevel = 0;
    this.spokeAt = this.changedAt = performance.now();
    // Time with the microphone off is no pause.
    if (this.state.phase === 'listening') this.meter.listen(this.spokeAt);
    this.set({ muted, sendsIn: null });
  }

  setAutoSend = (autoSend: boolean) => this.set({ autoSend, sendsIn: null });

  /** How the answer so far was spoken; null when nothing was heard. */
  timing = () => this.meter.result();

  /** Leaves the call: no sound, and the microphone is released. The text stays. */
  suspend() {
    this.enabling += 1;
    this.begin();
    this.microphone?.close();
    this.microphone = null;
    this.micLevel = 0;
    this.closeConnections();
    this.set({ phase: 'off', inCall: false, interruptible: false, muted: false });
  }

  private closeConnections() {
    [...this.listeners, ...this.speakers].forEach((item) => item.close());
    this.options = null;
  }
}
