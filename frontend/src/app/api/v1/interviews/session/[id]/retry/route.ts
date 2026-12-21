import { NextRequest, NextResponse } from 'next/server';
import { coreRequest } from '@/lib/core-api';

export async function POST(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const body = await request.json().catch(() => null);
  if (
    typeof body?.answer !== 'string' ||
    !body.answer.trim() ||
    typeof body.question_id !== 'string' ||
    !Number.isInteger(body.expected_revision)
  ) {
    return NextResponse.json(
      { message: 'Câu trả lời hoặc trạng thái phiên không hợp lệ.' },
      { status: 400 },
    );
  }
  return coreRequest(request, `/${encodeURIComponent(id)}/retry`, 'POST', {
    question_id: body.question_id,
    answer: body.answer.trim(),
    input_mode: body.input_mode === 'voice' ? 'voice' : 'text',
    expected_revision: body.expected_revision,
  });
}
