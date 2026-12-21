'use client';

import { useT } from '@/lib/i18n';
import type { CompetencyProgressTrend, MemorySessionRecord } from '@/types/interview';

const SERIES_COLORS = [
  'var(--series-1)',
  'var(--series-2)',
  'var(--series-3)',
  'var(--series-4)',
  'var(--series-5)',
  'var(--series-6)',
];

// Bảng màu riêng cho nền sáng và nền tối, đã kiểm tra tương phản và mù màu trên màu surface.
const SERIES_THEME = [
  '[--series-1:#2563eb] [--series-2:#d9631a] [--series-3:#0b8a70]',
  '[--series-4:#7c4ddb] [--series-5:#a07800] [--series-6:#c2417a]',
  '[.dark_&]:[--series-1:#4a86e8] [.dark_&]:[--series-2:#d9702c] [.dark_&]:[--series-3:#16a579]',
  '[.dark_&]:[--series-4:#9b7cf0] [.dark_&]:[--series-5:#b08a0c] [.dark_&]:[--series-6:#da5f95]',
].join(' ');

/** Vertical distance between topics with the same score, in chart units (one score is 52). */
const SERIES_GAP = 5;

type Props = {
  sessions: MemorySessionRecord[];
  trends: CompetencyProgressTrend[];
  nameOf: (competencyId: string) => string;
};

function shortDate(iso: string, locale: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso.slice(0, 10);
  return parsed.toLocaleDateString(locale, { day: 'numeric', month: 'numeric' });
}

/** Scores per topic over at least two interviews. */
export function ProgressChart({ sessions, trends, nameOf }: Props) {
  const t = useT();
  const width = 720;
  const height = 280;
  const padLeft = 44;
  const padRight = 36;
  const padTop = 20;
  const padBottom = 52;
  const plotWidth = width - padLeft - padRight;
  const plotHeight = height - padTop - padBottom;

  const sessionIndex = new Map(sessions.map((s, idx) => [s.session_id, idx]));
  const xForIndex = (idx: number) => {
    return padLeft + (idx / (sessions.length - 1)) * plotWidth;
  };
  const yForScore = (score: number) => padTop + ((5 - score) / 4) * plotHeight;

  return (
    <div className={`space-y-2 ${SERIES_THEME}`}>
      <div
        tabIndex={0}
        role="region"
        aria-label={t('Biểu đồ điểm, cuộn ngang được')}
        className="w-full overflow-x-auto rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
      >
        {/* Giới hạn bề rộng để biểu đồ không chiếm cả màn hình. */}
        <svg
          viewBox={`0 0 ${width} ${height}`}
          role="img"
          aria-label={t('Điểm từng chủ đề qua các buổi phỏng vấn')}
          className="mx-auto h-auto w-full min-w-[460px] max-w-3xl text-[17px] sm:text-[15px] md:text-[12px] lg:text-[11px] [&:has(.series:hover)_.series:not(:hover)]:opacity-20"
        >
          {[1, 2, 3, 4, 5].map((tick) => {
            const y = yForScore(tick);
            return (
              <g key={tick}>
                <line
                  x1={padLeft}
                  y1={y}
                  x2={width - padRight}
                  y2={y}
                  stroke="var(--border-strong)"
                  strokeWidth={1}
                />
                <text x={padLeft - 14} y={y + 4} textAnchor="end" fill="var(--muted)">
                  {tick}
                </text>
              </g>
            );
          })}

          {sessions.map((session, idx) => {
            const x = xForIndex(idx);
            return (
              <text
                key={session.session_id}
                x={x}
                y={height - 28}
                textAnchor="middle"
                fill="var(--muted)"
              >
                <tspan x={x}>
                  {session.mode === 'practice'
                    ? t('Luyện tập {0}', idx + 1)
                    : t('Buổi {0}', idx + 1)}
                </tspan>
                <tspan x={x} dy="1.25em">
                  {shortDate(session.date, t.locale)}
                </tspan>
              </text>
            );
          })}

          {trends.map((trend, trendIdx) => {
            const color = SERIES_COLORS[trendIdx % SERIES_COLORS.length];
            // Scores are whole numbers, so topics often share a point: each line sits a little apart.
            const shift = (trendIdx - (trends.length - 1) / 2) * SERIES_GAP;
            const points = trend.history
              .map((point) => {
                const idx = sessionIndex.get(point.session_id);
                if (idx === undefined) return null;
                return { x: xForIndex(idx), y: yForScore(point.score) + shift, point };
              })
              .filter((p): p is NonNullable<typeof p> => p !== null);

            if (!points.length) return null;
            const polyline = points.map((p) => `${p.x},${p.y}`).join(' ');

            return (
              <g key={trend.competency_id} className="series transition-opacity duration-200">
                <title>{nameOf(trend.competency_id)}</title>
                {points.length > 1 && (
                  <>
                    <polyline
                      fill="none"
                      stroke={color}
                      strokeWidth={2}
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      points={polyline}
                    />
                    {/* Vùng rê chuột rộng hơn nét vẽ. */}
                    <polyline fill="none" stroke="transparent" strokeWidth={14} points={polyline} />
                  </>
                )}
                {points.map((p) => (
                  <g key={`${trend.competency_id}-${p.point.session_id}`} className="group">
                    <title>
                      {`${nameOf(trend.competency_id)}: ${p.point.score}/5 (${shortDate(p.point.date, t.locale)})`}
                    </title>
                    <circle cx={p.x} cy={p.y} r={14} fill="transparent" />
                    <circle
                      cx={p.x}
                      cy={p.y}
                      r={4}
                      fill={color}
                      stroke="var(--surface)"
                      strokeWidth={2}
                      className="transition-transform duration-200 [transform-box:fill-box] [transform-origin:center] group-hover:scale-150"
                    />
                  </g>
                ))}
              </g>
            );
          })}
        </svg>
      </div>

      <ul className="flex flex-wrap justify-center gap-x-4 gap-y-1 text-xs">
        {trends.map((trend, idx) => {
          const color = SERIES_COLORS[idx % SERIES_COLORS.length];
          return (
            <li key={trend.competency_id} className="inline-flex max-w-full items-center gap-1.5">
              <span
                className="inline-block h-1.5 w-3 shrink-0 rounded-full"
                style={{ backgroundColor: color }}
                aria-hidden="true"
              />
              <span className="min-w-0 font-medium text-foreground">
                {nameOf(trend.competency_id)}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
