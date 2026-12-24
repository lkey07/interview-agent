import type { ReactNode } from 'react';
import { interviewKinds } from '@/lib/interview-options';
import { Portrait } from './Room';

type Props = {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
};

/** The top of a page that belongs to no single room: across the window, with the three who wait. */
export function PageHeader({ title, description, actions }: Props) {
  return (
    <div className="overflow-hidden bg-band text-band-foreground">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-10 gap-y-4 px-4 py-6 sm:px-6 md:flex-nowrap md:py-0">
        <div className="min-w-0 flex-1 basis-full md:basis-auto md:py-7">
          <h1 className="text-balance text-3xl font-bold leading-tight sm:text-4xl">{title}</h1>
          {description && (
            <p className="mt-1.5 max-w-2xl text-pretty leading-relaxed">{description}</p>
          )}
        </div>
        {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
        <div aria-hidden="true" className="hidden shrink-0 items-end gap-2 self-end lg:flex">
          {interviewKinds.map(({ value }, index) => (
            <Portrait
              key={value}
              kind={value}
              className={`w-20 rounded-t-full object-top ${['h-[5.5rem]', 'h-28', 'h-20'][index]}`}
            />
          ))}
        </div>
      </div>
    </div>
  );
}
