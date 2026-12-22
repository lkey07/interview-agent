import type { Page } from '@playwright/test';

type Talker = Window & { talk: (on: boolean) => void };

/** A microphone that the test switches between silence and a voice. */
export async function fakeMicrophone(page: Page) {
  await page.addInitScript(() => {
    const open = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    navigator.mediaDevices.getUserMedia = async (constraints) => {
      const context = new AudioContext();
      await context.resume();
      if (constraints?.video) {
        const canvas = document.createElement('canvas');
        canvas.getContext('2d')!.fillRect(0, 0, 10, 10);
        return canvas.captureStream();
      }
      if (!constraints?.audio) return open(constraints);
      const voice = context.createOscillator();
      const volume = context.createGain();
      const output = context.createMediaStreamDestination();
      volume.gain.value = 0;
      voice.connect(volume).connect(output);
      voice.start();
      // With short gaps like speech: a sound that never changes counts as noise.
      let talking = false;
      let beat = 0;
      setInterval(() => (volume.gain.value = talking && (beat += 1) % 4 ? 0.3 : 0), 250);
      (window as unknown as Talker).talk = (on) => {
        talking = on;
      };
      (window as unknown as { mic: MediaStream }).mic = output.stream;
      return output.stream;
    };
  });
}

/** Stands in for the live speech service of Google. */
export async function fakeGoogle(page: Page, { secondsOfVoice = 0.4, silentReadings = 0 } = {}) {
  const google = {
    read: [] as string[],
    chunks: 0,
    /** Chunks of audio that each connection for listening got. */
    heard: [] as number[],
    hear: (_text: string, _final = false) => {},
    hangUp: () => {},
  };
  await page.routeWebSocket(/generativelanguage/, (socket) => {
    // Google answers with binary frames that contain JSON.
    const reply = (message: unknown) => socket.send(Buffer.from(JSON.stringify(message)));
    const listening = socket.url().includes('kind=listen');
    const connection = listening ? google.heard.push(0) - 1 : -1;
    if (listening) {
      google.hear = (text, final = false) =>
        reply({
          serverContent: { [final ? 'inputTranscription' : 'interimInputTranscription']: { text } },
        });
      google.hangUp = () => void socket.close();
    }
    socket.onMessage((data) => {
      const message = JSON.parse(String(data));
      if (message.setup) return reply({ setupComplete: {} });
      const { text, audio } = message.realtimeInput;
      if (audio) {
        google.chunks += 1;
        google.heard[connection] += 1;
      }
      if (!text) return;
      google.read.push(text);
      if (google.read.length <= silentReadings)
        return reply({ serverContent: { generationComplete: true } });
      const voice = Buffer.alloc(secondsOfVoice * 48000);
      for (let at = 0; at < voice.length; at += 2)
        voice.writeInt16LE(Math.round(6000 * Math.sin(at / 20)), at);
      reply({
        serverContent: {
          modelTurn: {
            parts: [
              { inlineData: { data: voice.toString('base64'), mimeType: 'audio/pcm;rate=24000' } },
            ],
          },
        },
      });
      reply({ serverContent: { generationComplete: true } });
      setTimeout(() => reply({ serverContent: { turnComplete: true } }), secondsOfVoice * 1000);
    });
  });
  return google;
}

export const talk = (page: Page, on: boolean) =>
  page.evaluate((value) => (window as unknown as Talker).talk(value), on);
export const status = (page: Page, text: string) =>
  page.getByRole('status').filter({ hasText: text });
