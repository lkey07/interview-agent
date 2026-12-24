import { Check } from 'lucide-react';
import { useT, type Message } from '@/lib/i18n';
import type { DesignStep, DesignView } from '@/types/interview';
import { DesignSketch } from '../DesignSketch';

const STEPS: [DesignStep, Message][] = [
  ['requirements', 'Hỏi rõ'],
  ['design', 'Tổng thể'],
  ['deep', 'Đi sâu'],
  ['change', 'Tình huống'],
];

/** What lies on the table in a system design interview: the problem, and the design so far. */
export function DesignBoard({ design }: { design: DesignView }) {
  const t = useT();
  const now = STEPS.findIndex(([step]) => step === design.step);
  return (
    <section
      aria-label={t('Đề bài và bản thiết kế')}
      tabIndex={0}
      className="room-glass relative space-y-4 rounded-3xl px-4 py-4 sm:px-6 lg:fixed lg:bottom-3 lg:right-6 lg:top-[4.75rem] lg:w-96 lg:overflow-y-auto lg:overscroll-contain xl:w-[28rem]"
    >
      <ol className="flex gap-1.5">
        {STEPS.map(([step, label], index) => (
          <li
            key={step}
            aria-current={index === now ? 'step' : undefined}
            className={`min-w-0 flex-1 border-t-[3px] pt-1.5 text-[12px] font-medium ${
              index <= now ? 'border-sun text-foreground' : 'border-white/15 text-muted'
            }`}
          >
            {t(label)}
          </li>
        ))}
      </ol>
      <div>
        <h2 className="font-display text-lg font-bold">{design.title}</h2>
        <p className="mt-1 text-sm leading-relaxed text-muted">{design.statement}</p>
      </div>
      {design.facts.length > 0 && (
        <ul aria-label={t('Thông tin đã biết')} className="space-y-1.5 text-sm leading-relaxed">
          {design.facts.map((fact) => (
            <li key={fact} className="flex gap-2">
              <Check className="mt-1 h-3.5 w-3.5 shrink-0 text-success" aria-hidden="true" />
              {fact}
            </li>
          ))}
        </ul>
      )}
      <div className="border-t border-white/10 pt-4">
        <h3 className="text-sm font-semibold">{t('Bản thiết kế của bạn')}</h3>
        {design.parts.length > 0 ? (
          <>
            <p className="mt-0.5 text-[13px] leading-relaxed text-muted">
              {t('AI vẽ theo lời bạn. Thấy sai thì cứ nói lại, sơ đồ sẽ đổi theo.')}
            </p>
            <div className="mt-4">
              <DesignSketch parts={design.parts} links={design.links} />
            </div>
          </>
        ) : (
          <p className="mt-0.5 text-[13px] leading-relaxed text-muted">
            {t('Khi bạn nói tới từng phần của hệ thống, AI sẽ vẽ chúng ở đây.')}
          </p>
        )}
      </div>
    </section>
  );
}
