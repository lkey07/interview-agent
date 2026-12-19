import { NextRequest, NextResponse } from 'next/server';
import { coreUrl } from '@/lib/core-api';

export async function GET(request: NextRequest) {
  const token = request.cookies.get('ia_access_token')?.value;
  const headers = { 'Cache-Control': 'private, no-store' };
  if (!token) {
    return NextResponse.json({ code: 'UNAUTHORIZED' }, { status: 401, headers });
  }
  try {
    const url = new URL(`${coreUrl}/v1/observability`);
    url.search = request.nextUrl.search;
    const response = await fetch(url, {
      cache: 'no-store',
      headers: { Authorization: `Bearer ${token}` },
      signal: request.signal,
    });
    const data = await response.json();
    return NextResponse.json(data, {
      status: response.status,
      headers,
    });
  } catch {
    return NextResponse.json({ code: 'BACKEND_UNAVAILABLE' }, { status: 503, headers });
  }
}
