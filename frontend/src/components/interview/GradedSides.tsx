import { useT, type Message } from '@/lib/i18n';
import type { CoreReport, GradedSide } from '@/types/interview';
import { badgeTone, Quotes, WithCode } from './ReportParts';

const LIMITS: Record<NonNullable<GradedSide['limit']>, Message> = {
  hints: 'Điểm mục này bị giới hạn vì bạn đã dùng gợi ý về cách giải.',
  not_asked: 'Điểm mục này bị giới hạn vì bạn chưa hỏi gì về những điều đề bài bỏ ngỏ.',
  tests: 'Điểm mục này bị giới hạn vì code qua chưa tới một nửa số test ẩn.',
  not_tested: 'Điểm mục này bị giới hạn vì bạn chưa chạy thử và chưa tự nêu trường hợp nào.',
  silent: 'Điểm mục này bị giới hạn vì bạn viết code mà không nói mình đang nghĩ gì.',
  no_questions:
    'Điểm mục này bị giới hạn vì bạn thiết kế mà chưa hỏi những thông tin quan trọng của đề.',
  prompted: 'Điểm mục này bị giới hạn vì phần lớn thiết kế chỉ có sau khi AI hỏi tới.',
  mistakes: 'Điểm mục này bị giới hạn vì có chỗ nói sai kiến thức.',
  not_reached: 'Điểm mục này bị giới hạn vì buổi phỏng vấn dừng trước khi đi sâu vào phần nào.',
};

/** What an interview around one problem is graded on, side by side. */
export function GradedSides({
  sides,
  practise,
  report,
  spokenTurnIds,
}: {
  sides: GradedSide[];
  practise: string;
  report: CoreReport;
  spokenTurnIds: ReadonlySet<string>;
}) {
  const t = useT();
  return (
    <section className="ui-card min-w-0 p-5 sm:p-6" aria-labelledby="report-sides">
      <h3 id="report-sides" className="text-xl font-bold">
        {t('Bốn mặt được chấm')}
      </h3>
      <ul className="mt-3 space-y-2">
        {sides.map((side) => {
          const graded = report.competencies.find(
            (item) => item.competency_id === side.competency_id,
          );
          return (
            <li key={side.competency_id} className="flex gap-3.5 rounded-2xl bg-inset p-4 text-sm">
              <span
                className={`inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-lg font-semibold tabular-nums ${badgeTone(graded?.score)}`}
              >
                {graded?.score ?? '—'}
              </span>
              <div className="min-w-0 flex-1">
                <h4 className="font-semibold">
                  {report.competency_titles?.[side.competency_id] ?? side.competency_id}
                </h4>
                <p className="mt-0.5 leading-relaxed">
                  <WithCode>{side.comment}</WithCode>
                </p>
                {side.limit && (
                  <p className="mt-1 text-[13px] text-warning">{t(LIMITS[side.limit])}</p>
                )}
                <Quotes items={graded?.evidence ?? []} spokenTurnIds={spokenTurnIds} />
              </div>
            </li>
          );
        })}
      </ul>
      {practise && (
        <div className="mt-2 rounded-2xl bg-field px-5 py-4 text-sm text-white">
          <p className="font-semibold">{t('Nên luyện tiếp')}</p>
          <p className="mt-1 leading-relaxed">{practise.replaceAll('`', '')}</p>
        </div>
      )}
    </section>
  );
}
