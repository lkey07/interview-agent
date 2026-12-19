const intFormatter = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 0 });
const decimalFormatter = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 1 });
const percentFormatter = new Intl.NumberFormat('vi-VN', {
  style: 'percent',
  maximumFractionDigits: 1,
});
const dateTimeFormatter = new Intl.DateTimeFormat('vi-VN', {
  dateStyle: 'short',
  timeStyle: 'short',
});
const timeFormatter = new Intl.DateTimeFormat('vi-VN', { timeStyle: 'medium' });

export function formatInt(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return intFormatter.format(value);
}

export function formatDecimal(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return decimalFormatter.format(value);
}

export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return percentFormatter.format(value);
}

export function calcCacheHitRate(
  cached: number | null | undefined,
  input: number | null | undefined,
  explicit?: number | null,
): number | null {
  if (explicit !== null && explicit !== undefined && !Number.isNaN(explicit)) return explicit;
  if (!input || input <= 0 || !cached || cached <= 0) return null;
  return Math.min(1, Math.max(0, cached / input));
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || Number.isNaN(ms)) return '—';
  if (ms < 1000) return `${intFormatter.format(Math.round(ms))} ms`;
  return `${decimalFormatter.format(ms / 1000)} s`;
}

export function formatDateTime(unixSeconds: number | null | undefined): string {
  if (unixSeconds === null || unixSeconds === undefined) return '—';
  return dateTimeFormatter.format(unixSeconds * 1000);
}

export function formatTime(value: number | string | null | undefined): string {
  if (value === null || value === undefined) return '—';
  const date = typeof value === 'number' ? new Date(value * 1000) : new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return timeFormatter.format(date);
}

export function formatAge(seconds: number): string {
  const minutes = Math.max(0, Math.floor(seconds / 60));
  if (minutes < 1) return '< 1 phút';
  if (minutes < 60) return `${minutes} phút`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} giờ${minutes % 60 ? ` ${minutes % 60} phút` : ''}`;
  return `${Math.floor(hours / 24)} ngày${hours % 24 ? ` ${hours % 24} giờ` : ''}`;
}

export function shortId(id: string | null | undefined, length = 8): string {
  if (!id) return '—';
  return id.length <= length ? id : `${id.slice(0, length)}…`;
}

export function displayOwner(email: string | null | undefined, ownerId: string): string {
  return email?.trim() ? email.trim() : `ID ${shortId(ownerId, 10)}`;
}
