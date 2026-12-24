import { NextRequest, NextResponse } from 'next/server';
import { backendUrl } from '@/lib/core-api';

type Context = { params: Promise<{ jdId: string }> };

async function forward(request: NextRequest, { params }: Context) {
  const token = request.cookies.get('ia_access_token')?.value;
  if (!token) {
    return NextResponse.json(
      { code: 'UNAUTHORIZED', message: 'Bạn cần đăng nhập.' },
      { status: 401 },
    );
  }
  const { jdId } = await params;
  try {
    const response = await fetch(
      `${backendUrl}/api/v1/memory/job-targets/${encodeURIComponent(jdId)}`,
      {
        method: request.method,
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: (await request.text()) || undefined,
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

/** Sets or clears the interview date of one job description. */
export const PUT = forward;
/** Takes one job description off the readiness map. */
export const DELETE = forward;
