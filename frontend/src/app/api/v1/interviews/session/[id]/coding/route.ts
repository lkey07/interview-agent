import { NextRequest, NextResponse } from 'next/server';
import { backendUrl } from '@/lib/core-api';

type Context = { params: Promise<{ id: string }> };

async function forward(req: NextRequest, ctx: Context) {
  const token = req.cookies.get('ia_access_token')?.value;
  if (!token) return NextResponse.json({ code: 'UNAUTHORIZED' }, { status: 401 });
  const { id } = await ctx.params;
  const attempt = req.nextUrl.searchParams.get('attempt');
  if (attempt && !/^[a-f0-9-]{36}$/i.test(attempt))
    return NextResponse.json({ code: 'INVALID_ID' }, { status: 400 });
  const path =
    '/api/v1/coding/' +
    encodeURIComponent(id) +
    (attempt ? '/' + attempt + (req.method === 'POST' ? '/explanation' : '') : '');
  try {
    const response = await fetch(backendUrl + path, {
      method: req.method,
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
      body: req.method === 'POST' ? JSON.stringify(await req.json()) : undefined,
      cache: 'no-store',
    });
    return NextResponse.json(await response.json(), { status: response.status });
  } catch {
    return NextResponse.json({ code: 'BACKEND_UNAVAILABLE' }, { status: 503 });
  }
}
export { forward as GET, forward as POST };
