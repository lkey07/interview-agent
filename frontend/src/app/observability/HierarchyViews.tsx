'use client';

import { useEffect, useState } from 'react';
import {
  Activity,
  ChevronRight,
  Cpu,
  FolderKanban,
  ListChecks,
  Search,
  User as UserIcon,
  Wrench,
} from 'lucide-react';
import {
  calcCacheHitRate,
  displayOwner,
  formatDateTime,
  formatDuration,
  formatInt,
  formatPercent,
  shortId,
} from './format';
import {
  actions,
  codingReviewCategoryLabels,
  guardFlagLabels,
  levels,
  sessionStatusLabels,
  sessionStatusStyles,
  statusLabels,
  statusStyles,
  type Run,
  type SessionDetail,
  type SessionSummary,
  type UserSummary,
} from './types';

const panel = 'rounded-2xl border border-border-strong bg-surface';
const inputStyle =
  'min-h-10 w-full rounded-xl border border-border-strong bg-surface pl-9 pr-3 text-sm text-foreground outline-none focus:border-primary focus:ring-2 focus:ring-focus-ring';
const selectStyle =
  'min-h-10 rounded-xl border border-border-strong bg-surface px-3 text-sm text-foreground outline-none focus:border-primary focus:ring-2 focus:ring-focus-ring';

/* ------------------------- LEVEL 1: USERS TABLE ------------------------- */

export function UsersTable({
  users,
  loading,
  search,
  sort,
  onSearchChange,
  onSortChange,
  onSelectUser,
}: {
  users: UserSummary[];
  loading: boolean;
  search: string;
  sort: 'last_active' | 'runs' | 'tokens' | 'errors' | 'latency';
  onSearchChange: (val: string) => void;
  onSortChange: (val: 'last_active' | 'runs' | 'tokens' | 'errors' | 'latency') => void;
  onSelectUser: (user: UserSummary) => void;
}) {
  return (
    <section className={panel} aria-labelledby="users-hierarchy-heading">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border-strong p-4 sm:px-5">
        <div>
          <h2 id="users-hierarchy-heading" className="text-base font-bold text-foreground">
            Danh sách Người dùng ({formatInt(users.length)})
          </h2>
          <p className="text-xs text-muted">
            Chọn một người dùng để xem toàn bộ các phiên phỏng vấn và chỉ số chi tiết của họ
          </p>
        </div>
        <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
          <label className="relative min-w-[200px] flex-1 sm:flex-none">
            <span className="sr-only">Tìm người dùng theo email hoặc ID</span>
            <Search
              className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted"
              aria-hidden="true"
            />
            <input
              type="search"
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Tìm email hoặc ID…"
              className={inputStyle}
            />
          </label>
          <select
            aria-label="Sắp xếp người dùng"
            value={sort}
            onChange={(e) =>
              onSortChange(
                e.target.value as 'last_active' | 'runs' | 'tokens' | 'errors' | 'latency',
              )
            }
            className={selectStyle}
          >
            <option value="last_active">Hoạt động gần nhất</option>
            <option value="tokens">Token xác nhận cao nhất</option>
            <option value="runs">Nhiều lượt chạy nhất</option>
            <option value="errors">Nhiều lỗi nhất</option>
            <option value="latency">Latency P95 cao nhất</option>
          </select>
        </div>
      </div>

      <div className="overflow-x-auto">
        {users.length > 0 ? (
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border-strong bg-background text-xs font-semibold text-muted">
              <tr>
                <th className="px-4 py-2.5">Người dùng</th>
                <th className="px-3 py-2.5 text-right">Phiên</th>
                <th className="px-3 py-2.5 text-right">Lượt &amp; Tỷ lệ OK</th>
                <th className="px-3 py-2.5 text-right">Token Input / Output (Model)</th>
                <th className="px-3 py-2.5 text-right">Latency P95</th>
                <th className="px-3 py-2.5 text-right">Lỗi &amp; Chặn</th>
                <th className="px-3 py-2.5 text-right">Hoạt động cuối</th>
                <th className="w-8 px-2 py-2.5" />
              </tr>
            </thead>
            <tbody className="divide-y divide-border tabular-nums">
              {users.map((user) => {
                const totalErrors = user.error_count + user.tool_errors + user.model_errors;
                const totalBlocked = user.blocked_count;
                const userCacheRate = calcCacheHitRate(
                  user.confirmed_cached_tokens,
                  user.confirmed_input_tokens,
                  user.cache_hit_rate,
                );
                return (
                  <tr
                    key={user.owner_id}
                    onClick={() => onSelectUser(user)}
                    className="cursor-pointer transition-colors hover:bg-surface-hover"
                  >
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2.5">
                        <span className="grid size-8 shrink-0 place-items-center rounded-full bg-primary-light text-primary">
                          <UserIcon className="size-4" aria-hidden="true" />
                        </span>
                        <div className="min-w-0">
                          <p className="truncate font-semibold text-foreground">
                            {displayOwner(user.email, user.owner_id)}
                          </p>
                          <p className="font-mono text-[11px] text-muted">
                            {shortId(user.owner_id, 12)}
                            {user.awaiting_approval_sessions > 0 && (
                              <span className="ml-2 font-sans font-semibold text-warning">
                                · {user.awaiting_approval_sessions} chờ duyệt
                              </span>
                            )}
                          </p>
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-3 text-right">
                      <span className="font-semibold text-foreground">
                        {formatInt(user.session_count)}
                      </span>
                      <span className="block text-[11px] text-muted">
                        {user.completed_sessions} xong
                      </span>
                    </td>
                    <td className="px-3 py-3 text-right">
                      <span className="font-semibold text-foreground">
                        {formatInt(user.run_count)} lượt
                      </span>
                      <span
                        className={`block text-[11px] font-medium ${
                          user.success_rate === null
                            ? 'text-muted'
                            : user.success_rate >= 0.9
                              ? 'text-success'
                              : 'text-danger'
                        }`}
                      >
                        {user.success_rate === null ? '—' : formatPercent(user.success_rate)} OK
                      </span>
                    </td>
                    <td className="px-3 py-3 text-right">
                      <span className="font-medium text-foreground">
                        {user.confirmed_usage_calls > 0
                          ? `${formatInt(user.confirmed_input_tokens)} / ${formatInt(user.confirmed_output_tokens)}`
                          : '—'}
                      </span>
                      <span className="block text-[11px] text-muted">
                        {formatInt(user.confirmed_usage_calls)}/{formatInt(user.usage_calls)} call
                        {userCacheRate !== null && (
                          <span className="ml-1 text-success">
                            · Cache {formatPercent(userCacheRate)}
                          </span>
                        )}
                        {user.over_budget_runs > 0 && (
                          <span className="ml-1 font-semibold text-danger">
                            · {user.over_budget_runs} vượt
                          </span>
                        )}
                      </span>
                    </td>
                    <td className="px-3 py-3 text-right">
                      <span className="font-medium text-foreground">
                        {formatDuration(user.latency_p95_ms)}
                      </span>
                      <span className="block text-[11px] text-muted">
                        n={formatInt(user.latency_samples)}
                      </span>
                    </td>
                    <td className="px-3 py-3 text-right">
                      <div className="flex flex-col items-end gap-0.5 text-xs">
                        <span
                          className={totalErrors > 0 ? 'font-semibold text-danger' : 'text-muted'}
                        >
                          {formatInt(totalErrors)} lỗi
                        </span>
                        <span
                          className={totalBlocked > 0 ? 'font-semibold text-warning' : 'text-muted'}
                        >
                          {formatInt(totalBlocked)} chặn
                        </span>
                      </div>
                    </td>
                    <td className="px-3 py-3 text-right text-xs text-muted">
                      {formatDateTime(user.last_active_at)}
                    </td>
                    <td className="px-2 py-3 text-right text-muted">
                      <ChevronRight className="size-4" aria-hidden="true" />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : (
          <p className="px-5 py-10 text-center text-sm text-muted">
            {loading
              ? 'Đang tải danh sách người dùng…'
              : 'Không tìm thấy người dùng nào trong khoảng thời gian này.'}
          </p>
        )}
      </div>
    </section>
  );
}

/* ------------------------- LEVEL 2: SESSIONS TABLE ------------------------- */

export function SessionsTable({
  sessions,
  loading,
  hideOwnerColumn,
  statusFilter,
  search,
  sort,
  onStatusChange,
  onSearchChange,
  onSortChange,
  onSelectSession,
}: {
  sessions: SessionSummary[];
  loading: boolean;
  hideOwnerColumn?: boolean;
  statusFilter: string;
  search: string;
  sort: 'recent' | 'tokens' | 'errors' | 'latency' | 'runs';
  onStatusChange: (val: string) => void;
  onSearchChange: (val: string) => void;
  onSortChange: (val: 'recent' | 'tokens' | 'errors' | 'latency' | 'runs') => void;
  onSelectSession: (session: SessionSummary) => void;
}) {
  return (
    <section className={panel} aria-labelledby="sessions-hierarchy-heading">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border-strong p-4 sm:px-5">
        <div>
          <h2 id="sessions-hierarchy-heading" className="text-base font-bold text-foreground">
            Phiên phỏng vấn ({formatInt(sessions.length)})
          </h2>
          <p className="text-xs text-muted">
            Chọn một phiên để xem dòng thời gian chi tiết từng lượt chạy, model call và trace span
          </p>
        </div>
        <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
          <label className="relative min-w-[180px] flex-1 sm:flex-none">
            <span className="sr-only">Tìm phiên phỏng vấn</span>
            <Search
              className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted"
              aria-hidden="true"
            />
            <input
              type="search"
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Tìm vai trò, email, ID…"
              className={inputStyle}
            />
          </label>
          <select
            aria-label="Lọc trạng thái phiên"
            value={statusFilter}
            onChange={(e) => onStatusChange(e.target.value)}
            className={selectStyle}
          >
            <option value="">Mọi trạng thái</option>
            <option value="awaiting_approval">Chờ duyệt kịch bản</option>
            <option value="ACTIVE">Đang phỏng vấn</option>
            <option value="COMPLETED">Hoàn thành</option>
            <option value="FINISHING">Đang chấm điểm</option>
            <option value="PREPARING">Đang chuẩn bị</option>
            <option value="PAUSED">Tạm dừng</option>
          </select>
          <select
            aria-label="Sắp xếp phiên"
            value={sort}
            onChange={(e) =>
              onSortChange(e.target.value as 'recent' | 'tokens' | 'errors' | 'latency' | 'runs')
            }
            className={selectStyle}
          >
            <option value="recent">Mới nhất</option>
            <option value="tokens">Token xác nhận cao nhất</option>
            <option value="errors">Nhiều lỗi nhất</option>
            <option value="latency">Latency P95 cao nhất</option>
            <option value="runs">Nhiều lượt nhất</option>
          </select>
        </div>
      </div>

      <div className="overflow-x-auto">
        {sessions.length > 0 ? (
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border-strong bg-background text-xs font-semibold text-muted">
              <tr>
                <th className="px-4 py-2.5">Phiên &amp; Cấu hình</th>
                {!hideOwnerColumn && <th className="px-3 py-2.5">Người dùng</th>}
                <th className="px-3 py-2.5">Trạng thái</th>
                <th className="px-3 py-2.5 text-right">Lượt (CB/TL/CĐ/Code)</th>
                <th className="px-3 py-2.5 text-right">Token Input / Output</th>
                <th className="px-3 py-2.5 text-right">Latency P95</th>
                <th className="px-3 py-2.5 text-right">Lỗi / Chặn</th>
                <th className="w-8 px-2 py-2.5" />
              </tr>
            </thead>
            <tbody className="divide-y divide-border tabular-nums">
              {sessions.map((session) => {
                const statusBadge =
                  sessionStatusStyles[session.session_status] ?? 'bg-secondary text-muted';
                const statusText =
                  sessionStatusLabels[session.session_status] ?? session.session_status;
                const totalIssues =
                  session.error_count + session.tool_errors + session.model_errors;
                const totalBlocked = session.blocked_count;
                const sessionCacheRate = calcCacheHitRate(
                  session.confirmed_cached_tokens,
                  session.confirmed_input_tokens,
                  session.cache_hit_rate,
                );

                return (
                  <tr
                    key={session.session_id}
                    onClick={() => onSelectSession(session)}
                    className="cursor-pointer transition-colors hover:bg-surface-hover"
                  >
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2.5">
                        <span className="grid size-8 shrink-0 place-items-center rounded-xl bg-secondary text-primary">
                          <FolderKanban className="size-4" aria-hidden="true" />
                        </span>
                        <div className="min-w-0">
                          <p className="truncate font-semibold text-foreground">
                            {session.role || 'Chưa rõ vai trò'}{' '}
                            <span className="font-normal text-muted">
                              · {levels[session.level] ?? session.level}
                            </span>
                          </p>
                          <p className="text-[11px] text-muted">
                            <code className="font-mono">{shortId(session.session_id, 8)}</code>
                            {' · '}
                            {formatDateTime(session.created_at)}
                            {session.duration_min ? ` · ${session.duration_min} phút` : ''}
                          </p>
                        </div>
                      </div>
                    </td>
                    {!hideOwnerColumn && (
                      <td className="px-3 py-3 text-xs text-muted">
                        <span className="block max-w-[160px] truncate text-foreground">
                          {displayOwner(session.owner_email, session.owner_id)}
                        </span>
                      </td>
                    )}
                    <td className="px-3 py-3">
                      <span
                        className={`inline-block whitespace-nowrap rounded-md px-2 py-0.5 text-xs font-semibold ${statusBadge}`}
                      >
                        {statusText}
                      </span>
                    </td>
                    <td className="px-3 py-3 text-right">
                      <span className="font-semibold text-foreground">
                        {formatInt(session.run_count)} lượt
                      </span>
                      <span className="block text-[11px] text-muted">
                        {session.prepare_runs}/{session.answer_runs}/{session.finish_runs}/
                        {session.coding_review_runs ?? 0}
                        {session.success_rate !== null &&
                          ` · ${formatPercent(session.success_rate)}`}
                      </span>
                    </td>
                    <td className="px-3 py-3 text-right">
                      <span className="font-medium text-foreground">
                        {session.confirmed_usage_calls > 0
                          ? `${formatInt(session.confirmed_input_tokens)} / ${formatInt(session.confirmed_output_tokens)}`
                          : '—'}
                      </span>
                      <span className="block text-[11px] text-muted">
                        {formatInt(session.confirmed_usage_calls)}/{formatInt(session.usage_calls)}{' '}
                        call
                        {sessionCacheRate !== null && (
                          <span className="ml-1 text-success">
                            · Cache {formatPercent(sessionCacheRate)}
                          </span>
                        )}
                        {session.over_budget_runs > 0 && (
                          <span className="ml-1 font-semibold text-danger">
                            · {session.over_budget_runs} vượt
                          </span>
                        )}
                      </span>
                    </td>
                    <td className="px-3 py-3 text-right">
                      <span className="font-medium text-foreground">
                        {formatDuration(session.latency_p95_ms)}
                      </span>
                      <span className="block text-[11px] text-muted">
                        n={formatInt(session.latency_samples)}
                      </span>
                    </td>
                    <td className="px-3 py-3 text-right text-xs">
                      <span
                        className={totalIssues > 0 ? 'font-semibold text-danger' : 'text-muted'}
                      >
                        {formatInt(totalIssues)} lỗi
                      </span>
                      <span className="mx-1 text-muted">/</span>
                      <span
                        className={totalBlocked > 0 ? 'font-semibold text-warning' : 'text-muted'}
                      >
                        {formatInt(totalBlocked)} chặn
                      </span>
                    </td>
                    <td className="px-2 py-3 text-right text-muted">
                      <ChevronRight className="size-4" aria-hidden="true" />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : (
          <p className="px-5 py-10 text-center text-sm text-muted">
            {loading ? 'Đang tải danh sách phiên…' : 'Không có phiên phỏng vấn phù hợp bộ lọc.'}
          </p>
        )}
      </div>
    </section>
  );
}

/* ------------------------- LEVEL 3: SESSION TIMELINE ------------------------- */

export function SessionTimelineView({
  detail,
  loading,
  onInspectRun,
}: {
  detail: SessionDetail | null;
  loading: boolean;
  onInspectRun: (run: Run) => void;
}) {
  const [detailTab, setDetailTab] = useState<'timeline' | 'context_logs'>('timeline');
  const currentSessionId = detail?.session.session_id;

  useEffect(() => {
    setDetailTab('timeline');
  }, [currentSessionId]);

  if (loading && !detail) {
    return (
      <div className={`${panel} px-5 py-12 text-center text-sm text-muted`}>
        Đang tải chi tiết phiên và danh sách lượt chạy…
      </div>
    );
  }
  if (!detail) {
    return (
      <div className={`${panel} px-5 py-12 text-center text-sm text-muted`}>
        Không tải được chi tiết phiên phỏng vấn.
      </div>
    );
  }

  const { session, runs } = detail;
  const ctx = detail.context_status ?? null;
  const apiLogs = ctx?.api_logs ?? [];
  const statusBadge = sessionStatusStyles[session.session_status] ?? 'bg-secondary text-muted';
  const statusText = sessionStatusLabels[session.session_status] ?? session.session_status;
  const sessionCacheRate = calcCacheHitRate(
    detail.summary.confirmed_cached_tokens,
    detail.summary.confirmed_input_tokens,
    detail.summary.cache_hit_rate,
  );

  return (
    <div className="space-y-4">
      {/* Session Meta Card */}
      <section className={`${panel} p-4 sm:px-5`}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className={`rounded-md px-2 py-0.5 text-xs font-semibold ${statusBadge}`}>
                {statusText}
              </span>
              <span className="text-xs text-muted">
                {displayOwner(session.owner_email, session.owner_id)}
              </span>
              <code className="rounded bg-background px-1.5 py-0.5 font-mono text-[11px] text-muted">
                {session.session_id}
              </code>
            </div>
            <h2 className="mt-1.5 text-lg font-bold text-foreground">
              {session.role || 'Phiên phỏng vấn'} · {levels[session.level] ?? session.level}
              {session.duration_min ? ` · ${session.duration_min} phút` : ''}
            </h2>
            <p className="text-xs text-muted">
              Tạo lúc {formatDateTime(session.created_at)}
              {session.ready_at
                ? ` · Kịch bản sẵn sàng lúc ${formatDateTime(session.ready_at)}`
                : ''}
            </p>
          </div>
          <div className="flex flex-wrap gap-3 text-right text-xs tabular-nums">
            <div className="rounded-xl border border-border bg-background px-3 py-2">
              <span className="block text-[11px] text-muted">Tổng Token Input</span>
              <strong className="text-sm text-foreground">
                {formatInt(detail.summary.confirmed_input_tokens)}
              </strong>
            </div>
            <div className="rounded-xl border border-border bg-background px-3 py-2">
              <span className="block text-[11px] text-muted">Cache đọc</span>
              <strong className="text-sm text-success">
                {formatInt(detail.summary.confirmed_cached_tokens)}
              </strong>
              {sessionCacheRate !== null && (
                <span className="block text-[10px] text-muted">
                  Hit {formatPercent(sessionCacheRate)}
                </span>
              )}
            </div>
            <div className="rounded-xl border border-border bg-background px-3 py-2">
              <span className="block text-[11px] text-muted">Tổng Token Output</span>
              <strong className="text-sm text-foreground">
                {formatInt(detail.summary.confirmed_output_tokens)}
              </strong>
            </div>
            <div className="rounded-xl border border-border bg-background px-3 py-2">
              <span className="block text-[11px] text-muted">P95 Phiên</span>
              <strong className="text-sm text-primary">
                {formatDuration(detail.summary.latency_p95_ms)}
              </strong>
            </div>
          </div>
        </div>
      </section>

      {/* Session Detail Tabs */}
      <div
        role="tablist"
        aria-label="Chi tiết phiên quản trị"
        className="flex flex-wrap gap-1.5 border-b border-border-strong pb-2"
      >
        <button
          type="button"
          role="tab"
          aria-selected={detailTab === 'timeline'}
          onClick={() => setDetailTab('timeline')}
          className={`inline-flex min-h-10 items-center gap-2 rounded-xl px-3.5 py-2 text-sm font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
            detailTab === 'timeline'
              ? 'bg-primary text-primary-foreground'
              : 'bg-surface text-muted hover:bg-surface-hover hover:text-foreground'
          }`}
        >
          <ListChecks className="size-4" aria-hidden="true" />
          <span>Dòng thời gian lượt chạy</span>
          <span
            className={`rounded-full px-2 py-0.5 text-xs tabular-nums ${
              detailTab === 'timeline'
                ? 'bg-primary-foreground/20 text-primary-foreground'
                : 'bg-secondary text-foreground'
            }`}
          >
            {formatInt(runs.length)}
          </span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={detailTab === 'context_logs'}
          onClick={() => setDetailTab('context_logs')}
          className={`inline-flex min-h-10 items-center gap-2 rounded-xl px-3.5 py-2 text-sm font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
            detailTab === 'context_logs'
              ? 'bg-primary text-primary-foreground'
              : 'bg-surface text-muted hover:bg-surface-hover hover:text-foreground'
          }`}
        >
          <Activity className="size-4" aria-hidden="true" />
          <span>API &amp; Context Log</span>
          <span
            className={`rounded-full px-2 py-0.5 text-xs tabular-nums ${
              detailTab === 'context_logs'
                ? 'bg-primary-foreground/20 text-primary-foreground'
                : 'bg-secondary text-foreground'
            }`}
          >
            {formatInt(apiLogs.length)}
          </span>
        </button>
      </div>

      {detailTab === 'timeline' ? (
        /* Chronological Turns Table */
        <section className={panel} aria-labelledby="session-turns-heading">
          <div className="border-b border-border-strong px-4 py-3.5 sm:px-5">
            <h3 id="session-turns-heading" className="text-base font-bold text-foreground">
              Dòng thời gian từng lượt trong phiên ({formatInt(runs.length)} lượt)
            </h3>
            <p className="text-xs text-muted">
              Nhấn vào bất kỳ lượt nào để mở bảng kiểm tra chi tiết từng Model Call, Tool và Trace
              Span
            </p>
          </div>

          {runs.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-border-strong bg-background text-xs font-semibold text-muted">
                  <tr>
                    <th className="px-4 py-2.5">#</th>
                    <th className="px-3 py-2.5">Tác vụ &amp; Thời gian</th>
                    <th className="px-3 py-2.5">Trạng thái</th>
                    <th className="px-3 py-2.5 text-right">Thời lượng</th>
                    <th className="px-3 py-2.5 text-right">Token Input</th>
                    <th className="px-3 py-2.5 text-right">Token Output</th>
                    <th className="px-3 py-2.5 text-right">Tổng / Ngân sách</th>
                    <th className="px-3 py-2.5 text-right">Model / Tool</th>
                    <th className="w-8 px-2 py-2.5" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-border tabular-nums">
                  {runs.map((run) => {
                    const toolErrors = run.tools.reduce((acc, t) => acc + t.errors, 0);
                    const totalConfirmed =
                      run.confirmed_total_tokens ??
                      run.confirmed_input_tokens + run.confirmed_output_tokens;
                    const runCacheRate = calcCacheHitRate(
                      run.confirmed_cached_tokens,
                      run.confirmed_input_tokens,
                      run.cache_hit_rate,
                    );
                    const statusLabel =
                      run.guard_source === 'backend'
                        ? 'Backend chặn'
                        : run.recovered
                          ? 'Đã phục hồi'
                          : run.success_with_issues
                            ? 'Hoàn tất có sự cố'
                            : statusLabels[run.status];

                    return (
                      <tr
                        key={run.id}
                        onClick={() => onInspectRun(run)}
                        className="cursor-pointer transition-colors hover:bg-surface-hover"
                      >
                        <td className="px-4 py-3 font-mono text-xs text-muted">
                          #{run.sequence ?? '—'}
                        </td>
                        <td className="px-3 py-3">
                          <p className="font-semibold text-foreground">
                            {actions[run.action]}
                            {run.turn_number != null && (
                              <span className="ml-1.5 rounded bg-primary-light px-1.5 py-0.5 text-[11px] font-semibold text-primary">
                                Lượt {run.turn_number}
                              </span>
                            )}
                            {run.coding_review_meta?.stage && (
                              <span className="ml-1.5 rounded bg-secondary px-1.5 py-0.5 text-[11px] font-medium text-foreground">
                                {run.coding_review_meta.stage === 'question'
                                  ? `Sinh câu hỏi${run.coding_review_meta.category ? ` · ${codingReviewCategoryLabels[run.coding_review_meta.category] ?? run.coding_review_meta.category}` : ''}`
                                  : 'Chấm giải thích'}
                              </span>
                            )}
                          </p>
                          <p className="text-[11px] text-muted">
                            {formatDateTime(run.started_at)}
                            {run.guard_flag ? (
                              <span className="ml-1.5 text-warning">
                                · {guardFlagLabels[run.guard_flag] ?? run.guard_flag}
                                {run.guard_detail?.malicious_score != null
                                  ? ` (${run.guard_detail.malicious_score.toFixed(2)})`
                                  : ''}
                              </span>
                            ) : run.guard_detail?.malicious_score != null ? (
                              <span className="ml-1.5 text-success">
                                · Guard an toàn ({run.guard_detail.malicious_score.toFixed(2)})
                              </span>
                            ) : null}
                            {run.error_code && (
                              <code className="ml-1.5 text-danger">· {run.error_code}</code>
                            )}
                          </p>
                        </td>
                        <td className="px-3 py-3">
                          <span
                            className={`inline-block rounded-md px-2 py-0.5 text-xs font-semibold ${
                              run.success_with_issues && !run.recovered
                                ? statusStyles.pending
                                : statusStyles[run.status]
                            }`}
                          >
                            {statusLabel}
                          </span>
                        </td>
                        <td className="px-3 py-3 text-right font-medium text-foreground">
                          {formatDuration(run.duration_ms)}
                        </td>
                        <td className="px-3 py-3 text-right">
                          <span className="font-medium text-foreground">
                            {run.confirmed_usage_calls > 0
                              ? formatInt(run.confirmed_input_tokens)
                              : '—'}
                          </span>
                          {(run.confirmed_cached_tokens ?? 0) > 0 && (
                            <span className="block text-[10px] text-success">
                              Cache {formatInt(run.confirmed_cached_tokens)}
                              {runCacheRate !== null ? ` (${formatPercent(runCacheRate)})` : ''}
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-3 text-right">
                          <span className="font-medium text-foreground">
                            {run.confirmed_usage_calls > 0
                              ? formatInt(run.confirmed_output_tokens)
                              : '—'}
                          </span>
                        </td>
                        <td className="px-3 py-3 text-right">
                          <span
                            className={`font-medium ${
                              run.token_status === 'over_budget'
                                ? 'font-semibold text-danger'
                                : 'text-foreground'
                            }`}
                          >
                            {run.confirmed_usage_calls > 0 ? formatInt(totalConfirmed) : '—'}
                          </span>
                          {run.token_budget !== null && !run.guard_source && (
                            <span className="text-[11px] text-muted">
                              {' '}
                              / {formatInt(run.token_budget)}
                            </span>
                          )}
                          {run.token_status === 'over_budget' && (
                            <span className="block text-[10px] font-semibold text-danger">
                              Vượt ngân sách
                            </span>
                          )}
                          {!run.tokens_fully_confirmed && run.usage_calls > 0 && (
                            <span className="block text-[10px] text-warning">
                              {run.confirmed_usage_calls}/{run.usage_calls} call xác nhận
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-3 text-right text-xs">
                          <div className="inline-flex flex-col items-end gap-0.5">
                            <span className="inline-flex items-center gap-1 text-muted">
                              <Cpu className="size-3" aria-hidden="true" />
                              {formatInt(run.usage_calls)} call
                              {run.model_call_errors > 0 && (
                                <span className="font-semibold text-danger">
                                  ({run.model_call_errors} lỗi)
                                </span>
                              )}
                            </span>
                            {run.tools.length > 0 && (
                              <span
                                className={`inline-flex items-center gap-1 ${toolErrors > 0 ? 'font-semibold text-danger' : 'text-muted'}`}
                              >
                                <Wrench className="size-3" aria-hidden="true" />
                                {run.tools.reduce((acc, t) => acc + t.calls, 0)} tool
                                {toolErrors > 0 ? ` (${toolErrors} lỗi)` : ''}
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="px-2 py-3 text-right text-muted">
                          <ChevronRight className="size-4" aria-hidden="true" />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="px-5 py-8 text-center text-sm text-muted">
              Phiên này chưa ghi nhận lượt xử lý Agent nào.
            </p>
          )}
        </section>
      ) : (
        /* Admin-only API & Context Log View */
        (() => {
          const totalIn = ctx?.total_input_tokens ?? 0;
          const totalOut = ctx?.total_output_tokens ?? 0;
          const totalTokens = totalIn + totalOut;
          const pct = Math.min(100, Math.max(0, ctx?.utilization_pct ?? 0));
          const progressBg = pct >= 80 ? 'bg-danger' : pct >= 60 ? 'bg-warning' : 'bg-primary';
          const cp = ctx?.checkpoint ?? null;
          return (
            <section className={`${panel} space-y-4 p-4 sm:p-5`} aria-labelledby="admin-context-logs-heading">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 id="admin-context-logs-heading" className="text-base font-bold text-foreground">
                  Nhật ký API &amp; Context phiên
                </h3>
              </div>

              {!ctx ? (
                <p className="py-6 text-center text-sm text-muted">
                  Chưa có dữ liệu ngữ cảnh và nhật ký API cho phiên này.
                </p>
              ) : (
                <>
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                    <div className="rounded-xl border border-border-strong p-3.5">
                      <p className="text-[13px] text-muted">Số lần gọi API (LLM)</p>
                      <p className="mt-1 text-lg font-semibold tabular-nums text-foreground">
                        {ctx.api_call_count ?? 0}
                      </p>
                      <p className="mt-0.5 text-xs text-muted">
                        Tổng lệnh ghi nhận: {apiLogs.length}
                      </p>
                    </div>
                    <div className="rounded-xl border border-border-strong p-3.5">
                      <p className="text-[13px] text-muted">Tổng Token đã dùng</p>
                      <p className="mt-1 text-lg font-semibold tabular-nums text-foreground">
                        {totalTokens.toLocaleString()}
                      </p>
                      <p className="mt-0.5 font-mono text-xs text-muted">
                        In: {totalIn.toLocaleString()} · Out: {totalOut.toLocaleString()}
                      </p>
                    </div>
                    <div className="rounded-xl border border-border-strong p-3.5">
                      <p className="text-[13px] text-muted">Số lần nén Context</p>
                      <p className="mt-1 text-lg font-semibold tabular-nums text-foreground">
                        {ctx.is_compacted ? ctx.checkpoint_version : 0}
                      </p>
                      <p className="mt-0.5 text-xs text-muted">
                        {ctx.is_compacted
                          ? `Gần nhất tại Turn ${ctx.compacted_turn}`
                          : 'Chưa nén lần nào'}
                      </p>
                    </div>
                    <div className="rounded-xl border border-border-strong p-3.5">
                      <p className="text-[13px] text-muted">Context hiện tại</p>
                      <p className="mt-1 text-lg font-semibold tabular-nums text-foreground">
                        {pct}%
                      </p>
                      <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-secondary">
                        <div className={`h-full ${progressBg}`} style={{ width: `${pct}%` }} />
                      </div>
                      <p className="mt-1 font-mono text-xs text-muted">
                        {ctx.current_tokens.toLocaleString()} / {ctx.max_tokens.toLocaleString()}{' '}
                        tokens
                      </p>
                    </div>
                  </div>

                  <div className="grid gap-4 lg:grid-cols-2">
                    <section className="min-w-0 rounded-xl border border-border-strong p-4">
                      <h4 className="text-sm font-semibold text-foreground">
                        Thông số Context &amp; Ngưỡng nén
                      </h4>
                      <dl className="mt-2 divide-y divide-border-strong text-[13px]">
                        <div className="flex justify-between gap-3 py-2">
                          <dt className="text-muted">Token hiện tại / Trần an toàn</dt>
                          <dd className="text-right font-mono text-foreground">
                            {ctx.current_tokens.toLocaleString()} /{' '}
                            {ctx.max_tokens.toLocaleString()}
                          </dd>
                        </div>
                        <div className="flex justify-between gap-3 py-2">
                          <dt className="text-muted">Ngưỡng kích hoạt nén (Token)</dt>
                          <dd className="text-right font-mono text-foreground">
                            {(ctx.threshold_tokens ?? 0).toLocaleString()} tokens
                          </dd>
                        </div>
                        <div className="flex justify-between gap-3 py-2">
                          <dt className="text-muted">Turn chưa nén / Tối đa</dt>
                          <dd className="text-right font-mono text-foreground">
                            {ctx.uncompacted_turns ?? 0} / {ctx.max_uncompacted_turns ?? 20}
                          </dd>
                        </div>
                        <div className="flex justify-between gap-3 py-2">
                          <dt className="text-muted">Cửa sổ giữ lại (keep_last_n_turns)</dt>
                          <dd className="text-right font-mono text-foreground">
                            {ctx.keep_last_n_turns ?? 4} turns
                          </dd>
                        </div>
                        <div className="flex justify-between gap-3 py-2">
                          <dt className="text-muted">Lần nén gần nhất</dt>
                          <dd className="text-right font-medium text-foreground">
                            {ctx.is_compacted
                              ? `v${ctx.checkpoint_version} (Turn ${ctx.compacted_turn})`
                              : 'Chưa có'}
                          </dd>
                        </div>
                      </dl>
                    </section>

                    <section className="min-w-0 rounded-xl border border-border-strong p-4 [overflow-wrap:anywhere]">
                      <h4 className="text-sm font-semibold text-foreground">
                        Trạng thái Compaction Checkpoint
                      </h4>
                      {cp ? (
                        <div className="mt-3 space-y-2 text-[13px] leading-relaxed">
                          <p className="text-foreground">
                            <span className="font-medium text-muted">Mục tiêu:</span> {cp.goal}
                          </p>
                          <div>
                            <span className="font-medium text-muted">Kỹ năng đã tóm tắt:</span>
                            <div className="mt-1 flex flex-wrap gap-1.5">
                              {cp.covered.map((c) => (
                                <span
                                  key={c.competency_id}
                                  className="rounded bg-secondary px-2 py-0.5 text-xs font-medium text-foreground"
                                >
                                  {c.competency_id} ({c.coverage})
                                </span>
                              ))}
                            </div>
                          </div>
                          {cp.open_item && (
                            <p className="text-foreground">
                              <span className="font-medium text-muted">Đang mở:</span>{' '}
                              {cp.open_item.question_id} · follow-up:{' '}
                              {cp.open_item.follow_ups_used}
                              {cp.open_item.pending_point ? ` — ${cp.open_item.pending_point}` : ''}
                            </p>
                          )}
                          {cp.do_not_repeat.length > 0 && (
                            <p className="text-muted">
                              <span className="font-medium">Đã hỏi (do_not_repeat):</span>{' '}
                              <span className="font-mono">{cp.do_not_repeat.join(', ')}</span>
                            </p>
                          )}
                        </div>
                      ) : (
                        <p className="mt-3 text-[13px] italic leading-relaxed text-muted">
                          Chưa phát sinh checkpoint. Hệ thống chỉ nén khi ngữ cảnh vượt ngưỡng
                          token hoặc số lượt chưa nén.
                        </p>
                      )}
                    </section>
                  </div>

                  <section className="rounded-xl border border-border-strong p-4">
                    <h4 className="text-sm font-semibold text-foreground">
                      Nhật ký gọi API &amp; Xử lý theo lượt
                    </h4>
                    {apiLogs.length === 0 ? (
                      <p className="mt-2 text-[13px] text-muted">Chưa có log nào được ghi nhận.</p>
                    ) : (
                      <div className="mt-3 max-h-96 overflow-auto">
                        <table className="w-full min-w-[640px] border-collapse text-left text-[13px]">
                          <thead className="sticky top-0 bg-surface">
                            <tr className="border-b border-border-strong text-muted">
                              <th className="py-2 pr-3 font-medium">Turn</th>
                              <th className="py-2 pr-3 font-medium">Action</th>
                              <th className="py-2 pr-3 font-medium">Loại / Bước</th>
                              <th className="py-2 pr-3 font-medium">Tokens (In / Out)</th>
                              <th className="py-2 pr-3 font-medium">Thời gian</th>
                              <th className="py-2 font-medium">Trạng thái</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-border-strong">
                            {[...apiLogs].reverse().map((entry, idx) => (
                              <tr key={`${entry.timestamp}-${idx}`}>
                                <td className="py-2 pr-3 font-mono text-muted">#{entry.turn}</td>
                                <td className="py-2 pr-3 font-medium text-foreground">
                                  {entry.action}
                                </td>
                                <td className="py-2 pr-3">
                                  <span
                                    className={`mr-1.5 rounded px-1.5 py-0.5 text-[11px] font-medium ${
                                      entry.kind === 'error'
                                        ? 'bg-danger-bg text-danger'
                                        : 'bg-secondary text-muted'
                                    }`}
                                  >
                                    {entry.kind}
                                  </span>
                                  <span className="font-mono text-foreground">{entry.name}</span>
                                </td>
                                <td className="py-2 pr-3 font-mono text-foreground">
                                  {entry.input_tokens > 0 || entry.output_tokens > 0
                                    ? `${entry.input_tokens.toLocaleString()} / ${entry.output_tokens.toLocaleString()}`
                                    : '—'}
                                </td>
                                <td className="py-2 pr-3 font-mono text-muted">
                                  {entry.duration_ms.toFixed(0)} ms
                                </td>
                                <td className="py-2">
                                  <span
                                    className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${
                                      entry.status === 'ok'
                                        ? 'bg-success-bg text-success'
                                        : 'bg-danger-bg text-danger'
                                    }`}
                                  >
                                    {entry.status}
                                  </span>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </section>
                </>
              )}
            </section>
          );
        })()
      )}
    </div>
  );
}
