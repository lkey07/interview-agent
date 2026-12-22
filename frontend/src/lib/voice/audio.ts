/** What every listener takes: mono 16-bit samples at this rate, in chunks of CHUNK_MS. */
export const MIC_RATE = 16000;
export const CHUNK_MS = 100;

/** Averages the samples that fall together, which is enough of a filter for speech. */
export function toMicRate(input: Float32Array, rate: number): Int16Array {
  const ratio = rate / MIC_RATE;
  const output = new Int16Array(Math.floor(input.length / ratio));
  for (let index = 0; index < output.length; index += 1) {
    const start = Math.floor(index * ratio);
    const end = Math.max(start + 1, Math.floor((index + 1) * ratio));
    let sum = 0;
    for (let at = start; at < end; at += 1) sum += input[at];
    const sample = Math.max(-1, Math.min(1, sum / (end - start)));
    output[index] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
  }
  return output;
}

/** Root mean square, from 0 (silence) to 1. */
export function loudness(samples: Int16Array | Float32Array): number {
  let sum = 0;
  for (const sample of samples) sum += sample * sample;
  const full = samples instanceof Int16Array ? 0x8000 : 1;
  return Math.sqrt(sum / Math.max(1, samples.length)) / full;
}

/** Loudness as it is shown: speech at a normal distance fills more than half of a meter. */
export const meter = (level: number) => Math.min(1, Math.sqrt(level) * 2.2);

export function toBase64(samples: Int16Array): string {
  const bytes = new Uint8Array(samples.buffer, samples.byteOffset, samples.byteLength);
  let binary = '';
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary);
}

export function samplesFromBase64(data: string): Float32Array<ArrayBuffer> {
  const binary = atob(data);
  const bytes = new DataView(new ArrayBuffer(binary.length));
  for (let index = 0; index < binary.length; index += 1)
    bytes.setUint8(index, binary.charCodeAt(index));
  const samples = new Float32Array(binary.length >> 1);
  for (let index = 0; index < samples.length; index += 1)
    samples[index] = bytes.getInt16(index * 2, true) / 0x8000;
  return samples;
}

export function toWav(chunks: Int16Array[]): Blob {
  const size = chunks.reduce((sum, chunk) => sum + chunk.byteLength, 0);
  const view = new DataView(new ArrayBuffer(44 + size));
  const text = (offset: number, value: string) =>
    [...value].forEach((char, index) => view.setUint8(offset + index, char.charCodeAt(0)));
  text(0, 'RIFF');
  view.setUint32(4, 36 + size, true);
  text(8, 'WAVE');
  text(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, MIC_RATE, true);
  view.setUint32(28, MIC_RATE * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, 'data');
  view.setUint32(40, size, true);
  let offset = 44;
  for (const chunk of chunks)
    for (const sample of chunk) {
      view.setInt16(offset, sample, true);
      offset += 2;
    }
  return new Blob([view], { type: 'audio/wav' });
}

const WORKLET = `registerProcessor('microphone', class extends AudioWorkletProcessor {
  chunk = new Float32Array(Math.round(sampleRate * ${CHUNK_MS / 1000}));
  filled = 0;
  process([input]) {
    for (const sample of input[0] ?? []) {
      this.chunk[this.filled++] = sample;
      if (this.filled < this.chunk.length) continue;
      this.port.postMessage(this.chunk);
      this.filled = 0;
    }
    return true;
  }
});`;

export interface Microphone {
  close: () => void;
}

/** Opens the microphone. Throws what getUserMedia throws, for example when it is not allowed. */
export async function openMicrophone(
  onChunk: (chunk: Int16Array) => void,
  onLost: () => void,
): Promise<Microphone> {
  // Made before the first wait, so that Safari still counts the click that led here.
  const context = new AudioContext();
  let stream: MediaStream | undefined;
  const close = () => {
    stream?.getTracks().forEach((track) => track.stop());
    if (context.state !== 'closed') void context.close();
  };
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      // Echo cancellation keeps the voice of the interviewer out, so it can be interrupted.
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    const script = URL.createObjectURL(new Blob([WORKLET], { type: 'text/javascript' }));
    await context.audioWorklet.addModule(script).finally(() => URL.revokeObjectURL(script));
    void context.resume();
    const node = new AudioWorkletNode(context, 'microphone');
    node.port.onmessage = (event: MessageEvent<Float32Array>) =>
      onChunk(toMicRate(event.data, context.sampleRate));
    context.createMediaStreamSource(stream).connect(node);
    node.connect(context.destination); // Silent, but some browsers only run connected nodes.
    stream.getAudioTracks()[0].onended = onLost; // Unplugged or blocked; not our own close().
  } catch (error) {
    close();
    throw error;
  }
  return { close };
}

/** Plays pieces of audio one after the other without a gap. */
export class Player {
  private context = new AudioContext();
  /** All sound goes through here. */
  readonly output = this.context.createAnalyser();
  private buffer = new Float32Array(512);
  private sources = new Set<AudioBufferSourceNode>();
  private endsAt = 0;
  private onEmpty: (() => void) | null = null;

  constructor() {
    this.output.fftSize = this.buffer.length;
    this.output.connect(this.context.destination);
  }

  /** False when the browser still blocks sound because nothing was clicked yet. */
  async unlock(): Promise<boolean> {
    await Promise.race([this.context.resume(), new Promise((done) => setTimeout(done, 500))]);
    return this.context.state === 'running';
  }

  play(samples: Float32Array<ArrayBuffer>, rate: number) {
    const buffer = this.context.createBuffer(1, samples.length, rate);
    buffer.copyToChannel(samples, 0);
    this.playBuffer(buffer);
  }

  async playFile(data: ArrayBuffer) {
    this.playBuffer(await this.context.decodeAudioData(data));
  }

  private playBuffer(buffer: AudioBuffer) {
    const source = this.context.createBufferSource();
    source.buffer = buffer;
    source.connect(this.output);
    // A little late at the start, so that the next pieces arrive in time.
    const start = Math.max(this.endsAt, this.context.currentTime + 0.08);
    this.endsAt = start + buffer.duration;
    this.sources.add(source);
    source.onended = () => {
      this.sources.delete(source);
      if (this.sources.size === 0) this.onEmpty?.();
    };
    source.start(start);
  }

  /** Resolves when all that was given to play is over, or stopped. */
  finished(): Promise<void> {
    return new Promise((resolve) => {
      if (this.sources.size === 0) resolve();
      else this.onEmpty = resolve;
    });
  }

  pause = () => void this.context.suspend();
  resume = () => void this.context.resume();

  stop() {
    for (const source of this.sources) {
      source.onended = null;
      source.stop();
    }
    this.sources.clear();
    this.endsAt = 0;
    this.onEmpty?.();
    this.onEmpty = null;
    this.resume();
  }

  level(): number {
    this.output.getFloatTimeDomainData(this.buffer);
    return loudness(this.buffer);
  }
}
