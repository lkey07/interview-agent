const number = (options: Intl.NumberFormatOptions) => new Intl.NumberFormat('vi-VN', options);
const whole = number({ maximumFractionDigits: 0 });
const seconds = number({ minimumFractionDigits: 1, maximumFractionDigits: 1 });
const percent = number({ style: 'percent', maximumFractionDigits: 1 });
const short = number({
  notation: 'compact',
  compactDisplay: 'long',
  maximumFractionDigits: 1,
});
const dateTime = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'short' });

export const formatInt = (value: number) => whole.format(value);

/** A big number that is read, not compared digit by digit: "1,2 triệu". */
export const formatShort = (value: number) => short.format(value);

export const formatShare = (part: number, all: number) => percent.format(all ? part / all : 0);

export function formatDuration(ms: number | null): string {
  if (ms === null) return '–';
  if (ms < 1000) return `${whole.format(ms)} ms`;
  if (ms < 60_000) return `${seconds.format(ms / 1000)} s`;
  const all = Math.round(ms / 1000);
  return `${Math.floor(all / 60)} phút ${all % 60} s`;
}

export const formatDateTime = (unixSeconds: number | null) =>
  unixSeconds === null ? '–' : dateTime.format(unixSeconds * 1000);
