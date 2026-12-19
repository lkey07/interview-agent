import { NextRequest, NextResponse } from 'next/server';
import { backendUrl } from '@/lib/core-api';

export async function POST(request: NextRequest) {
  const token = request.cookies.get('ia_access_token')?.value;
  if (!token) {
    return NextResponse.json(
      { code: 'UNAUTHORIZED', message: 'Cần xác nhận đồng ý trước khi đặt lịch luyện tập.' },
      { status: 401 },
    );
  }
  try {
    const body = await request.text();
    const response = await fetch(`${backendUrl}/api/v1/memory/schedule-practice`, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
      },
      body,
      cache: 'no-store',
    });
    const data = await response.json();
    return NextResponse.json(data, { status: response.status });
  } catch {
    return NextResponse.json(
      { code: 'BACKEND_UNAVAILABLE', message: 'Backend chưa sẵn sàng.' },
      { status: 503 },
    );
  }
}
