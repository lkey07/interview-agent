'use client';

import type { ReactElement, ReactNode } from 'react';
import {
  Bar,
  BarStack,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { Column, Overview } from './data';
import { formatDuration, formatInt } from './format';
import { Table } from './Table';

const day = new Intl.DateTimeFormat('vi-VN', { day: 'numeric', month: 'numeric' });
const weekday = new Intl.DateTimeFormat('vi-VN', {
  weekday: 'long',
  day: 'numeric',
  month: 'numeric',
});
const clock = new Intl.DateTimeFormat('vi-VN', { hour: '2-digit', minute: '2-digit' });

const toSeconds = (ms: number | null) => (ms === null ? null : ms / 1000);

function toRow(column: Column, hours: boolean) {
  const start = column.start * 1000;
  return {
    ...column,
    fine: column.runs - column.failed,
    p50: toSeconds(column.p50_ms),
    p95: toSeconds(column.p95_ms),
    tick: hours ? clock.format(start) : day.format(start),
    title: hours
      ? `${clock.format(start)}–${clock.format(start + 3_600_000)} ngày ${day.format(start)}`
      : weekday.format(start),
  };
}
type Row = ReturnType<typeof toRow>;

type Series = { color: string; label: string; value: (row: Row) => string };

const RUNS: Series[] = [
  { color: 'var(--chart-1)', label: 'Không lỗi', value: (row) => formatInt(row.fine) },
  { color: 'var(--chart-bad)', label: 'Lỗi', value: (row) => formatInt(row.failed) },
];
const WAITING = [
  {
    key: 'p50',
    color: 'var(--chart-1)',
    label: 'Thường phải chờ',
    value: (row: Row) => formatDuration(row.p50_ms),
  },
  {
    key: 'p95',
    color: 'var(--chart-2)',
    label: '5% số lượt lâu hơn',
    value: (row: Row) => formatDuration(row.p95_ms),
  },
] as const;

const axis = { tickLine: false, tick: { fill: 'var(--muted)', fontSize: 12 } } as const;

/** Both charts have the same columns, so that a slow day can be compared with its errors. */
function Chart({
  title,
  note,
  rows,
  series,
  unit = '',
  children,
}: {
  title: string;
  note: string;
  rows: Row[];
  series: readonly Series[];
  unit?: string;
  children: ReactNode;
}) {
  return (
    <figure className="min-w-0 rounded-2xl border border-border-strong bg-surface p-4 sm:p-5">
      <figcaption>
        <h2 className="text-base font-bold">{title}</h2>
        <p className="mt-0.5 text-sm text-muted">{note}</p>
        <p className="mb-2 mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
          {series.map(({ color, label }) => (
            <span key={label} className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm" style={{ background: color }} />
              {label}
            </span>
          ))}
        </p>
      </figcaption>
      <ResponsiveContainer width="100%" height={220}>
        <ComposedChart data={rows} margin={{ top: 8, right: 4, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--border)" />
          <XAxis
            dataKey="tick"
            scale="band"
            axisLine={{ stroke: 'var(--border-strong)' }}
            minTickGap={12}
            {...axis}
          />
          <YAxis
            width={44}
            axisLine={false}
            allowDecimals={false}
            niceTicks="snap125"
            tickFormatter={(value) => formatInt(value) + unit}
            {...axis}
          />
          <Tooltip
            isAnimationActive={false}
            cursor={{ stroke: 'var(--border-strong)' }}
            content={({ active, payload }) => {
              const row = payload?.[0]?.payload as Row | undefined;
              if (!active || !row) return null;
              return (
                <div className="rounded-xl border border-border-strong bg-surface px-3 py-2 text-xs shadow-soft">
                  <p className="font-semibold">{row.title}</p>
                  {series.map(({ color, label, value }) => (
                    <p key={label} className="mt-1 flex items-center gap-2 text-muted">
                      <span className="h-0.5 w-3" style={{ background: color }} />
                      <strong className="text-foreground">{value(row)}</strong> {label}
                    </p>
                  ))}
                </div>
              );
            }}
          />
          {children}
        </ComposedChart>
      </ResponsiveContainer>
    </figure>
  );
}

/** No line reaches a day between two days without runs, so it gets a point. */
const lonelyDot =
  (rows: Row[], key: 'p50' | 'p95', color: string) =>
  ({ cx, cy, index }: { cx?: number; cy?: number; index: number }): ReactElement => {
    const alone = [index - 1, index + 1].every((near) => (rows[near]?.[key] ?? null) === null);
    return <circle key={index} cx={cx} cy={cy} r={alone && cy ? 4 : 0} fill={color} />;
  };

export function Charts({ overview }: { overview: Overview }) {
  const hours = overview.column_seconds < 86_400;
  const rows = overview.columns.map((column) => toRow(column, hours));
  const bar = { maxBarSize: 24, isAnimationActive: false };
  return (
    <section aria-label="Biểu đồ" className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2">
        <Chart
          title="Số lượt chạy"
          note={hours ? 'Theo từng giờ' : 'Theo từng ngày'}
          rows={rows}
          series={RUNS}
        >
          <BarStack stackId="runs" radius={[4, 4, 0, 0]}>
            <Bar dataKey="fine" fill="var(--chart-1)" {...bar} />
            <Bar
              dataKey="failed"
              fill="var(--chart-bad)"
              stroke="var(--surface)"
              strokeWidth={2}
              {...bar}
            />
          </BarStack>
        </Chart>
        <Chart
          title="Thời gian chờ AI trả lời"
          note="Từ lúc gửi câu trả lời đến lúc có câu hỏi tiếp theo"
          rows={rows}
          series={WAITING}
          unit=" s"
        >
          {WAITING.map(({ key, color }) => (
            <Line
              key={key}
              dataKey={key}
              stroke={color}
              strokeWidth={2}
              strokeLinecap="round"
              dot={lonelyDot(rows, key, color)}
              activeDot={{ r: 5, stroke: 'var(--surface)', strokeWidth: 2 }}
              isAnimationActive={false}
            />
          ))}
        </Chart>
      </div>
      <details className="rounded-2xl border border-border-strong bg-surface px-4 py-3 sm:px-5">
        <summary className="cursor-pointer text-sm font-semibold">
          Xem hai biểu đồ dưới dạng bảng
        </summary>
        <div className="mt-2">
          <Table
            name="Số liệu của hai biểu đồ"
            head={[
              hours ? 'Giờ' : 'Ngày',
              'Lượt',
              'Lỗi',
              'Bị chặn',
              'Thường phải chờ',
              '5% lâu hơn',
            ]}
            rows={rows.map((row) => ({
              key: row.title,
              cells: [
                row.title,
                formatInt(row.runs),
                formatInt(row.failed),
                formatInt(row.blocked),
                formatDuration(row.p50_ms),
                formatDuration(row.p95_ms),
              ],
            }))}
          />
        </div>
      </details>
    </section>
  );
}
