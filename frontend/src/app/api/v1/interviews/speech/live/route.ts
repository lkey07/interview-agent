import { NextRequest, NextResponse } from 'next/server';
import { backendUrl } from '@/lib/core-api';

/** A one-use token with which this browser opens one connection to the live speech service. */
export async function POST(request: NextRequest) {
  const token = request.cookies.get('ia_access_token')?.value;
  if (!token) {
    return NextResponse.json(
      { code: 'UNAUTHORIZED', message: 'Bạn chưa đăng nhập.' },
      { status: 401 },
    );
  }
  const body = await request.json().catch(() => null);
  try {
    const backend = await fetch(`${backendUrl}/api/v1/speech/live`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({
        kind: body?.kind === 'speak' ? 'speak' : 'listen',
        language: body?.language === 'en' ? 'en' : 'vi',
        voice: body?.voice === 'male' ? 'male' : 'female',
        session_id: typeof body?.session_id === 'string' ? body.session_id.slice(0, 200) : null,
      }),
      cache: 'no-store',
    });
    return NextResponse.json(await backend.json().catch(() => ({})), {
      status: backend.status,
      headers: { 'Cache-Control': 'private, no-store' },
    });
  } catch {
    return NextResponse.json(
      { code: 'SPEECH_UNAVAILABLE', message: 'Dịch vụ giọng nói chưa sẵn sàng.' },
      { status: 503 },
    );
  }
}
