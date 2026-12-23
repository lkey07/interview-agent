import { useEffect, useState } from 'react';

// What the backend sends: interview_app/adapters/storage/runs.py.

type Times = { p50_ms: number | null; p95_ms: number | null };
type Tokens = { input_tokens: number; output_tokens: number };
type Counts = Times &
  Tokens & {
    runs: number;
    failed: number;
    blocked: number;
    calls: number;
    failed_calls: number;
    cached_tokens: number;
  };

export type Column = Times & { start: number; runs: number; failed: number; blocked: number };

export type Overview = {
  updated_at: number;
  column_seconds: number;
  totals: Counts;
  columns: Column[];
  actions: (Counts & { action: string })[];
  models: (Times &
    Tokens & { model: string; calls: number; failed: number; reasons: Record<string, number> })[];
};

type RunHead = {
  id: number;
  session_id: string | null;
  action: string;
  status: 'success' | 'error' | 'pending' | 'blocked';
  error: string | null;
  started_at: number;
  duration_ms: number;
};

export type RunRow = RunHead & Tokens & { calls: number; failed_calls: number };

export type RunPage = { total: number; per_page: number; runs: RunRow[] };

/** One piece of work inside a run. The backend may add more names, codes and numbers to it. */
export type Step = {
  id?: string;
  parent?: string | null;
  kind: 'step' | 'model_call' | 'tool_call' | 'error';
  name: string;
  status: 'ok' | 'error' | 'timeout' | 'cancelled';
  start_ms: number;
  ms: number;
  error?: string;
  reason?: string;
  model?: string;
  attempt?: number;
  input_tokens?: number;
  output_tokens?: number;
  cached_tokens?: number;
  [detail: string]: unknown;
};

export type Run = RunHead & {
  blocked: {
    text: string;
    reason: string;
    score: number | null;
    threshold: number | null;
  } | null;
  steps: Step[];
};

/** What the backend says at `path`. The last answer stays on the screen while a new one is on its way. */
export function useMonitoring<T>(path: string, revision = 0) {
  const [state, setState] = useState<{ data: T | null; loading: boolean; failed: boolean }>({
    data: null,
    loading: true,
    failed: false,
  });
  useEffect(() => {
    const controller = new AbortController();
    setState((last) => ({ ...last, loading: true, failed: false }));
    fetch(`/api/v1/observability${path}`, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error(String(response.status));
        setState({ data: await response.json(), loading: false, failed: false });
      })
      .catch(() => {
        if (!controller.signal.aborted)
          setState((last) => ({ ...last, loading: false, failed: true }));
      });
    return () => controller.abort();
  }, [path, revision]);
  return state;
}
