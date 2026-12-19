'use client';

import { FormEvent, useEffect, useMemo, useRef, useState } from 'react';
import {
  Bell,
  Calendar,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Download,
  ExternalLink,
  Plus,
  Repeat,
  X,
} from 'lucide-react';
import type { PracticeRecurrence, PracticeScheduleResult } from '@/types/interview';

type Props = {
  targetRole: string;
  weakCompetencies: string[];
  improvementPlan: string;
  sessionId?: string;
  defaultCollapsed?: boolean;
};

function getDefaultStartLocal(): string {
  const tomorrow = new Date(Date.now() + 24 * 60 * 60 * 1000);
  tomorrow.setHours(19, 0, 0, 0);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${tomorrow.getFullYear()}-${pad(tomorrow.getMonth() + 1)}-${pad(tomorrow.getDate())}T${pad(tomorrow.getHours())}:${pad(tomorrow.getMinutes())}`;
}

function toOffsetIsoString(localValue: string): string {
  const parsed = new Date(localValue);
  if (Number.isNaN(parsed.getTime())) return localValue;
  const offsetMin = -parsed.getTimezoneOffset();
  const sign = offsetMin >= 0 ? '+' : '-';
  const absMin = Math.abs(offsetMin);
  const hh = String(Math.floor(absMin / 60)).padStart(2, '0');
  const mm = String(absMin % 60).padStart(2, '0');
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${parsed.getFullYear()}-${pad(parsed.getMonth() + 1)}-${pad(parsed.getDate())}T${pad(parsed.getHours())}:${pad(parsed.getMinutes())}:00${sign}${hh}:${mm}`;
}

function buildDefaultTitle(role: string): string {
  const cleaned = role.trim();
  return cleaned ? `Luyện phỏng vấn: ${cleaned}` : 'Luyện tập phỏng vấn';
}

function formatPreviewTime(localValue: string): string {
  const parsed = new Date(localValue);
  if (Number.isNaN(parsed.getTime())) return localValue;
  return parsed.toLocaleString('vi-VN');
}

export function PracticeSchedulerCard({
  targetRole,
  weakCompetencies,
  improvementPlan,
  sessionId,
  defaultCollapsed = false,
}: Props) {
  const [expanded, setExpanded] = useState(!defaultCollapsed);
  const [title, setTitle] = useState(() => buildDefaultTitle(targetRole));
  const [startAt, setStartAt] = useState(getDefaultStartLocal);
  const [durationMin, setDurationMin] = useState(30);
  const [recurrence, setRecurrence] = useState<PracticeRecurrence>('none');
  const [occurrences, setOccurrences] = useState(4);
  const [reminderMinutes, setReminderMinutes] = useState<0 | 15 | 30 | 60>(15);
  const [focusList, setFocusList] = useState<string[]>(weakCompetencies);
  const [newFocus, setNewFocus] = useState('');
  const [notes, setNotes] = useState(improvementPlan);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<PracticeScheduleResult | null>(null);

  const dirtyRef = useRef({ title: false, focus: false, notes: false });

  useEffect(() => {
    if (!dirtyRef.current.title) {
      setTitle(buildDefaultTitle(targetRole));
    }
  }, [targetRole]);

  useEffect(() => {
    if (!dirtyRef.current.focus) {
      setFocusList(weakCompetencies);
    }
  }, [weakCompetencies]);

  useEffect(() => {
    if (!dirtyRef.current.notes) {
      setNotes(improvementPlan);
    }
  }, [improvementPlan]);

  const timezone = useMemo(() => {
    try {
      return Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Ho_Chi_Minh';
    } catch {
      return 'Asia/Ho_Chi_Minh';
    }
  }, []);

  const clearResult = () => {
    if (result !== null) setResult(null);
  };

  const addFocus = () => {
    const trimmed = newFocus.trim();
    if (!trimmed || focusList.includes(trimmed)) {
      setNewFocus('');
      return;
    }
    dirtyRef.current.focus = true;
    setFocusList((prev) => [...prev, trimmed]);
    setNewFocus('');
    clearResult();
  };

  const removeFocus = (cid: string) => {
    dirtyRef.current.focus = true;
    setFocusList((prev) => prev.filter((item) => item !== cid));
    clearResult();
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const response = await fetch('/api/v1/interviews/memory/schedule-practice', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: title.trim() || null,
          start_at: toOffsetIsoString(startAt),
          duration_min: durationMin,
          timezone,
          recurrence,
          occurrences: recurrence === 'none' ? 1 : occurrences,
          reminder_minutes: reminderMinutes,
          focus_competencies: focusList,
          notes: notes.trim(),
          session_id: sessionId ?? null,
          approved: true,
        }),
      });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(payload.message || payload.code || 'Không thể tạo lịch nhắc luyện tập.');
      }
      setResult(payload as PracticeScheduleResult);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không thể tạo lịch nhắc luyện tập.');
    } finally {
      setBusy(false);
    }
  };

  const handleDownloadIcs = () => {
    if (!result) return;
    const blob = new Blob([result.ics_content], { type: 'text/calendar;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = result.filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  const recurrenceSummary =
    recurrence === 'none'
      ? '1 buổi duy nhất'
      : recurrence === 'daily'
        ? `Lặp hàng ngày · ${occurrences} buổi`
        : `Lặp hàng tuần · ${occurrences} buổi`;

  return (
    <section aria-label="Đặt lịch nhắc luyện tập" className="ui-card min-w-0 p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 flex-[1_1_16rem] items-start gap-2">
          <Calendar className="mt-0.5 h-4 w-4 shrink-0 text-muted" aria-hidden="true" />
          <div className="min-w-0">
            <h2 className="text-base font-semibold leading-snug text-foreground [overflow-wrap:anywhere]">
              Đặt lịch nhắc luyện tập
            </h2>
            <p className="mt-0.5 text-[13px] text-muted">
              Tự động gợi ý từ năng lực yếu và kế hoạch cải thiện; không chứa điểm số hay PII.
            </p>
          </div>
        </div>
        {defaultCollapsed && (
          <button
            type="button"
            onClick={() => setExpanded((prev) => !prev)}
            aria-expanded={expanded}
            className="ui-btn ui-btn-secondary"
          >
            {expanded ? (
              <>
                Thu gọn <ChevronUp className="h-4 w-4" aria-hidden="true" />
              </>
            ) : (
              <>
                Đặt lịch nhắc luyện tập <ChevronDown className="h-4 w-4" aria-hidden="true" />
              </>
            )}
          </button>
        )}
      </div>

      {expanded && (
        <form
          onSubmit={handleSubmit}
          className="rise-in mt-4 space-y-4 border-t border-border-strong pt-4"
        >
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <label className="flex min-w-0 flex-col justify-end text-[13px] font-medium text-foreground sm:col-span-2 lg:col-span-1">
              Tiêu đề lịch nhắc
              <input
                type="text"
                value={title}
                onChange={(e) => {
                  dirtyRef.current.title = true;
                  setTitle(e.target.value);
                  clearResult();
                }}
                placeholder="Luyện tập phỏng vấn"
                className="ui-field mt-1.5 min-w-0 rounded-xl px-3 py-2.5 font-normal"
              />
            </label>

            <label className="flex min-w-0 flex-col justify-end text-[13px] font-medium text-foreground">
              Thời gian bắt đầu ({timezone})
              <input
                type="datetime-local"
                required
                value={startAt}
                onChange={(e) => {
                  setStartAt(e.target.value);
                  clearResult();
                }}
                className="ui-field mt-1.5 min-w-0 rounded-xl px-3 py-2.5 font-normal"
              />
            </label>

            <label className="flex min-w-0 flex-col justify-end text-[13px] font-medium text-foreground">
              <span className="inline-flex items-center gap-1.5">
                <Clock className="h-3.5 w-3.5 text-muted" aria-hidden="true" /> Thời lượng
              </span>
              <select
                value={durationMin}
                onChange={(e) => {
                  setDurationMin(Number(e.target.value));
                  clearResult();
                }}
                className="ui-field mt-1.5 min-w-0 rounded-xl px-3 py-2.5 font-normal"
              >
                {[15, 30, 45, 60, 90, 120].map((min) => (
                  <option key={min} value={min}>
                    {min} phút
                  </option>
                ))}
              </select>
            </label>

            <label className="flex min-w-0 flex-col justify-end text-[13px] font-medium text-foreground">
              <span className="inline-flex items-center gap-1.5">
                <Repeat className="h-3.5 w-3.5 text-muted" aria-hidden="true" /> Chu kỳ lặp
              </span>
              <select
                value={recurrence}
                onChange={(e) => {
                  setRecurrence(e.target.value as PracticeRecurrence);
                  clearResult();
                }}
                className="ui-field mt-1.5 min-w-0 rounded-xl px-3 py-2.5 font-normal"
              >
                <option value="none">Không lặp (1 buổi)</option>
                <option value="daily">Hàng ngày</option>
                <option value="weekly">Hàng tuần</option>
              </select>
            </label>

            {recurrence !== 'none' && (
              <label className="pop-in flex min-w-0 flex-col justify-end text-[13px] font-medium text-foreground">
                Số buổi lặp (2–12)
                <input
                  type="number"
                  min={2}
                  max={12}
                  value={occurrences}
                  onChange={(e) => {
                    const next = Math.min(12, Math.max(2, Number(e.target.value) || 2));
                    setOccurrences(next);
                    clearResult();
                  }}
                  className="ui-field mt-1.5 min-w-0 rounded-xl px-3 py-2.5 font-normal"
                />
              </label>
            )}

            <label className="flex min-w-0 flex-col justify-end text-[13px] font-medium text-foreground">
              <span className="inline-flex items-center gap-1.5">
                <Bell className="h-3.5 w-3.5 text-muted" aria-hidden="true" /> Nhắc trước (.ics)
              </span>
              <select
                value={reminderMinutes}
                onChange={(e) => {
                  setReminderMinutes(Number(e.target.value) as 0 | 15 | 30 | 60);
                  clearResult();
                }}
                className="ui-field mt-1.5 min-w-0 rounded-xl px-3 py-2.5 font-normal"
              >
                <option value={0}>Không nhắc trước</option>
                <option value={15}>15 phút trước</option>
                <option value={30}>30 phút trước</option>
                <option value={60}>60 phút trước</option>
              </select>
            </label>
          </div>

          <div>
            <span className="block text-[13px] font-medium text-foreground">
              Năng lực ưu tiên ôn tập
            </span>
            <div className="mt-2 flex flex-wrap gap-2">
              {focusList.length === 0 ? (
                <span className="text-[13px] italic text-muted">Chưa chọn năng lực cụ thể.</span>
              ) : (
                focusList.map((cid) => (
                  <span
                    key={cid}
                    className="pop-in inline-flex max-w-full items-center gap-1 rounded-lg border border-warning bg-warning-bg py-0.5 pl-2.5 pr-1 font-mono text-xs font-medium text-warning"
                  >
                    <span className="min-w-0 break-all">{cid}</span>
                    <button
                      type="button"
                      onClick={() => removeFocus(cid)}
                      aria-label={`Bỏ năng lực ${cid}`}
                      className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full transition hover:rotate-90 hover:bg-surface focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary"
                    >
                      <X className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </span>
                ))
              )}
            </div>
            <div className="mt-2 flex flex-col gap-2 sm:flex-row">
              <input
                type="text"
                value={newFocus}
                onChange={(e) => setNewFocus(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    addFocus();
                  }
                }}
                placeholder="Thêm mã năng lực (vd: BEJ-DATA)"
                className="ui-field min-w-0 rounded-xl px-3 py-2.5 sm:flex-1"
              />
              <button
                type="button"
                onClick={addFocus}
                className="ui-btn ui-btn-secondary min-h-10 shrink-0 gap-1.5 px-4 py-2"
              >
                <Plus className="h-4 w-4" aria-hidden="true" /> Thêm
              </button>
            </div>
          </div>

          <label className="block text-[13px] font-medium text-foreground">
            Nội dung ôn tập
            <textarea
              rows={3}
              value={notes}
              onChange={(e) => {
                dirtyRef.current.notes = true;
                setNotes(e.target.value);
                clearResult();
              }}
              placeholder="Ghi chú nội dung cần ôn tập (không nhập email, SĐT hay kết quả tuyển dụng)…"
              className="ui-field mt-1.5 rounded-xl px-3 py-2.5 font-normal leading-relaxed"
            />
          </label>

          <div className="rounded-xl border border-border-strong p-3.5 text-[13px] [overflow-wrap:anywhere]">
            <p className="font-semibold text-foreground">
              Xem trước nội dung lịch nhắc — duyệt trước khi tạo
            </p>
            <dl className="mt-2 space-y-1 leading-relaxed text-muted">
              <div>
                <span className="font-medium text-foreground">Sự kiện:</span>{' '}
                {title.trim() || buildDefaultTitle(targetRole)}
              </div>
              <div>
                <span className="font-medium text-foreground">Thời gian:</span>{' '}
                {formatPreviewTime(startAt)} · {durationMin} phút · {recurrenceSummary}
              </div>
              {focusList.length > 0 && (
                <div>
                  <span className="font-medium text-foreground">Trọng tâm:</span>{' '}
                  <span className="font-mono">{focusList.join(', ')}</span>
                </div>
              )}
              {notes.trim() && (
                <div className="whitespace-pre-wrap">
                  <span className="font-medium text-foreground">Ghi chú:</span> {notes.trim()}
                </div>
              )}
            </dl>
          </div>

          {error && (
            <p
              role="alert"
              className="rise-in rounded-xl border border-danger bg-danger-bg px-3.5 py-2.5 text-[13px] font-medium text-danger"
            >
              {error}
            </p>
          )}

          <div className="flex flex-wrap items-center justify-end gap-3">
            <button
              type="submit"
              disabled={busy || !startAt}
              className="ui-btn ui-btn-secondary w-full sm:w-auto"
            >
              <Calendar
                className={`h-4 w-4 shrink-0 ${busy ? 'animate-pulse' : ''}`}
                aria-hidden="true"
              />
              {busy ? 'Đang tạo lịch…' : 'Xác nhận nội dung & Tạo lịch nhắc'}
            </button>
          </div>

          {result && (
            <div className="rise-in space-y-3 rounded-xl border border-success bg-success-bg p-3.5 text-[13px]">
              <div className="flex items-start gap-2 text-success">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <div>
                  <p className="font-semibold">Đã tạo lịch nhắc luyện tập hợp lệ</p>
                  {result.sanitized_pii_types.length > 0 && (
                    <p className="mt-0.5 text-foreground">
                      Hệ thống đã tự động che thông tin nhạy cảm trước khi xuất lịch (
                      {result.sanitized_pii_types.join(', ')}).
                    </p>
                  )}
                </div>
              </div>

              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={handleDownloadIcs}
                  className="ui-btn ui-btn-secondary max-w-full [overflow-wrap:anywhere]"
                >
                  <Download className="h-4 w-4 shrink-0" aria-hidden="true" />
                  Tải file {result.filename}
                </button>
                <a
                  href={result.google_calendar_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="ui-btn ui-btn-secondary max-w-full text-primary"
                >
                  Thêm vào Google Calendar
                  <ExternalLink className="h-4 w-4 shrink-0" aria-hidden="true" />
                </a>
                <a
                  href={result.outlook_calendar_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="ui-btn ui-btn-secondary max-w-full text-primary"
                >
                  Thêm vào Outlook Web
                  <ExternalLink className="h-4 w-4 shrink-0" aria-hidden="true" />
                </a>
              </div>

              {result.recurrence !== 'none' && !result.outlook_supports_recurrence && (
                <p className="text-xs leading-relaxed text-foreground">
                  Lưu ý: Liên kết Outlook Web chỉ tạo sẵn buổi đầu tiên; hãy tải file{' '}
                  <span className="font-mono">.ics</span> nếu muốn nhập trọn chuỗi{' '}
                  {result.occurrences} buổi lặp vào Outlook.
                </p>
              )}
            </div>
          )}
        </form>
      )}
    </section>
  );
}
