import { NextRequest, NextResponse } from 'next/server';

export const backendUrl = process.env.BACKEND_API_URL || 'http://localhost:8000';
export const coreUrl = process.env.BACKEND_CORE_URL || `${backendUrl}/core`;

export async function coreRequest(
  request: NextRequest,
  path: string,
  method = 'GET',
  body?: unknown,
) {
  const token = request.cookies.get('ia_access_token')?.value;
  if (!token)
    return NextResponse.json(
      { code: 'UNAUTHORIZED', message: 'Cần đồng ý trước khi bắt đầu.' },
      { status: 401 },
    );
  try {
    const response = await fetch(`${coreUrl}/v1/sessions${path}`, {
      method,
      headers: {
        Authorization: `Bearer ${token}`,
        ...(method === 'POST'
          ? {
              'Content-Type': 'application/json',
              'Idempotency-Key': request.headers.get('Idempotency-Key') || crypto.randomUUID(),
            }
          : {}),
      },
      body: method === 'POST' ? JSON.stringify(body) : undefined,
      cache: 'no-store',
    });
    if (response.status === 204) return new NextResponse(null, { status: 204 });
    const data = await response.json();
    return NextResponse.json(data, { status: response.status });
  } catch {
    return NextResponse.json(
      { code: 'BACKEND_UNAVAILABLE', message: 'Backend chưa sẵn sàng.' },
      { status: 503 },
    );
  }
}
