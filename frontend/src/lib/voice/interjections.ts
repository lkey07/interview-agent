/** When the interviewer of a live-coding interview speaks without being asked, while code is being written. */

/** Neither typed nor talked for this long: probably stuck. */
const IDLE_MS = 90_000;
/** Typed without a word for this long. */
const SILENT_MS = 180_000;
/** Nobody is spoken to while their hands are on the keyboard. */
const HANDS_OFF_MS = 2000;
/** Then the end of the time does not wait for the hands any more. */
const OVERDUE_MS = 15_000;
const STILL_TYPING_MS = 30_000;

/** All times on the clock of performance.now(). */
export function interjection({
  now,
  typedAt,
  spokeAt,
  repliedAt,
  codeEnds,
}: {
  now: number;
  typedAt: number;
  spokeAt: number;
  /** The last time the interviewer said or did something. */
  repliedAt: number;
  /** When the code should be finished. */
  codeEnds: number;
}): 'time' | 'idle' | 'silent' | null {
  const untouched = now - typedAt;
  const quiet = now - Math.max(spokeAt, repliedAt);
  const handsOff = untouched > HANDS_OFF_MS;
  if (now >= codeEnds && (handsOff || now - codeEnds > OVERDUE_MS)) return 'time';
  if (Math.min(quiet, untouched) > IDLE_MS) return 'idle';
  if (quiet > SILENT_MS && handsOff && untouched < STILL_TYPING_MS) return 'silent';
  return null;
}

/** The lines of code somebody talks about: "dòng 12", "line 3". */
export const linesIn = (text: string): number[] =>
  [...text.matchAll(/(?:dòng|line)\s+(?:số\s+)?(\d+)/gi)].map((match) => Number(match[1]));
