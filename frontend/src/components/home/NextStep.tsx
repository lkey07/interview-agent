import Link from 'next/link';
import { ArrowRight, CheckCircle2, Circle } from 'lucide-react';
import { shortDate, UNFINISHED, type SessionSummary } from '@/lib/sessions';
import { scoreWords } from '@/lib/wording';
import type { CoachResponse } from '@/types/coach';

const formatScore = (value: number) =>
  value.toLocaleString('vi-VN', { minimumFractionDigits: 1, maximumFractionDigits: 1 });

function Step({
  title,
  text,
  href,
  action,
  children,
}: {
  title: string;
  text: string;
  href: string;
  action: string;
  children?: React.ReactNode;
}) {
  return (
    <section className="ui-card rise-in mt-6 space-y-4 p-5 sm:p-6" aria-labelledby="next-step">
      <div>
        <p className="ui-eyebrow">Việc nên làm tiếp</p>
        <h2 id="next-step" className="mt-2 text-xl font-bold leading-snug tracking-tight">
          {title}
        </h2>
        <p className="mt-1.5 text-sm leading-relaxed text-muted">{text}</p>
      </div>
      {children}
      <Link href={href} className="ui-btn ui-btn-primary w-full sm:w-auto">
        {action}
        <ArrowRight className="h-4 w-4" aria-hidden="true" />
      </Link>
    </section>
  );
}

/** The home page of someone who has practised before: the one thing to do next, and the last result. */
export function NextStep({
  sessions,
  coach,
}: {
  sessions: SessionSummary[];
  coach: CoachResponse | null;
}) {
  const open = sessions.find((item) => UNFINISHED.has(item.status));
  const last = sessions.find((item) => item.status === 'COMPLETED');
  const weak = coach?.plan?.focuses.filter((focus) => focus.status === 'active') ?? [];
  const exercises = weak.flatMap((focus) => focus.exercises);
  const done = exercises.filter((exercise) => exercise.passed).length;

  return (
    <div className="min-w-0">
      <h1 className="rise-in text-balance text-4xl font-extrabold leading-tight tracking-tight sm:text-5xl sm:leading-tight">
        Chào bạn trở lại
      </h1>

      {open ? (
        <Step
          title={`Buổi phỏng vấn ${open.role} đang dở`}
          text={`Bắt đầu ngày ${shortDate(open.created_at)} · ${open.duration_min} phút. Câu trả lời của bạn đã được lưu.`}
          href={`/interview/${open.session_id}`}
          action="Làm tiếp"
        />
      ) : weak.length > 0 && done < exercises.length ? (
        <Step
          title={`Luyện ${weak.length} điểm yếu từ buổi trước`}
          text={`Bạn đã xong ${done}/${exercises.length} bài luyện. Buổi phỏng vấn sau sẽ hỏi lại đúng những điểm này.`}
          href="/coach"
          action="Luyện tiếp"
        >
          <ul className="space-y-2 text-sm leading-relaxed">
            {weak.map((focus) => {
              const passed = focus.exercises.every((exercise) => exercise.passed);
              const Icon = passed ? CheckCircle2 : Circle;
              return (
                <li key={focus.focus_id} className="flex gap-2.5">
                  <Icon
                    className={`mt-0.5 h-4 w-4 shrink-0 ${passed ? 'text-success' : 'text-muted'}`}
                    aria-hidden="true"
                  />
                  <span className="min-w-0 [overflow-wrap:anywhere]">{focus.weak_point}</span>
                </li>
              );
            })}
          </ul>
        </Step>
      ) : weak.length > 0 ? (
        <section className="ui-card rise-in mt-6 p-5 sm:p-6">
          <p className="ui-eyebrow">Việc nên làm tiếp</p>
          <h2 className="mt-2 text-xl font-bold leading-snug tracking-tight">
            Phỏng vấn lại để xem điểm yếu đã hết chưa
          </h2>
          <p className="mt-1.5 text-sm leading-relaxed text-muted">
            Bạn đã làm xong mọi bài luyện. Buổi mới sẽ mở đầu bằng câu hỏi về đúng những điểm đó.
            Chọn phiên luyện ở khung bên cạnh để bắt đầu.
          </p>
        </section>
      ) : null}

      {last && (
        <Link
          href={`/interview/${last.session_id}`}
          className="rise-in mt-4 flex items-center justify-between gap-4 rounded-[1.75rem] border border-border-strong bg-surface px-5 py-4 transition-colors hover:bg-item-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary sm:px-6"
        >
          <span className="min-w-0">
            <span className="block text-xs text-muted">
              Buổi gần nhất · {shortDate(last.created_at)}
            </span>
            <span className="mt-0.5 block font-semibold">{last.role}</span>
            {last.average_score != null && (
              <span className="block text-sm text-muted">{scoreWords(last.average_score)}</span>
            )}
          </span>
          <span className="shrink-0 text-right">
            {last.average_score != null && (
              <span className="block font-display text-2xl font-bold tabular-nums">
                {formatScore(last.average_score)}
                <span className="text-sm text-muted">/5</span>
              </span>
            )}
            <span className="text-sm font-medium text-primary">Xem kết quả</span>
          </span>
        </Link>
      )}

      <p className="mt-4 flex flex-wrap gap-x-5 gap-y-1 px-1 text-sm">
        <Link
          href="/interview/resume"
          className="inline-flex min-h-9 items-center font-medium text-primary underline-offset-4 hover:underline"
        >
          Mọi buổi phỏng vấn
        </Link>
        <Link
          href="/memory"
          className="inline-flex min-h-9 items-center font-medium text-primary underline-offset-4 hover:underline"
        >
          Tiến bộ của bạn
        </Link>
      </p>
    </div>
  );
}
