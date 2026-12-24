'use client';

import { useT } from '@/lib/i18n';
import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { ArrowRight, Files, Loader2, RefreshCw } from 'lucide-react';
import { SiteHeader } from '@/components/SiteHeader';
import { BesideRoom } from '@/components/ui/Room';
import { interviewerOf } from '@/lib/interviewers';
import { AiInterviewNotice, DeclinedNotice } from '@/components/candidate/AiInterviewNotice';
import {
  CandidateDocumentUpload,
  emptyDocumentDraft,
  hasBothDocuments,
  type DocumentDraft,
} from '@/components/candidate/CandidateDocumentUpload';
import { FlowSteps } from '@/components/candidate/FlowSteps';
import {
  defaultInterviewLanguage,
  defaultInterviewRole,
  interviewKind,
  interviewLanguages,
  interviewLevels,
  interviewRoles,
  kindLabel,
  languageLabel,
  type InterviewKind,
  type InterviewLanguage,
} from '@/lib/interview-options';
import { shortDate, startHref, type SessionSummary } from '@/lib/sessions';
import { BROWSER_SPEECH, parseSpeechCapabilities, type SpeechCapabilities } from '@/lib/speech';

type Sources = { cv_id: string; jd_id: string };

/** Backend từ chối vì chưa đăng nhập hoặc token hết hạn. */
class LoginRequired extends Error {}

type CapabilitiesCheck =
  | { status: 'checking' }
  | { status: 'error' }
  | {
      status: 'checked';
      intake: boolean;
      prepare: boolean;
      speech: SpeechCapabilities;
    };

export default function CandidateConsentPage() {
  const t = useT();
  // Chỉ giữ trong bộ nhớ: tải lại trang, vào bằng liên kết hay mở phiên mới đều thấy lại thông báo.
  const [view, setView] = useState<'notice' | 'upload' | 'declined'>('notice');
  const [draft, setDraft] = useState<DocumentDraft>(emptyDocumentDraft);
  const [sources, setSources] = useState<Sources | null>(null);
  const [alreadySent, setAlreadySent] = useState(false);
  const [previous, setPrevious] = useState<SessionSummary | null>(null);
  const [capabilities, setCapabilities] = useState<CapabilitiesCheck>({ status: 'checking' });
  const [checkAttempt, setCheckAttempt] = useState(0);
  const [config, setConfig] = useState<{
    role: string;
    level: string;
    duration: number;
    language: InterviewLanguage;
    mode: 'exam' | 'practice';
    kind: InterviewKind;
  }>({
    role: defaultInterviewRole,
    level: 'junior',
    duration: 45,
    language: defaultInterviewLanguage,
    mode: 'exam',
    kind: 'technical',
  });
  const [stage, setStage] = useState<'consent' | 'upload' | 'session' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [needsLogin, setNeedsLogin] = useState(false);
  const createKey = useRef<string | null>(null);
  const [sentFiles, setSentFiles] = useState<ReadonlySet<File>>(new Set());
  const inFlight = useRef<AbortController | null>(null);
  const uploadHeading = useRef<HTMLHeadingElement>(null);
  const busy = stage !== null;

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 8000);
    let disposed = false;

    async function checkCapabilities() {
      try {
        const response = await fetch('/api/v1/interviews/capabilities', {
          cache: 'no-store',
          signal: controller.signal,
        });
        if (!response.ok) throw new Error('Capabilities request failed');
        const data = await response.json();
        if (typeof data?.intake !== 'boolean' || typeof data?.prepare !== 'boolean') {
          throw new Error('Invalid capabilities response');
        }
        if (!disposed)
          setCapabilities({
            status: 'checked',
            intake: data.intake,
            prepare: data.prepare,
            speech: parseSpeechCapabilities(data),
          });
      } catch {
        if (!disposed) setCapabilities({ status: 'error' });
      } finally {
        window.clearTimeout(timeout);
      }
    }

    void checkCapabilities();
    return () => {
      disposed = true;
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [checkAttempt]);

  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    const duration = Number(query.get('duration'));
    const selectedRole = interviewRoles.find((role) => role === query.get('role'));
    const selectedLevel = interviewLevels.find((level) => level.value === query.get('level'));
    const selectedLanguage = interviewLanguages.find(
      (item) => item.value === query.get('language'),
    );
    setConfig({
      role: selectedRole || defaultInterviewRole,
      level: selectedLevel?.value || 'junior',
      duration: [30, 45, 60].includes(duration) ? duration : 45,
      language: selectedLanguage?.value || defaultInterviewLanguage,
      mode: query.get('mode') === 'practice' ? 'practice' : 'exam',
      kind: interviewKind(query.get('kind')),
    });
  }, []);

  // Rời trang giữa chừng thì bỏ luôn chuỗi gửi tài liệu, tạo phiên và chuyển trang.
  useEffect(() => () => inFlight.current?.abort(), []);

  const reset = () => {
    inFlight.current?.abort();
    inFlight.current = null;
    setSentFiles(new Set());
    setDraft(emptyDocumentDraft);
    setSources(null);
    setStage(null);
    setError(null);
    createKey.current = null;
  };

  // Bấm "Quay lại" có thể khôi phục nguyên trang từ bộ nhớ đệm; phiên mới phải hỏi lại từ đầu.
  useEffect(() => {
    const onPageShow = (event: PageTransitionEvent) => {
      if (!event.persisted) return;
      reset();
      setAlreadySent(false);
      setView('notice');
    };
    window.addEventListener('pageshow', onPageShow);
    return () => window.removeEventListener('pageshow', onPageShow);
  }, []);

  useEffect(() => {
    if (view !== 'upload') return;
    window.scrollTo({ top: 0, behavior: 'instant' });
    uploadHeading.current?.focus({ preventScroll: true });
  }, [view]);

  // proxy.ts chỉ xem có cookie hay không; cookie cũ hoặc hết hạn phải hỏi backend mới biết.
  // Chỉ hỏi khi backend đã trả lời, để lúc backend tắt không đẩy nhầm sang trang đăng nhập.
  const backendUp = capabilities.status === 'checked';
  useEffect(() => {
    if (!backendUp) return;
    let disposed = false;
    void fetch('/api/v1/auth/me', { cache: 'no-store' })
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => {
        if (disposed || data?.authenticated !== false) return;
        const here = `${window.location.pathname}${window.location.search}`;
        window.location.replace(`/login?next=${encodeURIComponent(here)}`);
      })
      .catch(() => undefined);
    return () => {
      disposed = true;
    };
  }, [backendUp]);

  // Practising again should not mean looking for the same two files again.
  useEffect(() => {
    if (!backendUp) return;
    let disposed = false;
    void fetch('/api/v1/interviews/sessions', { cache: 'no-store' })
      .then((response) => (response.ok ? response.json() : null))
      .then((data: { sessions?: SessionSummary[] } | null) => {
        if (disposed) return;
        // Coming from the readiness map: the documents of that job description.
        const jd = new URLSearchParams(window.location.search).get('jd');
        const usable = (data?.sessions ?? []).filter((item) => item.cv_id && item.jd_id);
        setPrevious(usable.find((item) => item.jd_id === jd) ?? usable[0] ?? null);
      })
      .catch(() => undefined);
    return () => {
      disposed = true;
    };
  }, [backendUp]);

  const checking = capabilities.status === 'checking';
  const intakeAvailable = capabilities.status === 'checked' && capabilities.intake;
  const prepareAvailable = capabilities.status === 'checked' && capabilities.prepare;
  const canContinue = intakeAvailable && prepareAvailable;
  let statusMessage = '';
  if (checking) {
    statusMessage = t('Đang kiểm tra hệ thống…');
  } else if (capabilities.status === 'error') {
    statusMessage = t('Không thể kiểm tra trạng thái hệ thống. Vui lòng thử lại.');
  } else if (!intakeAvailable && !prepareAvailable) {
    statusMessage = t('Hệ thống tạm thời chưa thể nhận hồ sơ và chuẩn bị phỏng vấn.');
  } else if (!intakeAvailable) {
    statusMessage = t('Tính năng tải tài liệu tạm thời chưa sẵn sàng.');
  } else if (!prepareAvailable) {
    statusMessage = t('Hệ thống tạm thời chưa thể chuẩn bị kịch bản phỏng vấn.');
  }

  const hasDraft = Boolean(draft.cv || draft.jd || draft.jdText.trim());
  const homeHref = startHref(config).replace('/candidate/consent', '/');

  const sessionLabel = [
    config.role,
    ...(config.kind === 'technical' ? [] : [t(kindLabel(config.kind))]),
    interviewLevels.find((level) => level.value === config.level)?.label,
    t('{0} phút', config.duration),
    t(languageLabel(config.language)),
    ...(config.mode === 'practice' ? [t('Luyện tập')] : []),
  ].join(' · ');

  const changeDraft = (patch: Partial<DocumentDraft>) => {
    createKey.current = null;
    setSources(null);
    setError(null);
    setDraft((current) => ({ ...current, ...patch }));
  };

  const decline = () => {
    reset();
    setView('declined');
  };

  const uploadDocuments = async (signal: AbortSignal) => {
    const form = new FormData();
    form.append('cv', draft.cv as File);
    if (draft.jdMethod === 'file') form.append('jd', draft.jd as File);
    else form.append('jd_text', draft.jdText.trim());

    setAlreadySent(true);
    const files = [draft.cv, draft.jdMethod === 'file' ? draft.jd : null];
    setSentFiles((current) => new Set([...current, ...files.filter((file) => file !== null)]));
    const response = await fetch('/api/v1/interviews/intake', {
      method: 'POST',
      body: form,
      signal,
    });
    const data = await response.json().catch(() => ({}));
    if (response.status === 401) throw new LoginRequired();
    if (!response.ok) throw new Error(t.server(data, 'Không thể gửi tài liệu.'));
    if (typeof data.cv_id !== 'string' || typeof data.jd_id !== 'string')
      throw new Error(t('Không thể xác nhận tài liệu đã tải lên. Vui lòng thử lại.'));
    const next = { cv_id: data.cv_id, jd_id: data.jd_id };
    setSources(next);
    return next;
  };

  // Chỉ gọi được từ bước tải tài liệu, tức là sau khi đã bấm đồng ý.
  const start = async (reused?: Sources) => {
    if (inFlight.current || !canContinue) return;
    if (!reused && !hasBothDocuments(draft)) {
      setError(t('Thêm CV và JD để cá nhân hóa phiên luyện.'));
      return;
    }

    setError(null);
    setNeedsLogin(false);
    const controller = new AbortController();
    const { signal } = controller;
    inFlight.current = controller;
    try {
      setStage('consent');
      const consent = await fetch('/api/v1/interviews/consent', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ accepted: true, consent_speech_to_text: false }),
        signal,
      });
      if (signal.aborted) return;
      if (consent.status === 401) throw new LoginRequired();
      if (!consent.ok) {
        const detail = await consent.json().catch(() => null);
        throw new Error(t.server(detail, 'Không thể ghi nhận đồng ý.'));
      }

      let documents = reused ?? sources;
      if (!documents) {
        setStage('upload');
        documents = await uploadDocuments(signal);
      }
      if (signal.aborted) return;

      setStage('session');
      const session = await fetch('/api/v1/interviews/session/init', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Idempotency-Key': (createKey.current ||= crypto.randomUUID()),
        },
        body: JSON.stringify({
          role: config.role,
          level: config.level,
          duration_minutes: config.duration,
          language: config.language,
          mode: config.mode,
          kind: config.kind,
          cv_id: documents.cv_id,
          jd_id: documents.jd_id,
        }),
        signal,
      });
      if (session.status === 401) throw new LoginRequired();
      const data = await session.json();
      if (signal.aborted) return;
      if (!session.ok || typeof data.session_id !== 'string')
        throw new Error(t.server(data, 'Không thể tạo phiên.'));

      sessionStorage.setItem('consent_verified', 'true');
      sessionStorage.setItem('interview_duration', String(config.duration));
      window.location.href = `/interview/${data.session_id}`;
    } catch (cause) {
      if (signal.aborted) return;
      inFlight.current = null;
      if (cause instanceof LoginRequired) setNeedsLogin(true);
      else setError(cause instanceof Error ? cause.message : t('Có lỗi xảy ra.'));
      setStage(null);
    }
  };

  const stages = ['consent', 'upload', 'session'] as const;

  const buttonLabel = {
    consent: t('Đang ghi nhận đồng ý…'),
    upload: t('Đang đọc tài liệu…'),
    session: t('Đang tạo phiên…'),
  };

  return (
    <div className="app-backdrop min-h-screen text-foreground">
      <SiteHeader />

      <BesideRoom
        kind={config.kind}
        note={
          <>
            <p>
              <span className="font-display text-base font-bold">
                {interviewerOf(config.kind).name}
              </span>
              <span className="text-muted"> · {t('người phỏng vấn AI')}</span>
            </p>
            <p className="mt-0.5 [overflow-wrap:anywhere]">{sessionLabel}</p>
          </>
        }
      >
        <div className="mx-auto max-w-3xl space-y-6">
          {view !== 'declined' && (
            <div className="space-y-4">
              <FlowSteps current={view === 'notice' ? 0 : 1} />
              <div
                className={
                  statusMessage
                    ? `flex flex-wrap items-center justify-between gap-3 rounded-2xl border px-4 py-3 text-sm ${
                        checking
                          ? 'border-transparent bg-inset text-muted'
                          : 'border-transparent bg-warning-bg text-warning'
                      }`
                    : 'sr-only'
                }
              >
                <div role="status" className="flex items-center gap-2">
                  {checking && (
                    <Loader2
                      className="size-4 shrink-0 motion-safe:animate-spin"
                      aria-hidden="true"
                    />
                  )}
                  <span>{statusMessage || t('Hệ thống đã sẵn sàng.')}</span>
                </div>
                {statusMessage && !checking && (
                  <button
                    type="button"
                    onClick={() => {
                      setCapabilities({ status: 'checking' });
                      setCheckAttempt((attempt) => attempt + 1);
                    }}
                    className="ui-btn ui-btn-secondary min-h-10 px-4 py-2"
                  >
                    <RefreshCw className="size-4" aria-hidden="true" />
                    {t('Thử lại')}
                  </button>
                )}
              </div>
            </div>
          )}

          {view === 'notice' && (
            <AiInterviewNotice
              speech={capabilities.status === 'checked' ? capabilities.speech : BROWSER_SPEECH}
              alreadySent={alreadySent}
              agreeDisabled={capabilities.status === 'checking'}
              onAgree={() => setView('upload')}
              onDecline={decline}
            />
          )}

          {view === 'declined' && (
            <DeclinedNotice alreadySent={alreadySent} onReview={() => setView('notice')} />
          )}

          {view === 'upload' && (
            <div className="rise-in space-y-6">
              <div>
                <h1
                  ref={uploadHeading}
                  tabIndex={-1}
                  className="text-balance text-3xl font-bold leading-tight text-foreground outline-none sm:text-4xl sm:leading-tight"
                >
                  {t('Tải CV và mô tả công việc')}
                </h1>
                <p className="mt-1.5">
                  {busy ? (
                    <span className="text-sm text-muted">{t('Đổi lựa chọn')}</span>
                  ) : (
                    <Link
                      href={homeHref}
                      onClick={(event) => {
                        if (
                          hasDraft &&
                          !window.confirm(t('Đổi lựa chọn sẽ bỏ tài liệu bạn đã chọn. Tiếp tục?'))
                        )
                          event.preventDefault();
                      }}
                      className="rounded font-medium text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-50 text-sm"
                    >
                      {t('Đổi lựa chọn')}
                    </Link>
                  )}
                </p>
              </div>

              {previous?.cv_id && previous.jd_id && !hasDraft && (
                <section className="ui-card flex flex-wrap items-center gap-4 p-5 sm:p-6">
                  <span className="ui-icon-tile">
                    <Files className="h-5 w-5" aria-hidden="true" />
                  </span>
                  <div className="min-w-0 flex-1 basis-60">
                    <h2 className="font-semibold">
                      {t('Dùng lại CV và mô tả công việc lần trước')}
                    </h2>
                    <p className="mt-0.5 text-sm text-muted">
                      {t(
                        'Từ buổi {0} ngày {1}. Không cần tải lại.',
                        previous.role,
                        shortDate(previous.created_at, t.locale),
                      )}
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={busy || !canContinue}
                    onClick={() =>
                      void start({
                        cv_id: previous.cv_id as string,
                        jd_id: previous.jd_id as string,
                      })
                    }
                    className="ui-btn ui-btn-primary w-full sm:w-auto"
                  >
                    {busy ? t('Đang tạo phiên…') : t('Dùng lại và tiếp tục')}
                  </button>
                </section>
              )}
              {previous && !hasDraft && (
                <p className="text-sm font-medium text-muted">{t('Hoặc tải tài liệu khác:')}</p>
              )}

              <CandidateDocumentUpload
                draft={draft}
                onChange={changeDraft}
                sentFiles={sentFiles}
                disabled={busy}
              />

              {needsLogin && (
                <div
                  role="alert"
                  className="pop-in space-y-2 rounded-2xl bg-warning-bg px-5 py-4 text-sm text-warning"
                >
                  <p>
                    {t(
                      'Bạn chưa đăng nhập hoặc phiên đăng nhập đã hết hạn nên chưa tạo được phiên. Đăng nhập ở thẻ mới rồi quay lại đây bấm gửi, tài liệu bạn đã chọn vẫn còn.',
                    )}
                  </p>
                  <a
                    href="/login"
                    target="_blank"
                    rel="noopener"
                    className="inline-block font-semibold underline underline-offset-4"
                  >
                    {t('Đăng nhập ở thẻ mới')}
                  </a>
                </div>
              )}

              {error && (
                <p
                  role="alert"
                  className="pop-in rounded-2xl bg-danger-bg px-5 py-4 text-sm text-danger"
                >
                  {error}
                </p>
              )}

              <div className="flex flex-col gap-4 border-t border-border-strong pt-5 sm:flex-row sm:items-center sm:justify-between">
                <div className="text-sm leading-relaxed text-muted">
                  <p>{t('Bạn đã đồng ý với thông báo về dữ liệu.')}</p>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setView('notice')}
                    className="rounded font-medium text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-50"
                  >
                    {t('Xem lại thông báo')}
                  </button>
                </div>
                <div className="flex flex-col gap-2 sm:items-end">
                  <button
                    type="button"
                    onClick={() => void start()}
                    disabled={!busy && (!canContinue || !hasBothDocuments(draft))}
                    aria-disabled={busy || undefined}
                    aria-busy={busy || undefined}
                    className="ui-btn ui-btn-primary group min-h-12 px-7 text-base"
                  >
                    {stage ? (
                      <>
                        <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
                        {buttonLabel[stage]}
                      </>
                    ) : (
                      <>
                        {t('Gửi và soạn buổi phỏng vấn')}
                        <ArrowRight
                          className="h-5 w-5 transition-transform group-hover:translate-x-1"
                          aria-hidden="true"
                        />
                      </>
                    )}
                  </button>
                  {stage && (
                    <div aria-hidden="true" className="pop-in grid w-full grid-cols-3 gap-1.5">
                      {stages.map((item, index) => (
                        <span
                          key={item}
                          className="h-1.5 overflow-hidden rounded-full bg-secondary"
                        >
                          {index < stages.indexOf(stage) && (
                            <span className="block h-full rounded-full bg-primary" />
                          )}
                          {item === stage && (
                            <span className="progress-sweep block h-full w-1/2 rounded-full bg-primary" />
                          )}
                        </span>
                      ))}
                    </div>
                  )}
                  <p role="status" className="sr-only">
                    {stage ? buttonLabel[stage] : ''}
                  </p>
                  <p className="text-sm text-muted">
                    {hasBothDocuments(draft)
                      ? t('Tài liệu chỉ được gửi đi khi bạn bấm nút này.')
                      : t('Thêm CV và JD để tiếp tục.')}
                  </p>
                </div>
              </div>
            </div>
          )}
        </div>
      </BesideRoom>
    </div>
  );
}
