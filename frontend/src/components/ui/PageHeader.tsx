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
      <div className="mx-auto flex max-w-6xl items-end justify-between gap-8 px-4 sm:px-6">
        <div className="min-w-0 py-9 sm:py-12">
          <h1 className="text-balance text-4xl font-bold leading-tight sm:text-5xl sm:leading-tight">
            {title}
          </h1>
          {description && (
            <p className="mt-3 max-w-xl text-pretty leading-relaxed sm:text-lg">{description}</p>
          )}
          {actions && <div className="mt-5 flex flex-wrap items-center gap-2">{actions}</div>}
        </div>
        <div aria-hidden="true" className="hidden shrink-0 items-end gap-3 md:flex">
          {interviewKinds.map(({ value }, index) => (
            <Portrait
              key={value}
              kind={value}
              className={`w-28 rounded-t-full object-top lg:w-36 ${['h-36 lg:h-44', 'h-44 lg:h-56', 'h-32 lg:h-40'][index]}`}
            />
          ))}
        </div>
      </div>
    </div>
  );
}
