import {
  Box,
  Cloud,
  Database,
  HardDrive,
  ListOrdered,
  Monitor,
  Server,
  Zap,
  type LucideIcon,
} from 'lucide-react';
import { useId } from 'react';
import { useT } from '@/lib/i18n';
import { BOX, layOut, twoLines, type PlacedPart } from '@/lib/sketch';
import type { DesignLink, DesignPart } from '@/types/interview';

const ICONS: Record<DesignPart['kind'], LucideIcon> = {
  client: Monitor,
  service: Server,
  database: Database,
  cache: Zap,
  queue: ListOrdered,
  storage: HardDrive,
  external: Cloud,
  other: Box,
};

/** From the edge of one box to the edge of the other. */
function route(from: PlacedPart, to: PlacedPart) {
  const x1 = from.x + BOX.width / 2;
  const x2 = to.x + BOX.width / 2;
  if (from.y === to.y) {
    const right = to.x > from.x;
    const y = from.y + BOX.height / 2;
    const start = right ? from.x + BOX.width : from.x;
    const end = right ? to.x : to.x + BOX.width;
    // A box in between is passed below.
    if (Math.abs(to.x - from.x) > BOX.width + BOX.gapX) {
      const low = from.y + BOX.height;
      return {
        path: `M${x1} ${low} C${x1} ${low + 34} ${x2} ${low + 34} ${x2} ${low}`,
        middle: { x: (x1 + x2) / 2, y: low + 25 },
      };
    }
    return { path: `M${start} ${y} L${end} ${y}`, middle: { x: (start + end) / 2, y: y - 6 } };
  }
  const down = to.y > from.y;
  const y1 = down ? from.y + BOX.height : from.y;
  const y2 = down ? to.y : to.y + BOX.height;
  const bend = Math.min(60, Math.abs(y2 - y1) / 2) * (down ? 1 : -1);
  return {
    path: `M${x1} ${y1} C${x1} ${y1 + bend} ${x2} ${y2 - bend} ${x2} ${y2}`,
    middle: { x: (x1 + x2) / 2, y: (y1 + y2) / 2 + 3 },
  };
}

/** The design as the interviewer understood it: drawn from what the candidate said. */
export function DesignSketch({ parts, links }: { parts: DesignPart[]; links: DesignLink[] }) {
  const t = useT();
  const arrow = useId();
  const { placed, width, height } = layOut(parts, links);
  const at = new Map(placed.map((part) => [part.name, part]));
  const words = links.map(
    (link) => `${link.source} → ${link.target}${link.label ? `: ${link.label}` : ''}`,
  );
  return (
    <svg
      role="img"
      aria-label={t('Sơ đồ: {0}', [parts.map((part) => part.name).join(', '), ...words].join('. '))}
      viewBox={`-6 -6 ${width + 12} ${height + 12 + (links.length ? 20 : 0)}`}
      className="mx-auto block w-full"
      style={{ maxWidth: width + 12 }}
    >
      <defs>
        <marker
          id={arrow}
          viewBox="0 0 8 8"
          refX="7"
          refY="4"
          markerWidth="7"
          markerHeight="7"
          orient="auto-start-reverse"
        >
          <path d="M0 0 L8 4 L0 8 Z" className="fill-muted" />
        </marker>
      </defs>
      {links.map((link) => {
        const from = at.get(link.source);
        const to = at.get(link.target);
        if (!from || !to) return null;
        return (
          <path
            key={`${link.source}→${link.target}`}
            d={route(from, to).path}
            markerEnd={`url(#${arrow})`}
            strokeWidth="1.5"
            className="fill-none stroke-muted"
          />
        );
      })}
      {placed.map((part) => {
        const Icon = ICONS[part.kind];
        const lines = twoLines(part.name);
        return (
          <g key={part.name} transform={`translate(${part.x} ${part.y})`}>
            <title>{part.name}</title>
            <rect
              width={BOX.width}
              height={BOX.height}
              rx="12"
              className="fill-surface stroke-border-strong"
              strokeWidth="1.5"
            />
            <Icon x="9" y={BOX.height / 2 - 8} width="16" height="16" className="text-primary" />
            <text
              x={(BOX.width + 22) / 2 + 2}
              textAnchor="middle"
              className="fill-foreground text-[11.5px] font-semibold"
            >
              {lines.map((line, index) => (
                <tspan
                  key={index}
                  x={(BOX.width + 22) / 2 + 2}
                  y={BOX.height / 2 + 4 + (index - (lines.length - 1) / 2) * 14}
                >
                  {line}
                </tspan>
              ))}
            </text>
          </g>
        );
      })}
      {/* Above the boxes, with an outline that keeps the words readable on a line. */}
      {links.map((link) => {
        const from = at.get(link.source);
        const to = at.get(link.target);
        if (!link.label || !from || !to || from.y === to.y) return null;
        const { middle } = route(from, to);
        return (
          <text
            key={`${link.source}→${link.target}`}
            x={middle.x}
            y={middle.y}
            textAnchor="middle"
            strokeWidth="4"
            className="fill-muted stroke-surface text-[10px] [paint-order:stroke]"
          >
            {link.label.length > 24 ? `${link.label.slice(0, 23)}…` : link.label}
          </text>
        );
      })}
    </svg>
  );
}
