import { NextRequest } from 'next/server';
import { coreRequest } from '@/lib/core-api';

export async function GET(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return coreRequest(request, `/${encodeURIComponent(id)}/report`);
}
