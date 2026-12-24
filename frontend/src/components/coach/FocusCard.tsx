import { useT, type Message } from '@/lib/i18n';
import { ChevronDown } from 'lucide-react';
import { ExerciseCard } from '@/components/coach/ExerciseCard';
import { shortName } from '@/lib/wording';
import type { CoachApproach, CoachFocus, CoachResponse, RecheckResult } from '@/types/coach';

const APPROACHES: Record<CoachApproach, Message> = {
  foundations: 'Ôn lại nền tảng',
  worked_example: 'Học từ ví dụ mẫu',
  contrast: 'So sánh hai khái niệm',
  hands_on: 'Tự tay viết và chạy thử',
  scenario: 'Xử lý tình huống',
  teach_back: 'Giảng lại cho người khác',
};

const OUTCOMES: Record<RecheckResult['outcome'], { label: Message; tone: string }> = {
  solved: { label: 'Đã khắc phục', tone: 'text-success' },
  improved: { label: 'Có tiến bộ', tone: 'text-primary' },
  stuck: { label: 'Chưa tiến bộ', tone: 'text-warning' },
};

const score = (value: number, locale: string) =>
  `${value.toLocaleString(locale, { maximumFractionDigits: 1 })}/5`;

/** What each interview said about this weak point, with the way of practising in between. */
function History({ focus }: { focus: CoachFocus }) {
  const t = useT();
  const cameBack = focus.status === 'active' && focus.rechecks.at(-1)?.outcome === 'solved';
  const found = focus.quote && (
    <li>
      <p className="font-medium">
        {cameBack ? t('Lỗi cũ quay lại') : t('Lúc phát hiện')}: {score(focus.baseline, t.locale)}
      </p>
      <p className="text-muted [overflow-wrap:anywhere]">{t('Bạn nói: “{0}”', focus.quote)}</p>
    </li>
  );
  const recheck = (result: RecheckResult, withQuestion: boolean) => (
    <li key={result.session_id}>
      <p>
        <span className={`font-semibold ${OUTCOMES[result.outcome].tone}`}>
          {t(OUTCOMES[result.outcome].label)}: {score(result.score, t.locale)}
        </span>{' '}
        <span className="text-muted">
          {t('sau khi luyện theo cách “{0}”', t(APPROACHES[result.approach]).toLowerCase())}
        </span>
      </p>
      {withQuestion && (
        <p className="text-muted [overflow-wrap:anywhere]">
          {t('Câu hỏi lại: {0}', result.question)}
        </p>
      )}
    </li>
  );
  // The latest check says where things stand; earlier ones only on demand.
  const earlier = focus.rechecks.slice(0, -1);
  const latest = focus.rechecks.at(-1);
  return (
    <ol className="space-y-2.5 border-l-2 border-border-strong pl-4 text-sm leading-relaxed">
      {!cameBack && found}
      {earlier.length > 0 && (
        <li>
          <details>
            <summary className="cursor-pointer rounded text-muted hover:text-foreground">
              {t('{0} lần hỏi lại trước đó', earlier.length)}
            </summary>
            <ol className="mt-2 space-y-2">{earlier.map((result) => recheck(result, false))}</ol>
          </details>
        </li>
      )}
      {latest && recheck(latest, true)}
      {cameBack && found}
    </ol>
  );
}

export function FocusCard({
  focus,
  onChecked,
}: {
  focus: CoachFocus;
  onChecked: (response: CoachResponse) => void;
}) {
  const t = useT();
  const changed = focus.rechecks.length > 0 && focus.rechecks.at(-1)?.approach !== focus.approach;
  return (
    <article className="ui-card min-w-0 overflow-hidden">
      <header className="bg-field px-5 py-5 text-white sm:px-6">
        <p className="text-sm">{shortName(focus.title)}</p>
        <h3 className="mt-1 text-balance text-xl font-bold leading-snug [overflow-wrap:anywhere]">
          {focus.weak_point}
        </h3>
      </header>
      <div className="space-y-5 p-5 sm:p-6">
        <History focus={focus} />

        <div className="rounded-2xl bg-inset p-4 text-sm leading-relaxed">
          <p className="font-semibold text-primary">
            {changed ? t('Đổi cách luyện') : t('Cách luyện')}: {t(APPROACHES[focus.approach])}
          </p>
          <p className="mt-1">{focus.reason}</p>
        </div>

        {focus.reading.length > 0 && (
          <div className="text-sm">
            <h4 className="font-semibold">{t('Đọc trước')}</h4>
            <ul className="mt-1 space-y-1">
              {focus.reading.map((link) => (
                <li key={link.url} className="[overflow-wrap:anywhere]">
                  <a
                    href={link.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-primary underline underline-offset-4"
                  >
                    {link.title} ↗
                  </a>
                </li>
              ))}
            </ul>
          </div>
        )}

        <ol className="space-y-3">
          {focus.exercises.map((exercise, index) => (
            <ExerciseCard
              key={exercise.exercise_id}
              exercise={exercise}
              number={index + 1}
              onChecked={onChecked}
            />
          ))}
        </ol>
      </div>
    </article>
  );
}

/** A weak point that needs no more work: one line, the history behind it on demand. */
export function DoneFocus({ focus }: { focus: CoachFocus }) {
  const t = useT();
  return (
    <li className="py-3 text-sm">
      <details className="group/done">
        <summary className="flex cursor-pointer list-none items-start gap-3 rounded leading-relaxed [overflow-wrap:anywhere] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary [&::-webkit-details-marker]:hidden">
          <span className="min-w-0 flex-1">
            <span
              className={`font-semibold ${focus.status === 'solved' ? 'text-success' : 'text-muted'}`}
            >
              {focus.status === 'solved' ? t('Đã khắc phục') : t('Đã khép lại')}:
            </span>{' '}
            {focus.weak_point}
          </span>
          <ChevronDown
            className="mt-1 h-4 w-4 shrink-0 text-muted transition-transform group-open/done:rotate-180"
            aria-hidden="true"
          />
        </summary>
        <div className="mt-3">
          <History focus={focus} />
        </div>
      </details>
    </li>
  );
}
