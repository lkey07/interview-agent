import type { Message, Translate } from '@/lib/i18n';
import { getT } from '@/lib/i18n/server';
import { cookies } from 'next/headers';
import {
  Check,
  FileText,
  ListChecks,
  MessageSquareText,
  Sparkles,
  Target,
  type LucideIcon,
} from 'lucide-react';
import { NextStep } from '@/components/home/NextStep';
import { StartForm, type StartChoice } from '@/components/home/StartForm';
import { SiteHeader } from '@/components/SiteHeader';
import { backendUrl } from '@/lib/core-api';
import {
  defaultInterviewLanguage,
  defaultInterviewRole,
  durations,
  interviewLanguages,
  interviewLevels,
  interviewRoles,
} from '@/lib/interview-options';
import type { SessionSummary } from '@/lib/sessions';
import type { CoachResponse } from '@/types/coach';
import type { ProgressDashboard } from '@/types/interview';

export const dynamic = 'force-dynamic';

const steps: { icon: LucideIcon; title: Message; text: Message }[] = [
  {
    icon: FileText,
    title: 'Tải CV và mô tả công việc',
    text: 'AI soạn câu hỏi theo đúng công việc bạn nhắm tới.',
  },
  {
    icon: ListChecks,
    title: 'Xem trước các chủ đề',
    text: 'Biết sẽ được hỏi về gì, bao nhiêu câu, rồi mới bắt đầu.',
  },
  {
    icon: MessageSquareText,
    title: 'Trả lời từng câu',
    text: 'Gõ hoặc nói. AI hỏi tiếp dựa trên câu trả lời của bạn.',
  },
  {
    icon: Target,
    title: 'Luyện đúng điểm yếu',
    text: 'Xem điểm, câu trả lời mẫu và bài luyện. Buổi sau AI hỏi lại để kiểm tra.',
  },
];

const highlights: Message[] = [
  'Câu hỏi theo CV của bạn',
  'Nhận xét có trích dẫn câu trả lời',
  'Bài luyện cho từng điểm yếu',
];

/** Khung hội thoại trang trí, ghi rõ là ví dụ để không bị hiểu là dữ liệu thật. */
function ConversationPreview({ t }: { t: Translate }) {
  return (
    <figure
      aria-label={t('Ví dụ minh hoạ một lượt hỏi đáp')}
      className="rise-in ui-card relative mt-8 max-w-xl p-4 sm:p-5"
      style={{ animationDelay: '240ms' }}
    >
      <figcaption className="mb-3 flex items-center justify-between text-xs font-semibold text-muted">
        <span className="flex items-center gap-2">
          <span className="relative flex h-2.5 w-2.5">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-pop opacity-60" />
            <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-pop" />
          </span>
          {t('Phòng phỏng vấn')}
        </span>
        <span className="ui-chip">{t('Ví dụ minh hoạ')}</span>
      </figcaption>
      <div className="space-y-3 text-sm">
        <p
          className="rise-in w-fit max-w-[85%] rounded-3xl rounded-tl-md bg-secondary px-4 py-3 text-foreground"
          style={{ animationDelay: '500ms' }}
        >
          {t('Một API đột nhiên chậm hẳn. Bạn kiểm tra gì đầu tiên?')}
        </p>
        <p
          className="rise-in ml-auto w-fit max-w-[85%] rounded-3xl rounded-tr-md bg-primary-light px-4 py-3 text-foreground"
          style={{ animationDelay: '1100ms' }}
        >
          {t('Em xem độ trễ theo từng chặng để biết nghẽn ở đâu.')}
        </p>
        <p
          aria-hidden="true"
          className="rise-in flex w-fit items-center gap-1.5 rounded-3xl rounded-tl-md bg-secondary px-4 py-3.5"
          style={{ animationDelay: '1700ms' }}
        >
          {[0, 150, 300].map((delay) => (
            <span
              key={delay}
              className="typing-dot h-1.5 w-1.5 rounded-full bg-primary"
              style={{ animationDelay: `${delay}ms` }}
            />
          ))}
        </p>
      </div>
    </figure>
  );
}

/** Reads an API of the signed-in user; null for a visitor, an expired login or a backend that is down. */
async function read<T>(path: string, token: string | undefined): Promise<T | null> {
  if (!token) return null;
  try {
    const response = await fetch(`${backendUrl}${path}`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: 'no-store',
    });
    return response.ok ? ((await response.json()) as T) : null;
  } catch {
    return null;
  }
}

export default async function HomePage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const t = await getT();
  const token = (await cookies()).get('ia_access_token')?.value;
  const [list, coach, progress] = await Promise.all([
    read<{ sessions: SessionSummary[] }>('/api/v1/sessions', token),
    read<CoachResponse>('/api/v1/coach', token),
    read<ProgressDashboard>('/api/v1/memory/progress', token),
  ]);
  const sessions = list?.sessions ?? [];

  // "Đổi lựa chọn" từ bước tải tài liệu quay về đây kèm lựa chọn đang dùng; không thì lấy theo buổi trước.
  const query = await searchParams;
  const before = query.role ? undefined : sessions[0];
  const duration = Number(query.duration ?? before?.duration_min);
  const initial: StartChoice = {
    role:
      interviewRoles.find((item) => item === (query.role ?? before?.role)) ?? defaultInterviewRole,
    level:
      interviewLevels.find((item) => item.value === (query.level ?? before?.level))?.value ??
      'junior',
    duration: durations.includes(duration) ? duration : 30,
    language:
      interviewLanguages.find((item) => item.value === (query.language ?? before?.language))
        ?.value ?? defaultInterviewLanguage,
    mode: (query.mode ?? before?.mode) === 'practice' ? 'practice' : 'exam',
    kind: (query.kind ?? before?.kind) === 'behavioral' ? 'behavioral' : 'technical',
  };

  return (
    <div className="app-backdrop min-h-screen text-foreground">
      <SiteHeader active="home" />

      <main className="mx-auto max-w-6xl px-4 pb-16 pt-8 sm:px-6 sm:pt-12 md:pb-24">
        <section
          className="grid items-start gap-8 lg:grid-cols-[1.1fr_.9fr] lg:gap-14"
          aria-label={t('Bắt đầu luyện phỏng vấn')}
        >
          {sessions.length > 0 ? (
            <NextStep sessions={sessions} coach={coach} readiness={progress?.readiness ?? []} />
          ) : (
            <div className="min-w-0">
              <span className="rise-in ui-chip text-primary">
                <Sparkles className="h-4 w-4" aria-hidden="true" /> {t('Luyện tập cùng AI')}
              </span>
              <h1
                className="rise-in mt-5 text-balance text-5xl font-extrabold leading-[1.14] tracking-tight text-foreground sm:text-7xl sm:leading-[1.12]"
                style={{ animationDelay: '60ms' }}
              >
                {t('Tự tin')} <span className="whitespace-nowrap">{t('phỏng vấn')}</span>{' '}
                <span className="ui-mark whitespace-nowrap">{t('kỹ thuật')}</span>
              </h1>
              <p
                className="rise-in mt-5 max-w-xl text-pretty text-lg leading-relaxed text-muted sm:text-xl"
                style={{ animationDelay: '120ms' }}
              >
                {t(
                  'Phỏng vấn thử với AI theo CV của bạn, biết mình sai ở đâu và luyện tới khi hết sai.',
                )}
              </p>
              <ul
                className="rise-in mt-5 flex flex-wrap gap-x-6 gap-y-2 text-sm font-semibold text-foreground"
                style={{ animationDelay: '180ms' }}
              >
                {highlights.map((item) => (
                  <li key={item} className="inline-flex items-center gap-2">
                    <span className="flex h-5 w-5 items-center justify-center rounded-full bg-primary-light text-primary">
                      <Check className="h-3.5 w-3.5" aria-hidden="true" />
                    </span>
                    {t(item)}
                  </li>
                ))}
              </ul>
              {/* Trên điện thoại, khung chọn phiên quan trọng hơn ví dụ. */}
              <div className="hidden lg:block">
                <ConversationPreview t={t} />
              </div>
            </div>
          )}

          <div
            className="rise-in relative z-10 lg:sticky lg:top-28"
            style={{ animationDelay: '140ms' }}
          >
            <StartForm initial={initial} />
          </div>
        </section>

        {sessions.length === 0 && (
          <section className="mt-14 sm:mt-20" aria-labelledby="how-it-works">
            <h2 id="how-it-works" className="text-3xl font-bold tracking-tight sm:text-4xl">
              {t('Cách hoạt động')}
            </h2>
            <ol className="mt-6 grid gap-3 sm:grid-cols-2 sm:gap-4 lg:grid-cols-4">
              {steps.map(({ icon: Icon, title, text }, index) => (
                <li key={title} className="ui-card flex gap-4 p-5 lg:block lg:p-6">
                  <span className="ui-icon-tile">
                    <Icon className="h-5 w-5" aria-hidden="true" />
                  </span>
                  <div className="min-w-0 lg:mt-4">
                    <h3 className="text-balance text-base font-bold text-foreground">
                      {index + 1}. {t(title)}
                    </h3>
                    <p className="mt-1 text-pretty text-sm leading-relaxed text-muted">{t(text)}</p>
                  </div>
                </li>
              ))}
            </ol>
          </section>
        )}
      </main>
      <footer className="border-t border-border-strong bg-surface px-4 py-8 text-center text-sm text-muted">
        {t('Interview Agent · Luyện phỏng vấn kỹ thuật theo CV của bạn')}
      </footer>
    </div>
  );
}
