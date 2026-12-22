'use client';

import { Archive, Check, Download, RefreshCw, ShieldCheck, X } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { PageHeader } from '@/components/ui/PageHeader';
import { SegmentedControl } from '@/components/ui/SegmentedControl';
import { formatDateTime } from '@/app/observability/format';

type ClientsInfo = {
  transport: string;
  clients: { client_id: string; scopes: string[] }[];
  scopes: string[];
  tool_scopes: Record<string, string[]>;
  resource_scopes: string[];
};

type Submission = {
  submission_id: string;
  client_id: string;
  status: 'pending_review' | 'approved' | 'rejected';
  competency_id: string;
  level: string;
  language: string;
  flags: string[];
  submitted_at: number;
  reviewed_by: string | null;
  reviewed_at: number | null;
  review_note: string | null;
  payload: {
    text: string;
    type: string;
    difficulty: string;
    role?: string;
    expected_signals: string[];
    follow_up_hints: string[];
    rationale: string;
    similar_questions?: {
      question_id: string;
      text: string;
      similarity: number;
      match?: 'words' | 'meaning';
    }[];
  };
};

type Published = {
  question_id: string;
  competency_id: string;
  role: string;
  level: string;
  language: string;
  type: string;
  difficulty: string;
  text: string;
  status: 'active' | 'retired';
  submitted_by: string;
  approved_by: string;
  approved_at: number;
  retired_by: string | null;
  retired_at: number | null;
  retire_reason: string | null;
  expected_signals: string[];
  follow_up_hints: string[];
};

type Draft = {
  text: string;
  type: string;
  difficulty: string;
  signals: string;
  hints: string;
  note: string;
};

const fieldLabel: Record<string, string> = {
  text: 'đề câu hỏi (10–2000 ký tự)',
  type: 'loại câu hỏi',
  difficulty: 'độ khó',
  expected_signals: 'ý mong đợi (ít nhất 1)',
  follow_up_hints: 'gợi ý hỏi tiếp (ít nhất 1)',
  competency_id: 'năng lực',
};

const lines = (value: string) =>
  value
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean);

function draftOf(s: Submission): Draft {
  return {
    text: s.payload.text,
    type: s.payload.type,
    difficulty: s.payload.difficulty,
    signals: s.payload.expected_signals.join('\n'),
    hints: s.payload.follow_up_hints.join('\n'),
    note: '',
  };
}

type AuditEntry = {
  seq: number;
  ts: number;
  client_id: string;
  scopes: string;
  transport: string;
  method: string;
  target: string;
  outcome: string;
  error_code: string | null;
  params: Record<string, unknown>;
  result: Record<string, unknown>;
  session_id: string | null;
  duration_ms: number;
};

const statusOptions = [
  { value: 'pending_review', label: 'Chờ duyệt' },
  { value: 'approved', label: 'Đã duyệt' },
  { value: 'rejected', label: 'Từ chối' },
] as const;

const publishedOptions = [
  { value: 'active', label: 'Đang dùng' },
  { value: 'retired', label: 'Ngừng dùng' },
] as const;

const statusLabel: Record<Submission['status'], string> = {
  pending_review: 'Chờ duyệt',
  approved: 'Đã duyệt',
  rejected: 'Từ chối',
};

const outcomeTone: Record<string, string> = {
  ok: 'text-success',
  denied: 'text-danger',
  unauthenticated: 'text-danger',
  invalid_params: 'text-warning',
  not_found: 'text-muted',
  error: 'text-danger',
};

const card = 'rounded-2xl border border-border-strong bg-surface';
const button =
  'inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-border-strong px-3 text-sm font-semibold text-foreground hover:bg-item-hover disabled:opacity-50';

const auditKeyLabel: Record<string, string> = {
  question_id: 'Câu hỏi',
  question_ids: 'Mã câu hỏi',
  language: 'Ngôn ngữ',
  role: 'Vị trí',
  level: 'Cấp độ',
  competency_id: 'Năng lực',
  has_reference: 'Tham chiếu',
  signal_count: 'Ý mong đợi',
  hint_count: 'Gợi ý',
  count: 'Số lượng',
  withheld_fields: 'Trường ẩn',
  problem_id: 'Bài lập trình',
  case_count: 'Test ẩn',
  offset: 'Bắt đầu từ',
  truncated: 'Cắt bớt',
  submission_id: 'Đề xuất',
  status: 'Trạng thái',
  flags: 'Cờ',
  limit: 'Giới hạn',
  query: 'Từ khoá',
  type: 'Loại',
  difficulty: 'Độ khó',
  focus: 'Trọng tâm',
  exclude_ids: 'Loại trừ',
  reason: 'Lý do',
  note: 'Ghi chú',
  error: 'Lỗi',
  message: 'Chi tiết',
};

const monoValueKeys = new Set([
  'question_id',
  'question_ids',
  'submission_id',
  'problem_id',
  'competency_id',
  'exclude_ids',
]);

function truncateText(text: string, max = 100): string {
  return text.length > max ? `${text.slice(0, max)}…` : text;
}

function formatAuditValue(key: string, value: unknown): string | null {
  if (value === null || value === undefined || value === '') return null;
  if (typeof value === 'boolean') return value ? 'Có' : 'Không';
  if (typeof value === 'number') return String(value);
  if (typeof value === 'string') {
    if (key === 'language') {
      if (value === 'vi') return 'Tiếng Việt';
      if (value === 'en') return 'English';
    }
    return truncateText(value);
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return null;
    const shown = value.slice(0, 5).map((item) => truncateText(String(item), 40));
    return value.length > 5 ? `${shown.join(', ')} (+${value.length - 5})` : shown.join(', ');
  }
  if (typeof value === 'object') {
    const entries = Object.entries(value as Record<string, unknown>).filter(
      ([, v]) => v !== null && v !== undefined && v !== '',
    );
    if (entries.length === 0) return null;
    return entries.map(([k, v]) => `${k}: ${truncateText(String(v), 40)}`).join(', ');
  }
  return truncateText(String(value));
}

function AuditSummaryCell({ data }: { data: Record<string, unknown> | null | undefined }) {
  if (!data) return <span className="text-muted">—</span>;
  const items = Object.entries(data)
    .map(([key, value]) => ({
      key,
      label: auditKeyLabel[key] ?? key.replace(/_/g, ' '),
      text: formatAuditValue(key, value),
    }))
    .filter((item): item is { key: string; label: string; text: string } => item.text !== null);

  if (items.length === 0) return <span className="text-muted">—</span>;

  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map(({ key, label, text }) => (
        <span
          key={key}
          className="inline-flex max-w-full items-baseline gap-1 rounded-md border border-border-strong bg-background px-2 py-0.5 text-[11px] leading-snug"
        >
          <span className="shrink-0 text-muted">{label}:</span>
          <span
            className={`min-w-0 break-words font-medium text-foreground ${
              monoValueKeys.has(key) ? 'font-mono' : ''
            }`}
          >
            {text}
          </span>
        </span>
      ))}
    </div>
  );
}

export function KnowledgeBaseAdmin({ initialClients }: { initialClients: ClientsInfo }) {
  const [status, setStatus] = useState<Submission['status']>('pending_review');
  const [submissions, setSubmissions] = useState<Submission[]>([]);
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [clientFilter, setClientFilter] = useState('');
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [published, setPublished] = useState<Published[]>([]);
  const [publishedStatus, setPublishedStatus] = useState<Published['status']>('active');
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);

  const load = useCallback(async () => {
    setError(null);
    try {
      const auditQuery = new URLSearchParams({ limit: '100' });
      if (clientFilter) auditQuery.set('client_id', clientFilter);
      const [subRes, pubRes, auditRes] = await Promise.all([
        fetch(`/api/v1/admin/kb/submissions?status=${status}`, { cache: 'no-store' }),
        fetch(`/api/v1/admin/kb/questions?status=${publishedStatus}`, { cache: 'no-store' }),
        fetch(`/api/v1/admin/kb/audit?${auditQuery}`, { cache: 'no-store' }),
      ]);
      if (!subRes.ok || !pubRes.ok || !auditRes.ok) throw new Error(String(subRes.status));
      setSubmissions((await subRes.json()).submissions ?? []);
      setPublished((await pubRes.json()).questions ?? []);
      setAudit((await auditRes.json()).entries ?? []);
    } catch {
      setError('Không tải được dữ liệu từ backend.');
    }
  }, [status, publishedStatus, clientFilter]);

  useEffect(() => {
    void load();
  }, [load, revision]);

  const draft = (s: Submission) => drafts[s.submission_id] ?? draftOf(s);
  const edit = (s: Submission, patch: Partial<Draft>) =>
    setDrafts((all) => ({ ...all, [s.submission_id]: { ...draft(s), ...patch } }));

  const post = async (url: string, body: unknown, key: string) => {
    setBusy(key);
    setError(null);
    try {
      const res = await fetch(url, { method: 'POST', body: JSON.stringify(body) });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        if (data.code === 'SUBMISSION_INCOMPLETE') {
          const fields: string[] = data.detail?.invalid_fields ?? [];
          setError(`Chưa duyệt được: cần sửa ${fields.map((f) => fieldLabel[f] ?? f).join(', ')}.`);
        } else if (
          data.code === 'SUBMISSION_ALREADY_REVIEWED' ||
          data.code === 'QUESTION_ALREADY_RETIRED'
        ) {
          setError('Mục này đã được xử lý trước đó.');
        } else {
          setError('Không lưu được quyết định.');
        }
        return false;
      }
      setRevision((r) => r + 1);
      return true;
    } finally {
      setBusy(null);
    }
  };

  const approve = (s: Submission) => {
    const d = draft(s);
    const original = draftOf(s);
    // Gửi các trường admin đã sửa; trường không đổi giữ nguyên đề xuất.
    const edits: Record<string, unknown> = { note: d.note };
    if (d.text !== original.text) edits.text = d.text;
    if (d.type !== original.type) edits.type = d.type;
    if (d.difficulty !== original.difficulty) edits.difficulty = d.difficulty;
    if (d.signals !== original.signals) edits.expected_signals = lines(d.signals);
    if (d.hints !== original.hints) edits.follow_up_hints = lines(d.hints);
    return post(`/api/v1/admin/kb/submissions/${s.submission_id}/approve`, edits, s.submission_id);
  };

  const exportApproved = async () => {
    const res = await fetch('/api/v1/admin/kb/questions/export', { cache: 'no-store' });
    if (!res.ok) {
      setError('Không xuất được danh sách câu hỏi.');
      return;
    }
    const blob = new Blob([JSON.stringify(await res.json(), null, 2)], {
      type: 'application/json',
    });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = 'interview-kb-approved-questions.json';
    link.click();
    URL.revokeObjectURL(link.href);
    setRevision((r) => r + 1);
  };

  return (
    <>
      <PageHeader
        title="Ngân hàng câu hỏi"
        description="Duyệt câu hỏi được đề xuất, quản lý câu đang dùng và xem ai đã truy cập ngân hàng."
        actions={
          <button type="button" className={button} onClick={() => setRevision((r) => r + 1)}>
            <RefreshCw className="size-4" aria-hidden="true" /> Làm mới
          </button>
        }
      />
      <main className="mx-auto w-full min-w-0 max-w-6xl space-y-6 px-4 py-8 sm:px-6">
        {error && (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        )}

        <section className={card} aria-labelledby="kb-queue">
          <div className="flex flex-wrap items-center gap-3 border-b border-border-strong p-4 sm:px-5">
            <h2 id="kb-queue" className="text-base font-bold text-foreground">
              Câu hỏi chờ duyệt
            </h2>
            <div className="ml-auto">
              <SegmentedControl
                label="Trạng thái"
                options={statusOptions}
                value={status}
                onChange={(value) => setStatus(value as Submission['status'])}
              />
            </div>
          </div>
          {submissions.length === 0 ? (
            <p className="px-5 py-10 text-center text-sm text-muted">
              Không có câu hỏi nào ở trạng thái này.
            </p>
          ) : (
            <ul className="divide-y divide-border-strong">
              {submissions.map((s) => (
                <li key={s.submission_id} className="space-y-2 p-4 sm:px-5">
                  <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                    <span className="font-mono">{s.submission_id}</span>
                    <span>· {s.client_id}</span>
                    <span>
                      · {s.payload.role ?? ''} {s.competency_id} · {s.level} · {s.language} ·{' '}
                      {s.payload.type} · {s.payload.difficulty}
                    </span>
                    <span>· {formatDateTime(s.submitted_at)}</span>
                    {s.flags.map((flag) => (
                      <span key={flag} className="ui-chip text-warning">
                        {flag}
                      </span>
                    ))}
                  </div>
                  <p className="text-sm font-medium text-foreground">{s.payload.text}</p>
                  {(s.payload.similar_questions ?? []).length > 0 && (
                    <div className="rounded-lg border border-border-strong p-2 text-xs text-muted">
                      <p className="font-semibold text-foreground">Câu gần giống trong ngân hàng</p>
                      {(s.payload.similar_questions ?? []).map((q) => (
                        <p key={q.question_id}>
                          <span className="font-mono">{q.question_id}</span> ·{' '}
                          {q.match === 'meaning'
                            ? `gần nghĩa (embedding ${q.similarity.toFixed(2)})`
                            : `trùng ${Math.round(q.similarity * 100)}% từ`}{' '}
                          · {q.text}
                        </p>
                      ))}
                    </div>
                  )}
                  {s.payload.rationale && (
                    <p className="text-xs text-muted">Lý do: {s.payload.rationale}</p>
                  )}
                  {s.status === 'pending_review' ? (
                    <ReviewForm
                      submission={s}
                      draft={draft(s)}
                      onEdit={(patch) => edit(s, patch)}
                      busy={busy === s.submission_id}
                      onApprove={() => approve(s)}
                      onReject={() =>
                        post(
                          `/api/v1/admin/kb/submissions/${s.submission_id}/reject`,
                          { note: draft(s).note },
                          s.submission_id,
                        )
                      }
                    />
                  ) : (
                    <>
                      {s.payload.expected_signals.length > 0 && (
                        <p className="text-xs text-muted">
                          Ý mong đợi: {s.payload.expected_signals.join(' · ')}
                        </p>
                      )}
                      <p className="text-xs text-muted">
                        {statusLabel[s.status]} bởi {s.reviewed_by} lúc{' '}
                        {formatDateTime(s.reviewed_at)}
                        {s.review_note ? ` · ${s.review_note}` : ''}
                      </p>
                    </>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className={card} aria-labelledby="kb-published">
          <div className="flex flex-wrap items-center gap-3 border-b border-border-strong p-4 sm:px-5">
            <h2 id="kb-published" className="text-base font-bold text-foreground">
              Câu hỏi đã xuất bản
            </h2>
            <p className="text-xs text-muted">
              Câu đang dùng được tìm theo mức liên quan cùng ngân hàng gốc; câu ngừng dùng không còn
              được hỏi nhưng vẫn dùng để chấm lại phiên cũ.
            </p>
            <div className="ml-auto flex flex-wrap items-center gap-2">
              <SegmentedControl
                label="Trạng thái câu đã xuất bản"
                options={publishedOptions}
                value={publishedStatus}
                onChange={(value) => setPublishedStatus(value as Published['status'])}
              />
              <button type="button" className={button} onClick={() => void exportApproved()}>
                <Download className="size-4" aria-hidden="true" /> Xuất JSON
              </button>
            </div>
          </div>
          {published.length === 0 ? (
            <p className="px-5 py-10 text-center text-sm text-muted">
              Chưa có câu hỏi nào ở trạng thái này.
            </p>
          ) : (
            <ul className="divide-y divide-border-strong">
              {published.map((q) => (
                <li key={q.question_id} className="space-y-2 p-4 sm:px-5">
                  <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                    <span className="font-mono">{q.question_id}</span>
                    <span>
                      · {q.role} {q.competency_id} · {q.level} · {q.language} · {q.type} ·{' '}
                      {q.difficulty}
                    </span>
                    <span>
                      · duyệt bởi {q.approved_by} lúc {formatDateTime(q.approved_at)} · đề xuất bởi{' '}
                      {q.submitted_by}
                    </span>
                  </div>
                  <p className="text-sm font-medium text-foreground">{q.text}</p>
                  <p className="text-xs text-muted">
                    Ý mong đợi (chỉ grader thấy): {q.expected_signals.join(' · ')}
                  </p>
                  <p className="text-xs text-muted">
                    Gợi ý hỏi tiếp: {q.follow_up_hints.join(' · ')}
                  </p>
                  {q.status === 'active' ? (
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      <input
                        aria-label={`Lý do ngừng dùng ${q.question_id}`}
                        placeholder="Lý do ngừng dùng (tuỳ chọn)"
                        maxLength={1000}
                        value={reasons[q.question_id] ?? ''}
                        onChange={(e) =>
                          setReasons((r) => ({ ...r, [q.question_id]: e.target.value }))
                        }
                        className="min-h-9 min-w-0 flex-1 rounded-lg border border-border-strong bg-transparent px-3 text-sm"
                      />
                      <button
                        type="button"
                        className={button}
                        disabled={busy === q.question_id}
                        onClick={() =>
                          post(
                            `/api/v1/admin/kb/questions/${q.question_id}/retire`,
                            { reason: reasons[q.question_id] ?? '' },
                            q.question_id,
                          )
                        }
                      >
                        <Archive className="size-4" aria-hidden="true" /> Ngừng dùng
                      </button>
                    </div>
                  ) : (
                    <p className="text-xs text-muted">
                      Ngừng dùng bởi {q.retired_by} lúc {formatDateTime(q.retired_at)}
                      {q.retire_reason ? ` · ${q.retire_reason}` : ''}
                    </p>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className={card} aria-labelledby="kb-audit">
          <div className="flex flex-wrap items-center gap-3 border-b border-border-strong p-4 sm:px-5">
            <h2 id="kb-audit" className="text-base font-bold text-foreground">
              Nhật ký truy cập (100 lần gần nhất)
            </h2>
            <label className="ml-auto flex items-center gap-2 text-xs font-medium text-muted">
              Client
              <select
                value={clientFilter}
                onChange={(e) => setClientFilter(e.target.value)}
                className="min-h-9 rounded-lg border border-border-strong bg-transparent px-2 text-sm text-foreground"
              >
                <option value="">Tất cả</option>
                {initialClients.clients.map((c) => (
                  <option key={c.client_id} value={c.client_id}>
                    {c.client_id}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div
            tabIndex={0}
            role="region"
            aria-label="Nhật ký truy cập, cuộn được"
            className="max-h-[28rem] overflow-auto rounded-b-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            <table className="w-full min-w-[52rem] text-left text-sm">
              <thead className="sticky top-0 bg-surface text-xs text-muted shadow-soft">
                <tr>
                  <th className="px-4 py-2.5">Thời điểm</th>
                  <th className="px-3 py-2.5">Client · scope</th>
                  <th className="px-3 py-2.5">Tool / resource</th>
                  <th className="px-3 py-2.5">Kết quả</th>
                  <th className="px-3 py-2.5">Tham số</th>
                  <th className="px-3 py-2.5">Kết quả rút gọn</th>
                </tr>
              </thead>
              <tbody>
                {audit.map((row) => (
                  <tr key={row.seq} className="border-t border-border-strong align-top">
                    <td className="whitespace-nowrap px-4 py-2.5 text-xs text-muted">
                      {formatDateTime(row.ts)}
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="font-medium text-foreground">{row.client_id}</div>
                      <div className="text-[11px] text-muted">
                        {row.scopes || '—'} · {row.transport}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-xs text-foreground">{row.target}</td>
                    <td
                      className={`px-3 py-2.5 text-xs font-semibold ${outcomeTone[row.outcome] ?? ''}`}
                    >
                      {row.outcome}
                      {row.error_code ? (
                        <div className="font-normal text-muted">{row.error_code}</div>
                      ) : null}
                    </td>
                    <td className="max-w-[20rem] px-3 py-2.5">
                      <AuditSummaryCell data={row.params} />
                    </td>
                    <td className="max-w-[20rem] px-3 py-2.5">
                      <AuditSummaryCell data={row.result} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {audit.length === 0 && (
              <p className="px-5 py-10 text-center text-sm text-muted">Chưa có lời gọi nào.</p>
            )}
          </div>
        </section>

        <details className={card}>
          <summary className="flex cursor-pointer flex-wrap items-center gap-2 rounded-2xl p-4 hover:bg-item-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary sm:px-5">
            <ShieldCheck className="size-4" aria-hidden="true" />
            <h2 className="text-base font-bold text-foreground">Quyền truy cập của từng client</h2>
            <span className="ui-chip ml-auto">transport: {initialClients.transport}</span>
          </summary>
          <div className="grid gap-4 overflow-x-auto border-t border-border-strong p-4 md:grid-cols-2 sm:px-5">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-muted">
                <tr>
                  <th className="py-1.5">Client</th>
                  <th className="py-1.5">Scope được cấp</th>
                </tr>
              </thead>
              <tbody>
                {initialClients.clients.map((c) => (
                  <tr key={c.client_id} className="border-t border-border-strong">
                    <td className="py-2 font-medium text-foreground">{c.client_id}</td>
                    <td className="py-2 text-muted">{c.scopes.join(' · ')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-muted">
                <tr>
                  <th className="py-1.5">Tool / resource</th>
                  <th className="py-1.5">Scope cần</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(initialClients.tool_scopes).map(([tool, scopes]) => (
                  <tr key={tool} className="border-t border-border-strong">
                    <td className="py-2 font-mono text-xs text-foreground">{tool}</td>
                    <td className="py-2 text-muted">{scopes.join(' + ')}</td>
                  </tr>
                ))}
                <tr className="border-t border-border-strong">
                  <td className="py-2 font-mono text-xs text-foreground">
                    kb://roles, kb://frameworks/…
                  </td>
                  <td className="py-2 text-muted">{initialClients.resource_scopes.join(' + ')}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </details>
      </main>
    </>
  );
}

const control =
  'min-h-9 rounded-lg border border-border-strong bg-transparent px-2 text-sm text-foreground';

function ReviewForm({
  submission,
  draft,
  onEdit,
  busy,
  onApprove,
  onReject,
}: {
  submission: Submission;
  draft: Draft;
  onEdit: (patch: Partial<Draft>) => void;
  busy: boolean;
  onApprove: () => void;
  onReject: () => void;
}) {
  const id = submission.submission_id;
  const complete =
    lines(draft.signals).length > 0 &&
    lines(draft.hints).length > 0 &&
    draft.text.trim().length >= 10;
  return (
    <div className="space-y-2 rounded-lg border border-border-strong p-3">
      <label className="flex flex-col gap-1 text-xs font-medium text-muted">
        Đề câu hỏi
        <textarea
          rows={2}
          maxLength={2000}
          value={draft.text}
          onChange={(e) => onEdit({ text: e.target.value })}
          className={`${control} py-1.5`}
        />
      </label>
      <div className="flex flex-wrap gap-2">
        <label className="flex items-center gap-2 text-xs font-medium text-muted">
          Loại
          <select
            value={draft.type}
            onChange={(e) => onEdit({ type: e.target.value })}
            className={control}
          >
            <option value="technical">technical</option>
            <option value="behavioral">behavioral</option>
            <option value="situational">situational</option>
          </select>
        </label>
        <label className="flex items-center gap-2 text-xs font-medium text-muted">
          Độ khó
          <select
            value={draft.difficulty}
            onChange={(e) => onEdit({ difficulty: e.target.value })}
            className={control}
          >
            <option value="easy">easy</option>
            <option value="medium">medium</option>
            <option value="hard">hard</option>
          </select>
        </label>
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        <label className="flex flex-col gap-1 text-xs font-medium text-muted">
          Ý mong đợi (mỗi dòng một ý, chỉ grader thấy)
          <textarea
            rows={3}
            value={draft.signals}
            onChange={(e) => onEdit({ signals: e.target.value })}
            className={`${control} py-1.5`}
          />
        </label>
        <label className="flex flex-col gap-1 text-xs font-medium text-muted">
          Gợi ý hỏi tiếp (mỗi dòng một ý)
          <textarea
            rows={3}
            value={draft.hints}
            onChange={(e) => onEdit({ hints: e.target.value })}
            className={`${control} py-1.5`}
          />
        </label>
      </div>
      {!complete && (
        <p className="text-xs text-warning">
          Cần đề câu hỏi, ít nhất 1 ý mong đợi và 1 gợi ý hỏi tiếp trước khi duyệt.
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <input
          aria-label={`Ghi chú duyệt ${id}`}
          placeholder="Ghi chú (tuỳ chọn)"
          maxLength={1000}
          value={draft.note}
          onChange={(e) => onEdit({ note: e.target.value })}
          className="min-h-9 min-w-0 flex-1 rounded-lg border border-border-strong bg-transparent px-3 text-sm"
        />
        <button type="button" className={button} disabled={busy || !complete} onClick={onApprove}>
          <Check className="size-4" aria-hidden="true" /> Duyệt
        </button>
        <button type="button" className={button} disabled={busy} onClick={onReject}>
          <X className="size-4" aria-hidden="true" /> Từ chối
        </button>
      </div>
    </div>
  );
}
