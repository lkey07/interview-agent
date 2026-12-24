'use client';

import { useT, type Translate } from '@/lib/i18n';
import { FormEvent, useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { ArrowRight, Check, CheckCircle2, ChevronDown, ShieldCheck } from 'lucide-react';
import { SiteHeader } from '@/components/SiteHeader';
import { SegmentedControl } from '@/components/ui/SegmentedControl';
import { ConfirmDialog } from '@/components/ui/ConfirmDialog';
import { NothingYet, Portrait } from '@/components/ui/Room';
import { PageHeader } from '@/components/ui/PageHeader';
import { PracticeSchedulerCard } from '@/components/memory/PracticeSchedulerCard';
import { TopicTrend } from '@/components/memory/TopicTrend';
import { ReadinessMap } from '@/components/memory/ReadinessMap';
import { ToldNotes } from '@/components/memory/ToldNotes';
import {
  interviewKinds,
  interviewLevels,
  interviewRoles,
  kindOfTopic,
  type InterviewKind,
  type InterviewLevel,
} from '@/lib/interview-options';
import { practiceHref } from '@/lib/readiness';
import { shortDate, type SessionSummary } from '@/lib/sessions';
import { scoreWords, shortName, toReader } from '@/lib/wording';
import type {
  MemoryResponse,
  CompetencyProgressTrend,
  MemorySessionRecord,
} from '@/types/interview';

const formatScore = (value: number, t: Translate) =>
  value.toLocaleString(t.locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const kindOf = (session: MemorySessionRecord) => session.kind ?? 'technical';
const deltaWords = (delta: number, t: Translate) =>
  delta > 0
    ? t('Tăng {0} điểm', formatScore(delta, t))
    : delta < 0
      ? t('Giảm {0} điểm', formatScore(-delta, t))
      : t('Chưa đổi');

/** One bad day is not a trend: with fewer interviews a drop is not called one. */
const FEW_SESSIONS = 4;

/** How many topics are shown before the rest is asked for. */
const FIRST_TOPICS = 8;

/** The scores of one kind of interview at a time: they mean different things. */
function Scores({
  sessions: every,
  trends: everyTrend,
  nameOf,
}: {
  sessions: MemorySessionRecord[];
  trends: CompetencyProgressTrend[];
  nameOf: (competencyId: string) => string;
}) {
  const t = useT();
  const kinds = interviewKinds.filter(({ value }) => every.some((item) => kindOf(item) === value));
  const [kind, setKind] = useState<InterviewKind>(kindOf(every[every.length - 1]));
  const [all, setAll] = useState(false);
  const sessions = every.filter((item) => kindOf(item) === kind);
  const trends = everyTrend.filter((trend) => kindOfTopic(trend.competency_id) === kind);
  const averages = sessions.flatMap((item) =>
    item.average_score == null ? [] : [item.average_score],
  );
  const latest = averages.at(-1);
  return (
    <section data-kind={kind} className="ui-card overflow-hidden" aria-labelledby="scores">
      <div className="space-y-4 p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1">
          <h2 id="scores" className="text-xl font-bold">
            {t('Điểm qua các buổi')}
          </h2>
          <Link
            href="/interview/resume"
            className="inline-flex min-h-9 items-center text-sm font-medium text-primary underline-offset-4 hover:underline"
          >
            {t('Xem {0} buổi đã làm', every.length)}
          </Link>
        </div>
        {kinds.length > 1 && (
          <SegmentedControl
            label={t('Loại phỏng vấn')}
            options={kinds.map((item) => ({ value: item.value, label: t(item.label) }))}
            value={kind}
            onChange={(next) => {
              setKind(next);
              setAll(false);
            }}
          />
        )}
        <div className="flex items-center gap-4">
          <Portrait kind={kind} className="h-16 w-16 rounded-2xl" />
          {latest !== undefined && (
            <p className="font-display text-5xl font-bold tabular-nums">
              {formatScore(latest, t)}
              <span className="text-lg text-muted">/5</span>
            </p>
          )}
          <p className="min-w-0 text-sm leading-snug">
            {latest !== undefined && (
              <span className="block font-semibold">{t(scoreWords(latest))}</span>
            )}
            <span className="text-muted">
              {latest === undefined || averages.length < 2 ? (
                t('Sau buổi thứ hai, bạn sẽ thấy mình tiến bộ bao nhiêu.')
              ) : averages.length < FEW_SESSIONS && latest < averages[0] ? (
                t('Mới có {0} buổi, chưa đủ để nói bạn tiến hay lùi.', averages.length)
              ) : (
                <>
                  {deltaWords(latest - averages[0], t)} {t('so với buổi đầu')}
                </>
              )}
            </span>
          </p>
        </div>
      </div>
      <ul className="divide-y divide-border border-t border-border">
        {trends.slice(0, all ? undefined : FIRST_TOPICS).map((trend) => (
          <li
            key={trend.competency_id}
            className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 px-5 py-2.5 sm:grid-cols-[minmax(0,1fr)_10.5rem_4.5rem] sm:px-6"
          >
            <span className="min-w-0 text-sm font-medium">
              {nameOf(trend.competency_id)}
              {trend.is_weak && (
                <span className="ml-2 whitespace-nowrap rounded-md bg-warning-bg px-1.5 py-0.5 text-xs font-medium text-warning">
                  {t('Cần luyện')}
                </span>
              )}
            </span>
            {sessions.length > 1 && (
              <span className="order-last col-span-2 sm:order-none sm:col-span-1">
                <TopicTrend trend={trend} sessions={sessions} name={nameOf(trend.competency_id)} />
              </span>
            )}
            <span className="text-right tabular-nums sm:col-start-3">
              <span className="font-display font-bold">{trend.latest_score}/5</span>
              {!!trend.delta && (
                <span
                  className={`ml-1.5 text-sm font-semibold ${trend.delta > 0 ? 'text-success' : 'text-muted'}`}
                >
                  {trend.delta > 0 ? `+${trend.delta}` : trend.delta}
                </span>
              )}
            </span>
          </li>
        ))}
      </ul>
      {trends.length > FIRST_TOPICS && (
        <button
          type="button"
          aria-expanded={all}
          onClick={() => setAll(!all)}
          className="flex min-h-12 w-full items-center justify-center gap-1.5 border-t border-border text-sm font-semibold text-primary transition-colors hover:bg-item-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary"
        >
          {all ? t('Thu gọn') : t('Xem thêm {0} chủ đề', trends.length - FIRST_TOPICS)}
          <ChevronDown
            className={`h-4 w-4 transition-transform ${all ? 'rotate-180' : ''}`}
            aria-hidden="true"
          />
        </button>
      )}
    </section>
  );
}

/** competency_id -> short name, for everything the page shows. */
function competencyNames(data: MemoryResponse | null, t: Translate): Record<string, string> {
  return {
    // Roles outside the catalog are asked about these two.
    jd_knowledge: t('Kiến thức theo mô tả công việc'),
    jd_application: t('Vận dụng và xử lý tình huống'),
    ...Object.fromEntries(
      (data?.available_competencies ?? []).map((item) => [
        item.competency_id,
        shortName(
          item.titles?.[t.language] ??
            (item.title !== item.competency_id ? item.title : item.description),
        ),
      ]),
    ),
    ...Object.fromEntries(
      [...(data?.story_topics ?? []), ...(data?.live_topics ?? [])].map((item) => [
        item.competency_id,
        item.titles[t.language],
      ]),
    ),
    ...Object.fromEntries(
      (data?.memory?.job_targets ?? []).flatMap((job) =>
        job.requirements.map((item) => [
          item.competency_id,
          shortName(item.title || item.quote || ''),
        ]),
      ),
    ),
  };
}

export default function MemoryDashboardPage() {
  const t = useT();
  const [data, setData] = useState<MemoryResponse | null>(null);
  const [interviews, setInterviews] = useState<SessionSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [unauthorized, setUnauthorized] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [confirmDeleteAccount, setConfirmDeleteAccount] = useState(false);
  const [deletePassword, setDeletePassword] = useState('');
  const [deletingAccount, setDeletingAccount] = useState(false);
  const [deleteAccountError, setDeleteAccountError] = useState<string | null>(null);

  const [targetRole, setTargetRole] = useState('');
  const [targetLevel, setTargetLevel] = useState<InterviewLevel>('junior');
  const [weakCompetencies, setWeakCompetencies] = useState<string[]>([]);
  const [improvementPlan, setImprovementPlan] = useState('');
  const [note, setNote] = useState('');
  const [retentionDays, setRetentionDays] = useState(90);

  const syncForm = (res: MemoryResponse) => {
    const mem = res.memory;
    if (!mem) {
      setTargetRole('');
      setTargetLevel('junior');
      setWeakCompetencies([]);
      setImprovementPlan('');
      setNote('');
      setRetentionDays(90);
      return;
    }
    setTargetRole(mem.target_role || '');
    setTargetLevel(mem.target_level || 'junior');
    setWeakCompetencies(mem.weak_competencies || []);
    setImprovementPlan(toReader(mem.improvement_plan || '', competencyNames(res, t)));
    setNote(mem.candidate_note || '');
    setRetentionDays(mem.retention_days || 90);
  };

  const loadMemory = useCallback(async () => {
    setLoading(true);
    setError(null);
    setUnauthorized(false);
    try {
      const response = await fetch('/api/v1/interviews/memory', { cache: 'no-store' });
      const payload = await response.json();
      if (response.status === 401) {
        setUnauthorized(true);
        setData(null);
        return;
      }
      if (!response.ok) {
        throw new Error(t.server(payload, 'Không tải được tiến bộ của bạn.'));
      }
      const typed = payload as MemoryResponse;
      setData(typed);
      syncForm(typed);
    } catch (err) {
      setError(err instanceof Error ? err.message : t('Không tải được tiến bộ của bạn.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadMemory();
  }, [loadMemory]);

  // Which job descriptions can be practised again without uploading them.
  useEffect(() => {
    void fetch('/api/v1/interviews/sessions', { cache: 'no-store' })
      .then((response) => (response.ok ? response.json() : null))
      .then((list: { sessions?: SessionSummary[] } | null) => setInterviews(list?.sessions ?? []))
      .catch(() => undefined);
  }, []);

  const toggleWeakCompetency = (cid: string) => {
    setWeakCompetencies((prev) =>
      prev.includes(cid) ? prev.filter((item) => item !== cid) : [...prev, cid],
    );
  };

  const handleSave = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setNotice(null);
    setError(null);
    try {
      const response = await fetch('/api/v1/interviews/memory', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          target_role: targetRole.trim(),
          target_level: targetLevel,
          weak_competencies: weakCompetencies,
          candidate_note: note.trim(),
          retention_days: retentionDays,
        }),
      });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(t.server(payload, 'Không lưu được thay đổi.'));
      }
      const typed = payload as MemoryResponse;
      setData(typed);
      syncForm(typed);
      const redactedCount = typed.sanitized_pii_types?.length ?? 0;
      setNotice(
        redactedCount > 0
          ? t('Đã lưu. Thông tin cá nhân trong ghi chú đã được tự động bỏ đi.')
          : t('Đã lưu thay đổi.'),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : t('Không lưu được thay đổi.'));
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    setDeleting(true);
    setNotice(null);
    setError(null);
    try {
      const response = await fetch('/api/v1/interviews/memory', { method: 'DELETE' });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(t.server(payload, 'Không xoá được tiến bộ.'));
      }
      setNotice(t('Đã xoá tiến bộ. Buổi sau sẽ bắt đầu lại từ đầu.'));
      await loadMemory();
    } catch (err) {
      setError(err instanceof Error ? err.message : t('Không xoá được tiến bộ.'));
    } finally {
      setDeleting(false);
    }
  };

  const handleDeleteAccount = async (event: FormEvent) => {
    event.preventDefault();
    setDeletingAccount(true);
    setDeleteAccountError(null);
    try {
      const response = await fetch('/api/v1/auth/me', {
        method: 'DELETE',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ password: deletePassword }),
      });
      const payload = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error(t.server(payload, 'Không thể xoá tài khoản.'));
      }
      window.location.href = '/login';
    } catch (err) {
      setDeleteAccountError(err instanceof Error ? err.message : t('Không thể xoá tài khoản.'));
      setDeletingAccount(false);
    }
  };

  const names = useMemo(() => competencyNames(data, t), [data, t]);
  const weakNames = useMemo(
    () => weakCompetencies.map((id) => names[id] ?? id),
    [weakCompetencies, names],
  );
  const dashboard = data?.dashboard;
  const memory = data?.memory;
  const nameOf = (id: string) => names[id] ?? id;
  const sessions = dashboard?.sessions ?? [];
  const trends = dashboard?.competency_trends ?? [];
  // Topics of the chosen role and level, plus what is already selected.
  const topics = [
    ...new Set([
      ...(data?.available_competencies ?? [])
        .filter(
          (item) =>
            item.role.toLowerCase() === targetRole.trim().toLowerCase() &&
            item.level === targetLevel,
        )
        .map((item) => item.competency_id),
      ...weakCompetencies.filter((id) => kindOfTopic(id) === 'technical'),
    ]),
  ];
  const storyTopics = [
    ...new Set([
      ...(data?.story_topics ?? [])
        .filter((item) => item.levels.includes(targetLevel))
        .map((item) => item.competency_id),
      ...weakCompetencies.filter((id) => kindOfTopic(id) === 'behavioral'),
    ]),
  ];
  const topicChoices = (ids: string[]) => (
    <div className="mt-2 flex flex-wrap gap-2">
      {ids.map((id) => {
        const selected = weakCompetencies.includes(id);
        return (
          <label
            key={id}
            className={`inline-flex min-h-10 cursor-pointer items-center gap-1.5 rounded-2xl border px-3.5 py-1.5 text-[13px] leading-snug transition-colors focus-within:ring-2 focus-within:ring-primary ${
              selected
                ? 'border-primary bg-primary font-semibold text-primary-foreground'
                : 'border-border-strong text-foreground hover:bg-item-hover'
            }`}
          >
            <input
              type="checkbox"
              checked={selected}
              onChange={() => toggleWeakCompetency(id)}
              className="sr-only"
            />
            {selected && <Check className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />}
            {nameOf(id)}
          </label>
        );
      })}
    </div>
  );

  return (
    <div className="app-backdrop min-h-screen text-foreground">
      <SiteHeader active="memory" />

      <main>
        <PageHeader
          title={t('Tiến bộ của bạn')}
          description={t(
            'Điểm từng chủ đề qua các buổi phỏng vấn, và điều bạn muốn AI tập trung ở buổi sau.',
          )}
          actions={
            <Link href="/coach" className="ui-btn ui-btn-band">
              {t('Luyện điểm yếu')}
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
          }
        />
        <div className="mx-auto max-w-6xl space-y-5 px-4 pb-20 pt-6 sm:px-6 sm:pt-8">
          {notice && (
            <p
              role="status"
              className="rise-in flex items-start gap-2 rounded-xl border border-success bg-success-bg px-3.5 py-2.5 text-[13px] font-medium text-success md:sticky md:top-20 md:z-10"
            >
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{notice}</span>
            </p>
          )}

          {error && (
            <div
              role="alert"
              className="rise-in flex flex-wrap items-center justify-between gap-3 rounded-xl border border-danger bg-danger-bg px-3.5 py-2.5 text-[13px] font-medium text-danger"
            >
              {error}
              {!data && (
                <button
                  type="button"
                  onClick={() => void loadMemory()}
                  className="ui-btn ui-btn-secondary min-h-9 px-4 text-xs"
                >
                  {t('Thử lại')}
                </button>
              )}
            </div>
          )}

          {loading && (
            <div role="status" className="ui-card p-5">
              <p className="text-sm text-muted">{t('Đang tải tiến bộ của bạn…')}</p>
              <div
                aria-hidden="true"
                className="mt-3 h-1 overflow-hidden rounded-full bg-secondary"
              >
                <div className="progress-sweep h-full w-1/3 rounded-full bg-primary" />
              </div>
            </div>
          )}

          {!loading && (unauthorized || (data && sessions.length === 0)) && (
            <NothingYet
              title={
                unauthorized ? t('Bạn cần đăng nhập') : t('Chưa có buổi phỏng vấn nào được chấm')
              }
              text={
                unauthorized
                  ? t('Đăng nhập để xem điểm và lộ trình của bạn.')
                  : t('Hoàn thành buổi đầu tiên, điểm từng chủ đề sẽ hiện ở đây.')
              }
              href={unauthorized ? '/login?next=/memory' : '/'}
              action={unauthorized ? t('Đăng nhập') : t('Bắt đầu phỏng vấn')}
            />
          )}

          {!loading && data && (
            <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
              <div className="grid min-w-0 gap-5 empty:hidden">
                <ReadinessMap
                  readiness={dashboard?.readiness ?? []}
                  nameOf={nameOf}
                  practiceLink={(jdId, kind) => practiceHref(jdId, interviews, kind)}
                  onSaved={(saved) => setData({ ...data, dashboard: saved })}
                />

                {sessions.length > 0 && (
                  <Scores sessions={sessions} trends={trends} nameOf={nameOf} />
                )}

                {/* The form keeps what is typed and not saved yet. */}
                <ToldNotes notes={memory?.told ?? []} onSaved={setData} />
              </div>
              <div className="grid min-w-0 gap-5">
                <form onSubmit={handleSave} className="ui-card space-y-5 p-5 sm:p-6">
                  <div>
                    <h2 className="text-xl font-bold">{t('Buổi sau tập trung vào đâu')}</h2>
                    <p className="mt-0.5 text-sm text-muted">
                      {t('AI tự cập nhật sau mỗi buổi. Bạn có thể đổi theo ý mình.')}
                    </p>
                  </div>

                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
                    <label className="block min-w-0 text-sm font-medium">
                      {t('Vị trí mục tiêu')}
                      <select
                        value={targetRole}
                        onChange={(e) => {
                          setTargetRole(e.target.value);
                          setWeakCompetencies((prev) =>
                            prev.filter((id) => kindOfTopic(id) !== 'technical'),
                          );
                        }}
                        className="ui-field mt-1.5 cursor-pointer rounded-xl px-3 py-2.5 font-normal"
                      >
                        <option value="">{t('Chọn vị trí…')}</option>
                        {interviewRoles.map((role) => (
                          <option key={role} value={role}>
                            {role}
                          </option>
                        ))}
                        {targetRole.trim() &&
                          !interviewRoles.some((role) => role === targetRole) && (
                            <option value={targetRole}>{targetRole}</option>
                          )}
                      </select>
                    </label>
                    <label className="block min-w-0 text-sm font-medium">
                      {t('Cấp độ')}
                      <select
                        value={targetLevel}
                        onChange={(e) => {
                          setTargetLevel(e.target.value as InterviewLevel);
                          setWeakCompetencies((prev) =>
                            prev.filter((id) => kindOfTopic(id) !== 'technical'),
                          );
                        }}
                        className="ui-field mt-1.5 cursor-pointer rounded-xl px-3 py-2.5 font-normal"
                      >
                        {interviewLevels.map((level) => (
                          <option key={level.value} value={level.value}>
                            {level.label}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>

                  <fieldset>
                    <legend className="text-sm font-medium">
                      {t('Chủ đề muốn được hỏi nhiều hơn')}
                    </legend>
                    {topics.length === 0 ? (
                      <p className="mt-1.5 text-sm text-muted">
                        {t('Chọn vị trí để xem các chủ đề.')}
                      </p>
                    ) : (
                      topicChoices(topics)
                    )}
                    {storyTopics.length > 0 && (
                      <>
                        <p className="mt-4 text-sm text-muted">{t('Trong buổi hành vi')}</p>
                        {topicChoices(storyTopics)}
                      </>
                    )}
                  </fieldset>

                  {improvementPlan && (
                    <details className="group/plan rounded-2xl bg-inset px-4 py-2.5 text-sm">
                      <summary className="flex min-h-9 cursor-pointer list-none items-center gap-2 font-medium [&::-webkit-details-marker]:hidden">
                        <span className="min-w-0 flex-1">{t('AI sẽ tập trung vào gì')}</span>
                        <ChevronDown
                          className="h-4 w-4 shrink-0 text-muted transition-transform group-open/plan:rotate-180"
                          aria-hidden="true"
                        />
                      </summary>
                      <p className="mt-1 whitespace-pre-line leading-relaxed text-muted">
                        {improvementPlan}
                      </p>
                    </details>
                  )}

                  <label className="block text-sm font-medium">
                    {t('Lời nhắn của bạn cho buổi sau')}
                    <span className="block font-normal text-muted">
                      {t('Không bắt buộc. AI đọc lời nhắn này khi soạn câu hỏi.')}
                    </span>
                    <textarea
                      rows={3}
                      maxLength={1000}
                      value={note}
                      onChange={(e) => setNote(e.target.value)}
                      placeholder={t(
                        'Ví dụ: hỏi thêm về index và transaction. Đừng ghi thông tin cá nhân.',
                      )}
                      className="ui-field mt-1.5 rounded-xl px-3 py-2.5 font-normal leading-relaxed"
                    />
                  </label>

                  <div className="flex justify-end">
                    <button
                      type="submit"
                      disabled={saving}
                      className="ui-btn ui-btn-primary w-full sm:w-auto"
                    >
                      {saving ? t('Đang lưu…') : t('Lưu thay đổi')}
                    </button>
                  </div>
                </form>

                <PracticeSchedulerCard
                  defaultCollapsed
                  targetRole={targetRole}
                  weakCompetencies={weakNames}
                  improvementPlan={improvementPlan}
                />

                <details className="group/data ui-card">
                  <summary className="flex min-h-14 cursor-pointer list-none items-center gap-3 rounded-3xl px-5 py-3 text-lg font-bold hover:bg-item-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary sm:px-6 [&::-webkit-details-marker]:hidden">
                    <ShieldCheck className="h-4 w-4 shrink-0 text-muted" aria-hidden="true" />
                    <span className="min-w-0 flex-1">{t('Dữ liệu của bạn')}</span>
                    <ChevronDown
                      className="h-4 w-4 shrink-0 text-muted transition-transform group-open/data:rotate-180"
                      aria-hidden="true"
                    />
                  </summary>
                  <div className="space-y-5 border-t border-border-strong px-5 py-5 text-sm leading-relaxed sm:px-6">
                    <p className="text-muted">
                      {t(
                        'Trang này lưu vị trí mục tiêu, điểm các buổi, chủ đề cần luyện, lộ trình luyện tập (có trích câu trả lời của bạn), vài câu tóm tắt điều bạn đã kể về công việc của mình, các yêu cầu trích từ mô tả công việc và ngày phỏng vấn bạn đặt. Nó không lưu họ tên, số điện thoại hay nội dung CV.{0}',
                        memory &&
                          t(
                            ' Dữ liệu tự xoá vào {0}, và được gia hạn sau mỗi buổi.',
                            shortDate(memory.expires_at, t.locale),
                          ),
                      )}
                    </p>
                    <form onSubmit={handleSave} className="flex flex-wrap items-end gap-3">
                      <label className="block font-medium">
                        {t('Tự xoá nếu không luyện trong')}
                        <select
                          value={retentionDays}
                          onChange={(e) => setRetentionDays(Number(e.target.value))}
                          className="ui-field mt-1.5 block cursor-pointer rounded-xl px-3 py-2.5 font-normal sm:w-48"
                        >
                          {[30, 60, 90, 180].map((days) => (
                            <option key={days} value={days}>
                              {t('{0} ngày', days)}
                            </option>
                          ))}
                        </select>
                      </label>
                      <button type="submit" disabled={saving} className="ui-btn ui-btn-secondary">
                        {t('Lưu')}
                      </button>
                    </form>

                    <div className="space-y-3 border-t border-border-strong pt-5">
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <div className="min-w-0 flex-1 basis-64">
                          <h3 className="font-semibold">{t('Xoá tiến bộ')}</h3>
                          <p className="text-muted">
                            {t(
                              'Xoá điểm, chủ đề cần luyện, lộ trình và điều bạn đã kể. Các buổi phỏng vấn vẫn còn trong Lịch sử.',
                            )}
                          </p>
                        </div>
                        <button
                          type="button"
                          disabled={!data.exists || deleting}
                          onClick={() => setConfirmDelete(true)}
                          className="ui-btn ui-btn-secondary text-danger enabled:hover:border-danger enabled:hover:bg-danger-bg"
                        >
                          {deleting ? t('Đang xoá…') : t('Xoá tiến bộ')}
                        </button>
                      </div>
                      <ConfirmDialog
                        open={confirmDelete}
                        title={t('Xoá toàn bộ tiến bộ?')}
                        confirmLabel={t('Xoá vĩnh viễn')}
                        cancelLabel={t('Giữ lại')}
                        onCancel={() => setConfirmDelete(false)}
                        onConfirm={() => {
                          setConfirmDelete(false);
                          void handleDelete();
                        }}
                      >
                        <p>
                          {t(
                            'Điểm qua các buổi, chủ đề cần luyện và cả lộ trình luyện tập sẽ mất. Không khôi phục được.',
                          )}
                        </p>
                      </ConfirmDialog>
                    </div>

                    <div className="space-y-3 border-t border-border-strong pt-5">
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <div className="min-w-0 flex-1 basis-64">
                          <h3 className="font-semibold">{t('Xoá tài khoản')}</h3>
                          <p className="text-muted">
                            {t(
                              'Xoá vĩnh viễn tài khoản cùng mọi buổi phỏng vấn, bài làm và tài liệu.',
                            )}
                          </p>
                        </div>
                        {!confirmDeleteAccount && (
                          <button
                            type="button"
                            onClick={() => {
                              setConfirmDeleteAccount(true);
                              setDeletePassword('');
                              setDeleteAccountError(null);
                            }}
                            className="ui-btn ui-btn-secondary text-danger enabled:hover:border-danger enabled:hover:bg-danger-bg"
                          >
                            {t('Xoá tài khoản')}
                          </button>
                        )}
                      </div>
                      {confirmDeleteAccount && (
                        <form
                          onSubmit={handleDeleteAccount}
                          className="pop-in space-y-3 rounded-xl border border-danger bg-danger-bg p-4"
                        >
                          <label className="block font-medium text-danger">
                            {t('Không khôi phục được. Nhập mật khẩu hiện tại để xác nhận:')}
                            <input
                              type="password"
                              required
                              autoComplete="current-password"
                              value={deletePassword}
                              onChange={(e) => setDeletePassword(e.target.value)}
                              className="ui-field mt-1.5 rounded-xl px-3 py-2.5 font-normal"
                            />
                          </label>
                          {deleteAccountError && (
                            <p role="alert" className="font-medium text-danger">
                              {deleteAccountError}
                            </p>
                          )}
                          <div className="flex flex-wrap justify-end gap-2">
                            <button
                              type="button"
                              disabled={deletingAccount}
                              onClick={() => setConfirmDeleteAccount(false)}
                              className="ui-btn ui-btn-secondary"
                            >
                              {t('Huỷ')}
                            </button>
                            <button
                              type="submit"
                              disabled={deletingAccount}
                              className="ui-btn bg-danger text-surface hover:bg-danger-hover"
                            >
                              {deletingAccount ? t('Đang xoá…') : t('Xoá vĩnh viễn')}
                            </button>
                          </div>
                        </form>
                      )}
                    </div>
                  </div>
                </details>
              </div>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
