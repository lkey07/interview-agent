import { ChevronDown, Mic } from 'lucide-react';
import type { CouncilSummary } from '@/types/interview';

const GRADER_LABELS: Record<string, string> = {
  grader_technical: 'Kỹ thuật',
  grader_behavioral: 'Hành vi',
  grader_critic: 'Phản biện',
};

const STATUS_LABELS: Record<string, string> = {
  ok: 'hợp lệ',
  invalid_output: 'output sai, đã loại',
  unavailable: 'không khả dụng',
};

const REASON_LABELS: Record<string, string> = {
  disagreement_after_justification: 'vẫn lệch ≥ 2 điểm sau vòng giải trình',
  disagreement: 'lệch ≥ 2 điểm',
  too_few_valid_graders: 'không đủ grader hợp lệ',
  mixed_evidence_judgement: 'grader đánh giá khác nhau về việc đủ bằng chứng',
};

function scoreText(value: number | null) {
  return value === null ? '—' : `${value}`;
}

function spreadClass(spread: number | null, threshold: number) {
  if (spread === null) return 'text-muted';
  if (spread >= threshold) return 'font-semibold text-danger';
  if (spread === 1) return 'text-warning';
  return 'text-success';
}

export function GradingCouncilPanel({
  council,
  titles = {},
  spokenTurnIds,
}: {
  council: CouncilSummary;
  /** competency_id -> readable title. */
  titles?: Record<string, string>;
  spokenTurnIds?: ReadonlySet<string>;
}) {
  const graderIds = council.graders.map((grader) => grader.grader_id);
  const flagged = council.competencies.filter((item) => item.needs_human_review).length;
  const titleOf = (cid: string) => titles[cid] || cid;
  const models = [...new Set(council.graders.map((g) => g.model).filter(Boolean))];

  return (
    <section className="space-y-3 text-[13px]" aria-label="Hội đồng chấm điểm">
      <p className="max-w-[75ch] leading-relaxed text-muted">
        Các grader chấm độc lập, không thấy điểm của nhau. Hai người chấm trước; người thứ ba chỉ
        chấm năng lực mà hai người cho điểm khác nhau. Năng lực lệch từ{' '}
        {council.disagreement_threshold} điểm được mở một vòng giải trình; nếu vẫn lệch thì gắn cờ
        cần người xem xét. Điểm cuối là trung vị của các grader hợp lệ.
      </p>

      <ul className="flex flex-wrap gap-1.5 text-xs">
        {council.graders.map((grader) => (
          <li
            key={grader.grader_id}
            className={`rounded-md border px-2 py-0.5 ${
              grader.status === 'ok'
                ? 'border-border-strong text-muted'
                : 'border-warning text-warning'
            }`}
          >
            {GRADER_LABELS[grader.grader_id] || grader.grader_id}: {STATUS_LABELS[grader.status]}
            {grader.corrections > 0 && ` · sửa ${grader.corrections} lần`}
          </li>
        ))}
      </ul>

      {flagged > 0 && (
        <p className="rounded-lg bg-warning-bg px-3 py-2 text-warning">
          {flagged} năng lực cần người xem xét vì các grader vẫn lệch nhiều.
        </p>
      )}

      {council.competencies.length > 0 && (
        <div className="overflow-x-auto rounded-xl border border-border-strong">
          <table className="w-full min-w-[520px] text-left">
            <caption className="sr-only">Điểm của từng grader theo năng lực</caption>
            <thead className="bg-secondary text-xs text-muted">
              <tr>
                <th scope="col" className="px-3 py-2 font-medium">
                  Năng lực
                </th>
                {graderIds.map((id) => (
                  <th key={id} scope="col" className="px-3 py-2 text-center font-medium">
                    {GRADER_LABELS[id] || id}
                  </th>
                ))}
                <th scope="col" className="px-3 py-2 text-center font-medium">
                  Lệch
                </th>
                <th scope="col" className="px-3 py-2 text-center font-medium">
                  Cuối
                </th>
              </tr>
            </thead>
            <tbody>
              {council.competencies.map((item) => (
                <tr key={item.competency_id} className="border-t border-border-strong align-top">
                  <th scope="row" className="px-3 py-2 font-medium [overflow-wrap:anywhere]">
                    {titleOf(item.competency_id)}
                    {item.needs_human_review && (
                      <span className="mt-0.5 block text-xs font-normal text-warning">
                        Cần người xem xét
                      </span>
                    )}
                  </th>
                  {graderIds.map((id) => {
                    const score = item.grader_scores.find((s) => s.grader_id === id);
                    if (!score) {
                      return (
                        <td key={id} className="px-3 py-2 text-center text-muted">
                          {council.graders.find((g) => g.grader_id === id)?.status === 'ok'
                            ? 'không cần'
                            : 'loại'}
                        </td>
                      );
                    }
                    return (
                      <td key={id} className="px-3 py-2 text-center tabular-nums">
                        {score.revised ? (
                          <span title="Đã sửa sau giải trình">
                            <s className="text-muted">{scoreText(score.initial_score)}</s> →{' '}
                            <strong>{scoreText(score.final_score)}</strong>
                          </span>
                        ) : (
                          <strong>{scoreText(score.final_score)}</strong>
                        )}
                        {score.insufficient_evidence && (
                          <span className="block text-xs text-muted">thiếu bằng chứng</span>
                        )}
                        {score.asked_to_justify && !score.revised && (
                          <span className="block text-xs text-muted">giữ điểm</span>
                        )}
                      </td>
                    );
                  })}
                  <td className="px-3 py-2 text-center tabular-nums">
                    <span
                      className={spreadClass(item.final_spread, council.disagreement_threshold)}
                    >
                      {scoreText(item.final_spread)}
                    </span>
                    {item.justification_round && item.initial_spread !== item.final_spread && (
                      <span className="block text-xs text-muted">
                        từ {scoreText(item.initial_spread)}
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2 text-center font-semibold tabular-nums">
                    {item.final_score === null ? '—' : `${item.final_score}/5`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="space-y-1.5">
        {council.competencies.map((item) => (
          <details
            key={item.competency_id}
            className="group/grader rounded-xl border border-border-strong"
          >
            <summary className="flex min-h-10 cursor-pointer list-none items-center justify-between gap-3 rounded-xl px-3 py-2 font-medium transition-colors hover:bg-item-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary [&::-webkit-details-marker]:hidden">
              <span className="min-w-0 [overflow-wrap:anywhere]">
                {titleOf(item.competency_id)}{' '}
                <span className="font-normal text-muted">· lý do từng grader</span>
              </span>
              <ChevronDown
                className="h-4 w-4 shrink-0 text-muted transition-transform duration-200 group-open/grader:rotate-180"
                aria-hidden="true"
              />
            </summary>
            <div className="border-t border-border-strong px-3 pb-3 pt-2 leading-relaxed">
              {item.moderator_note && (
                <p>
                  <span className="font-semibold">Moderator:</span> {item.moderator_note}
                </p>
              )}
              {item.review_reasons.length > 0 && (
                <p className="mt-1 text-warning">
                  Lý do gắn cờ:{' '}
                  {item.review_reasons.map((reason) => REASON_LABELS[reason] || reason).join('; ')}
                </p>
              )}
              <ul className="mt-2 divide-y divide-border-strong">
                {item.grader_scores.map((score) => (
                  <li key={score.grader_id} className="py-2.5">
                    <p className="flex flex-wrap items-baseline justify-between gap-2">
                      <span className="font-semibold">
                        {GRADER_LABELS[score.grader_id] || score.grader_id}:{' '}
                        {scoreText(score.final_score)}
                      </span>
                      <span className="text-xs text-muted">
                        Độ tự tin {Math.round(score.confidence * 100)}%
                      </span>
                    </p>
                    <p className="mt-0.5 text-muted">{score.rationale}</p>
                    {(score.errors_found ?? []).length > 0 && (
                      <div className="mt-1.5 border-l-2 border-danger pl-3">
                        <p className="text-xs font-semibold text-danger">Lỗi kiến thức phát hiện</p>
                        <ul className="mt-0.5 list-disc space-y-0.5 pl-5">
                          {(score.errors_found ?? []).map((error, index) => (
                            <li key={index}>{error}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {(score.signals_found.length > 0 || score.signals_missing.length > 0) && (
                      <div className="mt-1.5 grid gap-2 sm:grid-cols-2">
                        {score.signals_found.length > 0 && (
                          <div className="min-w-0">
                            <p className="text-xs font-semibold text-success">Ý đã nêu</p>
                            <ul className="mt-0.5 list-disc space-y-0.5 pl-5 text-muted">
                              {score.signals_found.map((signal, index) => (
                                <li key={index}>{signal}</li>
                              ))}
                            </ul>
                          </div>
                        )}
                        {score.signals_missing.length > 0 && (
                          <div className="min-w-0">
                            <p className="text-xs font-semibold text-warning">Ý còn thiếu</p>
                            <ul className="mt-0.5 list-disc space-y-0.5 pl-5 text-muted">
                              {score.signals_missing.map((signal, index) => (
                                <li key={index}>{signal}</li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </div>
                    )}
                    {score.justification && (
                      <p className="mt-1.5">
                        <span className="font-semibold">Giải trình:</span> {score.justification}
                      </p>
                    )}
                    {score.evidence.length > 0 && (
                      <ul className="mt-1.5 space-y-1">
                        {score.evidence.map((evidence, index) => (
                          <li
                            key={`${evidence.turn_id}-${index}`}
                            className="border-l-2 border-border-strong pl-3 italic text-muted [overflow-wrap:anywhere]"
                          >
                            “{evidence.quote}”
                            {spokenTurnIds?.has(evidence.turn_id) && (
                              <span
                                className="ml-1.5 inline-flex items-center gap-1 rounded-md bg-secondary px-1.5 py-0.5 align-baseline text-[11px] font-medium not-italic text-muted"
                                title="Trích từ câu trả lời bằng giọng nói (chép tự động)"
                              >
                                <Mic className="h-3 w-3 shrink-0" aria-hidden="true" />
                                giọng nói
                              </span>
                            )}
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          </details>
        ))}
      </div>

      <p className="text-xs leading-relaxed text-muted">
        {council.rubric_version} · {council.council_version}
        {models.length > 0 && ` · ${models.join(', ')}`} · {council.total_model_calls} lượt gọi
        model · {council.total_input_tokens.toLocaleString('vi-VN')} token vào ·{' '}
        {council.total_output_tokens.toLocaleString('vi-VN')} token ra ·{' '}
        {(council.wall_time_ms / 1000).toLocaleString('vi-VN', { maximumFractionDigits: 1 })} giây.
        Đây là phản hồi luyện tập, không phải quyết định tuyển dụng.
      </p>
    </section>
  );
}
