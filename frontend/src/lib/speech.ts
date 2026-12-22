import type { Translate } from '@/lib/i18n';

/** Where speech runs, from /capabilities: each of STT and TTS is the browser or a server provider. */
export interface SpeechSide {
  mode: 'browser' | 'server';
  /** 'browser', 'gemini', or 'openai' (a server with OpenAI's audio API, e.g. the local models). */
  provider: string;
  /** Session languages the server handles; others fall back to the browser. */
  languages: Array<'vi' | 'en'>;
  /** True when audio or text leaves the deployment for a third-party service. */
  external: boolean;
}

export interface SpeechCapabilities {
  stt: SpeechSide;
  tts: SpeechSide;
  /** Real-time speech straight between the browser and Gemini; the two above are its fallback. */
  live: boolean;
}

const BROWSER_SIDE: SpeechSide = {
  mode: 'browser',
  provider: 'browser',
  languages: [],
  external: false,
};
export const BROWSER_SPEECH: SpeechCapabilities = {
  stt: BROWSER_SIDE,
  tts: BROWSER_SIDE,
  live: false,
};

function parseSide(value: unknown): SpeechSide {
  if (!value || typeof value !== 'object') return BROWSER_SIDE;
  const side = value as Record<string, unknown>;
  if (side.mode !== 'server') return BROWSER_SIDE;
  const languages = Array.isArray(side.languages)
    ? side.languages.filter((item): item is 'vi' | 'en' => item === 'vi' || item === 'en')
    : [];
  return {
    mode: 'server',
    provider: typeof side.provider === 'string' ? side.provider : 'server',
    languages,
    external: side.external === true,
  };
}

export function parseSpeechCapabilities(data: unknown): SpeechCapabilities {
  const speech = (data as { speech?: Record<string, unknown> } | null)?.speech;
  if (!speech || typeof speech !== 'object') return BROWSER_SPEECH;
  return {
    stt: parseSide(speech.stt),
    tts: parseSide(speech.tts),
    live: speech.live === true,
  };
}

/** False in browsers that cannot hold a call at all, whatever the server offers. */
export const canUseMicrophone = (): boolean =>
  window.isSecureContext &&
  Boolean(navigator.mediaDevices?.getUserMedia) &&
  typeof AudioWorkletNode !== 'undefined';

/** True when the server does this for the session language. */
export function serverHandles(side: SpeechSide, language: 'vi' | 'en'): boolean {
  return side.mode === 'server' && side.languages.includes(language);
}

function serviceName(side: SpeechSide, t: Translate): string {
  return side.provider === 'gemini'
    ? t('dịch vụ Google Gemini')
    : t('một dịch vụ giọng nói bên ngoài');
}

/** What a candidate agrees to by turning the microphone on, in one sentence. */
export function voiceConsentText({ stt, live }: SpeechCapabilities, t: Translate): string {
  if (live || (stt.mode === 'server' && stt.external))
    return t(
      'Giọng của bạn được gửi tới {0} để đổi thành chữ. Hệ thống không lưu bản ghi âm.',
      live ? t('dịch vụ Google Gemini') : serviceName(stt, t),
    );
  return stt.mode === 'server'
    ? t('Giọng của bạn được đổi thành chữ trên máy chủ của hệ thống và không được lưu lại.')
    : t(
        'Trình duyệt đổi giọng của bạn thành chữ và có thể gửi âm thanh tới dịch vụ của hãng trình duyệt. Hệ thống chỉ nhận phần chữ.',
      );
}

/** The audio terms of the consent notice, matching where speech actually runs. */
export function audioNotice(
  speech: SpeechCapabilities,
  t: Translate,
): { summary: string; detail: string } {
  const { stt, tts, live } = speech;
  const server = live || stt.mode === 'server' || tts.mode === 'server';
  const summary = server
    ? t(' chỉ thu âm khi bạn bật giọng nói và không lưu bản ghi âm, không quay hình;')
    : t(' không ghi âm, không quay hình;');

  const parts: string[] = [
    server
      ? t('Âm thanh: ứng dụng không quay hình.')
      : t('Âm thanh: ứng dụng không ghi âm và không quay hình.'),
    t('Camera, nếu bạn bật, chỉ hiện trên máy của bạn và không được gửi đi.'),
  ];
  if (live)
    parts.push(
      t(
        'Nếu bạn chọn nói chuyện, âm thanh từ micro đi thẳng từ trình duyệt của bạn tới dịch vụ Google Gemini để đổi thành chữ; hệ thống chỉ nhận phần chữ. Khi AI đang nói, micro vẫn mở để bạn có thể ngắt lời, nhưng âm thanh chỉ được gửi khi bạn lên tiếng. Câu hỏi cũng do Google Gemini đọc thành tiếng.',
      ),
      t('Khi kết nối đó bị lỗi, hệ thống dùng cách dự phòng sau.'),
    );
  if (stt.mode === 'server') {
    parts.push(
      stt.external
        ? t(
            'Nếu bạn bật giọng nói, mỗi đoạn bạn nói được gửi tới máy chủ của hệ thống và {0} để đổi thành chữ, rồi bỏ đi ngay; hệ thống không lưu bản ghi âm.',
            serviceName(stt, t),
          )
        : t(
            'Nếu bạn bật giọng nói, mỗi đoạn bạn nói được gửi tới máy chủ của hệ thống và đổi thành chữ ngay trên máy chủ đó, không gửi ra dịch vụ bên ngoài, rồi bỏ đi ngay; hệ thống không lưu bản ghi âm.',
          ),
    );
    if (stt.languages.length < 2)
      parts.push(
        t(
          'Với ngôn ngữ máy chủ chưa hỗ trợ, trình duyệt đổi giọng nói thành chữ và có thể gửi âm thanh tới dịch vụ của hãng trình duyệt.',
        ),
      );
  } else {
    parts.push(
      t(
        'Nếu bạn bật micro, trình duyệt đổi giọng nói thành chữ và có thể gửi âm thanh tới dịch vụ của hãng trình duyệt. Hệ thống chỉ nhận phần chữ.',
      ),
    );
  }
  parts.push(
    t('Câu trả lời được gửi khi bạn ngừng nói; hãy tắt tự gửi nếu bạn muốn sửa bản chép trước.'),
  );
  if (tts.mode === 'server') {
    parts.push(
      tts.external
        ? t('Câu hỏi được {0} đọc thành tiếng từ chữ của câu hỏi.', serviceName(tts, t))
        : t('Câu hỏi được đọc thành tiếng ngay trên máy chủ của hệ thống, từ chữ của câu hỏi.'),
    );
  } else {
    parts.push(
      t(
        'Khi câu hỏi được đọc thành tiếng, một số giọng đọc của trình duyệt có thể gửi chữ của câu hỏi tới dịch vụ của hãng.',
      ),
    );
  }
  if (server) parts.push(t('Hệ thống chỉ lưu phần chữ và việc câu trả lời được nói.'));
  return { summary, detail: parts.join(' ') };
}
