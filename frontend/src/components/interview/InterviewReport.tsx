import { useT, type Message } from '@/lib/i18n';
import Link from 'next/link';
import type { ComponentProps } from 'react';
import { AnswerAgain } from '@/components/interview/AnswerAgain';
import { ChevronDown, Lightbulb } from 'lucide-react';
import { FactChecks } from '@/components/interview/FactChecks';
import { GradingCouncilPanel } from '@/components/interview/GradingCouncilPanel';
import {
  DeliverySummary,
  QuestionDelivery,
  StarParts,
} from '@/components/interview/SpeechDelivery';
import { Portrait } from '@/components/ui/Room';
import { PracticeSchedulerCard } from '@/components/memory/PracticeSchedulerCard';
import { DesignReport } from '@/components/interview/DesignReport';
import { LiveCodeReport } from '@/components/interview/LiveCodeReport';
import { badgeTone, Label, Quotes, WithCode } from '@/components/interview/ReportParts';
import {
  interviewLanguages,
  interviewLevels,
  kindLabel,
  isStoryTopic,
} from '@/lib/interview-options';
import { dimensionsOf, isVietnamese, scoreWords } from '@/lib/wording';
import type { CoreReport, FactCheck, QuestionFeedback } from '@/types/interview';

type Competency = CoreReport['competencies'][number];
type QuestionEvaluation = CoreReport['question_evaluations'][number];

// Same scale as the grading rubric.
const RUBRIC_LEVELS: Record<number, Message> = {
  1: 'Thiếu hoặc sai cơ bản',
  2: 'Yếu: thiếu nhiều ý hoặc có lỗi lớn',
  3: 'Cơ bản đúng nhưng chưa đủ ý hoặc giải thích còn ít',
  4: 'Đúng, gần đủ ý, lập luận rõ',
  5: 'Chính xác, đủ ý và giải thích tốt',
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
  TOO_FEW_GRADERS: 'Một số điểm chưa chắc chắn vì có giám khảo AI không chấm được.',
  PRACTICE_FEEDBACK_UNAVAILABLE: 'Chưa tạo được phản hồi chi tiết và kế hoạch cải thiện.',
  MEMORY_WRITE_FAILED: 'Chưa lưu được kết quả vào tiến bộ của bạn.',
  CODE_NOT_TESTED: 'Không chạy được code của bạn với test ẩn, nên AI chỉ đọc code để chấm.',
};

/** A flagged score is uncertain because graders failed, not because they disagreed. */
function tooFewGraders(report: CoreReport, competencyId: string) {
  return Boolean(
    report.council?.competencies
      .find((item) => item.competency_id === competencyId)
      ?.review_reasons.includes('too_few_valid_graders'),
  );
}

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

function formatAverage(value: number, locale: string) {
  return value.toLocaleString(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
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
        <div
          className={`mt-2.5 grid gap-3 ${
            practice.strengths.length > 0 && practice.missing_points.length > 0
              ? 'sm:grid-cols-2'
              : ''
          }`}
        >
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
      <details className="group/question rounded-2xl bg-inset">
        <summary className={SECTION_SUMMARY}>
          <span
            className={`inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-lg font-bold tabular-nums ${badgeTone(score)}`}
          >
            {score === null ? '—' : score.toLocaleString(t.locale, { maximumFractionDigits: 1 })}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block font-medium leading-snug [overflow-wrap:anywhere]">
              <WithCode>{evaluation.question_text}</WithCode>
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
        <div className="space-y-3 border-t border-border px-4 pb-4 pt-3 text-sm">
          <div>
            <Label>{t('Câu trả lời của bạn')}</Label>
            {answers.some((answer) => answer.role !== 'assistant') ? (
              <div className="mt-1.5 space-y-1.5">
                {answers.map((answer) =>
                  answer.role === 'assistant' ? (
                    <p key={answer.turn_id} className="text-[13px] [overflow-wrap:anywhere]">
                      <span className="font-medium">{t('Hỏi thêm:')}</span>{' '}
                      <WithCode>{answer.text}</WithCode>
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
                    <WithCode>{hint.text}</WithCode>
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
  // At 5/5 older reports have praise here; what a grader found missing or wrong starts like this.
  const improvement = feedback.find(
    (item) =>
      item.kind === 'improvement' &&
      (competency.score !== 5 ||
        /^(Cần bổ sung|Cần sửa|Still missing|To correct): /.test(item.text)),
  );
  const found = competency.signals_found ?? [];
  const missing = competency.signals_missing ?? [];
  // Quotes already shown under a strength or improvement are not repeated.
  const shown = new Set(
    [strength, improvement].flatMap((item) => item?.evidence.map((e) => e.quote) ?? []),
  );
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
      <details className="group/comp rounded-2xl bg-inset">
        <summary className={SECTION_SUMMARY}>
          <span
            className={`inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-lg font-bold tabular-nums ${badgeTone(competency.score)}`}
          >
            {competency.score ?? '—'}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block font-semibold leading-snug [overflow-wrap:anywhere]">
              {title}
            </span>
            <span className="block text-[13px] text-muted">{level}</span>
            {competency.needs_human_review && (
              <span className="block text-xs font-medium text-warning">
                {t('Điểm chưa chắc chắn')}
              </span>
            )}
          </span>
          <ChevronDown
            className="h-4 w-4 shrink-0 text-muted transition-transform duration-200 group-open/comp:rotate-180"
            aria-hidden="true"
          />
        </summary>

        <div className="space-y-4 border-t border-border px-4 pb-4 pt-3 text-sm">
          {competency.needs_human_review && (
            <p className="rounded-lg bg-warning-bg px-3 py-2 text-[13px] text-warning">
              {tooFewGraders(report, cid)
                ? t('Có giám khảo AI không chấm được, hãy xem điểm này là tham khảo.')
                : t('Các giám khảo AI chấm lệch nhau khá nhiều, hãy xem điểm này là tham khảo.')}
            </p>
          )}

          {(strength || improvement) && (
            <div className="grid gap-3">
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
            <div className="grid gap-3">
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
  onRegrade,
  answerAgain,
}: {
  report: CoreReport;
  onRegrade: () => void;
  /** Lets each question be answered again; left out where that is not possible. */
  answerAgain?: Omit<
    ComponentProps<typeof AnswerAgain>,
    'questionId' | 'question' | 'first' | 'retries' | 'maxRetries'
  >;
}) {
  const t = useT();
  // The practice page has exercises for technical topics only; a story is practised by telling it again.
  // The same holds for a problem solved in code.
  const kind = report.kind ?? 'technical';
  // Graded as a whole, in a card of its own.
  const live = report.live_code;
  const design = report.design;
  const titles = report.competency_titles ?? {};
  const titleOf = (cid: string) => titles[cid] || cid;
  const conclusion = report.conclusion;
  const plan = report.practice_feedback?.improvement_plan;
  const gradingFailed = report.warnings.includes('GRADING_UNAVAILABLE');
  const uncertain = report.competencies
    .filter((item) => item.needs_human_review)
    .map((item) =>
      tooFewGraders(report, item.competency_id) ? 'TOO_FEW_GRADERS' : 'NEEDS_HUMAN_REVIEW',
    );
  const warnings = [
    ...new Set(
      report.warnings.flatMap((code) =>
        code === 'NEEDS_HUMAN_REVIEW' && uncertain.length ? uncertain : [code],
      ),
    ),
  ]
    .filter((code) => code !== 'GRADING_UNAVAILABLE')
    .map((code) => (WARNING_TEXT[code] ? t(WARNING_TEXT[code]) : code));
  const spokenTurnIds = new Set(report.spoken_turn_ids ?? []);
  const aside = Boolean(
    plan || report.delivery?.length || (!live && !design && report.competencies.length),
  );

  return (
    <section className="break-words" aria-label={t('Báo cáo phiên')}>
      {/* The result, from the one who asked */}
      <section className="overflow-hidden bg-field text-white" aria-labelledby="report-overview">
        <div className="mx-auto grid max-w-6xl gap-x-10 gap-y-6 px-4 pt-8 sm:px-6 sm:pt-12 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)]">
          <div className="min-w-0 lg:pb-12">
            <h2 id="report-overview" className="text-xl font-bold">
              {t('Kết quả phỏng vấn')}
              {kind !== 'technical' && <span> {t(kindLabel(kind))}</span>}
              {report.mode === 'practice' && (
                <span className="ml-2 align-middle text-sm font-medium">({t('Luyện tập')})</span>
              )}
            </h2>
            {report.role && (
              <p className="mt-1 text-sm">
                {[
                  report.role,
                  interviewLevels.find((item) => item.value === report.level)?.label,
                  report.duration_min && t('{0} phút', report.duration_min),
                  interviewLanguages.find((item) => item.value === report.language)?.label,
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </p>
            )}
            {conclusion?.average_score != null ? (
              <p className="mt-5">
                <span className="block font-display text-7xl font-bold tabular-nums leading-none sm:text-8xl sm:leading-none">
                  {formatAverage(conclusion.average_score, t.locale)}
                  <span className="text-3xl">/5</span>
                </span>
                <span className="mt-3 block text-xl font-semibold">
                  {t(scoreWords(conclusion.average_score))}
                </span>
              </p>
            ) : (
              <p className="mt-2 font-display text-3xl font-bold">
                {gradingFailed ? t('AI gặp lỗi khi chấm') : t('Chưa có điểm')}
              </p>
            )}
            {gradingFailed && (
              <p className="mt-2">
                {t('Câu trả lời của bạn vẫn được lưu. Hãy chấm lại, thường mất dưới một phút.')}
              </p>
            )}
            {!!report.hint_penalty && (
              <p className="mt-2 text-sm">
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
            <div className="mt-6 flex flex-wrap gap-2">
              {gradingFailed ? (
                <button
                  type="button"
                  onClick={onRegrade}
                  className="ui-btn ui-btn-primary min-h-12 px-6"
                >
                  {t('Chấm lại')}
                </button>
              ) : (
                kind === 'technical' && (
                  <Link href="/coach" className="ui-btn ui-btn-primary min-h-12 px-6">
                    {t('Luyện điểm yếu')}
                  </Link>
                )
              )}
              <Link
                href="/"
                className="ui-btn min-h-12 bg-field-deep px-6 text-white hover:bg-black/40"
              >
                {t('Phỏng vấn mới')}
              </Link>
            </div>
            {conclusion?.insufficient_evidence_count || warnings.length ? (
              <ul className="mt-5 space-y-1 text-sm leading-relaxed">
                {conclusion && conclusion.insufficient_evidence_count > 0 && (
                  <li>
                    {t(
                      '{0} chủ đề chưa chấm được vì bạn chưa trả lời.',
                      conclusion.insufficient_evidence_count,
                    )}
                  </li>
                )}
                {warnings.map((text) => (
                  <li key={text}>{text}</li>
                ))}
              </ul>
            ) : null}
          </div>

          <div className="flex min-w-0 items-end gap-4 sm:gap-5">
            <div className="min-w-0 flex-1 space-y-3 self-center pb-6 text-sm sm:text-[15px] lg:pb-12">
              {!conclusion && <p className="text-base leading-relaxed">{report.summary}</p>}
              {conclusion?.strength && (
                <div className="rounded-3xl rounded-br-md bg-surface p-5 text-foreground">
                  <p className="font-semibold text-success">
                    {t('Làm tốt nhất: {0}', titleOf(conclusion.strength.competency_id))}
                  </p>
                  <p className="mt-1 leading-relaxed">
                    <WithCode>{conclusion.strength.text}</WithCode>
                  </p>
                </div>
              )}
              {conclusion?.improvement && (
                <div className="rounded-3xl rounded-br-md bg-surface p-5 text-foreground">
                  <p className="font-semibold text-warning">
                    {conclusion.improvement.competency_id === conclusion.strength?.competency_id
                      ? t('Để tốt hơn nữa')
                      : t('Nên sửa trước: {0}', titleOf(conclusion.improvement.competency_id))}
                  </p>
                  <p className="mt-1 leading-relaxed">
                    <WithCode>{conclusion.improvement.text}</WithCode>
                  </p>
                </div>
              )}
            </div>
            <Portrait kind={kind} className="h-32 w-20 rounded-t-full sm:h-64 sm:w-44" />
          </div>
        </div>
      </section>

      <div className="mx-auto max-w-6xl space-y-5 px-4 pt-8 sm:px-6 sm:pt-10">
        <div
          className={
            aside ? 'grid items-start gap-5 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]' : ''
          }
        >
          <div className="grid min-w-0 gap-5">
            {/* One card per question: what you said, what was missing, and answering it again */}
            {report.question_evaluations.length > 0 && (
              <section className="ui-card p-5 sm:p-6" aria-labelledby="report-questions">
                <h3 id="report-questions" className="text-xl font-bold">
                  {t('Từng câu hỏi')}
                </h3>
                <p className="mt-1 text-[13px] text-muted">
                  {t(
                    'Xem lại câu trả lời, phần còn thiếu và câu trả lời mẫu, rồi thử trả lời lại.',
                  )}
                </p>
                <ol className="mt-4 space-y-2">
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

            {live && <LiveCodeReport live={live} report={report} spokenTurnIds={spokenTurnIds} />}
            {design && (
              <DesignReport design={design} report={report} spokenTurnIds={spokenTurnIds} />
            )}
          </div>
          {aside && (
            <div className="grid min-w-0 gap-5">
              {/* What next: the exercises live on the practice page, so this only points there. */}
              {plan && (
                <section className="ui-card space-y-3 p-5 sm:p-6" aria-labelledby="report-plan">
                  <div className="space-y-4">
                    <div className="min-w-0">
                      <h3 id="report-plan" className="text-xl font-bold">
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
                    {kind === 'technical' && (
                      <Link href="/coach" className="ui-btn ui-btn-secondary w-full">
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
                </section>
              )}

              {!live && !design && report.competencies.length > 0 && (
                <section className="ui-card p-5 sm:p-6" aria-labelledby="report-competencies">
                  <h3 id="report-competencies" className="text-xl font-bold">
                    {t('Từng chủ đề')}
                  </h3>
                  <p className="mt-1 text-[13px] text-muted">
                    {t('Điểm và nhận xét chung cho từng chủ đề.')}
                  </p>
                  <ul className="mt-4 space-y-2">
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

              {report.delivery && report.delivery.length > 0 && (
                <DeliverySummary items={report.delivery} />
              )}
            </div>
          )}
        </div>

        {plan && (
          <PracticeSchedulerCard
            defaultCollapsed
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
        )}

        {/* Coding exercises of interviews from before they were removed */}
        {report.coding && (
          <section className="ui-card p-5 sm:p-6" aria-labelledby="report-coding">
            <h3 id="report-coding" className="text-xl font-bold">
              {t('Phần lập trình')}
            </h3>
            <ul className="mt-2 divide-y divide-border-strong text-sm">
              {report.coding.map((item) => (
                <li key={item.problem_id ?? item.title} className="min-w-0 py-3">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                    <h4 className="min-w-0 font-semibold [overflow-wrap:anywhere]">{item.title}</h4>
                    <span className="text-[13px] text-muted">
                      {t('{0}/{1} testcase đạt', item.tests_passed, item.tests_total)}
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
                        <p className="font-semibold">
                          <WithCode>{item.review.question}</WithCode>
                        </p>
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
          </section>
        )}

        {/* Grading council: kept for transparency, collapsed by default */}
        {report.council && (
          <details className="group/council ui-card">
            <summary className={`${SECTION_SUMMARY} rounded-3xl sm:px-6`}>
              <span className="min-w-0 flex-1">
                <span className="block font-display text-lg font-bold">
                  {t('AI đã chấm thế nào')}
                </span>
                <span className="block text-[13px] text-muted">
                  {t('Điểm và lý do của từng giám khảo AI')}
                </span>
              </span>
              <ChevronDown
                className="h-4 w-4 shrink-0 text-muted transition-transform duration-200 group-open/council:rotate-180"
                aria-hidden="true"
              />
            </summary>
            <div className="px-4 pb-5 pt-1 sm:px-6">
              <GradingCouncilPanel council={report.council} titles={titles} />
            </div>
          </details>
        )}
      </div>
    </section>
  );
}
