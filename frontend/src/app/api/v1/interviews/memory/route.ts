import { NextRequest, NextResponse } from 'next/server';
import { backendUrl } from '@/lib/core-api';

async function forwardMemory(request: NextRequest, method: 'GET' | 'PUT' | 'DELETE') {
  const token = request.cookies.get('ia_access_token')?.value;
  if (!token) {
    return NextResponse.json(
      { code: 'UNAUTHORIZED', message: 'Cần xác nhận đồng ý trước khi truy cập bộ nhớ.' },
      { status: 401 },
    );
  }
  try {
    const body = method === 'PUT' ? await request.text() : undefined;
    const response = await fetch(`${backendUrl}/api/v1/memory`, {
      method,
      headers: {
        Authorization: `Bearer ${token}`,
        ...(method === 'PUT' ? { 'Content-Type': 'application/json' } : {}),
      },
      body,
      cache: 'no-store',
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

export async function GET(request: NextRequest) {
  return forwardMemory(request, 'GET');
}

export async function PUT(request: NextRequest) {
  return forwardMemory(request, 'PUT');
}

export async function DELETE(request: NextRequest) {
  return forwardMemory(request, 'DELETE');
}
