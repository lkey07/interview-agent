import { Mic } from 'lucide-react';
import { TraceDisclosure } from '@/components/interview/TraceDisclosure';
import { useT } from '@/lib/i18n';
import type { ChatMessage, TraceStep } from '@/types/interview';
import { AgentText } from './Question';

/** What was said, oldest first. */
export function Conversation({
  messages,
  traces,
}: {
  messages: ChatMessage[];
  traces: Record<string, TraceStep[]>;
}) {
  const t = useT();
  return (
    <ol aria-label={t('Cuộc hội thoại')} className="space-y-4">
      {messages.map((message) => {
        const isAgent = message.sender === 'agent';
        return (
          <li key={message.id}>
            <p className="flex items-center gap-1 text-xs font-semibold text-muted">
              {isAgent ? t('Người phỏng vấn AI') : t('Bạn')}
              {message.spoken && (
                <span className="inline-flex items-center gap-0.5 font-normal">
                  · <Mic className="h-3 w-3" aria-hidden="true" /> {t('trả lời bằng giọng nói')}
                </span>
              )}
            </p>
            <p
              className={`mt-1 whitespace-pre-wrap text-sm leading-relaxed text-foreground [overflow-wrap:anywhere] ${
                isAgent ? '' : 'rounded-xl bg-primary-light px-3 py-2'
              }`}
            >
              {isAgent ? <AgentText text={message.text} /> : message.text}
            </p>
            {message.traceTurnId && traces[message.traceTurnId] && (
              <TraceDisclosure steps={traces[message.traceTurnId]} />
            )}
          </li>
        );
      })}
    </ol>
  );
}
