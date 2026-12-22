'use client';

import { useT, type Translate } from '@/lib/i18n';
import { useEffect, useRef, useState, type DragEvent } from 'react';
import { BriefcaseBusiness, FileCheck2, FileText, UploadCloud, X } from 'lucide-react';
import { SegmentedControl } from '@/components/ui/SegmentedControl';

const MAX_BYTES = 5 * 1024 * 1024;

function fileProblem(file: File, t: Translate) {
  if (!/\.(pdf|docx|txt)$/i.test(file.name)) return t('Chỉ nhận tệp PDF, DOCX hoặc TXT.');
  if (!file.size) return t('Tệp đang trống.');
  if (file.size > MAX_BYTES) return t('Tệp vượt quá 5 MB.');
  return null;
}

function fileSize(bytes: number) {
  return bytes < 1024 * 1024
    ? `${Math.max(1, Math.round(bytes / 1024))} KB`
    : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function FileDrop({
  name,
  file,
  sent,
  disabled,
  onChange,
}: {
  name: string;
  file: File | null;
  sent: boolean;
  disabled: boolean;
  onChange: (file: File | null) => void;
}) {
  const t = useT();
  const [dragging, setDragging] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const refocus = useRef(false);

  // Ô vừa dùng bị thay bằng ô khác: đưa tiêu điểm sang đó, chỉ sau thao tác của người dùng.
  useEffect(() => {
    if (!refocus.current) return;
    refocus.current = false;
    root.current?.querySelector<HTMLElement>('[data-focus-target]')?.focus();
  }, [file]);

  const take = (next: File | undefined) => {
    if (!next || disabled) return;
    const found = fileProblem(next, t);
    setProblem(found);
    if (found) return;
    refocus.current = true;
    onChange(next);
  };

  const onDragOver = (event: DragEvent) => {
    event.preventDefault();
    if (!disabled) setDragging(true);
  };

  return (
    <div
      ref={root}
      onDragOver={onDragOver}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node)) setDragging(false);
      }}
      onDrop={(event) => {
        event.preventDefault();
        setDragging(false);
        take(event.dataTransfer.files[0]);
      }}
      className="flex flex-1 flex-col"
    >
      {file ? (
        <div
          data-focus-target=""
          tabIndex={-1}
          role="group"
          aria-label={t('Đã chọn tệp {0}: {1}', name, file.name)}
          className={`flex min-h-56 flex-1 flex-col items-center justify-center gap-2 rounded-3xl border-2 bg-success-bg p-5 text-center outline-none focus-visible:ring-2 focus-visible:ring-primary ${dragging ? 'border-primary' : 'border-success'}`}
        >
          <span className="pop-in flex h-14 w-14 items-center justify-center rounded-2xl bg-surface text-success shadow-soft">
            <FileCheck2 className="h-7 w-7" aria-hidden="true" />
          </span>
          <p className="max-w-full break-all text-sm font-semibold text-foreground">{file.name}</p>
          <p className="text-xs text-muted">
            {fileSize(file.size)} · {sent ? t('đã gửi') : t('chưa gửi đi')}
          </p>
          <button
            type="button"
            disabled={disabled}
            onClick={() => {
              setProblem(null);
              refocus.current = true;
              onChange(null);
            }}
            className="ui-btn ui-btn-secondary mt-2 min-h-9 gap-1.5 px-4 py-1.5 text-xs"
          >
            <X className="h-3.5 w-3.5" aria-hidden="true" /> {t('Bỏ tệp {0}', name)}
          </button>
        </div>
      ) : (
        <label
          className={`group flex min-h-56 flex-1 cursor-pointer flex-col items-center justify-center gap-2 rounded-3xl border-2 border-dashed p-5 text-center transition-[transform,background-color,border-color] duration-200 focus-within:ring-2 focus-within:ring-primary ${
            dragging
              ? 'border-primary bg-primary-light motion-safe:scale-[1.02]'
              : 'border-border-strong bg-surface hover:border-primary hover:bg-primary-light'
          } ${disabled ? 'pointer-events-none opacity-60' : ''}`}
        >
          <span className="flex h-14 w-14 items-center justify-center rounded-full bg-field text-white transition-transform duration-300 motion-safe:group-hover:-translate-y-1.5 motion-safe:group-hover:rotate-6">
            <UploadCloud
              className={`h-7 w-7 ${dragging ? 'animate-bounce' : ''}`}
              aria-hidden="true"
            />
          </span>
          <span className="mt-2 font-display text-lg font-bold text-foreground">
            {dragging ? t('Thả tệp vào đây') : t('Chọn tệp {0}', name)}
          </span>
          <span className="text-xs text-muted">
            {t('Kéo thả hoặc bấm để chọn')}
            <span className="block">{t('PDF, DOCX, TXT · tối đa 5 MB')}</span>
          </span>
          <input
            data-focus-target=""
            className="sr-only"
            type="file"
            accept=".pdf,.docx,.txt"
            disabled={disabled}
            onChange={(event) => {
              take(event.target.files?.[0]);
              event.target.value = '';
            }}
          />
        </label>
      )}
      {problem && (
        <p role="alert" className="mt-2 rounded-xl bg-danger-bg px-3 py-2 text-xs text-danger">
          {problem}
        </p>
      )}
    </div>
  );
}

export type DocumentDraft = {
  cv: File | null;
  jd: File | null;
  jdText: string;
  jdMethod: 'file' | 'text';
};

export const emptyDocumentDraft: DocumentDraft = {
  cv: null,
  jd: null,
  jdText: '',
  jdMethod: 'file',
};

export function hasBothDocuments(draft: DocumentDraft) {
  const hasJd = draft.jdMethod === 'file' ? Boolean(draft.jd) : Boolean(draft.jdText.trim());
  return Boolean(draft.cv) && hasJd;
}

type Props = {
  draft: DocumentDraft;
  onChange: (patch: Partial<DocumentDraft>) => void;
  /** Những tệp đã nằm trong một lần gửi lên backend. */
  sentFiles: ReadonlySet<File>;
  disabled: boolean;
};

export function CandidateDocumentUpload({ draft, onChange, sentFiles, disabled }: Props) {
  const t = useT();
  // Thả tệp lệch ra ngoài ô không được làm trình duyệt mở tệp và rời trang.
  useEffect(() => {
    const block = (event: globalThis.DragEvent) => {
      if (event.dataTransfer?.types.includes('Files')) event.preventDefault();
    };
    window.addEventListener('dragover', block);
    window.addEventListener('drop', block);
    return () => {
      window.removeEventListener('dragover', block);
      window.removeEventListener('drop', block);
    };
  }, []);

  return (
    <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
      <section aria-labelledby="cv-title" className="ui-card rise-in flex flex-col p-5 sm:p-6">
        <div className="flex items-center gap-3">
          <span className="ui-icon-tile">
            <FileText className="h-5 w-5" aria-hidden="true" />
          </span>
          <h2 id="cv-title" className="text-xl font-bold text-foreground">
            {t('CV của bạn')}
          </h2>
        </div>
        {/* Cùng chiều cao với hàng chọn cách thêm JD để hai ô thẳng nhau. */}
        <p className="my-4 flex min-h-12 items-center text-sm leading-relaxed text-muted">
          {t('Dùng để soạn câu hỏi và đối chiếu điều bạn kể khi phỏng vấn.')}
        </p>
        <FileDrop
          name="CV"
          file={draft.cv}
          sent={draft.cv !== null && sentFiles.has(draft.cv)}
          disabled={disabled}
          onChange={(cv) => onChange({ cv })}
        />
      </section>

      <section
        aria-labelledby="jd-title"
        className="ui-card rise-in flex flex-col p-5 sm:p-6"
        style={{ animationDelay: '90ms' }}
      >
        <div className="flex items-center gap-3">
          <span className="ui-icon-tile">
            <BriefcaseBusiness className="h-5 w-5" aria-hidden="true" />
          </span>
          <h2 id="jd-title" className="text-xl font-bold text-foreground">
            {t('Mô tả công việc (JD)')}
          </h2>
        </div>
        <div className="my-4 flex min-h-12 flex-col justify-center">
          <SegmentedControl
            label={t('Cách thêm JD')}
            options={[
              { value: 'file', label: t('Tải tệp') },
              { value: 'text', label: t('Nhập nội dung') },
            ]}
            value={draft.jdMethod}
            disabled={disabled}
            onChange={(method) => {
              if (draft.jdMethod !== method) onChange({ jdMethod: method as 'file' | 'text' });
            }}
          />
        </div>
        {draft.jdMethod === 'file' ? (
          <FileDrop
            name="JD"
            file={draft.jd}
            sent={draft.jd !== null && sentFiles.has(draft.jd)}
            disabled={disabled}
            onChange={(jd) => onChange({ jd })}
          />
        ) : (
          <textarea
            aria-label={t('Nội dung JD')}
            value={draft.jdText}
            disabled={disabled}
            onChange={(event) => onChange({ jdText: event.target.value })}
            placeholder={t('Dán mô tả công việc tại đây…')}
            className="ui-field min-h-56 flex-auto resize-y rounded-3xl disabled:opacity-60"
          />
        )}
      </section>
    </div>
  );
}
