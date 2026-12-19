import { NextRequest, NextResponse } from 'next/server';
import { backendUrl } from '@/lib/core-api';

export async function POST(request: NextRequest) {
  const token = request.cookies.get('ia_access_token')?.value;
  if (!token)
    return NextResponse.json({ message: 'Cần đồng ý trước khi tải tài liệu.' }, { status: 401 });
  try {
    const form = await request.formData();
    const cv = form.get('cv');
    const jd = form.get('jd');
    const jdText = form.get('jd_text');
    const hasJdFile = jd instanceof File;
    const hasJdText = typeof jdText === 'string' && Boolean(jdText.trim());
    if (!(cv instanceof File) || hasJdFile === hasJdText) {
      return NextResponse.json(
        { message: 'Gửi CV và đúng một JD dạng tệp hoặc văn bản.' },
        { status: 400 },
      );
    }
    if (cv.size > 5 * 1024 * 1024 || (hasJdFile && jd.size > 5 * 1024 * 1024)) {
      return NextResponse.json({ message: 'Mỗi tệp không được vượt quá 5 MB.' }, { status: 400 });
    }
    const backend = await fetch(`${backendUrl}/api/v1/intake`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
      body: form,
      cache: 'no-store',
    });
    const data = await backend.json();
    return NextResponse.json(data, { status: backend.status });
  } catch {
    return NextResponse.json({ message: 'Không thể tải tài liệu lên backend.' }, { status: 503 });
  }
}
