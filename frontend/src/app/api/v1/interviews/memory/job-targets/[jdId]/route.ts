import { NextRequest, NextResponse } from 'next/server';
import { backendUrl } from '@/lib/core-api';

/** Sets or clears the interview date of one job description. */
export async function PUT(request: NextRequest, { params }: { params: Promise<{ jdId: string }> }) {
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
        method: 'PUT',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: await request.text(),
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
