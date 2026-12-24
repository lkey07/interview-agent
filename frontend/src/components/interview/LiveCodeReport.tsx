import { useT, type Message } from '@/lib/i18n';
import type { CoreReport, LiveReport, LiveStep, LiveTaskReport } from '@/types/interview';
import { GradedSides } from './GradedSides';
import { BulletList, Label, WithCode } from './ReportParts';

const STEP_TIMES: [LiveStep, Message][] = [
  ['clarify', 'Hiểu đề'],
  ['approach', 'Cách giải'],
  ['code', 'Viết code'],
  ['test', 'Kiểm thử'],
  ['follow_up', 'Hỏi thêm'],
];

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
            <BulletList items={task.facts_asked} />
          </div>
        )}
        {task.facts_missed.length > 0 && (
          <div className="min-w-0">
            <Label tone="text-warning">{t('Nên hỏi trước khi viết')}</Label>
            <BulletList items={task.facts_missed} />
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
        <GradedSides
          sides={live.sides}
          practise={live.practise}
          report={report}
          spokenTurnIds={spokenTurnIds}
        />
      )}
      {live.tasks.map((task) => (
        <Task key={task.problem_id} task={task} />
      ))}
    </>
  );
}
