'use client';

import { FormEvent, useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import {
  AlertTriangle,
  ArrowRight,
  Brain,
  CheckCircle2,
  ChevronDown,
  Cpu,
  Save,
  ShieldCheck,
  Trash2,
  TrendingUp,
  X,
} from 'lucide-react';
import { SiteHeader } from '@/components/SiteHeader';
import { PageHeader } from '@/components/ui/PageHeader';
import { PracticeSchedulerCard } from '@/components/memory/PracticeSchedulerCard';
import { ProgressChart } from '@/components/memory/ProgressChart';
import { interviewLevels, interviewRoles, type InterviewLevel } from '@/lib/interview-options';
import type { MemoryResponse } from '@/types/interview';

function formatDateTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('vi-VN');
}

function deltaText(delta: number | null): string {
  if (delta === null) return '—';
  if (delta > 0) return `+${delta}`;
  return String(delta);
}

export default function MemoryDashboardPage() {
  const [data, setData] = useState<MemoryResponse | null>(null);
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
  const [showAllCompetencies, setShowAllCompetencies] = useState(false);
  const [competencyDropdownOpen, setCompetencyDropdownOpen] = useState(false);
  const competencyDropdownRef = useRef<HTMLDivElement>(null);
  const [improvementPlan, setImprovementPlan] = useState('');
  const [retentionDays, setRetentionDays] = useState(90);

  const syncForm = (res: MemoryResponse) => {
    const mem = res.memory;
    if (!mem) {
      setTargetRole('');
      setTargetLevel('junior');
      setWeakCompetencies([]);
      setImprovementPlan('');
      setRetentionDays(90);
      return;
    }
    setTargetRole(mem.target_role || '');
    setTargetLevel(mem.target_level || 'junior');
    setWeakCompetencies(mem.weak_competencies || []);
    setImprovementPlan(mem.improvement_plan || '');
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
        throw new Error(payload.message || payload.code || 'Không thể tải bộ nhớ dài hạn.');
      }
      const typed = payload as MemoryResponse;
      setData(typed);
      syncForm(typed);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không thể tải bộ nhớ dài hạn.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadMemory();
  }, [loadMemory]);

  useEffect(() => {
    if (!competencyDropdownOpen) return;
    const handleMouseDown = (event: MouseEvent) => {
      if (
        competencyDropdownRef.current &&
        !competencyDropdownRef.current.contains(event.target as Node)
      ) {
        setCompetencyDropdownOpen(false);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setCompetencyDropdownOpen(false);
      }
    };
    document.addEventListener('mousedown', handleMouseDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handleMouseDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [competencyDropdownOpen]);

  const toggleWeakCompetency = (cid: string) => {
    setWeakCompetencies((prev) =>
      prev.includes(cid) ? prev.filter((item) => item !== cid) : [...prev, cid],
    );
  };

  const removeWeakCompetency = (cid: string) => {
    setWeakCompetencies((prev) => prev.filter((item) => item !== cid));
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
          improvement_plan: improvementPlan.trim(),
          retention_days: retentionDays,
        }),
      });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(payload.message || payload.code || 'Không thể cập nhật bộ nhớ.');
      }
      const typed = payload as MemoryResponse;
      setData(typed);
      syncForm(typed);
      const redactedCount = typed.sanitized_pii_types?.length ?? 0;
      setNotice(
        redactedCount > 0
          ? `Đã lưu bộ nhớ. Hệ thống tự động loại bỏ thông tin nhạy cảm (${typed.sanitized_pii_types?.join(', ')}).`
          : 'Đã cập nhật bộ nhớ dài hạn.',
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không thể cập nhật bộ nhớ.');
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
        throw new Error(payload.message || payload.code || 'Không thể xoá bộ nhớ.');
      }
      setConfirmDelete(false);
      setNotice('Đã xoá toàn bộ bộ nhớ dài hạn. Phiên tiếp theo sẽ bắt đầu mới hoàn toàn.');
      await loadMemory();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không thể xoá bộ nhớ.');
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
        throw new Error(payload?.message || payload?.code || 'Không thể xoá tài khoản.');
      }
      window.location.href = '/login';
    } catch (err) {
      setDeleteAccountError(err instanceof Error ? err.message : 'Không thể xoá tài khoản.');
      setDeletingAccount(false);
    }
  };

  const dashboard = data?.dashboard;
  const memory = data?.memory;
  const usage = data?.usage;
  const availableCompetencies = data?.available_competencies ?? [];
  const roleMatchedCompetencies = availableCompetencies.filter(
    (item) => targetRole.trim() && item.role.toLowerCase() === targetRole.trim().toLowerCase(),
  );
  const hasRoleMatch = roleMatchedCompetencies.length > 0;
  const displayedCompetencies =
    !showAllCompetencies && hasRoleMatch ? roleMatchedCompetencies : availableCompetencies;
  const competencyTitleMap = new Map(
    availableCompetencies.map((item) => [item.competency_id, item.title]),
  );

  return (
    <div className="app-backdrop min-h-screen text-foreground">
      <SiteHeader active="memory" />

      <main className="mx-auto max-w-6xl space-y-4 px-4 py-6 sm:px-6">
        {/* Thu nhỏ phần đầu trang dùng chung cho hợp với trang nhiều thông tin. */}
        <div className="[&_.ui-eyebrow]:text-muted [&_h1+p]:text-sm [&_h1]:text-2xl">
          <PageHeader
            eyebrow="UC-09 · Hướng A · Luyện tập nhiều phiên"
            title="Tiến bộ & Bộ nhớ dài hạn"
            description="Theo dõi điểm qua các phiên và quản lý mục tiêu, điểm yếu để AI ưu tiên luyện tập ở phiên sau."
            actions={
              <Link href="/" className="ui-btn ui-btn-primary group">
                Luyện phiên mới
                <ArrowRight
                  className="h-4 w-4 transition-transform group-hover:translate-x-1"
                  aria-hidden="true"
                />
              </Link>
            }
          />
        </div>

        <section
          aria-label="Cam kết quyền riêng tư bộ nhớ"
          className="flex items-start gap-2.5 rounded-2xl border border-border-strong px-4 py-3"
        >
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-hidden="true" />
          <p className="min-w-0 text-[13px] leading-relaxed text-muted">
            <strong className="font-semibold text-foreground">Bảo vệ dữ liệu cá nhân:</strong> Bộ
            nhớ dài hạn chỉ lưu mã ứng viên ẩn danh, vị trí mục tiêu, năng lực cần cải thiện, điểm
            các phiên và kế hoạch luyện tập. Hệ thống không lưu họ tên, email, số điện thoại, thuộc
            tính được bảo vệ hay nguyên văn CV, và tự động xoá khi hết thời hạn lưu trữ (
            {memory?.retention_days ?? retentionDays} ngày).
          </p>
        </section>

        {notice && (
          <p
            role="status"
            className="rise-in flex items-start gap-2 rounded-xl border border-success bg-success-bg px-3.5 py-2.5 text-[13px] font-medium text-success md:sticky md:top-20 md:z-10 md:[&:has(~[role=alert])]:static"
          >
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{notice}</span>
          </p>
        )}

        {error && (
          <p
            role="alert"
            className="rise-in rounded-xl border border-danger bg-danger-bg px-3.5 py-2.5 text-[13px] font-medium text-danger md:sticky md:top-20 md:z-10"
          >
            {error}
          </p>
        )}

        {loading && (
          <div className="rounded-2xl border border-border-strong px-4 py-3">
            <p className="text-[13px] text-muted">Đang tải dữ liệu bộ nhớ…</p>
            <div aria-hidden="true" className="mt-2 h-1 overflow-hidden rounded-full bg-secondary">
              <div className="progress-sweep h-full w-1/3 rounded-full bg-primary" />
            </div>
          </div>
        )}

        {!loading && unauthorized && (
          <section className="ui-card rise-in space-y-3 px-5 py-8 text-center">
            <Brain className="mx-auto h-6 w-6 text-muted" aria-hidden="true" />
            <h2 className="text-base font-semibold">Chưa có phiên đồng ý hoạt động</h2>
            <p className="mx-auto max-w-md text-[13px] leading-relaxed text-muted">
              Hãy bắt đầu một phiên luyện và xác nhận đồng ý xử lý dữ liệu để hệ thống tạo mã ứng
              viên và lưu tiến bộ qua nhiều phiên.
            </p>
            <div className="pt-1">
              <Link href="/" className="ui-btn ui-btn-primary">
                Bắt đầu luyện tập
              </Link>
            </div>
          </section>
        )}

        {!loading && !unauthorized && data && (
          <>
            {/* Đường kẻ giữa các ô là nền của lưới lộ qua khe 1px. */}
            <section
              aria-label="Tổng quan tiến bộ"
              className="grid gap-px overflow-hidden rounded-2xl border border-border-strong bg-border-strong sm:grid-cols-2 lg:grid-cols-4"
            >
              <article className="min-w-0 bg-surface px-4 py-3">
                <p className="text-xs text-muted">Vị trí mục tiêu</p>
                <p className="mt-1 break-words text-base font-semibold leading-snug text-foreground">
                  {memory?.target_role || 'Chưa thiết lập'}
                </p>
                <p className="mt-0.5 text-xs uppercase text-muted">
                  {memory ? `Cấp độ: ${memory.target_level}` : 'Bắt đầu phiên đầu để ghi nhận'}
                </p>
              </article>

              <article className="min-w-0 bg-surface px-4 py-3">
                <p className="text-xs text-muted">Số phiên đã ghi</p>
                <p className="mt-1 text-base font-semibold tabular-nums leading-snug text-foreground">
                  {dashboard?.total_sessions ?? 0}
                </p>
                <p className="mt-0.5 text-xs text-muted">Dữ liệu lấy trực tiếp từ bộ nhớ</p>
              </article>

              <article className="min-w-0 bg-surface px-4 py-3">
                <p className="text-xs text-muted">Điểm trung bình gần nhất</p>
                <p className="mt-1 text-base font-semibold tabular-nums leading-snug text-foreground">
                  {dashboard?.latest_average != null ? `${dashboard.latest_average}/5` : '—'}
                </p>
                <p className="mt-0.5 text-xs text-muted">
                  Tiến bộ:{' '}
                  <span
                    className={
                      (dashboard?.average_delta ?? 0) > 0
                        ? 'font-semibold text-success'
                        : (dashboard?.average_delta ?? 0) < 0
                          ? 'font-semibold text-danger'
                          : ''
                    }
                  >
                    {dashboard?.average_delta != null
                      ? `${dashboard.average_delta > 0 ? '+' : ''}${dashboard.average_delta} điểm`
                      : 'Cần ≥ 2 phiên'}
                  </span>
                </p>
              </article>

              <article className="min-w-0 bg-surface px-4 py-3">
                <p className="text-xs text-muted">Năng lực yếu ưu tiên</p>
                <p className="mt-1 text-base font-semibold tabular-nums leading-snug text-foreground">
                  {memory?.weak_competencies.length ?? 0}
                </p>
                <p className="mt-0.5 break-words text-xs text-muted">
                  {memory?.weak_competencies.length
                    ? memory.weak_competencies.join(', ')
                    : 'Chưa ghi nhận điểm yếu'}
                </p>
              </article>
            </section>

            {usage && (
              <section
                aria-label="Thống kê sử dụng AI"
                className="rounded-2xl border border-border-strong px-4 py-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
                  <div className="flex items-center gap-2">
                    <Cpu className="h-4 w-4 shrink-0 text-muted" aria-hidden="true" />
                    <h2 className="text-[13px] font-semibold text-foreground">
                      Thống kê sử dụng AI
                    </h2>
                  </div>
                  <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-muted">
                    <span>
                      Hôm nay:{' '}
                      <strong className="font-semibold tabular-nums text-foreground">
                        {usage.today_total_tokens.toLocaleString('vi-VN')}
                      </strong>{' '}
                      token ({usage.today_model_calls.toLocaleString('vi-VN')} lượt gọi)
                    </span>
                    <span>
                      Tổng cộng:{' '}
                      <strong className="font-semibold tabular-nums text-foreground">
                        {usage.total_tokens.toLocaleString('vi-VN')}
                      </strong>{' '}
                      token ({usage.total_model_calls.toLocaleString('vi-VN')} lượt gọi)
                    </span>
                  </div>
                </div>
              </section>
            )}

            <section className="ui-card min-w-0 space-y-4 p-4 sm:p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex min-w-0 flex-[1_1_18rem] items-center gap-2">
                  <TrendingUp className="h-4 w-4 shrink-0 text-muted" aria-hidden="true" />
                  <h2 className="min-w-0 text-base font-semibold leading-snug">
                    Dashboard điểm theo năng lực qua các phiên
                  </h2>
                </div>
                {memory && (
                  <span className="text-xs text-muted">
                    Hết hạn lưu: {formatDateTime(memory.expires_at)}
                  </span>
                )}
              </div>

              <ProgressChart
                sessions={dashboard?.sessions ?? []}
                trends={dashboard?.competency_trends ?? []}
              />

              {(dashboard?.competency_trends.length ?? 0) > 0 && (
                <div className="space-y-2 border-t border-border-strong pt-4">
                  <h3 className="text-[13px] font-semibold text-foreground">
                    Chi tiết từng năng lực
                  </h3>
                  <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                    {dashboard?.competency_trends.map((trend) => (
                      <article
                        key={trend.competency_id}
                        className="min-w-0 rounded-xl border border-border-strong p-3 text-[13px]"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="min-w-0 break-all font-mono font-semibold text-foreground">
                            {trend.competency_id}
                          </span>
                          <span className="shrink-0 rounded-md bg-secondary px-2 py-0.5 font-mono text-xs font-semibold text-foreground">
                            {trend.latest_score}/5
                          </span>
                        </div>
                        <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
                          <span>TB: {trend.average_score}/5</span>
                          <span>·</span>
                          <span>
                            Thay đổi:{' '}
                            <strong
                              className={
                                (trend.delta ?? 0) > 0
                                  ? 'text-success'
                                  : (trend.delta ?? 0) < 0
                                    ? 'text-danger'
                                    : 'text-foreground'
                              }
                            >
                              {deltaText(trend.delta)}
                            </strong>
                          </span>
                          {trend.is_weak && (
                            <span className="rounded bg-warning-bg px-1.5 py-0.5 text-[11px] font-medium text-warning">
                              Ưu tiên phiên sau
                            </span>
                          )}
                        </div>
                      </article>
                    ))}
                  </div>
                </div>
              )}

              {(dashboard?.sessions.length ?? 0) > 0 && (
                <div className="space-y-2 border-t border-border-strong pt-4">
                  <h3 className="text-[13px] font-semibold text-foreground">Lịch sử các phiên</h3>
                  <div className="overflow-x-auto rounded-xl border border-border-strong">
                    <table className="w-full min-w-[40rem] border-collapse text-left text-[13px]">
                      <thead>
                        <tr className="border-b border-border-strong text-xs text-muted">
                          <th className="px-3 py-2 font-medium">Phiên</th>
                          <th className="px-3 py-2 font-medium">Ngày</th>
                          <th className="px-3 py-2 font-medium">Vị trí · Cấp độ</th>
                          <th className="px-3 py-2 font-medium">Điểm năng lực</th>
                          <th className="px-3 py-2 font-medium">TB</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border-strong">
                        {dashboard?.sessions.map((session, idx) => (
                          <tr key={session.session_id}>
                            <td className="px-3 py-2 font-mono text-muted">#{idx + 1}</td>
                            <td className="whitespace-nowrap px-3 py-2 tabular-nums text-foreground">
                              {formatDateTime(session.date)}
                            </td>
                            <td className="whitespace-nowrap px-3 py-2 text-foreground">
                              {session.role} ({session.level})
                            </td>
                            <td className="px-3 py-2">
                              <div className="flex min-w-[16rem] flex-wrap gap-1">
                                {Object.entries(session.scores).map(([cid, score]) => (
                                  <span
                                    key={cid}
                                    className="rounded bg-secondary px-1.5 py-0.5 font-mono text-[11px] text-foreground"
                                  >
                                    {cid}: {score}/5
                                  </span>
                                ))}
                              </div>
                            </td>
                            <td className="px-3 py-2 font-semibold tabular-nums text-foreground">
                              {session.average_score != null ? `${session.average_score}/5` : '—'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </section>

            <section className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
              <form onSubmit={handleSave} className="ui-card space-y-4 p-4 sm:p-5">
                <div className="min-w-0">
                  <h2 className="text-base font-semibold leading-snug">Xem và chỉnh sửa bộ nhớ</h2>
                  <p className="mt-1 break-words text-xs text-muted">
                    Mã ứng viên:{' '}
                    <span className="break-all font-mono">{data.dashboard.candidate_id}</span>
                    {memory
                      ? ` · Cập nhật: ${formatDateTime(memory.updated_at)}`
                      : ' · Chưa có bản ghi'}
                  </p>
                </div>

                <div className="grid gap-3 border-t border-border-strong pt-4 sm:grid-cols-2">
                  <label className="block min-w-0 text-[13px] font-medium text-foreground">
                    Vị trí mục tiêu
                    <select
                      value={targetRole}
                      onChange={(e) => setTargetRole(e.target.value)}
                      className="ui-field mt-1.5 cursor-pointer rounded-xl px-3 py-2.5 font-normal"
                    >
                      <option value="">Chọn vị trí mục tiêu…</option>
                      {interviewRoles.map((r) => (
                        <option key={r} value={r}>
                          {r}
                        </option>
                      ))}
                      {targetRole.trim() && !interviewRoles.some((r) => r === targetRole) && (
                        <option value={targetRole}>{targetRole}</option>
                      )}
                    </select>
                  </label>

                  <label className="block min-w-0 text-[13px] font-medium text-foreground">
                    Cấp độ mục tiêu
                    <select
                      value={targetLevel}
                      onChange={(e) => setTargetLevel(e.target.value as InterviewLevel)}
                      className="ui-field mt-1.5 cursor-pointer rounded-xl px-3 py-2.5 font-normal"
                    >
                      {interviewLevels.map((lvl) => (
                        <option key={lvl.value} value={lvl.value}>
                          {lvl.label}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>

                <div className="border-t border-border-strong pt-4">
                  <span
                    id="weak-competencies-label"
                    className="block text-[13px] font-medium text-foreground"
                  >
                    Năng lực yếu cần tập trung ở phiên sau (≥ 60% câu hỏi)
                  </span>

                  <div ref={competencyDropdownRef} className="relative mt-1.5">
                    <div
                      onClick={(e) => {
                        if ((e.target as HTMLElement).closest('button')) return;
                        setCompetencyDropdownOpen((prev) => !prev);
                      }}
                      className={`ui-field flex min-h-[2.75rem] cursor-pointer items-center justify-between gap-2 rounded-xl px-3 py-2 ${
                        competencyDropdownOpen ? 'border-primary ring-2 ring-focus-ring' : ''
                      }`}
                    >
                      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">
                        {weakCompetencies.length === 0 ? (
                          <span className="text-[13px] text-muted">
                            Chưa có năng lực yếu nào được chọn.
                          </span>
                        ) : (
                          weakCompetencies.map((cid) => {
                            const title = competencyTitleMap.get(cid);
                            return (
                              <span
                                key={cid}
                                className="pop-in inline-flex max-w-full items-center gap-1 rounded-lg border border-warning bg-warning-bg py-0.5 pl-2.5 pr-1 text-xs font-medium text-warning"
                              >
                                <span className="min-w-0 break-all font-mono">{cid}</span>
                                {title && title !== cid && (
                                  <span className="truncate font-sans text-[11px] opacity-90">
                                    · {title}
                                  </span>
                                )}
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    removeWeakCompetency(cid);
                                  }}
                                  aria-label={`Xoá năng lực ${cid}`}
                                  className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full transition hover:rotate-90 hover:bg-surface focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary"
                                >
                                  <X className="h-3.5 w-3.5" aria-hidden="true" />
                                </button>
                              </span>
                            );
                          })
                        )}
                      </div>

                      <button
                        type="button"
                        aria-labelledby="weak-competencies-label"
                        aria-expanded={competencyDropdownOpen}
                        aria-controls="weak-competencies-menu"
                        onClick={() => setCompetencyDropdownOpen((prev) => !prev)}
                        className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-muted transition hover:bg-item-hover hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                      >
                        <ChevronDown
                          className={`h-4 w-4 transition-transform duration-200 ${
                            competencyDropdownOpen ? 'rotate-180' : ''
                          }`}
                          aria-hidden="true"
                        />
                      </button>
                    </div>

                    {competencyDropdownOpen && (
                      <div
                        id="weak-competencies-menu"
                        role="group"
                        aria-label="Danh sách năng lực có trong hệ thống"
                        className="absolute left-0 right-0 z-30 mt-1.5 rounded-xl border border-border-strong bg-surface p-2 shadow-lift"
                      >
                        <div className="mb-2 flex flex-wrap items-center justify-between gap-2 border-b border-border-strong px-2 pb-2">
                          <span className="text-xs text-muted">
                            Đã chọn {weakCompetencies.length}
                          </span>
                          {hasRoleMatch && (
                            <button
                              type="button"
                              onClick={() => setShowAllCompetencies((prev) => !prev)}
                              className="text-xs font-medium text-primary underline underline-offset-4"
                            >
                              {showAllCompetencies
                                ? `Chỉ hiện theo ${targetRole.trim()}`
                                : `Hiện tất cả (${availableCompetencies.length})`}
                            </button>
                          )}
                        </div>

                        {displayedCompetencies.length === 0 ? (
                          <p className="rounded-lg px-2 py-2.5 text-[13px] text-muted">
                            Hệ thống chưa nạp danh sách năng lực từ ngân hàng câu hỏi.
                          </p>
                        ) : (
                          <div className="max-h-64 space-y-1.5 overflow-y-auto pr-0.5">
                            {displayedCompetencies.map((comp) => {
                              const selected = weakCompetencies.includes(comp.competency_id);
                              const matchesLevel = comp.level === targetLevel;
                              return (
                                <label
                                  key={comp.competency_id}
                                  className={`flex cursor-pointer items-start gap-2.5 rounded-lg border px-3 py-2 text-[13px] transition-colors ${
                                    selected
                                      ? 'border-warning bg-warning-bg/60'
                                      : 'border-transparent hover:bg-item-hover'
                                  }`}
                                >
                                  <input
                                    type="checkbox"
                                    checked={selected}
                                    onChange={() => toggleWeakCompetency(comp.competency_id)}
                                    className="mt-0.5 h-4 w-4 shrink-0 cursor-pointer accent-primary"
                                  />
                                  <span className="min-w-0 flex-1">
                                    <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                                      <span className="font-mono text-xs font-semibold text-foreground">
                                        {comp.competency_id}
                                      </span>
                                      {comp.title && comp.title !== comp.competency_id && (
                                        <span className="font-medium text-foreground">
                                          {comp.title}
                                        </span>
                                      )}
                                      <span
                                        className={`rounded px-1.5 py-0.5 text-[11px] ${
                                          matchesLevel
                                            ? 'bg-primary/10 font-medium text-primary'
                                            : 'bg-secondary text-muted'
                                        }`}
                                      >
                                        {comp.role} · {comp.level}
                                      </span>
                                    </span>
                                    <span className="mt-0.5 block text-xs leading-relaxed text-muted">
                                      {comp.description}
                                    </span>
                                  </span>
                                </label>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                </div>

                <div className="space-y-3 border-t border-border-strong pt-4">
                  <label className="block text-[13px] font-medium text-foreground">
                    Kế hoạch cải thiện hiện tại
                    <textarea
                      rows={4}
                      value={improvementPlan}
                      onChange={(e) => setImprovementPlan(e.target.value)}
                      placeholder="Ghi chú kế hoạch cải thiện năng lực (không nhập thông tin cá nhân hay CV)…"
                      className="ui-field mt-1.5 rounded-xl px-3 py-2.5 font-normal leading-relaxed"
                    />
                  </label>

                  <label className="block text-[13px] font-medium text-foreground">
                    Thời hạn lưu bộ nhớ
                    <select
                      value={retentionDays}
                      onChange={(e) => setRetentionDays(Number(e.target.value))}
                      className="ui-field mt-1.5 block cursor-pointer rounded-xl px-3 py-2.5 font-normal sm:w-48"
                    >
                      {[30, 60, 90, 180].map((days) => (
                        <option key={days} value={days}>
                          {days} ngày
                        </option>
                      ))}
                    </select>
                  </label>
                </div>

                <div className="flex justify-end border-t border-border-strong pt-4">
                  <button
                    type="submit"
                    disabled={saving}
                    className="ui-btn ui-btn-primary w-full sm:w-auto"
                  >
                    <Save
                      className={`h-4 w-4 ${saving ? 'animate-pulse' : ''}`}
                      aria-hidden="true"
                    />
                    {saving ? 'Đang lưu…' : 'Lưu thay đổi bộ nhớ'}
                  </button>
                </div>
              </form>

              <section className="ui-card space-y-3 p-4 sm:p-5">
                <div className="space-y-1.5">
                  <div className="flex items-center gap-2 text-danger">
                    <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
                    <h2 className="min-w-0 text-base font-semibold leading-snug">
                      Xoá bộ nhớ dài hạn
                    </h2>
                  </div>
                  <p className="text-[13px] leading-relaxed text-muted">
                    Xoá toàn bộ lịch sử điểm, vị trí mục tiêu, danh sách năng lực yếu và kế hoạch
                    cải thiện đã lưu cho mã ứng viên hiện tại. Phiên luyện tiếp theo sẽ không còn
                    dấu vết thông tin cũ.
                  </p>
                </div>

                {!confirmDelete ? (
                  <button
                    type="button"
                    disabled={!data.exists || deleting}
                    onClick={() => setConfirmDelete(true)}
                    className="ui-btn ui-btn-secondary w-full text-danger enabled:hover:border-danger enabled:hover:bg-danger-bg"
                  >
                    <Trash2 className="h-4 w-4" aria-hidden="true" />
                    Xoá bộ nhớ của tôi
                  </button>
                ) : (
                  <div className="pop-in space-y-3 rounded-xl border border-danger bg-danger-bg p-3">
                    <p className="text-[13px] font-medium leading-relaxed text-danger">
                      Hành động này không thể hoàn tác. Bạn chắc chắn muốn xoá toàn bộ bộ nhớ, gồm
                      cả lộ trình luyện tập?
                    </p>
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        disabled={deleting}
                        onClick={() => void handleDelete()}
                        className="ui-btn flex-1 bg-danger text-surface hover:bg-danger-hover"
                      >
                        {deleting ? 'Đang xoá…' : 'Xác nhận xoá vĩnh viễn'}
                      </button>
                      <button
                        type="button"
                        disabled={deleting}
                        onClick={() => setConfirmDelete(false)}
                        className="ui-btn ui-btn-secondary"
                      >
                        Huỷ
                      </button>
                    </div>
                  </div>
                )}
              </section>
            </section>

            <PracticeSchedulerCard
              targetRole={targetRole}
              weakCompetencies={weakCompetencies}
              improvementPlan={improvementPlan}
            />

            <section className="rounded-2xl border border-border-strong px-4 py-3 sm:px-5 sm:py-4">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0 space-y-1">
                  <div className="flex items-center gap-2 text-danger">
                    <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
                    <h2 className="min-w-0 text-base font-semibold leading-snug">Xoá tài khoản</h2>
                  </div>
                  <p className="text-[13px] leading-relaxed text-muted">
                    Xoá vĩnh viễn tài khoản cùng toàn bộ phiên phỏng vấn, bài lập trình, tài liệu
                    CV/JD, bộ nhớ dài hạn và log sử dụng gắn với tài khoản này.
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
                    className="ui-btn ui-btn-secondary shrink-0 text-danger enabled:hover:border-danger enabled:hover:bg-danger-bg"
                  >
                    <Trash2 className="h-4 w-4" aria-hidden="true" />
                    Xoá tài khoản
                  </button>
                )}
              </div>

              {confirmDeleteAccount && (
                <form
                  onSubmit={handleDeleteAccount}
                  className="pop-in mt-3 space-y-3 rounded-xl border border-danger bg-danger-bg p-3"
                >
                  <p className="text-[13px] font-medium leading-relaxed text-danger">
                    Hành động này không thể hoàn tác. Nhập mật khẩu hiện tại để xác nhận xoá tài
                    khoản:
                  </p>
                  {deleteAccountError && (
                    <p role="alert" className="text-[13px] font-medium text-danger">
                      {deleteAccountError}
                    </p>
                  )}
                  <div className="flex flex-col gap-2 sm:flex-row">
                    <input
                      type="password"
                      required
                      value={deletePassword}
                      onChange={(e) => setDeletePassword(e.target.value)}
                      placeholder="Nhập mật khẩu hiện tại"
                      className="ui-field min-w-0 rounded-xl px-3 py-2.5 sm:flex-1"
                    />
                    <button
                      type="submit"
                      disabled={deletingAccount}
                      className="ui-btn bg-danger text-surface hover:bg-danger-hover"
                    >
                      {deletingAccount ? 'Đang xoá…' : 'Xác nhận xoá vĩnh viễn'}
                    </button>
                    <button
                      type="button"
                      disabled={deletingAccount}
                      onClick={() => {
                        setConfirmDeleteAccount(false);
                        setDeletePassword('');
                        setDeleteAccountError(null);
                      }}
                      className="ui-btn ui-btn-secondary"
                    >
                      Huỷ
                    </button>
                  </div>
                </form>
              )}
            </section>
          </>
        )}
      </main>
    </div>
  );
}
