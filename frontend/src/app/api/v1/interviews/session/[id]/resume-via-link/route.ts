import { NextRequest, NextResponse } from 'next/server';
import { backendUrl } from '@/lib/core-api';

export async function POST(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const token = request.cookies.get('ia_access_token')?.value;
  if (!token) {
    return NextResponse.json(
      { code: 'UNAUTHORIZED', message: 'Bạn chưa đăng nhập.' },
      { status: 401 },
    );
  }
  const { id } = await params;
  let body: unknown = {};
  try {
    body = await request.json();
  } catch {
    body = {};
  }
  try {
    const response = await fetch(
      `${backendUrl}/api/v1/sessions/${encodeURIComponent(id)}/resume-via-link`,
      {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
          'Idempotency-Key': request.headers.get('Idempotency-Key') || crypto.randomUUID(),
        },
        body: JSON.stringify(body),
        cache: 'no-store',
      },
    );
    const data = await response.json();
    return NextResponse.json(data, { status: response.status });
  } catch {
    return NextResponse.json(
      { code: 'BACKEND_UNAVAILABLE', message: 'Backend chưa sẵn sàng.' },
      { status: 503 },
    );
  }
}
