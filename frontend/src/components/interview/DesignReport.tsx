import { Check, X } from 'lucide-react';
import { useT, type Message } from '@/lib/i18n';
import type { CoreReport, DesignReport as Design, DesignStep } from '@/types/interview';
import { DesignSketch } from './DesignSketch';
import { GradedSides } from './GradedSides';
import { BulletList, Label, Quotes } from './ReportParts';

const STEP_TIMES: [DesignStep, Message][] = [
  ['requirements', 'Hỏi rõ'],
  ['design', 'Tổng thể'],
  ['deep', 'Đi sâu'],
  ['change', 'Tình huống'],
];

/** A system design interview: the four things it is graded on, then the design and what it lacks. */
export function DesignReport({
  design,
  report,
  spokenTurnIds,
}: {
  design: Design;
  report: CoreReport;
  spokenTurnIds: ReadonlySet<string>;
}) {
  const t = useT();
  const times = STEP_TIMES.flatMap(([step, label]) => {
    const minutes = Math.round((design.seconds[step] ?? 0) / 60);
    return minutes > 0 ? [`${t(label)} ${t('{0} phút', minutes)}`] : [];
  });
  return (
    <>
      {design.sides.length > 0 && (
        <GradedSides
          sides={design.sides}
          practise={design.practise}
          report={report}
          spokenTurnIds={spokenTurnIds}
        />
      )}
      {design.mistakes.length > 0 && (
        <section className="ui-card min-w-0 p-5 sm:p-6" aria-labelledby="report-mistakes">
          <h3 id="report-mistakes" className="text-xl font-bold">
            {t('Chỗ nói sai')}
          </h3>
          <ul className="mt-3 space-y-2">
            {design.mistakes.map((item, index) => (
              <li key={index} className="rounded-2xl bg-inset p-4 text-sm">
                <Quotes items={[item]} spokenTurnIds={spokenTurnIds} />
                <p className="mt-2 leading-relaxed">{item.correction}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
      <section className="ui-card min-w-0 space-y-4 p-5 text-sm sm:p-6">
        <div>
          <h3 className="text-xl font-bold">{design.title}</h3>
          <p className="mt-1 leading-relaxed text-muted">{design.statement}</p>
        </div>
        {design.parts.length > 0 && (
          <div>
            <Label>{t('Bản thiết kế của bạn')}</Label>
            <div className="mt-3 rounded-2xl border border-border p-4">
              <DesignSketch parts={design.parts} links={design.links} />
            </div>
          </div>
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          {design.facts_asked.length > 0 && (
            <div className="min-w-0">
              <Label tone="text-success">{t('Thông tin bạn đã hỏi ra')}</Label>
              <BulletList items={design.facts_asked} />
            </div>
          )}
          {design.facts_missed.length > 0 && (
            <div className="min-w-0">
              <Label tone="text-warning">{t('Nên hỏi trước khi thiết kế')}</Label>
              <BulletList items={design.facts_missed} />
            </div>
          )}
          {design.open_needs.length > 0 && (
            <div className="min-w-0">
              <Label tone="text-warning">{t('Thiết kế còn bỏ ngỏ')}</Label>
              <BulletList items={design.open_needs} />
            </div>
          )}
        </div>
        <div>
          <Label>{t('Một cách thiết kế hợp lý')}</Label>
          <p className="mt-1 leading-relaxed">{design.good}</p>
        </div>
        {times.length > 0 && <p className="text-[13px] text-muted">{times.join(' · ')}</p>}
      </section>
      {design.topics.length > 0 && (
        <section className="ui-card min-w-0 p-5 sm:p-6" aria-labelledby="report-deep">
          <h3 id="report-deep" className="text-xl font-bold">
            {t('Các phần đã đi sâu')}
          </h3>
          <ul className="mt-3 space-y-2">
            {design.topics.map((topic) => (
              <li key={topic.question} className="rounded-2xl bg-inset p-4 text-sm">
                <h4 className="font-semibold leading-relaxed">{topic.question}</h4>
                <ul className="mt-2 space-y-1.5">
                  {[
                    ...topic.said.map((text) => ({ text, said: true })),
                    ...topic.missing.map((text) => ({ text, said: false })),
                  ].map(({ text, said }) => {
                    const Icon = said ? Check : X;
                    return (
                      <li key={text} className="flex gap-2 leading-relaxed">
                        <Icon
                          className={`mt-1 h-3.5 w-3.5 shrink-0 ${said ? 'text-success' : 'text-warning'}`}
                          aria-hidden="true"
                        />
                        <span>
                          <span className="sr-only">
                            {said ? t('Bạn đã nói:') : t('Còn thiếu:')}{' '}
                          </span>
                          {text}
                        </span>
                      </li>
                    );
                  })}
                </ul>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
