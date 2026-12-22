import { HeadAudio } from '@met4citizen/headaudio/dist/headaudio.min.mjs';

/** Listens to the voice of the interviewer and tells which sound the lips make right now. */
export class Lips {
  private node: HeadAudio | null = null;
  private source: AudioNode | null = null;

  constructor(private onSound: (name: string, amount: number) => void) {}

  /** Follows this sound. Until everything is loaded, or when it cannot be, nothing is reported. */
  async follow(source: AudioNode) {
    if (this.source === source) return;
    this.source = source;
    const context = source.context as AudioContext;
    const asset = (url: URL) => url.href;
    await context.audioWorklet.addModule(
      asset(new URL('@met4citizen/headaudio/dist/headworklet.min.mjs', import.meta.url)),
    );
    const node = new HeadAudio(context);
    await node.loadModel(
      asset(new URL('@met4citizen/headaudio/dist/model-en-mixed.bin', import.meta.url)),
    );
    if (this.source !== source) return;
    node.onvalue = this.onSound;
    source.connect(node);
    this.node = node;
  }

  update(seconds: number) {
    this.node?.update(seconds * 1000);
  }

  close() {
    if (this.node) this.source?.disconnect(this.node);
    this.node = null;
    this.source = null;
  }
}
