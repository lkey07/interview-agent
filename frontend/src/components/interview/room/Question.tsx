import { useState } from 'react';
import { useT } from '@/lib/i18n';
import type { ChatMessage, Citation } from '@/types/interview';

const CITATION_LABELS: Record<Citation['kind'], string> = {
  cv: 'CV',
  jd: 'JD',
  readme: 'GitHub',
  code: 'GitHub',
};

/** Repository and README section or file of a GitHub citation, without the generic prefix. */
function citationContext(citation: Citation): string | null {
  return citation.label ? citation.label.replace(/^GitHub (README|code) · /, '') : null;
}

/** Only links the backend builds to README lines on github.com are opened. */
function citationLink(citation: Citation): string | null {
  return citation.url && citation.url.startsWith('https://github.com/') ? citation.url : null;
}

/** The candidate's own code a question is about: always visible, because answering needs it. */
function QuestionCode({ citation }: { citation: Citation }) {
  const t = useT();
  const link = citationLink(citation);
  return (
    <figure className="overflow-hidden rounded-lg border border-border-strong">
      <figcaption className="flex flex-wrap items-center justify-between gap-x-3 border-b border-border-strong bg-item-hover px-3 py-1.5 text-xs text-muted">
        <span className="[overflow-wrap:anywhere]">{citationContext(citation)}</span>
        {link && (
          <a
            href={link}
            target="_blank"
            rel="noopener noreferrer"
            className="underline underline-offset-2 hover:text-foreground"
          >
            {t('Xem trên GitHub ↗')}
          </a>
        )}
      </figcaption>
      <pre
        tabIndex={0}
        aria-label={t('Đoạn mã của câu hỏi')}
        className="max-h-80 overflow-auto p-3 font-mono text-xs leading-relaxed text-foreground"
      >
        {citation.code}
      </pre>
    </figure>
  );
}

/** Text of the agent, with `code` in a code font. */
export function AgentText({ text }: { text: string }) {
  return text.split(/(`[^`\n]+`)/g).map((part, index) =>
    part.startsWith('`') && part.endsWith('`') && part.length > 2 ? (
      <code
        key={index}
        className="rounded bg-secondary px-1.5 py-0.5 font-mono text-[0.9em] text-foreground"
      >
        {part.slice(1, -1)}
      </code>
    ) : (
      part
    ),
  );
}

/** The question on the table, with what it is based on. */
export function Question({ message }: { message: ChatMessage }) {
  const t = useT();
  const [open, setOpen] = useState<number | null>(null);
  const citations = message.citations ?? [];
  return (
    <div className="space-y-3">
      <p className="whitespace-pre-wrap text-pretty text-lg font-medium leading-relaxed text-foreground [overflow-wrap:anywhere] sm:text-xl sm:leading-relaxed">
        <AgentText text={message.text} />
      </p>
      {message.referencedSpan && (
        <p className="text-[13px] leading-relaxed text-muted [overflow-wrap:anywhere]">
          {t('Đào sâu từ câu trả lời trước: “{0}”', message.referencedSpan)}
        </p>
      )}
      {citations.map(
        (citation, index) => citation.code && <QuestionCode key={index} citation={citation} />,
      )}
      {citations.some((citation) => !citation.code) && (
        <ul className="flex flex-wrap gap-1.5">
          {citations.map((citation, index) => {
            if (citation.code) return null;
            const isOpen = open === index;
            const context = citationContext(citation);
            const link = citationLink(citation);
            return (
              <li key={index} className="min-w-0 max-w-full">
                <button
                  type="button"
                  onClick={() => setOpen(isOpen ? null : index)}
                  aria-expanded={isOpen}
                  className={`rounded-xl border border-border-strong px-2.5 py-1 text-left text-xs text-muted transition-colors hover:bg-item-hover ${
                    isOpen
                      ? 'block w-full whitespace-pre-wrap bg-item-hover leading-relaxed [overflow-wrap:anywhere]'
                      : 'block max-w-[32ch] truncate bg-surface'
                  }`}
                >
                  <span className="font-medium text-foreground">
                    {CITATION_LABELS[citation.kind] ?? citation.kind}
                    {context && ` · ${context}`}
                  </span>{' '}
                  “{citation.quote}”
                </button>
                {isOpen && link && (
                  <a
                    href={link}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="mt-1 inline-block px-2.5 text-xs text-muted underline underline-offset-2 hover:text-foreground"
                  >
                    {t('Xem đoạn này trên GitHub ↗')}
                  </a>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
