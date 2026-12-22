import { useT, type Message } from '@/lib/i18n';
import Link from 'next/link';
import type { ComponentProps, ReactNode } from 'react';
import { AnswerAgain } from '@/components/interview/AnswerAgain';
import { ChevronDown, Lightbulb, Mic } from 'lucide-react';
import { FactChecks } from '@/components/interview/FactChecks';
import { GradingCouncilPanel } from '@/components/interview/GradingCouncilPanel';
import {
  DeliverySummary,
  QuestionDelivery,
  StarParts,
} from '@/components/interview/SpeechDelivery';
import { PracticeSchedulerCard } from '@/components/memory/PracticeSchedulerCard';
import { isStoryTopic } from '@/lib/interview-options';
import { dimensionsOf, isVietnamese, scoreWords } from '@/lib/wording';
import type { CoreReport, FactCheck, QuestionFeedback } from '@/types/interview';

type Competency = CoreReport['competencies'][number];
type QuestionEvaluation = CoreReport['question_evaluations'][number];
type Quote = { turn_id: string; quote: string };

// Same scale as the grading rubric.
const RUBRIC_LEVELS: Record<number, Message> = {
  1: 'Thiếu hoặc sai cơ bản',
  2: 'Yếu: thiếu nhiều ý hoặc có lỗi lớn',
  3: 'Cơ bản đúng nhưng chưa đủ ý hoặc giải thích còn ít',
  4: 'Đúng, gần đủ ý, lập luận rõ',
  5: 'Chính xác, đủ ý cho cấp mục tiêu và giải thích tốt',
};

const STORY_LEVELS: Record<number, Message> = {
  1: 'Chưa kể được chuyện nào có thật',
  2: 'Còn chung chung, thiếu nhiều phần',
  3: 'Có chuyện để kể nhưng còn thiếu một phần',
  4: 'Chuyện cụ thể, gần đủ các phần',
  5: 'Chuyện cụ thể, đủ các phần, rõ lý do và bài học',
};

const WARNING_TEXT: Record<string, Message | undefined> = {
  PARTIAL_PUBLIC_FEEDBACK: 'Một số nhận xét chưa có đủ dẫn chứng để hiển thị.',
  PARTIAL_GRADING: 'Điểm chỉ tính các câu có dẫn chứng đã được xác minh.',
  GRADING_PENDING: 'Phần chấm điểm đang được xử lý.',
  NEEDS_HUMAN_REVIEW: 'Một số điểm chưa chắc chắn vì các giám khảo AI chấm lệch nhau.',
  PRACTICE_FEEDBACK_UNAVAILABLE: 'Chưa tạo được phản hồi chi tiết và kế hoạch cải thiện.',
  MEMORY_WRITE_FAILED: 'Chưa lưu được kết quả vào tiến bộ của bạn.',
};

/** What a hint takes from the score of its question; the backend takes the same from the average. */
const HINT_PENALTY = 0.5;

const SECTION_SUMMARY =
  'flex min-h-12 cursor-pointer list-none items-center gap-3 rounded-2xl px-4 py-3 transition-colors hover:bg-item-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary [&::-webkit-details-marker]:hidden';

function scoreTone(score: number | null | undefined) {
  if (score === null || score === undefined) return 'text-muted';
  if (score >= 4) return 'text-success';
  if (score >= 3) return 'text-warning';
  return 'text-danger';
}

function badgeTone(score: number | null | undefined) {
  if (score === null || score === undefined) return 'border-border-strong bg-secondary text-muted';
  if (score >= 4) return 'border-success bg-success-bg text-success';
  if (score >= 3) return 'border-warning bg-warning-bg text-warning';
  return 'border-danger bg-danger-bg text-danger';
}

function formatAverage(value: number, locale: string) {
  return value.toLocaleString(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
}

function Quotes({ items, spokenTurnIds }: { items: Quote[]; spokenTurnIds?: ReadonlySet<string> }) {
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

function Label({ children, tone = 'text-muted' }: { children: ReactNode; tone?: string }) {
  return <p className={`text-xs font-semibold uppercase tracking-wide ${tone}`}>{children}</p>;
}

/** What was said about one question: grades, comment, checked facts, strengths, gaps and a sample answer. */
function QuestionBlock({
  evaluation,
  factChecks,
  practice,
  spokenTurnIds,
}: {
  evaluation: QuestionEvaluation;
  factChecks: FactCheck[];
  practice?: QuestionFeedback;
  spokenTurnIds: ReadonlySet<string>;
}) {
  const t = useT();
  const scored =
    evaluation.status === 'scored' &&
    evaluation.accuracy !== null &&
    evaluation.completeness !== null &&
    evaluation.explanation !== null;
  const star = practice?.star_sample_answer;

  return (
    <div>
      {scored ? (
        <>
          <p className="flex flex-wrap gap-x-3 gap-y-1 text-[13px] text-muted">
            {dimensionsOf(evaluation.competency_id).map(([key, label]) => (
              <span key={key}>
                {t(label)}{' '}
                <span className={`font-semibold ${scoreTone(evaluation[key])}`}>
                  {evaluation[key]}/5
                </span>
              </span>
            ))}
          </p>
          {evaluation.comment && (
            <p className="mt-1.5 text-sm leading-relaxed">{evaluation.comment}</p>
          )}
        </>
      ) : (
        <p className="text-[13px] text-muted">
          {evaluation.status === 'unavailable'
            ? (evaluation.comment ?? t('Chưa thể đánh giá câu trả lời này.'))
            : evaluation.reason === 'skipped'
              ? t('Chưa đủ dữ liệu: bạn đã bỏ qua câu hỏi.')
              : t('Chưa đủ dữ liệu: không có câu trả lời được lưu.')}
        </p>
      )}

      <FactChecks checks={factChecks} />

      {practice && (practice.strengths.length > 0 || practice.missing_points.length > 0) && (
        <div className="mt-2.5 grid gap-3 sm:grid-cols-2">
          {practice.strengths.length > 0 && (
            <div className="min-w-0">
              <Label tone="text-success">{t('Làm tốt')}</Label>
              <ul className="mt-1 space-y-2 text-[13px] leading-relaxed">
                {practice.strengths.map((s, index) => (
                  <li key={index}>
                    {s.point}
                    <Quotes items={[s.evidence]} spokenTurnIds={spokenTurnIds} />
                  </li>
                ))}
              </ul>
            </div>
          )}
          {practice.missing_points.length > 0 && (
            <div className="min-w-0">
              <Label tone="text-warning">{t('Còn thiếu')}</Label>
              <ul className="mt-1 space-y-2 text-[13px] leading-relaxed">
                {practice.missing_points.map((point, index) => (
                  <li key={index}>
                    {/* The bank keeps some reference points in English only; the explanation says the same. */}
                    {isVietnamese(point.expected_signal) === isVietnamese(point.explanation) && (
                      <span className="font-medium">{point.expected_signal}</span>
                    )}
                    <span className="block text-muted">{point.explanation}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {practice?.question_type === 'behavioral' && practice.star_parts && (
        <div className="mt-2.5">
          <StarParts parts={practice.star_parts} />
        </div>
      )}

      {(star || practice?.sample_answer) && (
        <details className="group/sample mt-2.5 text-[13px]">
          <summary className="inline-flex min-h-8 cursor-pointer list-none items-center gap-1 rounded text-primary underline underline-offset-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary [&::-webkit-details-marker]:hidden">
            {star ? t('Câu trả lời mẫu (khung STAR)') : t('Câu trả lời mẫu')}
            <ChevronDown
              className="h-4 w-4 shrink-0 transition-transform group-open/sample:rotate-180"
              aria-hidden="true"
            />
          </summary>
          {star ? (
            <dl className="mt-2 grid gap-2 rounded-xl bg-secondary p-3 leading-relaxed [overflow-wrap:anywhere] sm:grid-cols-2">
              {(
                [
                  [t('Bối cảnh'), star.situation],
                  [t('Nhiệm vụ'), star.task],
                  [t('Hành động'), star.action],
                  [t('Kết quả'), star.result],
                ] as const
              ).map(([label, text]) => (
                <div key={label}>
                  <dt className="font-semibold">{label}</dt>
                  <dd className="mt-0.5 text-muted">{text}</dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="mt-2 whitespace-pre-wrap rounded-xl bg-secondary p-3 leading-relaxed text-muted">
              {practice?.sample_answer}
            </p>
          )}
        </details>
      )}
    </div>
  );
}

function scoreOf(evaluation: QuestionEvaluation): number | null {
  const values = [evaluation.accuracy, evaluation.completeness, evaluation.explanation];
  return evaluation.status === 'scored' && values.every((v) => v !== null)
    ? Math.round((values as number[]).reduce((a, b) => a + b, 0) / 3)
    : null;
}

/** One question: the candidate's answer, its review, and a way to answer it again. */
function QuestionCard({
  evaluation,
  topic,
  report,
  spokenTurnIds,
  again,
}: {
  evaluation: QuestionEvaluation;
  topic: string;
  report: CoreReport;
  spokenTurnIds: ReadonlySet<string>;
  again?: Omit<
    ComponentProps<typeof AnswerAgain>,
    'questionId' | 'question' | 'first' | 'retries' | 'maxRetries'
  >;
}) {
  const t = useT();
  const id = evaluation.question_id;
  const hints = (report.hints ?? []).filter((hint) => hint.question_id === id);
  const graded = scoreOf(evaluation);
  // Each hint takes HINT_PENALTY from the score of its question.
  const score = graded === null ? null : Math.max(1, graded - HINT_PENALTY * hints.length);
  const answers = (report.answers ?? []).filter((answer) => answer.question_id === id);
  const retries = (report.retries ?? []).filter((retry) => retry.question_id === id);
  const practice = report.practice_feedback?.question_feedbacks.find(
    (item) => item.question_id === id,
  );
  const delivery = report.delivery?.find((item) => item.question_id === id);
  return (
    <li>
      <details className="group/question rounded-2xl border border-border-strong">
        <summary className={SECTION_SUMMARY}>
          <span
            className={`inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border text-base font-semibold tabular-nums ${badgeTone(score)}`}
          >
            {score === null ? '—' : score.toLocaleString(t.locale, { maximumFractionDigits: 1 })}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block font-medium leading-snug [overflow-wrap:anywhere]">
              {evaluation.question_text}
            </span>
            <span className="block text-[13px] text-muted">
              {topic}
              {retries.length > 0 && ` · ${t('đã trả lời lại {0} lần', retries.length)}`}
            </span>
          </span>
          <ChevronDown
            className="h-4 w-4 shrink-0 text-muted transition-transform duration-200 group-open/question:rotate-180"
            aria-hidden="true"
          />
        </summary>
        <div className="space-y-3 border-t border-border-strong px-4 pb-4 pt-3 text-sm">
          <div>
            <Label>{t('Câu trả lời của bạn')}</Label>
            {answers.some((answer) => answer.role !== 'assistant') ? (
              <div className="mt-1.5 space-y-1.5">
                {answers.map((answer) =>
                  answer.role === 'assistant' ? (
                    <p key={answer.turn_id} className="text-[13px] [overflow-wrap:anywhere]">
                      <span className="font-medium">{t('Hỏi thêm:')}</span> {answer.text}
                    </p>
                  ) : (
                    <Quotes
                      key={answer.turn_id}
                      items={[{ turn_id: answer.turn_id, quote: answer.text }]}
                      spokenTurnIds={spokenTurnIds}
                    />
                  ),
                )}
              </div>
            ) : (
              <p className="mt-1 text-[13px] text-muted">{t('Bạn chưa trả lời câu này.')}</p>
            )}
          </div>
          {hints.length > 0 && (
            <div>
              <Label>
                {graded !== null && score !== null && graded > score
                  ? t(
                      'Đã dùng {0} gợi ý: trừ {1} điểm',
                      hints.length,
                      (graded - score).toLocaleString(t.locale),
                    )
                  : t('Đã dùng {0} gợi ý', hints.length)}
              </Label>
              <ul className="mt-1.5 space-y-1 text-[13px] leading-relaxed">
                {hints.map((hint, index) => (
                  <li key={index} className="flex gap-2">
                    <Lightbulb
                      className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warning"
                      aria-hidden="true"
                    />
                    {hint.text}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {delivery && <QuestionDelivery item={delivery} />}
          <QuestionBlock
            evaluation={evaluation}
            factChecks={(report.fact_checks ?? []).filter((check) => check.question_id === id)}
            practice={practice}
            spokenTurnIds={spokenTurnIds}
          />
          {again && (
            <AnswerAgain
              {...again}
              questionId={id}
              question={evaluation.question_text}
              first={evaluation}
              retries={retries}
              maxRetries={report.max_retries ?? 3}
            />
          )}
        </div>
      </details>
    </li>
  );
}

function CompetencyCard({
  competency,
  title,
  report,
  spokenTurnIds,
}: {
  competency: Competency;
  title: string;
  report: CoreReport;
  spokenTurnIds: ReadonlySet<string>;
}) {
  const t = useT();
  const cid = competency.competency_id;
  const feedback = report.feedback.filter((item) => item.competency_id === cid);
  const strength = feedback.find((item) => item.kind === 'strength');
  const improvement = feedback.find((item) => item.kind === 'improvement');
  const found = competency.signals_found ?? [];
  const missing = competency.signals_missing ?? [];
  // Quotes already shown under a strength or improvement are not repeated.
  const shown = new Set(feedback.flatMap((item) => item.evidence.map((e) => e.quote)));
  const otherEvidence = competency.evidence.filter((e) => !shown.has(e.quote));
  // Not rubric_level_matched: it describes what is typical for the level, for example an error that
  // this candidate did not make.
  const level =
    competency.score !== null
      ? t((isStoryTopic(cid) ? STORY_LEVELS : RUBRIC_LEVELS)[competency.score])
      : competency.status === 'unavailable'
        ? t('Chưa thể chấm')
        : t('Chưa đủ dữ liệu để chấm');

  return (
    <li>
      <details className="group/comp rounded-2xl border border-border-strong">
        <summary className={SECTION_SUMMARY}>
          <span
            className={`inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border text-base font-semibold tabular-nums ${badgeTone(competency.score)}`}
          >
            {competency.score ?? '—'}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block font-semibold leading-snug [overflow-wrap:anywhere]">
              {title}
            </span>
            <span className="block text-[13px] text-muted">{level}</span>
            {competency.needs_human_review && (
              <span className="block text-xs font-medium text-warning sm:hidden">
                {t('Điểm chưa chắc chắn')}
              </span>
            )}
          </span>
          {competency.needs_human_review && (
            <span className="hidden shrink-0 rounded-md bg-warning-bg px-2 py-0.5 text-xs font-medium text-warning sm:inline">
              {t('Điểm chưa chắc chắn')}
            </span>
          )}
          <ChevronDown
            className="h-4 w-4 shrink-0 text-muted transition-transform duration-200 group-open/comp:rotate-180"
            aria-hidden="true"
          />
        </summary>

        <div className="space-y-4 border-t border-border-strong px-4 pb-4 pt-3 text-sm">
          {competency.needs_human_review && (
            <p className="rounded-lg bg-warning-bg px-3 py-2 text-[13px] text-warning">
              {t('Các giám khảo AI chấm lệch nhau khá nhiều, hãy xem điểm này là tham khảo.')}
            </p>
          )}

          {(strength || improvement) && (
            <div className="grid gap-3 sm:grid-cols-2">
              {strength && (
                <div className="min-w-0">
                  <Label tone="text-success">{t('Điểm làm tốt')}</Label>
                  <p className="mt-1 leading-relaxed">{strength.text}</p>
                  <Quotes items={strength.evidence} spokenTurnIds={spokenTurnIds} />
                </div>
              )}
              {improvement && (
                <div className="min-w-0">
                  <Label tone="text-warning">{t('Cần cải thiện')}</Label>
                  <p className="mt-1 leading-relaxed">{improvement.text}</p>
                  <Quotes items={improvement.evidence} spokenTurnIds={spokenTurnIds} />
                </div>
              )}
            </div>
          )}

          {(found.length > 0 || missing.length > 0) && (
            <div className="grid gap-3 sm:grid-cols-2">
              {found.length > 0 && (
                <div className="min-w-0">
                  <Label>{t('Ý đã nêu')}</Label>
                  <ul className="mt-1 list-disc space-y-0.5 pl-5 text-[13px] leading-relaxed">
                    {found.map((signal, index) => (
                      <li key={index}>{signal}</li>
                    ))}
                  </ul>
                </div>
              )}
              {missing.length > 0 && (
                <div className="min-w-0">
                  <Label>{t('Ý còn thiếu')}</Label>
                  <ul className="mt-1 list-disc space-y-0.5 pl-5 text-[13px] leading-relaxed">
                    {missing.map((signal, index) => (
                      <li key={index}>{signal}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {otherEvidence.length > 0 && (
            <div>
              <Label>{t('Dẫn chứng khác')}</Label>
              <Quotes items={otherEvidence} spokenTurnIds={spokenTurnIds} />
            </div>
          )}
        </div>
      </details>
    </li>
  );
}

export function InterviewReport({
  report,
  sessionId,
  codingPassed,
  codingTotal,
  onOpenCoding,
  onRegrade,
  answerAgain,
}: {
  report: CoreReport;
  sessionId: string;
  codingPassed: number;
  codingTotal: number;
  onOpenCoding: () => void;
  onRegrade: () => void;
  /** Lets each question be answered again; left out where that is not possible. */
  answerAgain?: Omit<
    ComponentProps<typeof AnswerAgain>,
    'questionId' | 'question' | 'first' | 'retries' | 'maxRetries'
  >;
}) {
  const t = useT();
  // The practice page has exercises for technical topics only; a story is practised by telling it again.
  const stories = report.kind === 'behavioral';
  const titles = report.competency_titles ?? {};
  const titleOf = (cid: string) => titles[cid] || cid;
  const conclusion = report.conclusion;
  const plan = report.practice_feedback?.improvement_plan;
  const gradingFailed = report.warnings.includes('GRADING_UNAVAILABLE');
  const warnings = [...new Set(report.warnings)]
    .filter((code) => code !== 'GRADING_UNAVAILABLE')
    .map((code) => (WARNING_TEXT[code] ? t(WARNING_TEXT[code]) : code));
  const coding = report.coding ?? [];
  const spokenTurnIds = new Set(report.spoken_turn_ids ?? []);

  return (
    <section className="space-y-4 break-words" aria-label={t('Báo cáo phiên')}>
      {/* Overview */}
      <section className="ui-card rise-in space-y-4 p-4 sm:p-5" aria-labelledby="report-overview">
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
          <div className="min-w-0">
            <h2 id="report-overview" className="flex items-center gap-2 text-sm text-muted">
              {t('Kết quả phỏng vấn')}
              {stories && (
                <span className="rounded-md bg-secondary px-1.5 py-0.5 text-[11px] font-medium">
                  {t('Hành vi')}
                </span>
              )}
              {report.mode === 'practice' && (
                <span className="rounded-md bg-secondary px-1.5 py-0.5 text-[11px] font-medium">
                  {t('Luyện tập')}
                </span>
              )}
            </h2>
            {conclusion?.average_score != null ? (
              <p className="mt-1 flex flex-wrap items-baseline gap-x-3">
                <span
                  className={`font-display text-4xl font-bold tabular-nums ${scoreTone(conclusion.average_score)}`}
                >
                  {formatAverage(conclusion.average_score, t.locale)}
                  <span className="text-xl text-muted">/5</span>
                </span>
                <span className="text-base font-semibold">
                  {t(scoreWords(conclusion.average_score))}
                </span>
              </p>
            ) : (
              <p className="mt-1 text-xl font-semibold">
                {gradingFailed ? t('AI gặp lỗi khi chấm') : t('Chưa có điểm')}
              </p>
            )}
            {gradingFailed && (
              <p className="mt-1 text-sm text-muted">
                {t('Câu trả lời của bạn vẫn được lưu. Hãy chấm lại, thường mất dưới một phút.')}
              </p>
            )}
            {!!report.hint_penalty && (
              <p className="mt-1 text-sm text-muted">
                {t(
                  'Đã trừ {0} điểm vì dùng {1} gợi ý.',
                  report.hint_penalty.toLocaleString(t.locale, { maximumFractionDigits: 2 }),
                  (report.hints ?? []).filter((hint) =>
                    report.question_evaluations.some(
                      (item) => item.question_id === hint.question_id && item.status === 'scored',
                    ),
                  ).length,
                )}
              </p>
            )}
            {report.coding && codingTotal > 0 && (
              <p className="mt-1 text-sm text-muted">
                {t('Bài lập trình: đạt {0}/{1} test', codingPassed, codingTotal)}
              </p>
            )}
          </div>
          <div className="flex w-full flex-col-reverse gap-2 sm:w-auto sm:flex-row">
            <Link href="/" className="ui-btn ui-btn-secondary">
              {t('Phỏng vấn mới')}
            </Link>
            {gradingFailed ? (
              <button type="button" onClick={onRegrade} className="ui-btn ui-btn-primary">
                {t('Chấm lại')}
              </button>
            ) : (
              !stories && (
                <Link href="/coach" className="ui-btn ui-btn-primary">
                  {t('Luyện điểm yếu')}
                </Link>
              )
            )}
          </div>
        </div>

        {conclusion ? (
          (conclusion.strength || conclusion.improvement) && (
            <div className="grid gap-3 text-sm sm:auto-cols-fr sm:grid-flow-col">
              {conclusion.strength && (
                <div className="min-w-0 rounded-xl bg-success-bg px-3.5 py-3">
                  <p className="font-semibold text-success">
                    {t('Làm tốt nhất: {0}', titleOf(conclusion.strength.competency_id))}
                  </p>
                  <p className="mt-1 leading-relaxed">{conclusion.strength.text}</p>
                </div>
              )}
              {conclusion.improvement && (
                <div className="min-w-0 rounded-xl bg-warning-bg px-3.5 py-3">
                  <p className="font-semibold text-warning">
                    {t('Nên sửa trước: {0}', titleOf(conclusion.improvement.competency_id))}
                  </p>
                  <p className="mt-1 leading-relaxed">{conclusion.improvement.text}</p>
                </div>
              )}
            </div>
          )
        ) : (
          <p className="text-sm leading-relaxed text-muted">{report.summary}</p>
        )}

        {conclusion?.insufficient_evidence_count || warnings.length ? (
          <ul className="space-y-1 text-[13px] leading-relaxed text-muted">
            {conclusion && conclusion.insufficient_evidence_count > 0 && (
              <li>
                {t(
                  '{0} chủ đề chưa chấm được vì bạn chưa trả lời.',
                  conclusion.insufficient_evidence_count,
                )}
              </li>
            )}
            {warnings.map((text) => (
              <li key={text} className="text-warning">
                {text}
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      {/* One card per question: what you said, what was missing, and answering it again */}
      {report.question_evaluations.length > 0 && (
        <section className="ui-card rise-in p-4 sm:p-5" aria-labelledby="report-questions">
          <h3 id="report-questions" className="text-base font-semibold">
            {t('Từng câu hỏi')}
          </h3>
          <p className="mt-1 text-[13px] text-muted">
            {t('Xem lại câu trả lời, phần còn thiếu và câu trả lời mẫu, rồi thử trả lời lại.')}
          </p>
          <ol className="mt-3 space-y-2">
            {report.question_evaluations.map((item) => (
              <QuestionCard
                key={item.question_id}
                evaluation={item}
                topic={titleOf(item.competency_id)}
                report={report}
                spokenTurnIds={spokenTurnIds}
                again={answerAgain}
              />
            ))}
          </ol>
        </section>
      )}

      {report.delivery && report.delivery.length > 0 && <DeliverySummary items={report.delivery} />}

      {/* One card per competency: score, feedback and signals */}
      {report.competencies.length > 0 && (
        <section className="ui-card rise-in p-4 sm:p-5" aria-labelledby="report-competencies">
          <h3 id="report-competencies" className="text-base font-semibold">
            {t('Từng chủ đề')}
          </h3>
          <p className="mt-1 text-[13px] text-muted">
            {t('Điểm và nhận xét chung cho từng chủ đề.')}
          </p>
          <ul className="mt-3 space-y-2">
            {report.competencies.map((item) => (
              <CompetencyCard
                key={item.competency_id}
                competency={item}
                title={titleOf(item.competency_id)}
                report={report}
                spokenTurnIds={spokenTurnIds}
              />
            ))}
          </ul>
        </section>
      )}

      {/* What next: the exercises live on the practice page, so this only points there. */}
      {plan && (
        <section className="ui-card rise-in space-y-3 p-4 sm:p-5" aria-labelledby="report-plan">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0 flex-1 basis-64">
              <h3 id="report-plan" className="text-base font-semibold">
                {t('Nên làm gì tiếp')}
              </h3>
              <p className="mt-1 text-sm leading-relaxed">
                {plan.next_session_focus ? (
                  <>
                    <span className="font-semibold">{t('Buổi sau tập trung vào:')}</span>{' '}
                    {plan.next_session_focus}
                  </>
                ) : (
                  plan.summary
                )}
              </p>
            </div>
            {!stories && (
              <Link href="/coach" className="ui-btn ui-btn-secondary w-full sm:w-auto">
                {t('Mở bài luyện tập')}
              </Link>
            )}
          </div>
          {plan.action_items.length > 0 && (
            <details className="group/actions border-t border-border-strong pt-2 text-sm">
              <summary className="flex min-h-10 cursor-pointer list-none items-center gap-2 font-medium [&::-webkit-details-marker]:hidden">
                <span className="min-w-0 flex-1">{t('Việc cụ thể cho từng chủ đề')}</span>
                <ChevronDown
                  className="h-4 w-4 shrink-0 text-muted transition-transform group-open/actions:rotate-180"
                  aria-hidden="true"
                />
              </summary>
              <ol className="space-y-3 pt-2">
                {plan.action_items.map((act) => (
                  <li key={act.competency_id} className="[overflow-wrap:anywhere]">
                    <p className="font-semibold">{titleOf(act.competency_id)}</p>
                    <p className="leading-relaxed">{act.goal}</p>
                    {act.concrete_actions.length > 0 && (
                      <ul className="mt-1 list-disc space-y-0.5 pl-5 text-[13px] leading-relaxed text-muted">
                        {act.concrete_actions.map((step, index) => (
                          <li key={index}>{step}</li>
                        ))}
                      </ul>
                    )}
                    {act.practice_focus && (
                      <p className="mt-1 text-[13px] text-muted">
                        {t('Luyện tập: {0}', act.practice_focus)}
                      </p>
                    )}
                  </li>
                ))}
              </ol>
            </details>
          )}
          <PracticeSchedulerCard
            defaultCollapsed
            sessionId={sessionId}
            targetRole=""
            weakCompetencies={plan.priority_competencies.map(titleOf)}
            improvementPlan={[
              plan.summary,
              plan.next_session_focus ? t('Trọng tâm phiên sau: {0}', plan.next_session_focus) : '',
              ...plan.action_items.map((act) =>
                act.concrete_actions.length > 0
                  ? `${titleOf(act.competency_id)}: ${act.concrete_actions.join('; ')}`
                  : `${titleOf(act.competency_id)}: ${act.goal}`,
              ),
            ]
              .filter(Boolean)
              .join('\n')}
          />
        </section>
      )}

      {/* Coding */}
      {report.coding_pending && (
        <section className="ui-card rise-in flex flex-wrap items-center justify-between gap-3 p-4 sm:p-5">
          <div className="min-w-0 flex-1 basis-64">
            <h3 className="text-base font-semibold">{t('Bài lập trình')}</h3>
            <p className="mt-0.5 text-sm text-muted">
              {t('Chưa có kết quả. Phần này không bắt buộc và không ảnh hưởng điểm phỏng vấn.')}
            </p>
          </div>
          <button type="button" onClick={onOpenCoding} className="ui-btn ui-btn-secondary">
            {t('Mở bài lập trình')}
          </button>
        </section>
      )}
      {report.coding && (
        <section className="ui-card rise-in p-4 sm:p-5" aria-labelledby="report-coding">
          <h3 id="report-coding" className="text-base font-semibold">
            {t('Phần lập trình')}
          </h3>
          {coding.length === 0 ? (
            <p className="mt-2 text-sm text-muted">
              {t('Không có bài lập trình trong phiên này.')}
            </p>
          ) : (
            <ul className="mt-2 divide-y divide-border-strong text-sm">
              {coding.map((item) => (
                <li key={item.problem_id ?? item.title} className="min-w-0 py-3">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                    <h4 className="min-w-0 font-semibold [overflow-wrap:anywhere]">{item.title}</h4>
                    <span className="text-[13px] text-muted">
                      {item.system_error
                        ? t('Lỗi hệ thống · Miễn tính điểm')
                        : (item.submitted === false ? t('Chưa nộp · ') : '') +
                          t(
                            '{0}/{1} testcase đạt',
                            item.tests_passed,
                            item.tests_total ?? item.tests_passed,
                          )}
                      {item.runtime_ms != null && ` · ${Math.round(item.runtime_ms)} ms`}
                    </span>
                  </div>
                  {item.review?.answer ? (
                    <details className="group/review mt-1">
                      <summary className="inline-flex min-h-9 cursor-pointer list-none items-center gap-1.5 rounded text-[13px] text-primary underline underline-offset-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary [&::-webkit-details-marker]:hidden">
                        {t('Xem giải thích và nhận xét')}
                        <ChevronDown
                          className="h-4 w-4 shrink-0 transition-transform group-open/review:rotate-180"
                          aria-hidden="true"
                        />
                      </summary>
                      <div className="mt-2 space-y-2 break-words rounded-xl bg-secondary p-3 text-[13px] leading-relaxed">
                        <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-[13px] leading-6 text-muted [overflow-wrap:anywhere]">
                          {t('Dòng {0} · {1}', item.review.line, item.review.quote)}
                        </pre>
                        <p>{item.review.quality}</p>
                        <p className="font-semibold">{item.review.question}</p>
                        <p className="whitespace-pre-wrap">{item.review.answer}</p>
                        {item.review.feedback && (
                          <div className="border-t border-border-strong pt-2">
                            <p className="font-semibold">{t('Nhận xét phần giải thích')}</p>
                            <p className="mt-1 whitespace-pre-line">{item.review.feedback}</p>
                          </div>
                        )}
                      </div>
                    </details>
                  ) : item.review ? (
                    <p className="mt-1 text-[13px] text-muted">{t('Chưa gửi phần giải thích.')}</p>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {/* Grading council: kept for transparency, collapsed by default */}
      {report.council && (
        <details className="group/council ui-card rise-in">
          <summary className={SECTION_SUMMARY}>
            <span className="min-w-0 flex-1">
              <span className="block text-base font-semibold">{t('AI đã chấm thế nào')}</span>
              <span className="block text-[13px] text-muted">
                {t('Điểm của từng giám khảo AI, chỗ họ chấm lệch nhau và cách chốt điểm')}
              </span>
            </span>
            <ChevronDown
              className="h-4 w-4 shrink-0 text-muted transition-transform duration-200 group-open/council:rotate-180"
              aria-hidden="true"
            />
          </summary>
          <div className="px-4 pb-4 sm:px-5">
            <GradingCouncilPanel
              council={report.council}
              titles={titles}
              spokenTurnIds={spokenTurnIds}
            />
          </div>
        </details>
      )}
    </section>
  );
}
