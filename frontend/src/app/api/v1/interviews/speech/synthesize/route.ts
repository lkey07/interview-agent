import { NextRequest, NextResponse } from 'next/server';
import { backendUrl } from '@/lib/core-api';

export async function POST(request: NextRequest) {
  const token = request.cookies.get('ia_access_token')?.value;
  if (!token) {
    return NextResponse.json(
      { code: 'UNAUTHORIZED', message: 'Bạn chưa đăng nhập.' },
      { status: 401 },
    );
  }
  const body = await request.json().catch(() => null);
  if (typeof body?.text !== 'string' || !body.text.trim()) {
    return NextResponse.json(
      { code: 'INVALID_SPEECH_TEXT', message: 'Không có nội dung để đọc.' },
      { status: 400 },
    );
  }
  try {
    const backend = await fetch(`${backendUrl}/api/v1/speech/synthesize`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({
        text: body.text,
        language: body.language === 'en' ? 'en' : 'vi',
        session_id: typeof body.session_id === 'string' ? body.session_id.slice(0, 200) : null,
      }),
      cache: 'no-store',
    });
    if (!backend.ok) {
      return NextResponse.json(await backend.json().catch(() => ({})), { status: backend.status });
    }
    return new NextResponse(await backend.arrayBuffer(), {
      status: 200,
      headers: { 'Content-Type': 'audio/wav', 'Cache-Control': 'private, no-store' },
    });
  } catch {
    return NextResponse.json(
      { code: 'SPEECH_UNAVAILABLE', message: 'Dịch vụ giọng nói chưa sẵn sàng.' },
      { status: 503 },
    );
  }
}
