'use client';

import { FormEvent, useId, useState } from 'react';
import { Check, Clock } from 'lucide-react';
import type { CoachExercise, CoachResponse } from '@/types/coach';

type Props = {
  exercise: CoachExercise;
  number: number;
  onChecked: (response: CoachResponse) => void;
};

const codeBlock =
  'mt-1 max-h-80 overflow-auto rounded-xl border border-border-strong bg-background p-3 font-mono text-xs leading-relaxed';

/** One exercise: the task, an answer box, and what the last check said. */
export function ExerciseCard({ exercise, number, onChecked }: Props) {
  const code = exercise.kind === 'code';
  const last = exercise.attempts.at(-1);
  const [answer, setAnswer] = useState(last?.answer ?? exercise.starter_code);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fieldId = useId();
  const open = !exercise.passed && exercise.attempts_left > 0;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const response = await fetch(`/api/v1/coach/exercises/${exercise.exercise_id}/attempts`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ answer }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.message || 'Chưa kiểm tra được bài làm.');
      onChecked(payload as CoachResponse);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Chưa kiểm tra được bài làm.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <li className="rounded-2xl border border-border-strong p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-sm font-semibold">
          Bài {number} · {code ? 'Viết mã' : 'Giải thích'}
        </h4>
        {exercise.passed ? (
          <span className="inline-flex items-center gap-1 text-xs font-semibold text-success">
            <Check className="h-4 w-4" aria-hidden="true" /> Đã đạt
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 text-xs text-muted">
            <Clock className="h-3.5 w-3.5" aria-hidden="true" /> khoảng {exercise.minutes} phút
          </span>
        )}
      </div>
      <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed [overflow-wrap:anywhere]">
        {exercise.task}
      </p>

      {code && (
        <details className="mt-2 text-[13px]">
          <summary className="cursor-pointer text-muted">Xem phần kiểm tra sẽ chạy</summary>
          <pre className={codeBlock}>{exercise.tests}</pre>
        </details>
      )}

      {open ? (
        <form onSubmit={submit} className="mt-3 space-y-2">
          <label htmlFor={fieldId} className="sr-only">
            Bài làm
          </label>
          <textarea
            id={fieldId}
            value={answer}
            onChange={(event) => setAnswer(event.target.value)}
            rows={code ? 10 : 5}
            maxLength={8000}
            spellCheck={!code}
            placeholder={code ? undefined : 'Viết bằng lời của bạn, vài câu là đủ.'}
            className={`ui-field ${code ? 'font-mono !text-[13px]' : ''}`}
          />
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="submit"
              disabled={busy || !answer.trim()}
              className="ui-btn ui-btn-primary"
            >
              {busy ? 'Đang kiểm tra…' : code ? 'Chạy và kiểm tra' : 'Kiểm tra'}
            </button>
            <span className="text-xs text-muted">Còn {exercise.attempts_left} lượt</span>
          </div>
        </form>
      ) : (
        last && (
          <details className="mt-3 text-[13px]">
            <summary className="cursor-pointer text-muted">Xem bài đã làm</summary>
            <pre className={`${codeBlock} ${code ? '' : 'whitespace-pre-wrap font-sans'}`}>
              {last.answer}
            </pre>
          </details>
        )
      )}

      <div aria-live="polite">
        {error && <p className="mt-2 text-[13px] text-danger">{error}</p>}
        {last && !last.passed && !busy && (
          <div className="mt-3 rounded-xl bg-warning-bg p-3 text-[13px] leading-relaxed">
            <p className="font-semibold text-warning">Chưa đạt</p>
            {code ? (
              <pre className="mt-1 overflow-auto whitespace-pre-wrap font-mono text-xs">
                {last.feedback || 'Phần kiểm tra không chạy tới cuối.'}
              </pre>
            ) : (
              <>
                <p className="mt-1">{last.feedback}</p>
                <ul className="mt-1.5 list-disc space-y-1 pl-5">
                  {last.missing.map((hint, index) => (
                    <li key={index}>{hint}</li>
                  ))}
                </ul>
              </>
            )}
          </div>
        )}
        {last?.passed && !code && (
          <p className="mt-3 text-[13px] leading-relaxed text-muted">{last.feedback}</p>
        )}
      </div>

      {exercise.solution && (
        <details className="mt-3 text-[13px]">
          <summary className="cursor-pointer text-muted">Xem lời giải mẫu</summary>
          <pre className={`${codeBlock} ${code ? '' : 'whitespace-pre-wrap font-sans'}`}>
            {exercise.solution}
          </pre>
        </details>
      )}
    </li>
  );
}
