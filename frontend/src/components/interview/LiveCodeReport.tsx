import { useT, type Message } from '@/lib/i18n';
import type { CoreReport, LiveReport, LiveStep, LiveTaskReport } from '@/types/interview';
import { badgeTone, Label, Quotes, WithCode } from './ReportParts';

const LIMITS: Record<string, Message> = {
  hints: 'Điểm mục này bị giới hạn vì bạn đã dùng gợi ý về cách giải.',
  not_asked: 'Điểm mục này bị giới hạn vì bạn chưa hỏi gì về những điều đề bài bỏ ngỏ.',
  tests: 'Điểm mục này bị giới hạn vì code qua chưa tới một nửa số test ẩn.',
  not_tested: 'Điểm mục này bị giới hạn vì bạn chưa chạy thử và chưa tự nêu trường hợp nào.',
  silent: 'Điểm mục này bị giới hạn vì bạn viết code mà không nói mình đang nghĩ gì.',
};

const STEP_TIMES: [LiveStep, Message][] = [
  ['clarify', 'Hiểu đề'],
  ['approach', 'Cách giải'],
  ['code', 'Viết code'],
  ['test', 'Kiểm thử'],
  ['follow_up', 'Hỏi thêm'],
];

function List({ items }: { items: string[] }) {
  return (
    <ul className="mt-1 list-disc space-y-0.5 pl-5 leading-relaxed">
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  );
}

function Task({ task }: { task: LiveTaskReport }) {
  const t = useT();
  const times = STEP_TIMES.flatMap(([step, label]) => {
    const minutes = Math.round((task.seconds[step] ?? 0) / 60);
    return minutes > 0 ? [`${t(label)} ${t('{0} phút', minutes)}`] : [];
  });
  return (
    <section className="ui-card min-w-0 space-y-4 p-5 text-sm sm:p-6">
      <div>
        <h3 className="text-xl font-bold">{task.title}</h3>
        <p className="mt-1 whitespace-pre-line leading-relaxed text-muted">
          <WithCode>{task.statement}</WithCode>
        </p>
      </div>
      <p className="font-semibold">
        {!task.code
          ? t('Bạn chưa viết code cho bài này.')
          : task.tests_passed === null
            ? t('Không chạy được test ẩn.')
            : t('Qua {0}/{1} test ẩn.', task.tests_passed, task.tests_total ?? 0)}
        {task.large_passed === false && (
          <span className="block font-normal text-warning">
            {t('Test với dữ liệu lớn chưa qua: cách làm còn chậm hoặc cho kết quả sai.')}
          </span>
        )}
      </p>
      {task.code && (
        <div>
          <Label>{t('Code của bạn')}</Label>
          <pre
            tabIndex={0}
            aria-label={t('Code của bạn')}
            className="mt-1.5 max-h-96 overflow-auto rounded-xl bg-secondary p-3 font-mono text-[13px] leading-relaxed"
          >
            {task.code
              .trimEnd()
              .split('\n')
              .map((line, index) => (
                <span key={index} className="block">
                  <span
                    aria-hidden="true"
                    className="mr-4 inline-block w-6 select-none text-right text-muted"
                  >
                    {index + 1}
                  </span>
                  {line || ' '}
                </span>
              ))}
          </pre>
        </div>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        {task.facts_asked.length > 0 && (
          <div className="min-w-0">
            <Label tone="text-success">{t('Thông tin bạn đã hỏi ra')}</Label>
            <List items={task.facts_asked} />
          </div>
        )}
        {task.facts_missed.length > 0 && (
          <div className="min-w-0">
            <Label tone="text-warning">{t('Nên hỏi trước khi viết')}</Label>
            <List items={task.facts_missed} />
          </div>
        )}
      </div>
      <div>
        <Label>{t('Cách giải tốt')}</Label>
        <p className="mt-1 leading-relaxed">
          <WithCode>{task.better}</WithCode>
        </p>
      </div>
      <p className="text-[13px] text-muted">
        {[...times, t('chạy thử {0} lần', task.runs), t('{0} gợi ý', task.hints)].join(' · ')}
      </p>
    </section>
  );
}

/** A live-coding interview: the four things it is graded on, then each problem with the code. */
export function LiveCodeReport({
  live,
  report,
  spokenTurnIds,
}: {
  live: LiveReport;
  report: CoreReport;
  spokenTurnIds: ReadonlySet<string>;
}) {
  const t = useT();
  return (
    <>
      {live.sides.length > 0 && (
        <section className="ui-card min-w-0 p-5 sm:p-6" aria-labelledby="report-sides">
          <h3 id="report-sides" className="text-xl font-bold">
            {t('Bốn mặt được chấm')}
          </h3>
          <ul className="mt-3 space-y-2">
            {live.sides.map((side) => {
              const graded = report.competencies.find(
                (item) => item.competency_id === side.competency_id,
              );
              return (
                <li
                  key={side.competency_id}
                  className="flex gap-3.5 rounded-2xl bg-inset p-4 text-sm"
                >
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
          {live.practise && (
            <div className="mt-2 rounded-2xl bg-field px-5 py-4 text-sm text-white">
              <p className="font-semibold">{t('Nên luyện tiếp')}</p>
              <p className="mt-1 leading-relaxed">{live.practise.replaceAll('`', '')}</p>
            </div>
          )}
        </section>
      )}
      {live.tasks.map((task) => (
        <Task key={task.problem_id} task={task} />
      ))}
    </>
  );
}
