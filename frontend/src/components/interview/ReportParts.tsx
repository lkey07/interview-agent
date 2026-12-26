import type { ReactNode } from 'react';
import { Mic } from 'lucide-react';
import { useT } from '@/lib/i18n';

type Quote = { turn_id: string; quote: string };

export function badgeTone(score: number | null | undefined) {
  if (score === null || score === undefined) return 'bg-secondary text-muted';
  if (score >= 4) return 'bg-success-bg text-success';
  if (score >= 3) return 'bg-warning-bg text-warning';
  return 'bg-danger-bg text-danger';
}

/** Words of the candidate that a judgement is based on. */
export function Quotes({
  items,
  spokenTurnIds,
}: {
  items: Quote[];
  spokenTurnIds?: ReadonlySet<string>;
}) {
  const t = useT();
  if (items.length === 0) return null;
  return (
    <ul className="mt-1.5 space-y-1">
      {items.map((item, index) => (
        <li
          key={`${item.turn_id}-${index}`}
          className="border-l-2 border-border-strong pl-3 text-[13px] italic leading-relaxed text-muted [overflow-wrap:anywhere]"
        >
          “{item.quote}”
          {spokenTurnIds?.has(item.turn_id) && (
            <span
              className="ml-1.5 inline-flex items-center gap-1 rounded-md bg-secondary px-1.5 py-0.5 align-baseline text-[11px] font-medium not-italic text-muted"
              title={t('Trích từ câu trả lời bằng giọng nói (chép tự động)')}
            >
              <Mic className="h-3 w-3 shrink-0" aria-hidden="true" />
              {t('giọng nói')}
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}

export function BulletList({ items }: { items: string[] }) {
  return (
    <ul className="mt-1 list-disc space-y-0.5 pl-5 leading-relaxed">
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  );
}

export function Label({ children, tone = 'text-muted' }: { children: ReactNode; tone?: string }) {
  return <p className={`text-sm font-semibold ${tone}`}>{children}</p>;
}

/** Text with names from the code between backticks and whole lines of it between lines of three. */
export function WithCode({ children }: { children: string }) {
  return children.split(/\s*```[^\n`]*\n([\s\S]*?)\n?[ ]*```\s*|`([^`\n]+)`/).map((part, index) => {
    if (index % 3 === 0 || part === undefined) return part;
    return index % 3 === 1 ? (
      <code
        key={index}
        className="my-2 block overflow-x-auto whitespace-pre rounded-xl bg-secondary p-3 font-mono text-xs leading-relaxed [overflow-wrap:normal]"
      >
        {part}
      </code>
    ) : (
      <code key={index} className="rounded bg-secondary px-1 py-0.5 font-mono text-[0.9em]">
        {part}
      </code>
    );
  });
}
