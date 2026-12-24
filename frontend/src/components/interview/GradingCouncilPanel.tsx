import { useT, type Message } from '@/lib/i18n';
import { ChevronDown } from 'lucide-react';
import type { CouncilCompetency, CouncilSummary } from '@/types/interview';

const GRADER_LABELS: Record<string, Message | undefined> = {
  grader_technical: 'Kiến thức',
  grader_behavioral: 'Cách trình bày',
  grader_critic: 'Phản biện',
};

/** What the same graders look at in a behavioural interview. */
const STORY_GRADER_LABELS: Record<string, Message | undefined> = {
  grader_technical: 'Chuyện cụ thể',
  grader_behavioral: 'Bố cục STAR',
  grader_critic: 'Phản biện',
};

function doubt(item: CouncilCompetency): Message | null {
  if (!item.needs_human_review) return null;
  return item.review_reasons.includes('too_few_valid_graders')
    ? 'Chưa chắc chắn: có giám khảo không chấm được'
    : 'Chưa chắc chắn: các giám khảo vẫn chấm lệch nhau';
}

/** How the scores came about: what each AI grader gave, and why. */
export function GradingCouncilPanel({
  council,
  titles = {},
}: {
  council: CouncilSummary;
  /** competency_id -> readable title. */
  titles?: Record<string, string>;
}) {
  const t = useT();
  const titleOf = (cid: string) => titles[cid] || cid;
  const labels = council.rubric_version.startsWith('story') ? STORY_GRADER_LABELS : GRADER_LABELS;
  const graderName = (id: string) => (labels[id] ? t(labels[id]) : id);
  const failed = council.graders.filter((grader) => grader.status !== 'ok');

  return (
    <section className="space-y-4 text-sm" aria-label={t('AI đã chấm thế nào')}>
      <p className="max-w-[75ch] leading-relaxed text-muted">
        {t(
          'Ba giám khảo AI chấm riêng, không thấy điểm của nhau. Hai người chấm trước; người thứ ba chỉ chấm chủ đề mà hai người cho điểm khác nhau. Lệch từ {0} điểm thì họ phải giải thích và xem lại điểm. Điểm cuối là điểm nằm giữa.',
          council.disagreement_threshold,
        )}
      </p>
      {failed.length > 0 && (
        <p className="rounded-xl bg-warning-bg px-3 py-2 text-warning">
          {t(
            'Lần này có giám khảo không chấm được: {0}.',
            failed.map((grader) => graderName(grader.grader_id)).join(', '),
          )}
        </p>
      )}

      <ul className="divide-y divide-border">
        {council.competencies.map((item) => {
          const reason = doubt(item);
          return (
            <li key={item.competency_id}>
              <details className="group/grader">
                <summary className="flex min-h-12 cursor-pointer list-none items-center gap-3 rounded-xl py-2.5 transition-colors hover:bg-item-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary sm:px-2 [&::-webkit-details-marker]:hidden">
                  <span className="min-w-0 flex-1">
                    <span className="block font-semibold [overflow-wrap:anywhere]">
                      {titleOf(item.competency_id)}
                    </span>
                    <span className="mt-0.5 flex flex-wrap gap-x-3 text-[13px] text-muted">
                      {item.grader_scores.map((score) => (
                        <span key={score.grader_id}>
                          {graderName(score.grader_id)}{' '}
                          <span className="font-semibold tabular-nums text-foreground">
                            {score.revised && (
                              <>
                                <s className="font-normal text-muted">
                                  {score.initial_score ?? '—'}
                                </s>{' '}
                              </>
                            )}
                            {score.final_score ?? '—'}
                          </span>
                        </span>
                      ))}
                    </span>
                    {reason && (
                      <span className="mt-0.5 block text-[13px] text-warning">{t(reason)}</span>
                    )}
                  </span>
                  <span className="shrink-0 font-display text-lg font-bold tabular-nums">
                    {item.final_score === null ? '—' : `${item.final_score}/5`}
                  </span>
                  <ChevronDown
                    className="h-4 w-4 shrink-0 text-muted transition-transform duration-200 group-open/grader:rotate-180"
                    aria-hidden="true"
                  />
                </summary>
                <ul className="mb-3 space-y-3 rounded-2xl bg-inset p-4 leading-relaxed">
                  {item.grader_scores.map((score) => (
                    <li key={score.grader_id}>
                      <p className="font-semibold">
                        {graderName(score.grader_id)}
                        {score.final_score !== null && `: ${score.final_score}/5`}
                      </p>
                      <p className="text-muted [overflow-wrap:anywhere]">{score.rationale}</p>
                      {(score.errors_found ?? []).length > 0 && (
                        <>
                          <p className="mt-1.5 text-[13px] font-semibold text-danger">
                            {t('Chỗ sai tìm thấy')}
                          </p>
                          <ul className="list-disc space-y-0.5 pl-5 [overflow-wrap:anywhere]">
                            {(score.errors_found ?? []).map((error, index) => (
                              <li key={index}>{error}</li>
                            ))}
                          </ul>
                        </>
                      )}
                      {score.justification && (
                        <p className="mt-1.5 [overflow-wrap:anywhere]">
                          <span className="font-semibold">{t('Giải thích khi chấm lệch:')}</span>{' '}
                          {score.justification}
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              </details>
            </li>
          );
        })}
      </ul>

      <p className="text-[13px] text-muted">
        {t('Đây là phản hồi để luyện tập, không phải quyết định tuyển dụng.')}
      </p>
    </section>
  );
}
