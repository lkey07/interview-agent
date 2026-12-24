'use client';

import { Archive, Check, Download, RefreshCw, X } from 'lucide-react';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { Table } from '@/app/observability/Table';
import { formatDateTime } from '@/app/observability/format';
import { PageHeader } from '@/components/ui/PageHeader';
import { SegmentedControl } from '@/components/ui/SegmentedControl';

type ClientsInfo = { clients: { client_id: string }[] };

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

type AuditEntry = {
  seq: number;
  ts: number;
  client_id: string;
  target: string;
  outcome: string;
  params: Record<string, unknown>;
};

const FIELDS: Record<string, string> = {
  text: 'câu hỏi (10–2000 ký tự)',
  type: 'loại câu hỏi',
  difficulty: 'độ khó',
  expected_signals: 'ý cần có trong câu trả lời (ít nhất 1)',
  follow_up_hints: 'gợi ý hỏi tiếp (ít nhất 1)',
  competency_id: 'chủ đề',
};
const TYPES: Record<string, string> = {
  technical: 'Kỹ thuật',
  behavioral: 'Hành vi',
  situational: 'Tình huống',
};
const DIFFICULTIES: Record<string, string> = { easy: 'Dễ', medium: 'Vừa', hard: 'Khó' };
const LANGUAGES: Record<string, string> = { vi: 'Tiếng Việt', en: 'English' };
const FLAGS: Record<string, string> = {
  possible_prompt_injection: 'Có thể chứa lệnh cho AI',
  possible_duplicate: 'Có thể trùng câu đã có',
  missing_metadata: 'Thiếu thông tin',
};
const CLIENTS: Record<string, string> = {
  'interviewer-agent': 'Người phỏng vấn AI',
  'grader-agent': 'Giám khảo AI',
  'external-client': 'Ứng dụng ngoài',
  'question-contributor': 'Người đề xuất câu hỏi',
};
const TARGETS: Record<string, string> = {
  search_questions: 'Tìm câu hỏi',
  get_question: 'Xem một câu hỏi',
  get_rubric: 'Lấy thang chấm',
  submit_question: 'Đề xuất câu hỏi',
  approve_question: 'Duyệt câu hỏi',
  reject_question: 'Từ chối câu hỏi',
  retire_question: 'Ngừng dùng câu hỏi',
  export_approved: 'Tải danh sách câu hỏi',
};
const OUTCOMES: Record<string, { label: string; tone: string }> = {
  ok: { label: 'Được', tone: 'text-success' },
  denied: { label: 'Không có quyền', tone: 'text-danger' },
  unauthenticated: { label: 'Sai khoá truy cập', tone: 'text-danger' },
  invalid_params: { label: 'Yêu cầu sai', tone: 'text-warning' },
  not_found: { label: 'Không tìm thấy', tone: 'text-muted' },
  error: { label: 'Lỗi', tone: 'text-danger' },
};
const STATUSES = [
  { value: 'pending_review', label: 'Chờ duyệt' },
  { value: 'approved', label: 'Đã duyệt' },
  { value: 'rejected', label: 'Từ chối' },
] as const;
const USES = [
  { value: 'active', label: 'Đang dùng' },
  { value: 'retired', label: 'Ngừng dùng' },
] as const;

const FIRST_CALLS = 10;

const clientName = (id: string) =>
  id.startsWith('admin:') ? 'Quản trị viên' : (CLIENTS[id] ?? id);
const targetName = (target: string) =>
  target.startsWith('kb://') ? 'Xem danh mục chủ đề' : (TARGETS[target] ?? target);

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

/** Calls of one kind in a row are one line: an interview reads the same thing dozens of times. */
function together(entries: AuditEntry[]) {
  const groups: { last: AuditEntry; count: number }[] = [];
  for (const entry of entries) {
    const group = groups.at(-1);
    if (
      group &&
      group.last.client_id === entry.client_id &&
      targetName(group.last.target) === targetName(entry.target) &&
      group.last.outcome === entry.outcome
    )
      group.count += 1;
    else groups.push({ last: entry, count: 1 });
  }
  return groups;
}

function Section({
  title,
  text,
  controls,
  children,
}: {
  title: string;
  text: string;
  controls?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="ui-card min-w-0" aria-label={title}>
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 p-5 sm:px-6">
        <div className="min-w-0 flex-1 basis-72">
          <h2 className="text-xl font-bold">{title}</h2>
          <p className="mt-0.5 text-sm text-muted">{text}</p>
        </div>
        {controls && <div className="flex flex-wrap items-center gap-2">{controls}</div>}
      </div>
      <div className="border-t border-border px-5 sm:px-6">{children}</div>
    </section>
  );
}

const Nothing = ({ children }: { children: string }) => (
  <p className="py-8 text-center text-sm text-muted">{children}</p>
);

/** Where a question belongs, in one line. */
const Tags = ({ parts }: { parts: (string | undefined)[] }) => (
  <p className="text-[13px] text-muted [overflow-wrap:anywhere]">
    {parts.filter(Boolean).join(' · ')}
  </p>
);

function Points({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div className="min-w-0 text-[13px] leading-relaxed">
      <p className="font-semibold">{title}</p>
      <ul className="list-disc pl-5 text-muted [overflow-wrap:anywhere]">
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

export function KnowledgeBaseAdmin({ initialClients }: { initialClients: ClientsInfo }) {
  const [status, setStatus] = useState<Submission['status']>('pending_review');
  const [submissions, setSubmissions] = useState<Submission[]>([]);
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [client, setClient] = useState('');
  const [allCalls, setAllCalls] = useState(false);
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [published, setPublished] = useState<Published[]>([]);
  const [use, setUse] = useState<Published['status']>('active');
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);

  const load = useCallback(async () => {
    setError(null);
    try {
      const query = new URLSearchParams({ limit: '300', ...(client && { client_id: client }) });
      const [asked, used, calls] = await Promise.all(
        [`submissions?status=${status}`, `questions?status=${use}`, `audit?${query}`].map(
          async (path) => {
            const response = await fetch(`/api/v1/admin/kb/${path}`, { cache: 'no-store' });
            if (!response.ok) throw new Error(String(response.status));
            return response.json();
          },
        ),
      );
      setSubmissions(asked.submissions ?? []);
      setPublished(used.questions ?? []);
      setAudit(calls.entries ?? []);
    } catch {
      setError('Không tải được dữ liệu. Bấm Làm mới để thử lại.');
    }
  }, [status, use, client]);

  useEffect(() => {
    void load();
  }, [load, revision]);

  const calls = together(audit);
  const draft = (s: Submission) => drafts[s.submission_id] ?? draftOf(s);
  const edit = (s: Submission, patch: Partial<Draft>) =>
    setDrafts((all) => ({ ...all, [s.submission_id]: { ...draft(s), ...patch } }));

  const post = async (path: string, body: unknown, key: string) => {
    setBusy(key);
    setError(null);
    try {
      const res = await fetch(`/api/v1/admin/kb/${path}`, {
        method: 'POST',
        body: JSON.stringify(body),
      });
      if (res.ok) return setRevision((r) => r + 1);
      const data = await res.json().catch(() => ({}));
      const fields: string[] = data.detail?.invalid_fields ?? [];
      setError(
        data.code === 'SUBMISSION_INCOMPLETE'
          ? `Chưa duyệt được, cần sửa: ${fields.map((f) => FIELDS[f] ?? f).join(', ')}.`
          : data.code === 'SUBMISSION_ALREADY_REVIEWED' || data.code === 'QUESTION_ALREADY_RETIRED'
            ? 'Câu này đã được xử lý trước đó.'
            : 'Không lưu được quyết định. Hãy thử lại.',
      );
    } catch {
      setError('Không lưu được quyết định. Hãy thử lại.');
    } finally {
      setBusy(null);
    }
  };

  const approve = (s: Submission) => {
    const d = draft(s);
    const original = draftOf(s);
    // Only what the admin changed; the rest stays as proposed.
    const edits: Record<string, unknown> = { note: d.note };
    if (d.text !== original.text) edits.text = d.text;
    if (d.type !== original.type) edits.type = d.type;
    if (d.difficulty !== original.difficulty) edits.difficulty = d.difficulty;
    if (d.signals !== original.signals) edits.expected_signals = lines(d.signals);
    if (d.hints !== original.hints) edits.follow_up_hints = lines(d.hints);
    return post(`submissions/${s.submission_id}/approve`, edits, s.submission_id);
  };

  const exportApproved = async () => {
    const res = await fetch('/api/v1/admin/kb/questions/export', { cache: 'no-store' });
    if (!res.ok) {
      setError('Không tải được danh sách câu hỏi.');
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
    <main>
      <PageHeader
        title="Ngân hàng câu hỏi"
        description="Duyệt câu hỏi được đề xuất, quản lý câu đang dùng và xem ai đã dùng ngân hàng."
        actions={
          <button
            type="button"
            className="ui-btn ui-btn-band"
            onClick={() => setRevision((r) => r + 1)}
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" /> Làm mới
          </button>
        }
      />
      <div className="mx-auto max-w-6xl space-y-5 px-4 pb-20 pt-6 sm:px-6 sm:pt-8">
        {error && (
          <p role="alert" className="rounded-xl bg-danger-bg px-4 py-3 text-sm text-danger">
            {error}
          </p>
        )}

        <Section
          title="Câu hỏi được đề xuất"
          text="Câu được duyệt sẽ có trong các buổi phỏng vấn sau."
          controls={
            <div className="w-full sm:w-80">
              <SegmentedControl
                label="Trạng thái"
                options={STATUSES}
                value={status}
                onChange={setStatus}
              />
            </div>
          }
        >
          {submissions.length === 0 ? (
            <Nothing>Không có câu nào ở đây.</Nothing>
          ) : (
            <ul className="divide-y divide-border">
              {submissions.map((s) => (
                <li key={s.submission_id} className="space-y-2.5 py-5">
                  <p className="font-semibold leading-snug [overflow-wrap:anywhere]">
                    {s.payload.text}
                  </p>
                  <Tags
                    parts={[
                      s.payload.role,
                      s.level,
                      s.competency_id,
                      LANGUAGES[s.language],
                      `${clientName(s.client_id)} gửi ${formatDateTime(s.submitted_at)}`,
                    ]}
                  />
                  {s.flags.length > 0 && (
                    <p className="flex flex-wrap gap-1.5 text-xs font-medium">
                      {s.flags.map((flag) => (
                        <span
                          key={flag}
                          className="rounded-md bg-warning-bg px-2 py-0.5 text-warning"
                        >
                          {FLAGS[flag] ?? flag}
                        </span>
                      ))}
                    </p>
                  )}
                  {s.payload.rationale && (
                    <p className="text-[13px] text-muted">Lý do đề xuất: {s.payload.rationale}</p>
                  )}
                  <Points
                    title="Câu gần giống đã có"
                    items={(s.payload.similar_questions ?? []).map(
                      (q) =>
                        `${q.text} (${q.match === 'meaning' ? 'giống nghĩa' : 'giống chữ'} ${Math.round(q.similarity * 100)}%)`,
                    )}
                  />
                  {s.status === 'pending_review' ? (
                    <ReviewForm
                      id={s.submission_id}
                      draft={draft(s)}
                      onEdit={(patch) => edit(s, patch)}
                      busy={busy === s.submission_id}
                      onApprove={() => approve(s)}
                      onReject={() =>
                        post(
                          `submissions/${s.submission_id}/reject`,
                          { note: draft(s).note },
                          s.submission_id,
                        )
                      }
                    />
                  ) : (
                    <>
                      <Points
                        title="Ý cần có trong câu trả lời"
                        items={s.payload.expected_signals}
                      />
                      <p className="text-[13px] text-muted">
                        {s.status === 'approved' ? 'Đã duyệt' : 'Đã từ chối'}{' '}
                        {formatDateTime(s.reviewed_at)}
                        {s.review_note ? `: ${s.review_note}` : ''}
                      </p>
                    </>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section
          title="Câu hỏi thêm vào ngân hàng"
          text="Câu ngừng dùng không được hỏi nữa, nhưng vẫn cần để xem lại các buổi cũ."
          controls={
            <>
              <div className="w-56">
                <SegmentedControl
                  label="Đang dùng hay không"
                  options={USES}
                  value={use}
                  onChange={setUse}
                />
              </div>
              <button
                type="button"
                className="ui-btn ui-btn-secondary"
                onClick={() => void exportApproved()}
              >
                <Download className="h-4 w-4" aria-hidden="true" /> Tải về
              </button>
            </>
          }
        >
          {published.length === 0 ? (
            <Nothing>Không có câu nào ở đây.</Nothing>
          ) : (
            <ul className="divide-y divide-border">
              {published.map((q) => (
                <li key={q.question_id} className="space-y-2.5 py-5">
                  <p className="font-semibold leading-snug [overflow-wrap:anywhere]">{q.text}</p>
                  <Tags
                    parts={[
                      q.role,
                      q.level,
                      q.competency_id,
                      LANGUAGES[q.language],
                      TYPES[q.type],
                      DIFFICULTIES[q.difficulty],
                      `duyệt ${formatDateTime(q.approved_at)}`,
                    ]}
                  />
                  <div className="grid gap-3 sm:grid-cols-2">
                    <Points title="Ý cần có trong câu trả lời" items={q.expected_signals} />
                    <Points title="Gợi ý hỏi tiếp" items={q.follow_up_hints} />
                  </div>
                  {q.status === 'active' ? (
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        aria-label={`Lý do ngừng dùng câu: ${q.text}`}
                        placeholder="Lý do ngừng dùng (không bắt buộc)"
                        maxLength={1000}
                        value={reasons[q.question_id] ?? ''}
                        onChange={(e) =>
                          setReasons((r) => ({ ...r, [q.question_id]: e.target.value }))
                        }
                        className="ui-field min-w-0 flex-1 basis-56 py-2.5"
                      />
                      <button
                        type="button"
                        className="ui-btn ui-btn-secondary"
                        disabled={busy === q.question_id}
                        onClick={() =>
                          post(
                            `questions/${q.question_id}/retire`,
                            { reason: reasons[q.question_id] ?? '' },
                            q.question_id,
                          )
                        }
                      >
                        <Archive className="h-4 w-4" aria-hidden="true" /> Ngừng dùng
                      </button>
                    </div>
                  ) : (
                    <p className="text-[13px] text-muted">
                      Ngừng dùng {formatDateTime(q.retired_at)}
                      {q.retire_reason ? `: ${q.retire_reason}` : ''}
                    </p>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section
          title="Ai đã dùng ngân hàng"
          text="300 lần gần nhất. Chỉ giám khảo AI được đọc thang chấm."
          controls={
            <select
              aria-label="Chỉ xem của"
              value={client}
              onChange={(e) => setClient(e.target.value)}
              className="ui-field w-60 py-2.5"
            >
              <option value="">Tất cả</option>
              {initialClients.clients.map((c) => (
                <option key={c.client_id} value={c.client_id}>
                  {clientName(c.client_id)}
                </option>
              ))}
            </select>
          }
        >
          {audit.length === 0 ? (
            <Nothing>Chưa có ai dùng.</Nothing>
          ) : (
            <div className="py-3">
              <Table
                name="Ai đã dùng ngân hàng"
                head={['Ai, làm gì', 'Số lần', 'Kết quả', 'Gần nhất']}
                rows={calls.slice(0, allCalls ? undefined : FIRST_CALLS).map(({ last, count }) => ({
                  key: String(last.seq),
                  cells: [
                    <span key="who">
                      {clientName(last.client_id)}
                      <span className="block text-[13px] font-normal text-muted">
                        {targetName(last.target)}
                      </span>
                    </span>,
                    count,
                    <span key="outcome" className={OUTCOMES[last.outcome]?.tone}>
                      {OUTCOMES[last.outcome]?.label ?? last.outcome}
                    </span>,
                    formatDateTime(last.ts),
                  ],
                }))}
              />
              {calls.length > FIRST_CALLS && (
                <button
                  type="button"
                  aria-expanded={allCalls}
                  onClick={() => setAllCalls(!allCalls)}
                  className="min-h-11 w-full border-t border-border pt-2 text-sm font-semibold text-primary underline-offset-4 hover:underline"
                >
                  {allCalls ? 'Thu gọn' : `Xem thêm ${calls.length - FIRST_CALLS} dòng`}
                </button>
              )}
            </div>
          )}
        </Section>
      </div>
    </main>
  );
}

const label = 'block min-w-0 text-[13px] font-medium';
const field = 'ui-field mt-1 px-3 py-2 font-normal';

function ReviewForm({
  id,
  draft,
  onEdit,
  busy,
  onApprove,
  onReject,
}: {
  id: string;
  draft: Draft;
  onEdit: (patch: Partial<Draft>) => void;
  busy: boolean;
  onApprove: () => void;
  onReject: () => void;
}) {
  const complete =
    lines(draft.signals).length > 0 &&
    lines(draft.hints).length > 0 &&
    draft.text.trim().length >= 10;
  const choice = (name: 'type' | 'difficulty', title: string, words: Record<string, string>) => (
    <label className={label}>
      {title}
      <select
        value={draft[name]}
        onChange={(e) => onEdit({ [name]: e.target.value })}
        className={field}
      >
        {Object.entries(words).map(([value, word]) => (
          <option key={value} value={value}>
            {word}
          </option>
        ))}
      </select>
    </label>
  );
  const area = (name: 'text' | 'signals' | 'hints', title: string, rows: number) => (
    <label className={label}>
      {title}
      <textarea
        rows={rows}
        maxLength={name === 'text' ? 2000 : undefined}
        value={draft[name]}
        onChange={(e) => onEdit({ [name]: e.target.value })}
        className={field}
      />
    </label>
  );
  return (
    <div className="space-y-3 rounded-2xl bg-inset p-4">
      {area('text', 'Câu hỏi', 2)}
      <div className="grid gap-3 sm:grid-cols-2">
        {choice('type', 'Loại', TYPES)}
        {choice('difficulty', 'Độ khó', DIFFICULTIES)}
        {area('signals', 'Ý cần có trong câu trả lời (mỗi dòng một ý, chỉ giám khảo thấy)', 3)}
        {area('hints', 'Gợi ý hỏi tiếp (mỗi dòng một ý)', 3)}
      </div>
      {!complete && (
        <p className="text-[13px] text-warning">
          Cần có câu hỏi, ít nhất một ý cần có và một gợi ý hỏi tiếp thì mới duyệt được.
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <input
          aria-label={`Ghi chú cho câu ${id}`}
          placeholder="Ghi chú (không bắt buộc)"
          maxLength={1000}
          value={draft.note}
          onChange={(e) => onEdit({ note: e.target.value })}
          className="ui-field min-w-0 flex-1 basis-56 py-2.5"
        />
        <button
          type="button"
          className="ui-btn ui-btn-primary"
          disabled={busy || !complete}
          onClick={onApprove}
        >
          <Check className="h-4 w-4" aria-hidden="true" /> Duyệt
        </button>
        <button
          type="button"
          className="ui-btn ui-btn-secondary"
          disabled={busy}
          onClick={onReject}
        >
          <X className="h-4 w-4" aria-hidden="true" /> Từ chối
        </button>
      </div>
    </div>
  );
}
