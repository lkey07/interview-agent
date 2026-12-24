'use client';

import {
  ChevronDown,
  CircleAlert,
  CircleCheck,
  Clock3,
  RefreshCw,
  ShieldAlert,
  X,
} from 'lucide-react';
import { useState, type ReactNode } from 'react';
import { PageHeader } from '@/components/ui/PageHeader';
import { SegmentedControl } from '@/components/ui/SegmentedControl';
import { Charts } from './Charts';
import { useMonitoring, type Overview, type RunPage, type RunRow } from './data';
import { formatDateTime, formatDuration, formatInt, formatShare, formatShort } from './format';
import { actionName, errorName, reasonName, STATUSES } from './labels';
import { RunDetails } from './RunDetails';
import { Table } from './Table';

const card = 'min-w-0 rounded-2xl border border-border-strong bg-surface';

const PERIODS = [
  { value: '1', label: '24 giờ' },
  { value: '7', label: '7 ngày' },
  { value: '30', label: '30 ngày' },
] as const;
const SHOWN = [
  { value: 'all', label: 'Tất cả' },
  { value: 'problems', label: 'Có lỗi' },
  { value: 'blocked', label: 'Bị chặn' },
] as const;

const LOOKS = {
  success: { Icon: CircleCheck, tone: 'text-success' },
  error: { Icon: CircleAlert, tone: 'text-danger' },
  pending: { Icon: Clock3, tone: 'text-muted' },
  blocked: { Icon: ShieldAlert, tone: 'text-warning' },
};

type Filter = {
  show: (typeof SHOWN)[number]['value'];
  action: string;
  session: string;
  page: number;
};

function Tile({ label, value, note }: { label: string; value: string; note: string }) {
  return (
    <div className={`${card} p-4 sm:p-5`}>
      <dt className="text-sm text-muted">{label}</dt>
      <dd>
        <span className="mt-1 block text-3xl font-semibold">{value}</span>
        <span className="mt-1 block text-sm text-muted">{note}</span>
      </dd>
    </div>
  );
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className={`${card} p-4 sm:p-5`}>
      <h2 className="text-base font-bold">{title}</h2>
      <div className="mt-2">{children}</div>
    </section>
  );
}

/** A number of failures; none is not worth a glance. */
const Failures = ({ count, of }: { count: number; of: number }) =>
  count ? (
    <span className="text-danger">
      {formatInt(count)} ({formatShare(count, of)})
    </span>
  ) : (
    <span className="text-muted">0</span>
  );

function Numbers({ overview }: { overview: Overview }) {
  const { totals, actions, models } = overview;
  return (
    <>
      <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Tile
          label="Lượt chạy"
          value={formatInt(totals.runs)}
          note={`${formatInt(totals.failed)} lỗi, ${formatInt(totals.blocked)} bị chặn`}
        />
        <Tile
          label="Thường phải chờ AI"
          value={formatDuration(totals.p50_ms)}
          note={`5% số lượt lâu hơn ${formatDuration(totals.p95_ms)}`}
        />
        <Tile
          label="Lượt gọi mô hình"
          value={formatInt(totals.calls)}
          note={`${formatInt(totals.failed_calls)} hỏng (${formatShare(totals.failed_calls, totals.calls)})`}
        />
        <Tile
          label="Token"
          value={formatShort(totals.input_tokens + totals.output_tokens)}
          note={`${formatShort(totals.input_tokens)} vào, ${formatShort(totals.output_tokens)} ra`}
        />
      </dl>
      <Charts overview={overview} />
      {actions.length > 0 && (
        <Card title="Theo việc">
          <Table
            name="Theo việc"
            head={['Việc', 'Lượt', 'Lỗi', 'Thường mất', '5% lâu hơn', 'Gọi mô hình', 'Token']}
            rows={actions.map((item) => ({
              key: item.action,
              cells: [
                actionName(item.action),
                formatInt(item.runs),
                <Failures key="failed" count={item.failed} of={item.runs} />,
                formatDuration(item.p50_ms),
                formatDuration(item.p95_ms),
                formatInt(item.calls),
                formatShort(item.input_tokens + item.output_tokens),
              ],
            }))}
          />
        </Card>
      )}
      {models.length > 0 && (
        <Card title="Theo mô hình">
          <Table
            name="Theo mô hình"
            head={['Mô hình', 'Lượt gọi', 'Hỏng', 'Thường mất', '5% lâu hơn', 'Token']}
            rows={models.map((item) => ({
              key: item.model,
              cells: [
                <>
                  {item.model}
                  {item.failed > 0 && (
                    <span className="mt-0.5 block max-w-[11rem] whitespace-normal sm:max-w-xs text-xs font-normal text-muted">
                      {Object.entries(item.reasons)
                        .map(([reason, times]) => `${reasonName(reason)}: ${formatInt(times)}`)
                        .join(', ')}
                    </span>
                  )}
                </>,
                formatInt(item.calls),
                <Failures key="failed" count={item.failed} of={item.calls} />,
                formatDuration(item.p50_ms),
                formatDuration(item.p95_ms),
                formatShort(item.input_tokens + item.output_tokens),
              ],
            }))}
          />
        </Card>
      )}
    </>
  );
}

function RunItem({ run, onSession }: { run: RunRow; onSession?: () => void }) {
  const [open, setOpen] = useState(false);
  const { Icon, tone } = LOOKS[run.status];
  return (
    <li className="border-t border-border">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="flex w-full items-center gap-3 px-4 py-3 text-left text-sm hover:bg-item-hover focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary sm:px-5"
      >
        <span className="grid min-w-0 flex-1 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-0.5 sm:grid-cols-[8.5rem_minmax(0,1fr)_8rem_10rem_5.5rem]">
          <span className="order-3 tabular-nums text-muted sm:order-none">
            {formatDateTime(run.started_at)}
          </span>
          <span className="order-1 font-medium sm:order-none">{actionName(run.action)}</span>
          <span className={`order-4 inline-flex items-center gap-1.5 sm:order-none ${tone}`}>
            <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
            {STATUSES[run.status]}
          </span>
          <span className="order-5 text-muted sm:order-none sm:text-right">
            {formatInt(run.calls)} lượt gọi
            {run.failed_calls > 0 && `, ${formatInt(run.failed_calls)} hỏng`}
          </span>
          <span className="order-2 text-right tabular-nums sm:order-none">
            {formatDuration(run.duration_ms)}
          </span>
          {run.error && (
            <span className="order-6 col-span-2 text-xs text-danger sm:order-none sm:col-span-4 sm:col-start-2">
              Lỗi: {errorName(run.error)}
            </span>
          )}
        </span>
        <ChevronDown
          className={`h-4 w-4 shrink-0 text-muted transition-transform ${open ? 'rotate-180' : ''}`}
          aria-hidden="true"
        />
      </button>
      {open && (
        <>
          {onSession && (
            <button
              type="button"
              onClick={onSession}
              className="mx-4 mb-3 text-sm font-medium text-primary underline-offset-4 hover:underline sm:mx-5"
            >
              Chỉ xem các lượt của buổi phỏng vấn này
            </button>
          )}
          <RunDetails id={run.id} />
        </>
      )}
    </li>
  );
}

function Runs({
  period,
  revision,
  actions,
  filter,
  change,
}: {
  period: string;
  revision: number;
  actions: string[];
  filter: Filter;
  change: (part: Partial<Filter>) => void;
}) {
  const query = new URLSearchParams({ show: filter.show, page: String(filter.page) });
  if (filter.action) query.set('action', filter.action);
  if (filter.session) query.set('session', filter.session);
  const { data, loading, failed } = useMonitoring<RunPage>(`/runs?${period}&${query}`, revision);
  const pages = data ? Math.max(1, Math.ceil(data.total / data.per_page)) : 1;
  return (
    <section className={card} aria-labelledby="runs">
      <div className="flex flex-wrap items-center gap-3 p-4 sm:px-5">
        <h2 id="runs" className="mr-auto text-base font-bold">
          Từng lượt chạy
        </h2>
        <select
          aria-label="Việc"
          value={filter.action}
          onChange={(event) => change({ action: event.target.value })}
          className="ui-field min-h-11 w-full cursor-pointer rounded-xl px-3 py-2 sm:w-56"
        >
          <option value="">Mọi việc</option>
          {actions.map((action) => (
            <option key={action} value={action}>
              {actionName(action)}
            </option>
          ))}
        </select>
        <div className="w-full sm:w-72">
          <SegmentedControl
            label="Lượt được xem"
            options={SHOWN}
            value={filter.show}
            onChange={(show) => change({ show })}
          />
        </div>
        {filter.session && (
          <button
            type="button"
            onClick={() => change({ session: '' })}
            className="ui-chip min-h-9 cursor-pointer"
          >
            Chỉ một buổi phỏng vấn
            <X className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="sr-only">, bấm để xem mọi buổi</span>
          </button>
        )}
      </div>
      {failed && (
        <p role="alert" className="px-4 pb-4 text-sm text-danger sm:px-5">
          Không tải được danh sách. Bấm Làm mới để thử lại.
        </p>
      )}
      {data && (
        <ul className={`transition-opacity ${loading ? 'opacity-50' : ''}`}>
          {data.runs.map((run) => (
            <RunItem
              key={run.id}
              run={run}
              onSession={
                run.session_id && !filter.session
                  ? () => change({ session: run.session_id!, show: 'all', action: '' })
                  : undefined
              }
            />
          ))}
        </ul>
      )}
      {data?.total === 0 && (
        <p className="border-t border-border px-5 py-10 text-center text-sm text-muted">
          Không có lượt nào.
        </p>
      )}
      {pages > 1 && (
        <div className="flex items-center justify-end gap-3 border-t border-border px-4 py-3 text-sm sm:px-5">
          <span className="text-muted">
            Trang {filter.page}/{pages}
          </span>
          {[
            { label: 'Trước', page: filter.page - 1 },
            { label: 'Sau', page: filter.page + 1 },
          ].map(({ label, page }) => (
            <button
              key={label}
              type="button"
              disabled={page < 1 || page > pages}
              onClick={() => change({ page })}
              className="ui-btn ui-btn-secondary min-h-9 px-4 py-1.5"
            >
              {label}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

export function Monitoring() {
  const [days, setDays] = useState<(typeof PERIODS)[number]['value']>('7');
  const [revision, setRevision] = useState(0);
  const [filter, setFilter] = useState<Filter>({ show: 'all', action: '', session: '', page: 1 });
  // A page number belongs to one choice of runs.
  const change = (part: Partial<Filter>) => setFilter((last) => ({ ...last, page: 1, ...part }));
  const period = `days=${days}&offset=${-new Date().getTimezoneOffset()}`;
  const { data, loading, failed } = useMonitoring<Overview>(`?${period}`, revision);

  return (
    <main>
      <PageHeader
        title="Theo dõi hệ thống"
        description="Mỗi lần AI làm việc là một lượt: soạn buổi phỏng vấn, đọc một câu trả lời, chấm điểm. Ở đây có nó chạy bao lâu và hỏng ở đâu."
      />
      <div className="mx-auto max-w-6xl space-y-4 px-4 pb-20 pt-8 sm:px-6">
        <div className="flex flex-wrap items-center gap-3">
          <div className="w-full sm:w-72">
            <SegmentedControl
              label="Khoảng thời gian"
              options={PERIODS}
              value={days}
              onChange={(value) => {
                setDays(value);
                change({});
              }}
            />
          </div>
          <button
            type="button"
            onClick={() => setRevision(revision + 1)}
            className="ui-btn ui-btn-secondary"
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            Làm mới
          </button>
          <p role="status" className="text-sm text-muted">
            {loading ? 'Đang tải…' : data && `Số liệu lúc ${formatDateTime(data.updated_at)}`}
          </p>
        </div>
        {failed && (
          <p role="alert" className="rounded-xl bg-danger-bg px-4 py-3 text-sm text-danger">
            Không tải được số liệu. Bấm Làm mới để thử lại.
          </p>
        )}
        {data && (
          <div className={`space-y-4 transition-opacity ${loading ? 'opacity-50' : ''}`}>
            <Numbers overview={data} />
          </div>
        )}
        <Runs
          period={period}
          revision={revision}
          actions={data?.actions.map((item) => item.action) ?? []}
          filter={filter}
          change={change}
        />
      </div>
    </main>
  );
}
