import type { Message } from '@/lib/i18n';
import { speechLocale } from '@/lib/interview-options';
import { samplesFromBase64, type Player } from './audio';
import { openLive, type LiveConnection, type LiveContent, type LiveOptions } from './gemini-live';

/** Reads a question aloud. Three ways to do it, all used in the same manner. */
export interface Speaker {
  /** Failed readings so far; a speaker that fails twice is not used again. */
  failures: number;
  /** The candidate can talk over it: its sound is cancelled out of the microphone. */
  interruptible: boolean;
  /** Called a little before there is something to read. */
  prepare: () => void;
  /** Resolves when the text was read or the signal stopped it; rejects when it could not be read. */
  speak: (text: string, signal: AbortSignal) => Promise<void>;
  /** From 0 to 1, for the mouth of the interviewer. */
  level: () => number;
  close: () => void;
}

/** A failure with a reason that the candidate can do something about. */
export class SpeakerError extends Error {
  constructor(readonly reason: Message) {
    super(reason);
  }
}

/** Longest wait for the next piece of audio. */
const STALLED_MS = 7000;

/** Gemini Live: the first sound comes about half a second after the text was sent. */
export class LiveSpeaker implements Speaker {
  failures = 0;
  interruptible = true;
  private opening: Promise<LiveConnection> | null = null;
  private connection: LiveConnection | null = null;
  private receive: (content: LiveContent | null) => void = () => {};
  /** The current reading made a sound. */
  private heard = false;

  constructor(
    private player: Player,
    private options: Omit<LiveOptions, 'kind'>,
  ) {}

  prepare() {
    this.open().catch(() => {}); // speak() tries again and reports.
  }

  private open(): Promise<LiveConnection> {
    if (this.connection?.isFresh()) return Promise.resolve(this.connection);
    if (this.opening) return this.opening;
    this.close();
    this.opening = openLive(
      { ...this.options, kind: 'speak' },
      (content) => this.receive(content),
      () => this.receive(null),
    )
      .then((connection) => (this.connection = connection))
      .finally(() => (this.opening = null));
    return this.opening;
  }

  async speak(text: string, signal: AbortSignal) {
    try {
      await this.read(text, signal);
    } catch (error) {
      // Now and then Google ends a reading without a sound; the next try works.
      if (this.heard) throw error;
      await this.read(text, signal);
    }
  }

  private async read(text: string, signal: AbortSignal) {
    this.heard = false;
    const connection = await this.open();
    if (signal.aborted) return;
    try {
      await new Promise<void>((resolve, reject) => {
        let timer: ReturnType<typeof setTimeout>;
        const waitForMore = () => {
          clearTimeout(timer);
          timer = setTimeout(() => reject(new Error('The voice stopped')), STALLED_MS);
        };
        const end = () => {
          clearTimeout(timer);
          resolve();
        };
        signal.addEventListener('abort', end, { once: true });
        this.receive = (content) => {
          if (!content) return reject(new Error('The voice was cut off'));
          waitForMore();
          for (const { inlineData } of content.modelTurn?.parts ?? []) {
            if (!inlineData) continue;
            this.heard = true;
            const rate = Number(/rate=(\d+)/.exec(inlineData.mimeType)?.[1]) || 24000;
            this.player.play(samplesFromBase64(inlineData.data), rate);
          }
          if (content.generationComplete) {
            if (this.heard) end();
            else reject(new Error('The voice said nothing'));
          }
        };
        waitForMore();
        connection.send({ text: `<read>${text}</read>` });
      });
      if (!signal.aborted) await this.player.finished();
    } catch (error) {
      this.player.stop();
      this.close();
      throw error;
    } finally {
      this.receive = () => {};
      // The rest of an interrupted text would still arrive and be read with the next one.
      if (signal.aborted) this.close();
    }
  }

  level = () => this.player.level();

  close() {
    this.connection?.close();
    this.connection = null;
  }
}

/** The voice of the backend, which sends the whole reading at once. */
export class ServerSpeaker implements Speaker {
  failures = 0;
  interruptible = true;

  constructor(
    private player: Player,
    private options: Omit<LiveOptions, 'kind'>,
  ) {}

  prepare() {}

  async speak(text: string, signal: AbortSignal) {
    try {
      const response = await fetch('/api/v1/interviews/speech/synthesize', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          text,
          language: this.options.language,
          session_id: this.options.sessionId,
        }),
        signal,
      });
      if (!response.ok) throw new Error(`No voice (${response.status})`);
      const audio = await response.arrayBuffer();
      if (signal.aborted) return;
      await this.player.playFile(audio);
      if (signal.aborted) this.player.stop();
      await this.player.finished();
    } catch (error) {
      if (!signal.aborted) throw error;
    }
  }

  level = () => this.player.level();
  close() {}
}

/** The voice that reads this language best: exact tag, then same language, local voices first. */
function pickVoice(tag: string): SpeechSynthesisVoice | undefined {
  const normal = (text: string) => text.replace('_', '-').toLowerCase();
  const wanted = normal(tag);
  const rank = (voice: SpeechSynthesisVoice) =>
    (normal(voice.lang) === wanted ? 0 : 2) + (voice.localService ? 0 : 1);
  return window.speechSynthesis
    .getVoices()
    .filter((voice) => normal(voice.lang).startsWith(wanted.split('-')[0]))
    .sort((a, b) => rank(a) - rank(b))[0];
}

/** Most browsers load their voices late. */
async function findVoice(tag: string): Promise<SpeechSynthesisVoice | undefined> {
  if (window.speechSynthesis.getVoices().length === 0)
    await new Promise<void>((resolve) => {
      window.speechSynthesis.addEventListener('voiceschanged', () => resolve(), { once: true });
      setTimeout(resolve, 1000);
    });
  return pickVoice(tag);
}

/** The voices of the browser. Their sound is not cancelled, so they cannot be interrupted by voice. */
export class BrowserSpeaker implements Speaker {
  failures = 0;
  interruptible = false;
  private speaking = false;

  constructor(private language: 'vi' | 'en') {}

  prepare() {}

  async speak(text: string, signal: AbortSignal) {
    const lang = speechLocale(this.language);
    const voice = await findVoice(lang);
    if (signal.aborted) return;
    // Never a voice of another language: it mispronounces every word.
    if (!voice)
      throw new SpeakerError(
        this.language === 'vi'
          ? 'Máy này chưa có giọng đọc tiếng Việt nên câu hỏi không được đọc thành tiếng (đọc bằng giọng tiếng Anh sẽ sai). Bạn có thể cài giọng tiếng Việt trong cài đặt ngôn ngữ của hệ điều hành, hoặc dùng Microsoft Edge.'
          : 'Máy này chưa có giọng đọc tiếng Anh nên câu hỏi không được đọc thành tiếng. Bạn có thể cài thêm trong cài đặt ngôn ngữ của hệ điều hành.',
      );
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = lang;
    utterance.voice = voice;
    window.speechSynthesis.cancel();
    // Chrome stops long texts after about 15 seconds unless they are nudged.
    const nudge = setInterval(() => {
      window.speechSynthesis.pause();
      window.speechSynthesis.resume();
    }, 10_000);
    const stop = () => window.speechSynthesis.cancel();
    signal.addEventListener('abort', stop, { once: true });
    try {
      await new Promise<void>((resolve, reject) => {
        utterance.onstart = () => {
          this.speaking = true;
        };
        utterance.onend = () => resolve();
        utterance.onerror = ({ error }) => {
          if (signal.aborted || error === 'canceled' || error === 'interrupted') resolve();
          else if (error === 'not-allowed')
            reject(
              new SpeakerError(
                'Trình duyệt chặn tự phát âm thanh. Hãy bấm "Nghe câu hỏi" để nghe.',
              ),
            );
          else reject(new Error(error));
        };
        window.speechSynthesis.speak(utterance);
      });
    } finally {
      this.speaking = false;
      clearInterval(nudge);
      signal.removeEventListener('abort', stop);
    }
  }

  /** The browser does not tell how loud it is; this only shows that it is talking. */
  level = () => (this.speaking ? 0.04 + 0.04 * Math.sin(performance.now() / 70) : 0);
  close() {}
}
