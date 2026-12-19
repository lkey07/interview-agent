import { NextRequest, NextResponse } from 'next/server';
import { coreRequest } from '@/lib/core-api';

export async function POST(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const body = await request.json().catch(() => null);
  if (
    typeof body?.answer !== 'string' ||
    !body.answer.trim() ||
    typeof body.answer_to_question_id !== 'string' ||
    !Number.isInteger(body.expected_revision)
  ) {
    return NextResponse.json(
      { message: 'Câu trả lời hoặc trạng thái phiên không hợp lệ.' },
      { status: 400 },
    );
  }
  return coreRequest(request, `/${encodeURIComponent(id)}/turns`, 'POST', {
    answer: body.answer.trim(),
    answer_to_question_id: body.answer_to_question_id,
    client_turn_id: body.client_turn_id || crypto.randomUUID(),
    expected_revision: body.expected_revision,
    input_mode: body.input_mode === 'voice' ? 'voice' : 'text',
  });
}
