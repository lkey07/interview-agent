import { NextRequest, NextResponse } from 'next/server';
import { coreUrl } from '@/lib/core-api';

const headers = { 'Cache-Control': 'private, no-store' };

/** The numbers of the monitoring page, its list of runs, and one run. The backend lets only admins read them. */
export async function GET(request: NextRequest, context: { params: Promise<{ path?: string[] }> }) {
  const token = request.cookies.get('ia_access_token')?.value;
  if (!token) return NextResponse.json({ code: 'UNAUTHORIZED' }, { status: 401, headers });
  const path = (await context.params).path ?? [];
  if (!path.every((part) => /^\w+$/.test(part)))
    return NextResponse.json({ code: 'NOT_FOUND' }, { status: 404, headers });
  try {
    const response = await fetch(
      `${[`${coreUrl}/v1/observability`, ...path].join('/')}${request.nextUrl.search}`,
      { cache: 'no-store', headers: { Authorization: `Bearer ${token}` }, signal: request.signal },
    );
    return NextResponse.json(await response.json(), { status: response.status, headers });
  } catch {
    return NextResponse.json({ code: 'BACKEND_UNAVAILABLE' }, { status: 503, headers });
  }
}
