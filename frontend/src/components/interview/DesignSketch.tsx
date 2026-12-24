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
import { BOX, layOut, placeWords, route, twoLines } from '@/lib/sketch';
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

/** The design as the interviewer understood it: drawn from what the candidate said. */
export function DesignSketch({ parts, links }: { parts: DesignPart[]; links: DesignLink[] }) {
  const t = useT();
  const arrow = useId();
  const { placed, width, height } = layOut(parts, links);
  const at = new Map(placed.map((part) => [part.name, part]));
  const taken: number[] = [];
  const short = (text: string) => (text.length > 24 ? `${text.slice(0, 23)}…` : text);
  const lines = links.flatMap((link) => {
    const from = at.get(link.source);
    const to = at.get(link.target);
    if (!from || !to) return [];
    // Two parts that call each other share one line with two arrows, drawn from the upper one.
    const back = links.find((one) => one.source === link.target && one.target === link.source);
    if (back && (from.y - to.y || from.x - to.x) > 0) return [];
    const words = [link.label, back?.label ?? ''].filter(Boolean).map(short);
    const both = Boolean(back);
    return [
      { key: `${link.source}→${link.target}`, both, words, ...route(from, to, placed, taken) },
    ];
  });
  const places = placeWords(lines, placed);
  const spoken = links.map(
    (link) => `${link.source} → ${link.target}${link.label ? `: ${link.label}` : ''}`,
  );
  return (
    <svg
      role="img"
      aria-label={t(
        'Sơ đồ: {0}',
        [parts.map((part) => part.name).join(', '), ...spoken].join('. '),
      )}
      viewBox={`-20 -4 ${width + 40} ${height + 8 + (links.length ? 20 : 0)}`}
      className="mx-auto block w-full"
      style={{ maxWidth: (width + 40) * 1.15 }}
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
      {lines.map((line) => (
        <path
          key={line.key}
          d={line.path}
          markerStart={line.both ? `url(#${arrow})` : undefined}
          markerEnd={`url(#${arrow})`}
          strokeWidth="1.5"
          className="fill-none stroke-muted"
        />
      ))}
      {placed.map((part) => {
        const Icon = ICONS[part.kind];
        const name = twoLines(part.name);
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
            <Icon
              x={BOX.width / 2 - 8}
              y={name.length > 1 ? 7 : 13}
              width="16"
              height="16"
              className="text-primary"
            />
            <text textAnchor="middle" className="fill-foreground text-[11.5px] font-semibold">
              {name.map((line, index) => (
                <tspan key={index} x={BOX.width / 2} y={(name.length > 1 ? 37 : 46) + index * 14}>
                  {line}
                </tspan>
              ))}
            </text>
          </g>
        );
      })}
      {/* Above the boxes, with an outline that keeps the words readable on a line. */}
      {lines.map((line, index) => {
        const place = places[index];
        return (
          place && (
            <text
              key={line.key}
              textAnchor="middle"
              strokeWidth="4"
              className="fill-muted stroke-surface text-[10px] [paint-order:stroke]"
            >
              {line.words.map((text, row) => (
                <tspan
                  key={row}
                  x={place.x}
                  y={place.y + 3 + (row - (line.words.length - 1) / 2) * 12}
                >
                  {text}
                </tspan>
              ))}
            </text>
          )
        );
      })}
    </svg>
  );
}
