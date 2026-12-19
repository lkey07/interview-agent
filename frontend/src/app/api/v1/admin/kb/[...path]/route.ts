import { NextRequest, NextResponse } from 'next/server';
import { backendUrl } from '@/lib/core-api';

// UC-11: proxy tới API quản trị của interview-kb (hàng đợi duyệt câu hỏi, audit log, client/scope).
// Backend tự kiểm vai trò admin; route này chỉ chuyển token đăng nhập.
const allowed =
  /^(submissions(\/kbsub-\d+\/(approve|reject))?|questions(\/export|\/kbsub-\d+\/retire)?|audit|clients)$/;

async function forward(request: NextRequest, path: string[], method: 'GET' | 'POST') {
  const headers = { 'Cache-Control': 'private, no-store' };
  const token = request.cookies.get('ia_access_token')?.value;
  if (!token) return NextResponse.json({ code: 'UNAUTHORIZED' }, { status: 401, headers });
  const joined = path.join('/');
  if (!allowed.test(joined)) return NextResponse.json({ code: 'NOT_FOUND' }, { status: 404, headers });
  try {
    const url = new URL(`${backendUrl}/api/v1/admin/kb/${joined}`);
    url.search = request.nextUrl.search;
    const response = await fetch(url, {
      method,
      cache: 'no-store',
      headers: {
        Authorization: `Bearer ${token}`,
        ...(method === 'POST' ? { 'Content-Type': 'application/json' } : {}),
      },
      body: method === 'POST' ? (await request.text()) || '{}' : undefined,
      signal: request.signal,
    });
    const data = await response.json();
    return NextResponse.json(data, { status: response.status, headers });
  } catch {
    return NextResponse.json({ code: 'BACKEND_UNAVAILABLE' }, { status: 503, headers });
  }
}

export async function GET(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  return forward(request, (await context.params).path, 'GET');
}

export async function POST(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  return forward(request, (await context.params).path, 'POST');
}
