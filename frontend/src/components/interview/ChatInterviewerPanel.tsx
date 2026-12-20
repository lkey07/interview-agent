'use client';

import { useT, type Message, type Translate } from '@/lib/i18n';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AlertCircle, Mic, MicOff, Send, Square, Volume2 } from 'lucide-react';
import { LiveTrace, TraceDisclosure } from '@/components/interview/TraceDisclosure';
import { speechLocale } from '@/lib/interview-options';
import { AnswerInputMode, ChatMessage, Citation, TraceStep } from '@/types/interview';
import { recordingToWav } from '@/lib/wav';
import { BROWSER_SPEECH, serverHandles, type SpeechCapabilities } from '@/lib/speech';

/** Longest single recording sent for server transcription (the backend accepts about 4 min). */
const MAX_RECORD_MS = 3 * 60 * 1000;

/** Shown instead of reading a question with a voice of another language. */
const MISSING_VOICE: { vi: Message; en: string } = {
  vi: 'Máy này chưa có giọng đọc tiếng Việt nên câu hỏi không được đọc thành tiếng (đọc bằng giọng tiếng Anh sẽ sai). Bạn có thể cài giọng tiếng Việt trong cài đặt ngôn ngữ của hệ điều hành, hoặc dùng Microsoft Edge.',
  en: 'This device has no English voice installed, so questions are not read aloud. You can install one in your system language settings.',
};

/** The question an answer responds to goes along as context for technical terms. */
const MAX_PROMPT_CHARS = 1000;

/** The voice that reads this language best: exact tag, then same language, local voices first. */
function pickVoice(voices: SpeechSynthesisVoice[], tag: string): SpeechSynthesisVoice | null {
  const normalizedTag = tag.replace('_', '-').toLowerCase();
  const language = normalizedTag.split('-')[0];
  const matches = voices.filter((voice) =>
    voice.lang.replace('_', '-').toLowerCase().startsWith(language),
  );
  const rank = (voice: SpeechSynthesisVoice) =>
    (voice.lang.replace('_', '-').toLowerCase() === normalizedTag ? 0 : 2) +
    (voice.localService ? 0 : 1);
  return matches.sort((a, b) => rank(a) - rank(b))[0] ?? null;
}

/** Encode UTF-8 prompt to base64 for X-Speech-Prompt header (keeps questions out of URL logs). */
function encodePromptHeader(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let binary = '';
  for (let i = 0; i < bytes.length; i += 1) binary += String.fromCharCode(bytes[i]);
  return btoa(binary);
}

const CITATION_LABELS: Record<Citation['kind'], string> = {
  cv: 'CV',
  jd: 'JD',
  readme: 'GitHub',
  code: 'GitHub',
};

/** Shared default: a new object on every render would re-run the scroll effect each time. */
const NO_TRACES: Record<string, TraceStep[]> = {};

/** Repository and README section or file of a GitHub citation, without the generic prefix. */
function citationContext(citation: Citation): string | null {
  return citation.label ? citation.label.replace(/^GitHub (README|code) · /, '') : null;
}

/** Only links the backend builds to README lines on github.com are opened. */
function citationLink(citation: Citation): string | null {
  return citation.url && citation.url.startsWith('https://github.com/') ? citation.url : null;
}

/** The candidate's own code a question is about: always visible, because answering needs it. */
function QuestionCode({ citation }: { citation: Citation }) {
  const t = useT();
  const link = citationLink(citation);
  return (
    <figure className="overflow-hidden rounded-lg border border-border-strong">
      <figcaption className="flex flex-wrap items-center justify-between gap-x-3 border-b border-border-strong bg-item-hover px-3 py-1.5 text-xs text-muted">
        <span className="[overflow-wrap:anywhere]">{citationContext(citation)}</span>
        {link && (
          <a
            href={link}
            target="_blank"
            rel="noopener noreferrer"
            className="underline underline-offset-2 hover:text-foreground"
          >
            {t('Xem trên GitHub ↗')}
          </a>
        )}
      </figcaption>
      <pre
        tabIndex={0}
        aria-label={t('Đoạn mã của câu hỏi')}
        className="max-h-80 overflow-auto p-3 font-mono text-xs leading-relaxed text-foreground"
      >
        {citation.code}
      </pre>
    </figure>
  );
}

type RecognitionAlternative = { transcript: string };
type RecognitionResult = { 0: RecognitionAlternative; isFinal: boolean };
type RecognitionEvent = { results: ArrayLike<RecognitionResult> };
type RecognitionErrorEvent = { error: string };

interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: RecognitionEvent) => void) | null;
  onerror: ((event: RecognitionErrorEvent) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type SpeechRecognitionConstructor = new () => SpeechRecognitionLike;
type SpeechWindow = Window & {
  SpeechRecognition?: SpeechRecognitionConstructor;
  webkitSpeechRecognition?: SpeechRecognitionConstructor;
};

interface ChatInterviewerPanelProps {
  messages: ChatMessage[];
  /** inputMode is 'voice' when any part of the answer came from speech recognition. */
  onSendMessage: (text: string, inputMode: AnswerInputMode) => Promise<boolean>;
  guardWarning?: string | null;
  onClearGuardWarning?: () => void;
  isStreaming: boolean;
  voiceInputAllowed: boolean;
  /** Session language; recognition and reading follow it. */
  language?: 'vi' | 'en';
  /** Where speech runs (backend capabilities); the browser does what the server does not. */
  speech?: SpeechCapabilities;
  /** Attaches server speech calls to this session in the usage trace. */
  sessionId?: string;
  /** False while user views another tab (coding/report); stops audio/mic cleanly. */
  active?: boolean;
  disabled?: boolean;
  paused?: boolean;
  children?: React.ReactNode;
  /** Folded trace steps by turn id. */
  traces?: Record<string, TraceStep[]>;
  /** Turn whose POST is pending; its trace replaces the wait line. */
  liveTurnId?: string | null;
  /** Last turn that failed, so its trace stays reachable next to the error. */
  failedTurnId?: string | null;
}

function recognitionErrorMessage(error: string, t: Translate): string {
  if (error === 'not-allowed' || error === 'service-not-allowed')
    return t('Chưa được cấp quyền dùng micro. Hãy cho phép micro trong cài đặt trình duyệt.');
  if (error === 'no-speech') return t('Chưa nhận được giọng nói. Hãy thử nói lại.');
  if (error === 'audio-capture') return t('Không tìm thấy micro trên thiết bị này.');
  if (error === 'network') return t('Dịch vụ nhận dạng giọng nói không kết nối được.');
  return t('Không thể nhận dạng giọng nói. Bạn có thể chuyển sang nhập văn bản.');
}

function renderInlineCode(text: string) {
  const parts = text.split(/(`[^`\n]+`)/g);
  if (parts.length === 1) return text;
  return parts.map((part, idx) =>
    part.startsWith('`') && part.endsWith('`') && part.length > 2 ? (
      <code
        key={idx}
        className="rounded bg-secondary px-1.5 py-0.5 font-mono text-[0.9em] text-foreground"
      >
        {part.slice(1, -1)}
      </code>
    ) : (
      part
    ),
  );
}

export const ChatInterviewerPanel: React.FC<ChatInterviewerPanelProps> = ({
  messages,
  onSendMessage,
  guardWarning = null,
  onClearGuardWarning,
  isStreaming,
  voiceInputAllowed,
  language = 'vi',
  speech = BROWSER_SPEECH,
  sessionId,
  active = true,
  disabled = false,
  paused = false,
  children,
  traces = NO_TRACES,
  liveTurnId = null,
  failedTurnId = null,
}) => {
  const t = useT();
  const [input, setInput] = useState('');
  const [draftRead, setDraftRead] = useState(false);
  const answerRef = useRef<HTMLTextAreaElement>(null);
  const draftKey = `interview-draft-${sessionId}`;

  // An answer in progress survives a reload or a closed tab's "reopen".
  useEffect(() => {
    setInput(sessionStorage.getItem(draftKey) ?? '');
    setDraftRead(true);
  }, [draftKey]);
  useEffect(() => {
    if (!draftRead) return;
    if (input) sessionStorage.setItem(draftKey, input);
    else sessionStorage.removeItem(draftKey);
  }, [draftRead, draftKey, input]);

  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [voiceMode, setVoiceMode] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [browserCanRecognize, setBrowserCanRecognize] = useState(false);
  const [browserCanSpeak, setBrowserCanSpeak] = useState(false);
  const [canRecord, setCanRecord] = useState(false);
  const [secureContext, setSecureContext] = useState(true);
  const [startingMic, setStartingMic] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [hasPendingRecording, setHasPendingRecording] = useState(false);
  const [preparingAudio, setPreparingAudio] = useState(false);
  // Server speech needs the speech consent too; without it the browser voices still read aloud.
  // Each side runs on the server only for the languages its provider supports.
  const serverStt = voiceInputAllowed && serverHandles(speech.stt, language);
  const serverTts = voiceInputAllowed && serverHandles(speech.tts, language);
  const canRecognize = serverStt ? canRecord : browserCanRecognize;
  const canSpeak = serverTts || browserCanSpeak;
  const [speakingMessageId, setSpeakingMessageId] = useState<string | null>(null);
  const [voice, setVoice] = useState<SpeechSynthesisVoice | null>(null);
  const [voicesLoaded, setVoicesLoaded] = useState(false);
  const speechLang = speechLocale(language);
  // Set once recognition fills the box for the current answer; cleared when it is sent.
  const spokenAnswerRef = useRef(false);
  const [openCitation, setOpenCitation] = useState<string | null>(null);
  const messageFeedRef = useRef<HTMLOListElement>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const speechBaseRef = useRef('');
  const spokenMessageIdRef = useRef<string | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const pendingRecordingRef = useRef<Blob | null>(null);
  const startingMicRef = useRef(false);
  const mountedRef = useRef(true);
  const voiceModeRef = useRef(voiceMode);
  const pausedRef = useRef(paused);
  const activeRef = useRef(active);
  // Set when a recording must be dropped instead of transcribed (pause, switch to text).
  const discardRecordingRef = useRef(false);
  const autoStopRef = useRef<number | null>(null);
  const speechKeepAliveRef = useRef<number | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const audioUrlRef = useRef<string | null>(null);
  const ttsAbortRef = useRef<AbortController | null>(null);
  // Bumped on every play or stop, so a reply that arrives late never starts playing.
  const speakTokenRef = useRef(0);

  voiceModeRef.current = voiceMode;
  pausedRef.current = paused;
  activeRef.current = active;

  const clearSpeechKeepAlive = useCallback(() => {
    if (speechKeepAliveRef.current !== null) {
      window.clearInterval(speechKeepAliveRef.current);
      speechKeepAliveRef.current = null;
    }
  }, []);

  const stopAudio = useCallback(() => {
    ttsAbortRef.current?.abort();
    ttsAbortRef.current = null;
    audioRef.current?.pause();
    audioRef.current = null;
    if (audioUrlRef.current) URL.revokeObjectURL(audioUrlRef.current);
    audioUrlRef.current = null;
  }, []);

  const dropRecording = useCallback(() => {
    discardRecordingRef.current = true;
    if (autoStopRef.current !== null) {
      window.clearTimeout(autoStopRef.current);
      autoStopRef.current = null;
    }
    if (recorderRef.current?.state === 'recording') recorderRef.current.stop();
    recorderRef.current = null;
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    chunksRef.current = [];
    pendingRecordingRef.current = null;
    setHasPendingRecording(false);
    setIsListening(false);
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    const speechWindow = window as SpeechWindow;
    setSecureContext(window.isSecureContext);
    setBrowserCanRecognize(
      Boolean(speechWindow.SpeechRecognition || speechWindow.webkitSpeechRecognition),
    );
    setBrowserCanSpeak('speechSynthesis' in window && 'SpeechSynthesisUtterance' in window);
    setCanRecord(
      Boolean(navigator.mediaDevices?.getUserMedia) && typeof MediaRecorder !== 'undefined',
    );
    return () => {
      mountedRef.current = false;
      clearSpeechKeepAlive();
      recognitionRef.current?.abort();
      window.speechSynthesis?.cancel();
      dropRecording();
      stopAudio();
    };
  }, [clearSpeechKeepAlive, dropRecording, stopAudio]);

  // Voices load asynchronously in most browsers; pick one whenever the list changes.
  useEffect(() => {
    if (!('speechSynthesis' in window)) return;
    const update = () => {
      const voices = window.speechSynthesis.getVoices();
      setVoice(pickVoice(voices, speechLang));
      setVoicesLoaded(voices.length > 0);
    };
    update();
    window.speechSynthesis.addEventListener('voiceschanged', update);
    return () => window.speechSynthesis.removeEventListener('voiceschanged', update);
  }, [speechLang]);

  const noVoice = language === 'vi' ? t(MISSING_VOICE.vi) : MISSING_VOICE.en;
  const missingVoice = !serverTts && browserCanSpeak && voicesLoaded && !voice ? noVoice : null;

  useEffect(() => {
    const messageFeed = messageFeedRef.current;
    if (messageFeed) messageFeed.scrollTo({ top: messageFeed.scrollHeight, behavior: 'smooth' });
  }, [messages, isStreaming, traces]);

  const browserSpeak = useCallback(
    (text: string, messageId: string) => {
      if (!('speechSynthesis' in window)) {
        setVoiceError(t('Trình duyệt này chưa hỗ trợ phát giọng nói.'));
        return;
      }
      window.speechSynthesis.cancel();
      clearSpeechKeepAlive();
      // Never read with a voice of another language: the default voice is often English and
      // mispronounces every Vietnamese word. Voices may load late, so look again here.
      const chosen = voice ?? pickVoice(window.speechSynthesis.getVoices(), speechLang);
      if (!chosen) {
        setVoiceError(noVoice);
        return;
      }
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = speechLang;
      utterance.voice = chosen;
      utterance.onstart = () => {
        setSpeakingMessageId(messageId);
        // Work around Chrome silently stalling speechSynthesis utterances after ~15 seconds.
        clearSpeechKeepAlive();
        speechKeepAliveRef.current = window.setInterval(() => {
          if (window.speechSynthesis.speaking && !window.speechSynthesis.paused) {
            window.speechSynthesis.pause();
            window.speechSynthesis.resume();
          } else {
            clearSpeechKeepAlive();
          }
        }, 10_000);
      };
      utterance.onend = () => {
        clearSpeechKeepAlive();
        setSpeakingMessageId((current) => (current === messageId ? null : current));
      };
      utterance.onerror = (event) => {
        clearSpeechKeepAlive();
        setSpeakingMessageId((current) => (current === messageId ? null : current));
        if (event.error === 'not-allowed') {
          setVoiceError(t('Trình duyệt chặn tự phát âm thanh. Hãy bấm "Nghe câu hỏi" để nghe.'));
        } else if (event.error !== 'canceled' && event.error !== 'interrupted') {
          setVoiceError(t('Không thể phát giọng nói. Bạn có thể đọc câu hỏi trên màn hình.'));
        }
      };
      window.speechSynthesis.speak(utterance);
    },
    [clearSpeechKeepAlive, noVoice, speechLang, t, voice],
  );

  /** The server reads the question; on failure a browser voice of the same language does. */
  const serverSpeak = useCallback(
    async (text: string, messageId: string) => {
      const token = ++speakTokenRef.current;
      clearSpeechKeepAlive();
      window.speechSynthesis?.cancel();
      stopAudio();
      const abort = new AbortController();
      ttsAbortRef.current = abort;
      setSpeakingMessageId(messageId);
      setPreparingAudio(true);
      const finished = () =>
        setSpeakingMessageId((current) => (current === messageId ? null : current));
      let serverMessage = '';
      try {
        const response = await fetch('/api/v1/interviews/speech/synthesize', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text, language, session_id: sessionId }),
          signal: abort.signal,
        });
        if (!response.ok) {
          const data = await response.json().catch(() => ({}));
          serverMessage = typeof data.message === 'string' ? data.message : '';
          throw new Error('synthesize failed');
        }
        const url = URL.createObjectURL(await response.blob());
        if (token !== speakTokenRef.current) {
          URL.revokeObjectURL(url);
          return;
        }
        setPreparingAudio(false);
        const audio = new Audio(url);
        audioRef.current = audio;
        audioUrlRef.current = url;
        audio.onended = () => {
          if (audioRef.current === audio) stopAudio();
          finished();
        };
        audio.onerror = () => {
          if (audioRef.current === audio) stopAudio();
          finished();
          setVoiceError(
            t('Không thể phát âm thanh câu hỏi. Bạn có thể bấm "Nghe câu hỏi" để thử lại.'),
          );
        };
        await audio.play();
      } catch (error) {
        if (token !== speakTokenRef.current) return;
        stopAudio();
        finished();
        if (error instanceof DOMException && error.name === 'NotAllowedError') {
          setVoiceError(t('Trình duyệt chặn tự phát âm thanh. Hãy bấm "Nghe câu hỏi" để nghe.'));
          return;
        }
        if (error instanceof DOMException && error.name === 'AbortError') return;
        if (browserCanSpeak) browserSpeak(text, messageId);
        else
          setVoiceError(
            serverMessage || t('Không thể phát giọng nói. Bạn có thể đọc câu hỏi trên màn hình.'),
          );
      } finally {
        if (token === speakTokenRef.current) setPreparingAudio(false);
      }
    },
    [browserCanSpeak, browserSpeak, clearSpeechKeepAlive, language, sessionId, stopAudio, t],
  );

  const speakText = useCallback(
    (text: string, messageId: string) =>
      serverTts ? void serverSpeak(text, messageId) : browserSpeak(text, messageId),
    [browserSpeak, serverSpeak, serverTts],
  );

  const stopSpeaking = useCallback(() => {
    speakTokenRef.current += 1;
    clearSpeechKeepAlive();
    setPreparingAudio(false);
    stopAudio();
    window.speechSynthesis?.cancel();
    setSpeakingMessageId(null);
  }, [clearSpeechKeepAlive, stopAudio]);

  useEffect(() => {
    if (paused || !active) {
      recognitionRef.current?.abort();
      dropRecording();
      stopSpeaking();
      return;
    }
    if (!voiceMode || !canSpeak) return;
    const latestAgentMessage = [...messages]
      .reverse()
      .find((message) => message.sender === 'agent');
    if (!latestAgentMessage || spokenMessageIdRef.current === latestAgentMessage.id) return;
    spokenMessageIdRef.current = latestAgentMessage.id;
    speakText(latestAgentMessage.text, latestAgentMessage.id);
  }, [messages, paused, active, voiceMode, canSpeak, speakText, dropRecording, stopSpeaking]);

  /** Server transcription: the recording is re-encoded as WAV, sent once and kept only in RAM on error for retry. */
  const transcribeRecording = async (recording: Blob) => {
    if (recording.size === 0) {
      setVoiceError(t('Chưa nhận được giọng nói. Hãy thử nói lại.'));
      return;
    }
    pendingRecordingRef.current = recording;
    setHasPendingRecording(false);
    setTranscribing(true);
    setVoiceError(null);
    try {
      const wav = await recordingToWav(recording);
      const params = new URLSearchParams({ language });
      if (sessionId) params.set('session_id', sessionId);
      const question = [...messages].reverse().find((message) => message.sender === 'agent');
      const headers: Record<string, string> = { 'Content-Type': 'audio/wav' };
      if (question) {
        headers['X-Speech-Prompt'] = encodePromptHeader(question.text.slice(0, MAX_PROMPT_CHARS));
      }
      const response = await fetch(`/api/v1/interviews/speech/transcribe?${params}`, {
        method: 'POST',
        headers,
        body: wav,
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.message || '');
      const transcript = typeof data.text === 'string' ? data.text.trim() : '';
      if (!transcript) {
        pendingRecordingRef.current = null;
        setVoiceError(t('Chưa nhận được giọng nói. Hãy thử nói lại.'));
        return;
      }
      pendingRecordingRef.current = null;
      spokenAnswerRef.current = true;
      setInput([speechBaseRef.current, transcript].filter(Boolean).join(' '));
    } catch (error) {
      setHasPendingRecording(true);
      setVoiceError(
        error instanceof Error && error.message
          ? error.message
          : t(
              'Không thể chép giọng nói. Bạn có thể bấm "Thử chép lại", nói lại hoặc nhập bằng văn bản.',
            ),
      );
    } finally {
      setTranscribing(false);
    }
  };

  const startRecording = async () => {
    if (startingMicRef.current || recorderRef.current) return;
    if (!window.isSecureContext) {
      setVoiceError(
        t(
          'Thu âm yêu cầu kết nối HTTPS (hoặc localhost). Bạn vẫn có thể trả lời bằng văn bản hoặc nghe câu hỏi.',
        ),
      );
      return;
    }
    startingMicRef.current = true;
    setStartingMic(true);
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (error) {
      setVoiceError(
        error instanceof DOMException && error.name === 'NotAllowedError'
          ? t('Chưa được cấp quyền dùng micro. Hãy cho phép micro trong cài đặt trình duyệt.')
          : t('Không tìm thấy micro trên thiết bị này.'),
      );
      return;
    } finally {
      startingMicRef.current = false;
      if (mountedRef.current) setStartingMic(false);
    }
    // User left voice mode, paused, switched tab or unmounted while the mic permission prompt was open.
    if (!mountedRef.current || !voiceModeRef.current || pausedRef.current || !activeRef.current) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }
    stopSpeaking();
    speechBaseRef.current = input.trim();
    pendingRecordingRef.current = null;
    setHasPendingRecording(false);
    setVoiceError(null);
    let recorder: MediaRecorder;
    try {
      recorder = new MediaRecorder(stream);
      chunksRef.current = [];
      discardRecordingRef.current = false;
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunksRef.current.push(event.data);
      };
      recorder.onstop = () => {
        stream.getTracks().forEach((track) => track.stop());
        if (autoStopRef.current !== null) window.clearTimeout(autoStopRef.current);
        autoStopRef.current = null;
        recorderRef.current = null;
        streamRef.current = null;
        setIsListening(false);
        const recording = new Blob(chunksRef.current, { type: recorder.mimeType });
        chunksRef.current = [];
        if (!discardRecordingRef.current) void transcribeRecording(recording);
      };
      recorder.start();
    } catch {
      stream.getTracks().forEach((track) => track.stop());
      setVoiceError(
        t('Không thể bắt đầu thu âm trên trình duyệt này. Bạn có thể nhập bằng văn bản.'),
      );
      return;
    }
    recorderRef.current = recorder;
    streamRef.current = stream;
    setIsListening(true);
    autoStopRef.current = window.setTimeout(() => {
      if (recorder.state === 'recording') recorder.stop();
    }, MAX_RECORD_MS);
  };

  const startListening = () => {
    if (!voiceInputAllowed) {
      setVoiceError(t('Hãy cho phép dùng micro ở bước chuẩn bị phiên trước khi chọn giọng nói.'));
      return;
    }
    if (!window.isSecureContext) {
      setVoiceError(
        t(
          'Thu âm yêu cầu kết nối HTTPS (hoặc localhost). Bạn vẫn có thể trả lời bằng văn bản hoặc nghe câu hỏi.',
        ),
      );
      return;
    }
    if (serverStt) {
      void startRecording();
      return;
    }
    const speechWindow = window as SpeechWindow;
    const Recognition = speechWindow.SpeechRecognition || speechWindow.webkitSpeechRecognition;
    if (!Recognition) {
      setVoiceError(
        t('Trình duyệt này chưa hỗ trợ nhập bằng giọng nói. Bạn vẫn có thể trả lời bằng văn bản.'),
      );
      return;
    }

    const recognition = new Recognition();
    recognition.lang = speechLang;
    recognition.continuous = true;
    recognition.interimResults = true;
    stopSpeaking();
    speechBaseRef.current = input.trim();
    setVoiceError(null);
    recognition.onresult = (event) => {
      const transcript = Array.from(event.results)
        .map((result) => result[0].transcript)
        .join(' ')
        .trim();
      if (transcript) spokenAnswerRef.current = true;
      setInput([speechBaseRef.current, transcript].filter(Boolean).join(' '));
    };
    recognition.onerror = (event) => setVoiceError(recognitionErrorMessage(event.error, t));
    recognition.onend = () => {
      setIsListening(false);
      recognitionRef.current = null;
    };

    try {
      recognition.start();
      recognitionRef.current = recognition;
      setIsListening(true);
    } catch {
      setVoiceError(
        t('Không thể bật micro lúc này. Hãy thử lại hoặc nhập câu trả lời bằng văn bản.'),
      );
    }
  };

  const stopListening = () => {
    if (recorderRef.current?.state === 'recording') {
      recorderRef.current.stop(); // onstop sends the recording for transcription
      return;
    }
    recognitionRef.current?.stop();
    setIsListening(false);
  };

  const selectTextMode = () => {
    if (recorderRef.current) dropRecording();
    else if (isListening) stopListening();
    pendingRecordingRef.current = null;
    setHasPendingRecording(false);
    stopSpeaking();
    if (!input.trim()) spokenAnswerRef.current = false;
    setVoiceMode(false);
    setVoiceError(null);
  };

  const selectVoiceMode = () => {
    if (!voiceInputAllowed) {
      setVoiceError(t('Hãy cho phép dùng micro ở bước chuẩn bị phiên để bật giọng nói.'));
      return;
    }
    if (!secureContext) {
      setVoiceError(
        t(
          'Thu âm yêu cầu kết nối HTTPS (hoặc localhost). Bạn vẫn có thể trả lời bằng văn bản hoặc nghe câu hỏi.',
        ),
      );
      return;
    }
    if (!canRecognize) {
      setVoiceError(
        serverStt
          ? t('Trình duyệt này chưa hỗ trợ thu âm. Bạn vẫn có thể nghe câu hỏi bằng nút Nghe.')
          : canSpeak
            ? t(
                'Trình duyệt này chưa hỗ trợ nhập bằng giọng nói. Bạn vẫn có thể nghe câu hỏi bằng nút Nghe.',
              )
            : t(
                'Trình duyệt này chưa hỗ trợ nhập hoặc phát giọng nói. Bạn có thể tiếp tục bằng văn bản.',
              ),
      );
      return;
    }
    setVoiceError(null);
    setVoiceMode(true);
  };

  // With a keyboard at hand, the next answer can be typed right away. On a phone this would open
  // the on-screen keyboard over the question.
  useEffect(() => {
    if (active && !disabled && !isStreaming && !voiceMode && matchMedia('(pointer: fine)').matches)
      answerRef.current?.focus({ preventScroll: true });
  }, [active, disabled, isStreaming, voiceMode]);

  const handleSend = async () => {
    if (!input.trim() || isStreaming || disabled || transcribing) return;
    if (isListening) {
      stopListening();
      return;
    }
    stopSpeaking();
    pendingRecordingRef.current = null;
    setHasPendingRecording(false);
    onClearGuardWarning?.();

    const currentInput = input.trim();
    const inputMode: AnswerInputMode = spokenAnswerRef.current ? 'voice' : 'text';
    setInput('');
    if (await onSendMessage(currentInput, inputMode)) spokenAnswerRef.current = false;
    else setInput(currentInput);
  };

  return (
    <div className="ui-card rise-in flex h-[min(68vh,720px)] min-h-[540px] flex-col overflow-hidden sm:h-[min(74vh,820px)]">
      <ol
        ref={messageFeedRef}
        aria-label={t('Cuộc hội thoại')}
        className="flex-1 space-y-6 overflow-y-auto px-4 py-5 sm:px-6 sm:py-6"
      >
        {messages.map((message) => {
          const isAgent = message.sender === 'agent';
          return (
            <li
              key={message.id}
              className={
                isAgent
                  ? 'max-w-[68ch] space-y-2'
                  : 'ml-auto flex w-fit max-w-[85%] flex-col items-end gap-1 sm:max-w-[75%]'
              }
            >
              {isAgent ? (
                <>
                  <p className="text-xs font-semibold text-muted">{t('Người phỏng vấn AI')}</p>
                  <p className="whitespace-pre-wrap text-pretty text-base leading-relaxed text-foreground [overflow-wrap:anywhere]">
                    {renderInlineCode(message.text)}
                  </p>
                  {message.referencedSpan && (
                    <p className="text-[13px] leading-relaxed text-muted [overflow-wrap:anywhere]">
                      {t('Đào sâu từ câu trả lời trước: “{0}”', message.referencedSpan)}
                    </p>
                  )}
                  {message.citations
                    ?.filter((citation) => citation.code)
                    .map((citation, index) => (
                      <QuestionCode key={index} citation={citation} />
                    ))}
                  {message.citations && message.citations.length > 0 && (
                    <ul className="flex flex-wrap gap-1.5">
                      {message.citations.map((citation, index) => {
                        if (citation.code) return null;
                        const citationId = `${message.id}-${index}`;
                        const isOpen = openCitation === citationId;
                        const context = citationContext(citation);
                        const link = citationLink(citation);
                        return (
                          <li key={citationId} className="min-w-0 max-w-full">
                            <button
                              type="button"
                              onClick={() => setOpenCitation(isOpen ? null : citationId)}
                              aria-expanded={isOpen}
                              className={`rounded-xl border border-border-strong px-2.5 py-1 text-left text-xs text-muted transition-colors hover:bg-item-hover ${
                                isOpen
                                  ? 'block w-full whitespace-pre-wrap bg-item-hover leading-relaxed [overflow-wrap:anywhere]'
                                  : 'block max-w-[32ch] truncate bg-surface'
                              }`}
                            >
                              <span className="font-medium text-foreground">
                                {CITATION_LABELS[citation.kind] ?? citation.kind}
                                {context && ` · ${context}`}
                              </span>{' '}
                              “{citation.quote}”
                            </button>
                            {isOpen && link && (
                              <a
                                href={link}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="mt-1 inline-block px-2.5 text-xs text-muted underline underline-offset-2 hover:text-foreground"
                              >
                                {t('Xem đoạn này trên GitHub ↗')}
                              </a>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  )}
                  <div className="flex flex-wrap items-start gap-x-5">
                    {canSpeak && (
                      <button
                        type="button"
                        onClick={() =>
                          speakingMessageId === message.id
                            ? stopSpeaking()
                            : speakText(message.text, message.id)
                        }
                        className={`inline-flex min-h-9 items-center gap-2 rounded text-[13px] underline-offset-4 hover:underline ${
                          speakingMessageId === message.id
                            ? 'text-primary'
                            : 'text-muted hover:text-foreground'
                        }`}
                        aria-label={
                          speakingMessageId === message.id
                            ? t('Dừng đọc câu hỏi')
                            : t('Nghe câu hỏi')
                        }
                      >
                        {speakingMessageId === message.id ? (
                          <Square className="h-3.5 w-3.5 fill-current" aria-hidden="true" />
                        ) : (
                          <Volume2 className="h-4 w-4" aria-hidden="true" />
                        )}
                        {speakingMessageId === message.id ? t('Dừng đọc') : t('Nghe câu hỏi')}
                      </button>
                    )}
                    {message.traceTurnId && traces[message.traceTurnId] && (
                      <TraceDisclosure steps={traces[message.traceTurnId]} />
                    )}
                  </div>
                </>
              ) : (
                <>
                  <span className="inline-flex items-center gap-1 text-xs font-semibold text-muted">
                    {t('Bạn')}
                    {message.spoken && (
                      <span className="inline-flex items-center gap-0.5 font-normal">
                        · <Mic className="h-3 w-3" aria-hidden="true" />{' '}
                        {t('trả lời bằng giọng nói')}
                      </span>
                    )}
                  </span>
                  <p className="max-w-full whitespace-pre-wrap rounded-2xl rounded-tr-md bg-primary-light px-4 py-3 text-base leading-relaxed text-foreground [overflow-wrap:anywhere]">
                    {message.text}
                  </p>
                </>
              )}
            </li>
          );
        })}
        {isStreaming && (
          <LiveTrace
            key={liveTurnId ?? 'pending'}
            steps={(liveTurnId && traces[liveTurnId]) || []}
          />
        )}
        {!isStreaming && failedTurnId && traces[failedTurnId] && (
          <li className="max-w-[68ch]">
            <TraceDisclosure steps={traces[failedTurnId]} failed />
          </li>
        )}
      </ol>

      {guardWarning && (
        <div
          role="alert"
          className="mx-3 mb-3 flex items-start gap-2.5 rounded-xl border border-danger bg-danger-bg px-3.5 py-2.5 text-sm text-danger sm:mx-4"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{guardWarning}</span>
        </div>
      )}

      {children || (
        <div className="space-y-2.5 border-t border-border-strong bg-surface p-3 sm:p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div
              className="inline-flex rounded-lg bg-secondary p-1"
              role="group"
              aria-label={t('Cách trả lời')}
            >
              <button
                type="button"
                onClick={selectTextMode}
                aria-pressed={!voiceMode}
                className={`inline-flex min-h-9 items-center gap-2 rounded-md px-3 text-sm font-medium transition-colors ${voiceMode ? 'text-muted hover:text-foreground' : 'bg-surface text-foreground'}`}
              >
                {t('Văn bản')}
              </button>
              <button
                type="button"
                onClick={selectVoiceMode}
                aria-pressed={voiceMode}
                className={`inline-flex min-h-9 items-center gap-2 rounded-md px-3 text-sm font-medium transition-colors ${voiceMode ? 'bg-surface text-foreground' : 'text-muted hover:text-foreground'}`}
              >
                <Mic className="h-4 w-4" aria-hidden="true" />
                {t('Giọng nói')}
              </button>
            </div>
          </div>

          {voiceMode && (
            <div
              aria-live="polite"
              className="flex flex-wrap items-center justify-between gap-2 text-[13px] text-muted"
            >
              <span className="min-w-0 flex-1 basis-56">
                {transcribing
                  ? t('Đang chép giọng nói thành chữ…')
                  : preparingAudio
                    ? t('Đang chuẩn bị giọng đọc câu hỏi…')
                    : isListening
                      ? serverStt
                        ? t('Đang ghi âm… nói xong thì bấm Dừng nghe để chép thành chữ.')
                        : t('Đang nghe… hãy nói câu trả lời của bạn.')
                      : t('Bạn có thể nói hoặc chỉnh sửa nội dung bên dưới trước khi gửi.')}
              </span>
              <button
                type="button"
                onClick={isListening ? stopListening : startListening}
                disabled={transcribing || startingMic}
                className={`ui-btn px-4 ${isListening ? 'ui-btn-danger' : 'ui-btn-secondary'}`}
              >
                {isListening ? (
                  <MicOff className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <Mic className="h-4 w-4" aria-hidden="true" />
                )}
                {startingMic
                  ? t('Đang mở micro…')
                  : isListening
                    ? t('Dừng nghe')
                    : t('Bắt đầu nói')}
              </button>
            </div>
          )}
          {voiceError && (
            <div
              role="status"
              className="flex flex-wrap items-center gap-2 text-[13px] leading-relaxed text-warning"
            >
              <span>{voiceError}</span>
              {hasPendingRecording && pendingRecordingRef.current && !transcribing && (
                <button
                  type="button"
                  onClick={() => {
                    if (pendingRecordingRef.current) {
                      void transcribeRecording(pendingRecordingRef.current);
                    }
                  }}
                  className="ui-btn ui-btn-secondary min-h-8 px-3 text-xs"
                >
                  {t('Thử chép lại')}
                </button>
              )}
            </div>
          )}
          {voiceMode && missingVoice && voiceError !== missingVoice && (
            <p className="text-[13px] leading-relaxed text-warning">{missingVoice}</p>
          )}

          <textarea
            ref={answerRef}
            value={input}
            onChange={(event) => {
              const next = event.target.value;
              setInput(next);
              if (!next.trim()) spokenAnswerRef.current = false;
              if (guardWarning) onClearGuardWarning?.();
            }}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey) {
                event.preventDefault();
                handleSend();
              }
            }}
            rows={3}
            readOnly={isListening || transcribing || isStreaming || disabled}
            aria-label={
              voiceMode
                ? isListening
                  ? t('Đang nhận dạng giọng nói')
                  : t('Bản chép câu trả lời, có thể chỉnh sửa')
                : t('Câu trả lời')
            }
            placeholder={
              voiceMode
                ? t('Bản chép giọng nói sẽ xuất hiện ở đây…')
                : t('Nhập câu trả lời của bạn…')
            }
            className="ui-field block resize-none bg-background text-base leading-relaxed read-only:cursor-default focus:bg-surface"
          />

          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <span className="text-xs text-muted">
              {isListening || transcribing
                ? t('Dừng nghe để hoàn tất bản chép trước khi gửi.')
                : t('Enter để gửi · Shift + Enter để xuống dòng')}
            </span>
            <button
              type="button"
              disabled={!input.trim() || isStreaming || isListening || transcribing || disabled}
              onClick={handleSend}
              className="ui-btn ui-btn-primary shrink-0 px-6"
            >
              <span>{t('Gửi câu trả lời')}</span>
              <Send className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
