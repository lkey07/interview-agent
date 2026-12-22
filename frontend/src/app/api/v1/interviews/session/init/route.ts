import { NextRequest, NextResponse } from 'next/server';
import { coreUrl } from '@/lib/core-api';
import { interviewKind } from '@/lib/interview-options';

export async function POST(request: NextRequest) {
  const token = request.cookies.get('ia_access_token')?.value;
  if (!token) {
    return NextResponse.json({ message: 'Cần đăng nhập trước khi bắt đầu.' }, { status: 401 });
  }
  const body = await request.json().catch(() => null);
  const language = body?.language === undefined ? 'vi' : body.language;
  if (
    typeof body?.cv_id !== 'string' ||
    !body.cv_id.trim() ||
    typeof body?.jd_id !== 'string' ||
    !body.jd_id.trim() ||
    typeof body?.role !== 'string' ||
    !body.role.trim() ||
    !['intern', 'junior', 'middle', 'senior'].includes(body.level) ||
    !['vi', 'en'].includes(language) ||
    ![30, 45, 60].includes(Number(body.duration_minutes))
  ) {
    return NextResponse.json(
      { message: 'Tài liệu hoặc cấu hình phiên không hợp lệ.' },
      { status: 400 },
    );
  }
  const config = {
    cv_id: body.cv_id,
    jd_id: body.jd_id,
    role: body.role,
    level: body.level,
    language,
    duration_min: Number(body.duration_minutes),
    mode: body.mode === 'practice' ? 'practice' : 'exam',
    kind: interviewKind(body.kind),
    consent_ref: 'user-db-consent',
  };
  try {
    const response = await fetch(`${coreUrl}/v1/sessions`, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
        'Idempotency-Key': request.headers.get('Idempotency-Key') || crypto.randomUUID(),
      },
      body: JSON.stringify(config),
      cache: 'no-store',
    });
    const data = await response.json();
    if (response.status !== 201) return NextResponse.json(data, { status: response.status });
    if (typeof data.session_id !== 'string' || typeof data.revision !== 'number') {
      return NextResponse.json(
        { code: 'INVALID_BACKEND_RESPONSE', message: 'Phản hồi tạo phiên không hợp lệ.' },
        { status: 502 },
      );
    }
    return NextResponse.json(data, { status: 201 });
  } catch {
    return NextResponse.json({ message: 'Backend chưa sẵn sàng.' }, { status: 503 });
  }
}
