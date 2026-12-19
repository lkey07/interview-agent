import { NextRequest, NextResponse } from 'next/server';
import { clearAuthCookies } from '@/lib/auth-proxy';
import { backendUrl } from '@/lib/core-api';

export async function GET(request: NextRequest) {
  const headers = { 'Cache-Control': 'private, no-store' };
  const anonymous = () => NextResponse.json({ authenticated: false, user: null }, { headers });
  const token = request.cookies.get('ia_access_token')?.value;
  if (!token) {
    return anonymous();
  }
  try {
    const backend = await fetch(`${backendUrl}/api/v1/auth/me`, {
      method: 'GET',
      headers: { Authorization: `Bearer ${token}` },
      cache: 'no-store',
    });
    if (backend.ok) {
      const user = await backend.json();
      return NextResponse.json({ authenticated: true, user }, { headers });
    }
    if (backend.status === 401) {
      const response = anonymous();
      clearAuthCookies(response);
      return response;
    }
    return anonymous();
  } catch {
    return anonymous();
  }
}

export async function DELETE(request: NextRequest) {
  const token = request.cookies.get('ia_access_token')?.value;
  if (!token) {
    return NextResponse.json(
      { code: 'UNAUTHORIZED', message: 'Bạn chưa đăng nhập.' },
      { status: 401 },
    );
  }
  const body = await request.json().catch(() => null);
  try {
    const backend = await fetch(`${backendUrl}/api/v1/auth/me`, {
      method: 'DELETE',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ password: typeof body?.password === 'string' ? body.password : '' }),
      cache: 'no-store',
    });
    const data = await backend.json().catch(() => null);
    if (!backend.ok) {
      return NextResponse.json(
        data ?? { code: 'DELETE_FAILED', message: 'Không thể xoá tài khoản.' },
        { status: backend.status },
      );
    }
    const response = NextResponse.json(data ?? { deleted: true }, { status: 200 });
    clearAuthCookies(response);
    return response;
  } catch {
    return NextResponse.json(
      { code: 'BACKEND_UNAVAILABLE', message: 'Backend chưa sẵn sàng.' },
      { status: 503 },
    );
  }
}
