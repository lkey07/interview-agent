import Link from 'next/link';
import { Camera as CameraIcon, CameraOff } from 'lucide-react';
import { useT } from '@/lib/i18n';
import { kindLabel, languageLabel } from '@/lib/interview-options';
import type { SpeechCapabilities } from '@/lib/speech';
import type { VoiceCall } from '@/lib/voice/call';
import type { CoreSessionView } from '@/types/interview';
import { AnswerModeChoice, type AnswerMode } from './AnswerMode';
import { CameraView } from './CameraView';
import { InterviewerFace } from './InterviewerFace';
import { MicMeter } from './MicMeter';
import type { Camera } from './useCamera';
import { useCallState } from './useCallState';
import { VoiceConsent } from './VoiceConsent';

/** Before the clock starts: what will happen, and whether the candidate talks or types. */
export function Lobby({
  view,
  focusTopics,
  mode,
  onModeChange,
  voiceAvailable,
  voiceAllowed,
  speech,
  call,
  camera,
  joining,
  onJoinCall,
  starting,
  busy,
  onStart,
}: {
  view: CoreSessionView;
  focusTopics: string[];
  mode: AnswerMode;
  onModeChange: (mode: AnswerMode) => void;
  voiceAvailable: boolean;
  voiceAllowed: boolean;
  speech: SpeechCapabilities;
  call: VoiceCall;
  camera: Camera;
  joining: boolean;
  onJoinCall: () => void;
  starting: boolean;
  busy: boolean;
  onStart: () => void;
}) {
  const t = useT();
  const { inCall, notice } = useCallState(call);
  const preview = view.scenario_preview;
  const sections = preview?.sections ?? [];
  const kind = view.kind ?? 'technical';
  const stories = kind === 'behavioral';
  // Talking is part of it, so there is no choice and no way in without a microphone.
  const live = kind === 'live_code';
  const needsMicrophone = (live || mode === 'voice') && !inCall;

  return (
    <section className="ui-card rise-in overflow-hidden lg:grid lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
      <div className="space-y-4 p-5 sm:p-6">
        <div className="flex items-center gap-4">
          <InterviewerFace call={call} phase="off" className="h-16 w-16 shrink-0 sm:h-20 sm:w-20" />
          <div>
            <h2 className="text-xl font-semibold">{t('Buổi phỏng vấn đã sẵn sàng')}</h2>
            <p className="mt-0.5 text-sm text-muted">
              {kind !== 'technical' && `${t(kindLabel(kind))} · `}
              {t(
                live ? '{0} phút · {1} bài · {2}' : '{0} phút · {1} câu hỏi chính · {2}',
                preview?.duration_min ?? 0,
                sections.reduce((sum, item) => sum + item.question_count, 0),
                t(languageLabel(view.language ?? preview?.language ?? 'vi')),
              )}
              {view.mode === 'practice' && ` · ${t('Luyện tập')}`}
            </p>
          </div>
        </div>

        {!live && (
          <AnswerModeChoice mode={mode} voiceAvailable={voiceAvailable} onChange={onModeChange} />
        )}
        {live && !voiceAvailable && (
          <p role="alert" className="text-sm leading-relaxed text-danger">
            {t(
              'Buổi live code chỉ làm được bằng giọng nói, mà trình duyệt này chưa dùng được micro. Hãy mở lại buổi này từ trang Lịch sử bằng Chrome hoặc Edge bản mới.',
            )}
          </p>
        )}

        {(live ? voiceAvailable : mode === 'voice') && (
          <div className="space-y-3 rounded-2xl border border-border-strong p-4">
            {inCall ? (
              <>
                <MicMeter call={call} />
                <p className="text-[13px] leading-relaxed text-muted">
                  {t('Nên đeo tai nghe hoặc ngồi nơi yên tĩnh để AI nghe rõ hơn.')}
                </p>
                {!live && (
                  <div className="flex flex-wrap items-center gap-3">
                    {camera.stream && (
                      <CameraView stream={camera.stream} className="h-20 w-[6.5rem] rounded-xl" />
                    )}
                    <button
                      type="button"
                      onClick={camera.toggle}
                      className="ui-btn ui-btn-secondary min-h-10 px-4 py-2"
                    >
                      {camera.stream ? (
                        <CameraOff className="h-4 w-4" aria-hidden="true" />
                      ) : (
                        <CameraIcon className="h-4 w-4" aria-hidden="true" />
                      )}
                      {camera.stream ? t('Tắt camera') : t('Bật camera')}
                    </button>
                    <p className="min-w-0 flex-1 basis-40 text-[13px] leading-relaxed text-muted">
                      {t('Không bắt buộc. Chỉ bạn thấy hình này; không ghi lại, không gửi đi.')}
                    </p>
                  </div>
                )}
              </>
            ) : (
              <VoiceConsent speech={speech} />
            )}
            {(notice || camera.problem) && (
              <p role="alert" className="text-sm text-warning">
                {t((notice ?? camera.problem)!)}
              </p>
            )}
          </div>
        )}

        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:items-center">
          <Link href="/interview/resume" className="ui-btn ui-btn-secondary">
            {t('Để sau')}
          </Link>
          {needsMicrophone ? (
            <button
              type="button"
              disabled={joining || (live && !voiceAvailable)}
              onClick={onJoinCall}
              className="ui-btn ui-btn-primary px-7"
            >
              {joining
                ? t('Đang mở micro…')
                : voiceAllowed
                  ? t('Bật micro')
                  : t('Đồng ý và bật micro')}
            </button>
          ) : (
            <button
              type="button"
              disabled={busy || !preview}
              onClick={onStart}
              className="ui-btn ui-btn-primary px-7"
            >
              {starting ? t('Đang bắt đầu…') : t('Bắt đầu phỏng vấn')}
            </button>
          )}
        </div>
      </div>

      <div className="space-y-3 border-t border-border-strong bg-surface-hover p-5 sm:p-6 lg:border-l lg:border-t-0">
        <h3 className="text-sm font-semibold">{t('Nội dung buổi này')}</h3>
        {sections.length ? (
          <ol className="space-y-2.5">
            {sections.map((section, index) => (
              <li key={`${section.topic}-${index}`} className="flex gap-3 text-sm">
                <span className="w-4 shrink-0 text-muted">{index + 1}</span>
                <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">
                  {section.topic}
                  {section.competency_id &&
                    view.warnings.includes(`QUESTION_BANK_MISSING:${section.competency_id}`) && (
                      <span className="mt-1 block text-[13px] text-warning">
                        {t('Câu hỏi phần này do AI tự soạn.')}
                      </span>
                    )}
                </span>
                {!live && (
                  <span className="shrink-0 text-muted">
                    {t('{0} câu', section.question_count)}
                  </span>
                )}
              </li>
            ))}
          </ol>
        ) : (
          <p className="text-sm text-warning">{t('Kịch bản chưa sẵn sàng.')}</p>
        )}
        {focusTopics.length > 0 && focusTopics.length < sections.length && (
          <p className="rounded-xl bg-primary-light px-3.5 py-2.5 text-[13px] leading-relaxed">
            {t('Hỏi nhiều hơn về phần bạn đang luyện:')}{' '}
            <span className="font-semibold">{focusTopics.join(', ')}</span>
          </p>
        )}
        {(preview?.code_repositories?.length ?? 0) > 0 && (
          <p className="text-[13px] leading-relaxed text-muted [overflow-wrap:anywhere]">
            {t('AI đã đọc mã nguồn và có thể hỏi về code trong:')}{' '}
            <span className="font-mono font-semibold text-foreground">
              {preview?.code_repositories?.join(', ')}
            </span>
          </p>
        )}
        <p className="text-[13px] leading-relaxed text-muted">
          {live
            ? t(
                'Đồng hồ chạy khi bạn bấm bắt đầu. Đề cố ý thiếu vài thông tin, bạn hãy hỏi lại. Nói cách giải trước khi viết code, vừa viết vừa nói, rồi tự kiểm tra. Bàn phím chỉ để gõ code.',
              )
            : stories
              ? t(
                  'Đồng hồ chạy khi bạn bấm bắt đầu. Mỗi câu hỏi về một chuyện có thật: bối cảnh, chính bạn đã làm gì và vì sao, kết quả và bài học. Thiếu bối cảnh, hành động hay kết quả thì AI sẽ hỏi thêm.',
                )
              : t(
                  'Đồng hồ chạy khi bạn bấm bắt đầu. AI có thể thêm, bỏ hoặc đổi thứ tự câu hỏi tùy theo câu trả lời của bạn.',
                )}
        </p>
      </div>
    </section>
  );
}
