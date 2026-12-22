declare module '@met4citizen/headaudio/dist/headaudio.min.mjs' {
  export class HeadAudio extends AudioWorkletNode {
    constructor(context: AudioContext);
    onvalue: ((name: string, amount: number) => void) | null;
    loadModel: (url: string) => Promise<void>;
    /** Milliseconds since the last call. */
    update: (passed: number) => void;
  }
}
