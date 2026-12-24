import type { Message, Translate } from '@/lib/i18n';
import { getT } from '@/lib/i18n/server';
import { cookies } from 'next/headers';
import { FileText, ListChecks, MessageSquareText, Target, type LucideIcon } from 'lucide-react';
import { NextStep } from '@/components/home/NextStep';
import { StartForm, type StartChoice } from '@/components/home/StartForm';
import { RoomPicture } from '@/components/ui/Room';
import { SiteHeader } from '@/components/SiteHeader';
import { backendUrl } from '@/lib/core-api';
import {
  defaultInterviewLanguage,
  defaultInterviewRole,
  durations,
  interviewKind,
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

/** A question and an answer in front of a room; labelled as an example, not real data. */
function ConversationPreview({ t }: { t: Translate }) {
  return (
    <figure
      aria-label={t('Ví dụ minh hoạ một lượt hỏi đáp')}
      className="relative flex min-h-[26rem] flex-col justify-end overflow-hidden rounded-[2rem] p-4 sm:p-6"
    >
      <RoomPicture kind="behavioral" className="absolute inset-0" />
      <figcaption className="absolute left-4 top-4 rounded-full bg-surface px-3.5 py-1.5 text-xs font-semibold sm:left-6 sm:top-6">
        {t('Ví dụ minh hoạ')}
      </figcaption>
      <div className="relative space-y-2.5 text-[15px]">
        <p className="w-fit max-w-[85%] rounded-3xl rounded-bl-md bg-surface px-5 py-3.5 text-foreground shadow-soft">
          {t('Kể về một lần bạn và đồng đội không đồng ý với nhau.')}
        </p>
        <p className="ml-auto w-fit max-w-[85%] rounded-3xl rounded-br-md bg-sun px-5 py-3.5 text-sun-foreground shadow-soft">
          {t('Em rủ bạn ấy thử cả hai cách rồi so kết quả.')}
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
    kind: interviewKind(query.kind ?? before?.kind),
  };

  return (
    <div className="app-backdrop min-h-screen text-foreground">
      <SiteHeader active="home" />

      <main>
        <StartForm
          initial={initial}
          title={
            sessions.length > 0
              ? t('Chào bạn trở lại')
              : t('Phỏng vấn thử trước ngày phỏng vấn thật')
          }
          text={
            sessions.length > 0
              ? t('Hôm nay bạn muốn gặp ai?')
              : t(
                  'Ba người phỏng vấn AI hỏi theo CV của bạn và chỉ ra chỗ sai. Bạn muốn gặp ai trước?',
                )
          }
        />

        <div className="mx-auto max-w-6xl px-4 pb-16 pt-10 sm:px-6 sm:pt-14 md:pb-24">
          {sessions.length > 0 ? (
            <NextStep sessions={sessions} coach={coach} readiness={progress?.readiness ?? []} />
          ) : (
            <section aria-labelledby="how-it-works">
              <h2 id="how-it-works" className="text-3xl font-bold sm:text-4xl">
                {t('Cách hoạt động')}
              </h2>
              <div className="mt-7 grid gap-8 lg:grid-cols-2 lg:gap-12">
                <ol className="grid content-between gap-6">
                  {steps.map(({ icon: Icon, title, text }, index) => (
                    <li key={title} className="flex gap-4">
                      <span className="ui-icon-tile">
                        <Icon className="h-5 w-5" aria-hidden="true" />
                      </span>
                      <div className="min-w-0">
                        <h3 className="text-lg font-bold">
                          {index + 1}. {t(title)}
                        </h3>
                        <p className="mt-1 text-pretty leading-relaxed text-muted">{t(text)}</p>
                      </div>
                    </li>
                  ))}
                </ol>
                <ConversationPreview t={t} />
              </div>
            </section>
          )}
        </div>
      </main>
      <footer className="bg-[#221a33] px-4 py-6 text-center text-sm text-white">
        {t('Interview Agent · Luyện phỏng vấn theo CV và công việc bạn nhắm tới')}
      </footer>
    </div>
  );
}
