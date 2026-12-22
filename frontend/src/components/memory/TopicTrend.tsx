import { useT } from '@/lib/i18n';
import { shortDate } from '@/lib/sessions';
import type { CompetencyProgressTrend, MemorySessionRecord } from '@/types/interview';

const WIDTH = 168;
const HEIGHT = 44;
const EDGE = 7;
const y = (score: number) => EDGE + ((5 - score) / 4) * (HEIGHT - 2 * EDGE);

/** The scores of one topic, one place per interview; the same scale from 1 to 5 in every row. */
export function TopicTrend({
  trend,
  sessions,
  name,
}: {
  trend: CompetencyProgressTrend;
  sessions: MemorySessionRecord[];
  name: string;
}) {
  const t = useT();
  const step = (WIDTH - 2 * EDGE) / Math.max(1, sessions.length - 1);
  const points = trend.history.flatMap((point) => {
    const index = sessions.findIndex((item) => item.session_id === point.session_id);
    return index < 0 ? [] : [{ ...point, x: EDGE + index * step }];
  });
  const said = points
    .map((point) => `${shortDate(point.date, t.locale)}: ${point.score}/5`)
    .join(', ');
  return (
    <svg
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      role="img"
      aria-label={`${name}. ${said}`}
      className="h-11 w-full max-w-[10.5rem]"
    >
      <line x1="0" x2={WIDTH} y1={y(1)} y2={y(1)} stroke="var(--border-strong)" />
      <polyline
        points={points.map((point) => `${point.x},${y(point.score)}`).join(' ')}
        fill="none"
        stroke="var(--primary)"
        strokeWidth="2"
        strokeLinejoin="round"
        strokeLinecap="round"
      />
      {points.map((point, index) => (
        <g key={point.session_id}>
          <title>{`${shortDate(point.date, t.locale)}: ${point.score}/5`}</title>
          <rect x={point.x - step / 2} y="0" width={step} height={HEIGHT} fill="transparent" />
          <circle
            cx={point.x}
            cy={y(point.score)}
            r={index === points.length - 1 ? 5 : 3}
            fill="var(--primary)"
            stroke="var(--surface)"
            strokeWidth="2"
          />
        </g>
      ))}
    </svg>
  );
}
