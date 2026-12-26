'use client';

import { useT } from '@/lib/i18n';
import { FormEvent, useId, useState } from 'react';
import { Check, Clock } from 'lucide-react';
import { WithCode } from '@/components/interview/ReportParts';
import type { CoachExercise, CoachResponse } from '@/types/coach';

type Props = {
  exercise: CoachExercise;
  number: number;
  onChecked: (response: CoachResponse) => void;
};

const codeBlock =
  'mt-1 max-h-80 overflow-auto rounded-xl bg-secondary p-3 font-mono text-xs leading-relaxed';

/** One exercise: the task, an answer box, and what the last check said. */
export function ExerciseCard({ exercise, number, onChecked }: Props) {
  const t = useT();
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
      if (!response.ok) throw new Error(t.server(payload, 'Chưa kiểm tra được bài làm.'));
      onChecked(payload as CoachResponse);
    } catch (err) {
      setError(err instanceof Error ? err.message : t('Chưa kiểm tra được bài làm.'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <li className="rounded-2xl bg-inset p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-base font-bold">
          {t('Bài {0} · {1}', number, code ? t('Viết mã') : t('Giải thích'))}
        </h4>
        {exercise.passed ? (
          <span className="inline-flex items-center gap-1 text-xs font-semibold text-success">
            <Check className="h-4 w-4" aria-hidden="true" /> {t('Đã đạt')}
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 text-xs text-muted">
            <Clock className="h-3.5 w-3.5" aria-hidden="true" />{' '}
            {t('khoảng {0} phút', exercise.minutes)}
          </span>
        )}
      </div>
      <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed [overflow-wrap:anywhere]">
        <WithCode>{exercise.task}</WithCode>
      </p>

      {code && (
        <details className="mt-2 text-[13px]">
          <summary className="cursor-pointer text-muted">{t('Xem phần kiểm tra sẽ chạy')}</summary>
          <pre className={codeBlock}>{exercise.tests}</pre>
        </details>
      )}

      {open ? (
        <form onSubmit={submit} className="mt-3 space-y-2">
          <label htmlFor={fieldId} className="sr-only">
            {t('Bài làm')}
          </label>
          <textarea
            id={fieldId}
            value={answer}
            onChange={(event) => setAnswer(event.target.value)}
            rows={code ? 10 : 5}
            maxLength={8000}
            spellCheck={!code}
            placeholder={code ? undefined : t('Viết bằng lời của bạn, vài câu là đủ.')}
            className={`ui-field ${code ? 'font-mono !text-[13px]' : ''}`}
          />
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="submit"
              disabled={busy || !answer.trim()}
              className="ui-btn ui-btn-primary"
            >
              {busy ? t('Đang kiểm tra…') : code ? t('Chạy và kiểm tra') : t('Kiểm tra')}
            </button>
            <span className="text-xs text-muted">{t('Còn {0} lượt', exercise.attempts_left)}</span>
          </div>
        </form>
      ) : (
        last && (
          <details className="mt-3 text-[13px]">
            <summary className="cursor-pointer text-muted">{t('Xem bài đã làm')}</summary>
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
            <p className="font-semibold text-warning">{t('Chưa đạt')}</p>
            {code ? (
              <pre className="mt-1 overflow-auto whitespace-pre-wrap font-mono text-xs">
                {last.feedback || t('Phần kiểm tra không chạy tới cuối.')}
              </pre>
            ) : (
              <>
                <p className="mt-1">{last.feedback}</p>
                <ul className="mt-1.5 list-disc space-y-1 pl-5">
                  {last.missing.map((hint, index) => (
                    <li key={index}>
                      <WithCode>{hint}</WithCode>
                    </li>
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
          <summary className="cursor-pointer text-muted">{t('Xem lời giải mẫu')}</summary>
          <pre className={`${codeBlock} ${code ? '' : 'whitespace-pre-wrap font-sans'}`}>
            {exercise.solution}
          </pre>
        </details>
      )}
    </li>
  );
}
