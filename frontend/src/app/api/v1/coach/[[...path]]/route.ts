import { NextRequest, NextResponse } from 'next/server';
import { backendUrl } from '@/lib/core-api';

async function forward(
  request: NextRequest,
  context: { params: Promise<{ path?: string[] }> },
  method: 'GET' | 'POST',
) {
  const token = request.cookies.get('ia_access_token')?.value;
  if (!token) {
    return NextResponse.json(
      { code: 'UNAUTHORIZED', message: 'Hãy đăng nhập để xem lộ trình luyện tập.' },
      { status: 401 },
    );
  }
  const path = (await context.params).path ?? [];
  if (!path.every((part) => /^[\w-]+$/.test(part))) {
    return NextResponse.json({ code: 'NOT_FOUND' }, { status: 404 });
  }
  try {
    const response = await fetch(`${backendUrl}${['/api/v1/coach', ...path].join('/')}`, {
      method,
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: method === 'POST' ? await request.text() : undefined,
      cache: 'no-store',
    });
    return NextResponse.json(await response.json(), { status: response.status });
  } catch {
    return NextResponse.json(
      { code: 'BACKEND_UNAVAILABLE', message: 'Backend chưa sẵn sàng.' },
      { status: 503 },
    );
  }
}

type Context = { params: Promise<{ path?: string[] }> };

export async function GET(request: NextRequest, context: Context) {
  return forward(request, context, 'GET');
}

export async function POST(request: NextRequest, context: Context) {
  return forward(request, context, 'POST');
}
