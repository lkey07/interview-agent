import { NextResponse } from 'next/server';
import { backendUrl } from '@/lib/core-api';

export async function GET(request: Request) {
  try {
    const response = await fetch(`${backendUrl}/api/v1/capabilities`, {
      cache: 'no-store',
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(5000)]),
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
