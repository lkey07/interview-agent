'use client';

import { FormEvent, useState } from 'react';
import { Pencil, Trash2 } from 'lucide-react';
import { useT } from '@/lib/i18n';
import { shortDate } from '@/lib/sessions';
import type { MemoryResponse, ToldNote } from '@/types/interview';

const MAX_CHARS = 300;

/** What the AI noted from the answers. The candidate changes or removes each note. */
export function ToldNotes({
  notes,
  onSaved,
}: {
  notes: ToldNote[];
  onSaved: (memory: MemoryResponse) => void;
}) {
  const t = useT();
  const [editing, setEditing] = useState<{ id: string; text: string } | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (notes.length === 0) return null;

  const save = async (kept: ToldNote[]) => {
    setBusy(true);
    setError(null);
    try {
      const response = await fetch('/api/v1/interviews/memory', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ told: kept.map(({ note_id, text }) => ({ note_id, text })) }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(t.server(payload, 'Không lưu được thay đổi.'));
      onSaved(payload as MemoryResponse);
      setEditing(null);
      setRemoving(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : t('Không lưu được thay đổi.'));
    } finally {
      setBusy(false);
    }
  };

  const saveWording = (event: FormEvent) => {
    event.preventDefault();
    if (editing)
      void save(
        notes.map((note) =>
          note.note_id === editing.id ? { ...note, text: editing.text.trim() } : note,
        ),
      );
  };

  return (
    <section className="ui-card p-5 sm:p-6">
      <h2 className="text-xl font-bold">{t('Điều bạn đã kể')}</h2>
      <p className="mt-0.5 text-sm text-muted">
        {t('AI ghi lại sau mỗi buổi để lần sau hỏi tiếp. Sửa hoặc xoá câu nào bạn không muốn giữ.')}
      </p>
      {error && (
        <p role="alert" className="mt-3 text-sm font-medium text-danger">
          {error}
        </p>
      )}
      <ul className="mt-3">
        {notes.map((note) => (
          <li
            key={note.note_id}
            className="border-t border-border-strong py-3 first:border-t-0 last:pb-0"
          >
            {editing?.id === note.note_id ? (
              <form onSubmit={saveWording} className="space-y-2.5">
                <textarea
                  autoFocus
                  required
                  rows={2}
                  maxLength={MAX_CHARS}
                  aria-label={t('Sửa câu này')}
                  value={editing.text}
                  onChange={(event) => setEditing({ id: note.note_id, text: event.target.value })}
                  className="ui-field rounded-xl px-3 py-2.5 leading-relaxed"
                />
                <div className="flex flex-wrap justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setEditing(null)}
                    className="ui-btn ui-btn-secondary min-h-10"
                  >
                    {t('Huỷ')}
                  </button>
                  <button
                    type="submit"
                    disabled={busy || !editing.text.trim()}
                    className="ui-btn ui-btn-primary min-h-10"
                  >
                    {busy ? t('Đang lưu…') : t('Lưu')}
                  </button>
                </div>
              </form>
            ) : (
              <div className="flex items-start gap-3">
                <div className="min-w-0 flex-1">
                  <p className="break-words leading-relaxed">{note.text}</p>
                  <p className="text-sm text-muted">{shortDate(note.date, t.locale)}</p>
                </div>
                {removing === note.note_id ? (
                  <div className="flex shrink-0 flex-wrap justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => setRemoving(null)}
                      className="ui-btn ui-btn-secondary min-h-10"
                    >
                      {t('Giữ lại')}
                    </button>
                    <button
                      type="button"
                      autoFocus
                      disabled={busy}
                      onClick={() =>
                        void save(notes.filter((other) => other.note_id !== note.note_id))
                      }
                      className="ui-btn ui-btn-danger min-h-10"
                    >
                      {t('Xoá')}
                    </button>
                  </div>
                ) : (
                  <div className="flex shrink-0">
                    <button
                      type="button"
                      aria-label={t('Sửa: {0}', note.text)}
                      onClick={() => {
                        setRemoving(null);
                        setEditing({ id: note.note_id, text: note.text });
                      }}
                      className="grid h-10 w-10 place-items-center rounded-full text-muted hover:bg-item-hover hover:text-foreground"
                    >
                      <Pencil className="h-4 w-4" aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      aria-label={t('Xoá: {0}', note.text)}
                      onClick={() => {
                        setEditing(null);
                        setRemoving(note.note_id);
                      }}
                      className="grid h-10 w-10 place-items-center rounded-full text-muted hover:bg-item-hover hover:text-danger"
                    >
                      <Trash2 className="h-4 w-4" aria-hidden="true" />
                    </button>
                  </div>
                )}
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
