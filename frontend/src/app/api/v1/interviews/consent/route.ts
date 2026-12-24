import { NextRequest, NextResponse } from 'next/server';
import { backendUrl } from '@/lib/core-api';

export async function POST(request: NextRequest) {
  const body = await request.json().catch(() => null);
  if (!body?.accepted) {
    return NextResponse.json({ message: 'Cần đồng ý trước khi bắt đầu.' }, { status: 403 });
  }
  const token = request.cookies.get('ia_access_token')?.value;
  if (!token) {
    return NextResponse.json({ message: 'Cần đăng nhập trước khi bắt đầu.' }, { status: 401 });
  }
  try {
    const backend = await fetch(`${backendUrl}/api/v1/consent`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({
        accepted: true,
        // Left out when a new interview is prepared: another one may be using speech.
        consent_speech_to_text: body.consent_speech_to_text ?? null,
      }),
      cache: 'no-store',
    });
    if (backend.status === 204) return NextResponse.json({ success: true });
    const data = await backend.json().catch(() => null);
    if (!backend.ok) {
      return NextResponse.json(data ?? { message: 'Không thể ghi nhận đồng ý.' }, {
        status: backend.status,
      });
    }
    return NextResponse.json({ success: true, ...(data ?? {}) });
  } catch {
    return NextResponse.json({ message: 'Backend chưa sẵn sàng.' }, { status: 503 });
  }
}
