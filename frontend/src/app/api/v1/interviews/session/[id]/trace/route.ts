import { NextRequest, NextResponse } from 'next/server';
import { coreRequest } from '@/lib/core-api';

// Cursor read of one turn's trace. Like the other session routes, coreRequest turns the
// httpOnly auth cookie into the Bearer token on the server. Ownership is enforced by the
// backend: a session that is not the caller's answers 404, exactly like the session route.
export async function GET(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const turnId = request.nextUrl.searchParams.get('turn_id') ?? '';
  const after = request.nextUrl.searchParams.get('after') ?? '0';
  if (!turnId || turnId.length > 128 || !/^\d{1,18}$/.test(after)) {
    return NextResponse.json({ message: 'Tham số trace không hợp lệ.' }, { status: 400 });
  }
  const query = new URLSearchParams({ turn_id: turnId, after });
  const response = await coreRequest(request, `/${encodeURIComponent(id)}/traces?${query}`);
  // Per-user data that changes while the turn runs: no browser or shared cache may keep it.
  response.headers.set('Cache-Control', 'private, no-store');
  return response;
}
