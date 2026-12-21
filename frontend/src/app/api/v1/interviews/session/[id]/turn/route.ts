import { NextRequest, NextResponse } from 'next/server';
import { coreRequest } from '@/lib/core-api';

const isMs = (value: unknown): value is number =>
  Number.isInteger(value) && (value as number) >= 0 && (value as number) <= 3_600_000;

/** The browser's timing of a spoken answer; left out when it looks wrong, so the answer still goes through. */
function timingOf(value: unknown) {
  const timing = value as { talk_ms?: unknown; wait_ms?: unknown; pauses_ms?: unknown } | null;
  if (
    !timing ||
    !isMs(timing.talk_ms) ||
    !isMs(timing.wait_ms) ||
    !Array.isArray(timing.pauses_ms) ||
    !timing.pauses_ms.every(isMs)
  )
    return undefined;
  return {
    talk_ms: timing.talk_ms,
    wait_ms: timing.wait_ms,
    pauses_ms: timing.pauses_ms.slice(0, 500),
  };
}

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
    timing: body.input_mode === 'voice' ? timingOf(body.timing) : undefined,
  });
}
