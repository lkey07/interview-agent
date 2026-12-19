import { NextRequest, NextResponse } from 'next/server';
import { backendUrl } from '@/lib/core-api';

/** Same limit as the backend: about four minutes of 16 kHz mono WAV. */
const MAX_AUDIO_BYTES = 8 * 1024 * 1024;

export async function POST(request: NextRequest) {
  const token = request.cookies.get('ia_access_token')?.value;
  if (!token) {
    return NextResponse.json(
      { code: 'UNAUTHORIZED', message: 'Bạn chưa đăng nhập.' },
      { status: 401 },
    );
  }
  const audio = await request.arrayBuffer().catch(() => null);
  if (!audio || audio.byteLength === 0) {
    return NextResponse.json(
      { code: 'INVALID_AUDIO', message: 'Không đọc được bản ghi âm.' },
      { status: 400 },
    );
  }
  if (audio.byteLength > MAX_AUDIO_BYTES) {
    return NextResponse.json(
      { code: 'AUDIO_TOO_LARGE', message: 'Bản ghi âm quá dài.' },
      { status: 413 },
    );
  }
  const params = new URLSearchParams({
    language: request.nextUrl.searchParams.get('language') === 'en' ? 'en' : 'vi',
  });
  const sessionId = request.nextUrl.searchParams.get('session_id');
  if (sessionId) params.set('session_id', sessionId.slice(0, 200));
  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
    'Content-Type': 'audio/wav',
  };
  const headerPrompt = request.headers.get('x-speech-prompt')?.trim();
  const queryPrompt = request.nextUrl.searchParams.get('prompt')?.trim();
  if (headerPrompt) {
    headers['X-Speech-Prompt'] = headerPrompt.slice(0, 4096);
  } else if (queryPrompt) {
    headers['X-Speech-Prompt'] = Buffer.from(queryPrompt.slice(0, 1000), 'utf-8').toString(
      'base64',
    );
  }
  try {
    const backend = await fetch(`${backendUrl}/api/v1/speech/transcribe?${params}`, {
      method: 'POST',
      headers,
      body: audio,
      cache: 'no-store',
    });
    const data = await backend.json();
    return NextResponse.json(data, { status: backend.status });
  } catch {
    return NextResponse.json(
      { code: 'SPEECH_UNAVAILABLE', message: 'Dịch vụ giọng nói chưa sẵn sàng.' },
      { status: 503 },
    );
  }
}
