/** One connection to the Gemini Live API, opened with a one-use token from the backend. */

const OPEN_TIMEOUT_MS = 8000;

export interface LiveContent {
  interimInputTranscription?: { text?: string };
  inputTranscription?: { text?: string };
  modelTurn?: { parts?: { inlineData?: { data: string; mimeType: string } }[] };
  /** All audio was sent. `turnComplete` only follows when that audio would be over. */
  generationComplete?: boolean;
}

/** The interviewers sound like the person in the room. */
export type VoiceGender = 'female' | 'male';

export interface LiveOptions {
  kind: 'listen' | 'speak';
  voice?: VoiceGender;
  language: 'vi' | 'en';
  sessionId?: string;
}

export interface LiveConnection {
  send: (input: Record<string, unknown>) => void;
  close: () => void;
  isOpen: () => boolean;
  /** False when so little of its 10 minutes is left that the next answer needs a new one. */
  isFresh: () => boolean;
}

export async function openLive(
  { kind, language, sessionId, voice }: LiveOptions,
  onContent: (content: LiveContent) => void,
  onClose: () => void,
): Promise<LiveConnection> {
  const response = await fetch('/api/v1/interviews/speech/live', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ kind, language, session_id: sessionId, voice }),
    signal: AbortSignal.timeout(OPEN_TIMEOUT_MS),
  });
  if (!response.ok) throw new Error(`No live speech (${response.status})`);
  const { url, setup } = (await response.json()) as { url: string; setup: unknown };

  const socket = new WebSocket(url);
  socket.binaryType = 'arraybuffer'; // Google sends its JSON as binary frames.
  const openedAt = performance.now();
  const age = () => performance.now() - openedAt;
  await new Promise<void>((resolve, reject) => {
    const timer = setTimeout(() => fail(), OPEN_TIMEOUT_MS);
    const fail = () => {
      clearTimeout(timer);
      socket.onclose = null;
      socket.close();
      reject(new Error('The live speech service did not answer'));
    };
    let ready = false;
    socket.onopen = () => socket.send(JSON.stringify({ setup }));
    socket.onclose = () => (ready ? onClose() : fail());
    socket.onmessage = (event: MessageEvent<string | ArrayBuffer>) => {
      const text =
        typeof event.data === 'string' ? event.data : new TextDecoder().decode(event.data);
      const message = JSON.parse(text) as { setupComplete?: unknown; serverContent?: LiveContent };
      if (message.setupComplete) {
        ready = true;
        clearTimeout(timer);
        resolve();
      }
      if (message.serverContent) onContent(message.serverContent);
    };
  });
  return {
    send: (input) => {
      if (socket.readyState === WebSocket.OPEN)
        socket.send(JSON.stringify({ realtimeInput: input }));
    },
    close: () => {
      socket.onclose = null;
      socket.onmessage = null;
      socket.close();
    },
    isOpen: () => socket.readyState === WebSocket.OPEN,
    isFresh: () => socket.readyState === WebSocket.OPEN && age() < 5 * 60_000,
  };
}
