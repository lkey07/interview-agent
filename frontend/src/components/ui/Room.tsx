import Link from 'next/link';
import type { ReactNode } from 'react';
import { STILLS } from '@/components/interview/room/stills';
import type { InterviewKind } from '@/lib/interview-options';
import { interviewerOf } from '@/lib/interviewers';

/** The face of the interviewer of this kind of interview, next to a text that names them. */
export function Portrait({ kind, className = '' }: { kind: InterviewKind; className?: string }) {
  return (
    <img
      src={STILLS[interviewerOf(kind).id].face}
      alt=""
      width={320}
      height={320}
      className={`shrink-0 object-cover ${className}`}
    />
  );
}

/** Their room: by day in the light theme and by night in the dark one. Fills its box. */
export function RoomPicture({ kind, className = '' }: { kind: InterviewKind; className?: string }) {
  const { day, night } = STILLS[interviewerOf(kind).id];
  const image = `absolute inset-0 h-full w-full object-cover object-[46%_40%]`;
  return (
    <span aria-hidden="true" className={`block overflow-hidden bg-field ${className}`}>
      <img key={day} src={day} alt="" className={`${image} dark:hidden`} loading="lazy" />
      <img key={night} src={night} alt="" className={`${image} hidden dark:block`} loading="lazy" />
    </span>
  );
}

/** A page about one interview: its room beside the content, or above it on a phone. */
export function BesideRoom({
  kind,
  note,
  children,
}: {
  kind: InterviewKind;
  /** On the picture: who waits, and for what. */
  note: ReactNode;
  children: ReactNode;
}) {
  return (
    <div
      data-kind={kind}
      className="bg-background text-foreground lg:grid lg:grid-cols-[minmax(0,5fr)_minmax(0,8fr)]"
    >
      <aside className="relative h-52 sm:h-64 lg:sticky lg:top-[3.75rem] lg:h-[calc(100dvh-3.75rem)]">
        <RoomPicture kind={kind} className="absolute inset-0" />
        <div className="absolute inset-x-3 bottom-3 rounded-2xl bg-surface px-4 py-3 text-sm sm:inset-x-6 sm:bottom-6 sm:px-5 sm:py-4">
          {note}
        </div>
      </aside>
      <main className="min-w-0 px-4 pb-16 pt-7 sm:px-8 sm:pt-10 lg:px-14">{children}</main>
    </div>
  );
}

/** Nothing here yet: someone waits in their room, and the way to them. */
export function NothingYet({
  title,
  text,
  href,
  action,
}: {
  title: string;
  text: string;
  href: string;
  action: string;
}) {
  return (
    <section
      data-kind="behavioral"
      className="overflow-hidden rounded-[2rem] border border-border bg-surface text-foreground md:grid md:grid-cols-2"
    >
      <RoomPicture kind="behavioral" className="relative h-56 md:h-auto md:min-h-80" />
      <div className="self-center p-6 sm:p-10">
        <h2 className="text-balance text-3xl font-bold">{title}</h2>
        <p className="mt-2 text-pretty leading-relaxed text-muted">{text}</p>
        <Link href={href} className="ui-btn ui-btn-primary mt-5 min-h-12 px-7 text-base font-bold">
          {action}
        </Link>
      </div>
    </section>
  );
}
