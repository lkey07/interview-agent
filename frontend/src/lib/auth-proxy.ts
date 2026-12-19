import { NextRequest, NextResponse } from 'next/server';
import { backendUrl } from './core-api';

const AUTH_COOKIE_MAX_AGE = 7 * 86400;

function cookieOptions(maxAge: number) {
  return {
    httpOnly: true,
    sameSite: 'lax' as const,
    secure: process.env.NODE_ENV === 'production',
    maxAge,
    path: '/',
  };
}

export function setAuthCookie(response: NextResponse, token: string) {
  response.cookies.set('ia_access_token', token, cookieOptions(AUTH_COOKIE_MAX_AGE));
}

export function clearAuthCookies(response: NextResponse) {
  response.cookies.delete('ia_access_token');
  response.cookies.delete('ia_consent_ref');
  response.cookies.delete('ia_last_session');
}

export async function proxyAuthPost(
  request: NextRequest,
  backendPath: string,
  options: { setSessionCookie?: boolean } = {},
) {
  const body = await request.json().catch(() => null);
  try {
    const backend = await fetch(`${backendUrl}/api/v1/auth${backendPath}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body ?? {}),
      cache: 'no-store',
    });
    const data = await backend.json().catch(() => null);
    if (!backend.ok) {
      return NextResponse.json(
        data ?? { code: 'AUTH_ERROR', message: 'Yêu cầu xác thực thất bại.' },
        { status: backend.status },
      );
    }
    if (options.setSessionCookie) {
      if (typeof data?.token !== 'string') {
        return NextResponse.json(
          { code: 'INVALID_BACKEND_RESPONSE', message: 'Phản hồi xác thực không hợp lệ.' },
          { status: 502 },
        );
      }
      const response = NextResponse.json(
        { user: data.user ?? null, expires_at: data.expires_at },
        { status: backend.status },
      );
      setAuthCookie(response, data.token);
      return response;
    }
    return NextResponse.json(data, { status: backend.status });
  } catch {
    return NextResponse.json(
      { code: 'BACKEND_UNAVAILABLE', message: 'Backend chưa sẵn sàng.' },
      { status: 503 },
    );
  }
}
