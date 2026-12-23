'use client';

import {
  ArrowLeft,
  BarChart3,
  ChevronRight,
  FolderKanban,
  Globe,
  ListChecks,
  RefreshCw,
  Users,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { PageHeader } from '@/components/ui/PageHeader';
import { SegmentedControl } from '@/components/ui/SegmentedControl';
import { ChartsSection } from './ChartsSection';
import { displayOwner, formatDateTime, formatInt, shortId } from './format';
import { SessionsTable, SessionTimelineView, UsersTable } from './HierarchyViews';
import { KpiStrip } from './KpiStrip';
import { RunInspector } from './RunInspector';
import { RunsLogPanel } from './RunsLogPanel';
import {
  actionKeys,
  actions,
  levels,
  type Action,
  type Focus,
  type Run,
  type SessionDetail,
  type SessionSummary,
  type Snapshot,
  type UserSummary,
} from './types';

type TopTab = 'overview' | 'users' | 'sessions' | 'runs';

type ScopeState =
  | { level: 'system' }
  | { level: 'user'; ownerId: string; email: string | null }
  | {
      level: 'session';
      ownerId: string;
      email: string | null;
      sessionId: string;
      sessionLabel: string;
    };

const dayOptions = [
  { value: '1', label: '24 giờ' },
  { value: '7', label: '7 ngày' },
  { value: '30', label: '30 ngày' },
] as const;

export function ObservabilityDashboard() {
  // Global filters
  const [days, setDays] = useState<'1' | '7' | '30'>('7');
  const [action, setAction] = useState<Action | ''>('');
  const [revision, setRevision] = useState(0);

  // Hierarchical drill-down scope
  const [scope, setScope] = useState<ScopeState>({ level: 'system' });
  const [tab, setTab] = useState<TopTab>('overview');

  // Flat runs log filters
  const [focus, setFocus] = useState<Focus>('all');
  const [selectedTool, setSelectedTool] = useState('');
  const [selectedModel, setSelectedModel] = useState('');
  const [selectedReason, setSelectedReason] = useState('');
  const [page, setPage] = useState(1);

  // Users & Sessions table filters
  const [userSearch, setUserSearch] = useState('');
  const [userSort, setUserSort] = useState<
    'last_active' | 'runs' | 'tokens' | 'errors' | 'latency'
  >('last_active');
  const [sessionSearch, setSessionSearch] = useState('');
  const [sessionStatus, setSessionStatus] = useState('');
  const [sessionSort, setSessionSort] = useState<
    'recent' | 'tokens' | 'errors' | 'latency' | 'runs'
  >('recent');

  // Data states
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [snapshotLoading, setSnapshotLoading] = useState(true);
  const [snapshotError, setSnapshotError] = useState(false);

  const [users, setUsers] = useState<UserSummary[]>([]);
  const [usersLoading, setUsersLoading] = useState(false);

  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [sessionsLoading, setSessionsLoading] = useState(false);

  const [sessionDetail, setSessionDetail] = useState<SessionDetail | null>(null);
  const [sessionDetailLoading, setSessionDetailLoading] = useState(false);

  // Active inspected turn/run drawer
  const [inspectedRun, setInspectedRun] = useState<Run | null>(null);

  const scopeOwnerId = scope.level === 'system' ? '' : scope.ownerId;
  const scopeSessionId = scope.level === 'session' ? scope.sessionId : '';

  // 1. Load main scoped snapshot (/api/v1/observability)
  useEffect(() => {
    const controller = new AbortController();
    setSnapshotLoading(true);
    const params = new URLSearchParams({ days, focus, page: String(page) });
    if (action) params.set('action', action);
    if (selectedTool) params.set('tool', selectedTool);
    if (selectedModel) params.set('model', selectedModel);
    if (selectedReason) params.set('reason', selectedReason);
    if (scopeOwnerId) params.set('owner_id', scopeOwnerId);
    if (scopeSessionId) params.set('session_id', scopeSessionId);

    fetch(`/api/v1/observability?${params}`, { signal: controller.signal })
      .then(async (res) => {
        if (!res.ok) throw new Error(String(res.status));
        const data: Snapshot = await res.json();
        if (!controller.signal.aborted) {
          setSnapshot(data);
          setSnapshotError(false);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setSnapshotError(true);
      })
      .finally(() => {
        if (!controller.signal.aborted) setSnapshotLoading(false);
      });

    return () => controller.abort();
  }, [
    days,
    action,
    focus,
    selectedTool,
    selectedModel,
    selectedReason,
    page,
    scopeOwnerId,
    scopeSessionId,
    revision,
  ]);

  // 2. Load users hierarchy when on System level (for counts + Users tab)
  useEffect(() => {
    if (scope.level !== 'system') return;
    const controller = new AbortController();
    setUsersLoading(true);
    const params = new URLSearchParams({ days, sort: userSort });
    if (userSearch.trim()) params.set('search', userSearch.trim());

    fetch(`/api/v1/observability/users?${params}`, { signal: controller.signal })
      .then(async (res) => {
        if (!res.ok) throw new Error(String(res.status));
        const data = await res.json();
        if (!controller.signal.aborted) setUsers(data.users ?? []);
      })
      .catch(() => {
        if (!controller.signal.aborted) setUsers([]);
      })
      .finally(() => {
        if (!controller.signal.aborted) setUsersLoading(false);
      });

    return () => controller.abort();
  }, [scope.level, days, userSearch, userSort, revision]);

  // 3. Load sessions hierarchy when on System or User level
  useEffect(() => {
    if (scope.level === 'session') return;
    const controller = new AbortController();
    setSessionsLoading(true);
    const params = new URLSearchParams({ days, sort: sessionSort });
    if (scopeOwnerId) params.set('owner_id', scopeOwnerId);
    if (sessionStatus) params.set('status', sessionStatus);
    if (sessionSearch.trim()) params.set('search', sessionSearch.trim());

    fetch(`/api/v1/observability/sessions?${params}`, { signal: controller.signal })
      .then(async (res) => {
        if (!res.ok) throw new Error(String(res.status));
        const data = await res.json();
        if (!controller.signal.aborted) setSessions(data.sessions ?? []);
      })
      .catch(() => {
        if (!controller.signal.aborted) setSessions([]);
      })
      .finally(() => {
        if (!controller.signal.aborted) setSessionsLoading(false);
      });

    return () => controller.abort();
  }, [scope.level, scopeOwnerId, days, sessionStatus, sessionSearch, sessionSort, revision]);

  // 4. Load full session detail & chronological turns when drilled into a Session
  useEffect(() => {
    if (scope.level !== 'session') {
      setSessionDetail(null);
      return;
    }
    const controller = new AbortController();
    setSessionDetailLoading(true);

    fetch(`/api/v1/observability/sessions/${encodeURIComponent(scope.sessionId)}/runs`, {
      signal: controller.signal,
    })
      .then(async (res) => {
        if (!res.ok) throw new Error(String(res.status));
        const data: SessionDetail = await res.json();
        if (!controller.signal.aborted) setSessionDetail(data);
      })
      .catch(() => {
        if (!controller.signal.aborted) setSessionDetail(null);
      })
      .finally(() => {
        if (!controller.signal.aborted) setSessionDetailLoading(false);
      });

    return () => controller.abort();
  }, [scope, revision]);

  function handleSelectFocus(nextFocus: Focus, tool = '') {
    setFocus(nextFocus);
    setSelectedTool(tool);
    setSelectedModel('');
    setSelectedReason('');
    setPage(1);
    if (scope.level !== 'session') {
      setTab('runs');
    }
  }

  function drillIntoUser(user: UserSummary) {
    setScope({ level: 'user', ownerId: user.owner_id, email: user.email });
    setTab('sessions');
    setFocus('all');
    setSelectedTool('');
    setPage(1);
  }

  function drillIntoSession(session: SessionSummary) {
    const label = `${session.role || 'Phiên'} · ${levels[session.level] ?? session.level}`;
    setScope({
      level: 'session',
      ownerId: session.owner_id,
      email: session.owner_email,
      sessionId: session.session_id,
      sessionLabel: label,
    });
    setFocus('all');
    setSelectedTool('');
    setPage(1);
  }

  function jumpToSystem() {
    setScope({ level: 'system' });
    setFocus('all');
    setSelectedTool('');
    setPage(1);
  }

  function jumpToUserFromSession() {
    if (scope.level !== 'session') return;
    setScope({ level: 'user', ownerId: scope.ownerId, email: scope.email });
    setTab('sessions');
    setFocus('all');
    setPage(1);
  }

  function jumpToApprovals() {
    setSessionStatus('awaiting_approval');
    setTab('sessions');
  }

  // Use sessionDetail's exact summary when inside a session so all-time session turns match the KPI cards.
  const activeSummary =
    scope.level === 'session' && sessionDetail
      ? sessionDetail.summary
      : (snapshot?.summary ?? null);
  const activeLatencyByAction =
    scope.level === 'session' && sessionDetail
      ? sessionDetail.latency_breakdown.by_action
      : (snapshot?.latency_breakdown?.by_action ?? {});
  const activeToolMetrics =
    scope.level === 'session' && sessionDetail
      ? sessionDetail.tool_metrics
      : (snapshot?.tool_metrics ?? []);

  const isLoading = snapshotLoading || usersLoading || sessionsLoading || sessionDetailLoading;

  const availableTabs: { id: TopTab; label: string; count?: number; icon: typeof BarChart3 }[] =
    scope.level === 'system'
      ? [
          { id: 'overview', label: 'Tổng quan & Biểu đồ', icon: BarChart3 },
          { id: 'users', label: 'Người dùng', count: users.length, icon: Users },
          { id: 'sessions', label: 'Phiên phỏng vấn', count: sessions.length, icon: FolderKanban },
          {
            id: 'runs',
            label: 'Nhật ký lượt chạy',
            count: snapshot?.summary.total,
            icon: ListChecks,
          },
        ]
      : scope.level === 'user'
        ? [
            {
              id: 'sessions',
              label: 'Phiên của người dùng',
              count: sessions.length,
              icon: FolderKanban,
            },
            { id: 'overview', label: 'Biểu đồ người dùng', icon: BarChart3 },
            {
              id: 'runs',
              label: 'Tất cả lượt chạy',
              count: snapshot?.summary.total,
              icon: ListChecks,
            },
          ]
        : [];

  return (
    <>
      <PageHeader
        title="Dashboard Giám sát Agent"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <div className="w-52">
              <SegmentedControl
                label="Khoảng thời gian"
                options={dayOptions}
                value={days}
                onChange={(val) => {
                  setDays(val);
                  setPage(1);
                }}
              />
            </div>
            {scope.level !== 'session' && (
              <select
                aria-label="Lọc theo tác vụ"
                value={action}
                onChange={(e) => {
                  setAction(e.target.value as Action | '');
                  setPage(1);
                }}
                className="min-h-11 rounded-full border border-border-strong bg-surface px-4 text-sm font-medium text-foreground outline-none focus:border-primary focus:ring-2 focus:ring-focus-ring"
              >
                <option value="">Tất cả tác vụ</option>
                {actionKeys.map((key) => (
                  <option key={key} value={key}>
                    {actions[key]}
                  </option>
                ))}
              </select>
            )}
            <button
              type="button"
              onClick={() => setRevision((v) => v + 1)}
              disabled={isLoading}
              className="ui-btn ui-btn-secondary"
            >
              <RefreshCw
                aria-hidden="true"
                className={`size-4 ${isLoading ? 'motion-safe:animate-spin' : ''}`}
              />
              Làm mới
            </button>
          </div>
        }
      />
      <main className="mx-auto w-full max-w-7xl space-y-5 px-4 pb-20 pt-6 sm:px-6 sm:pt-8">
        {/* Hierarchical Breadcrumb & Live Status Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-border-strong bg-surface px-4 py-2.5 text-xs">
          <nav
            aria-label="Điều hướng phân cấp"
            className="flex flex-wrap items-center gap-1.5 font-medium"
          >
            {scope.level !== 'system' && (
              <button
                type="button"
                onClick={scope.level === 'session' ? jumpToUserFromSession : jumpToSystem}
                className="mr-1 inline-flex items-center gap-1 rounded-lg border border-border-strong bg-background px-2 py-1 text-xs font-semibold text-foreground hover:bg-item-hover"
              >
                <ArrowLeft className="size-3.5" aria-hidden="true" />
                Quay lại
              </button>
            )}
            <button
              type="button"
              onClick={jumpToSystem}
              aria-current={scope.level === 'system' ? 'page' : undefined}
              className={`inline-flex min-h-8 items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                scope.level === 'system'
                  ? 'border-primary bg-primary-light text-primary'
                  : 'border-border-strong bg-background text-foreground hover:border-primary hover:bg-item-hover hover:text-primary'
              }`}
            >
              <Globe className="size-3.5" aria-hidden="true" />
              Toàn hệ thống
            </button>

            {scope.level !== 'system' && (
              <>
                <ChevronRight className="size-3.5 text-muted" aria-hidden="true" />
                <button
                  type="button"
                  onClick={scope.level === 'session' ? jumpToUserFromSession : undefined}
                  className={`rounded-md px-1.5 py-0.5 ${
                    scope.level === 'user'
                      ? 'font-bold text-primary'
                      : 'text-muted hover:text-foreground hover:underline'
                  }`}
                >
                  {displayOwner(scope.email, scope.ownerId)}
                </button>
              </>
            )}

            {scope.level === 'session' && (
              <>
                <ChevronRight className="size-3.5 text-muted" aria-hidden="true" />
                <span className="rounded-md px-1.5 py-0.5 font-bold text-primary">
                  {scope.sessionLabel} ({shortId(scope.sessionId, 8)})
                </span>
              </>
            )}
          </nav>

          <div className="flex flex-wrap items-center gap-3 text-muted tabular-nums">
            {scope.level === 'system' && (
              <span>
                <strong className="text-foreground">{formatInt(users.length)}</strong> người dùng ·{' '}
                <strong className="text-foreground">{formatInt(sessions.length)}</strong> phiên
              </span>
            )}
            {snapshot && <span>Cập nhật {formatDateTime(snapshot.updated_at)}</span>}
          </div>
        </div>

        {/* Error Alert */}
        {!snapshotLoading && snapshotError && (
          <div
            role="alert"
            className="rounded-2xl border border-warning bg-warning-bg px-4 py-3 text-sm text-warning"
          >
            {snapshot
              ? 'Cập nhật mới thất bại. Số liệu đang hiển thị lấy từ lần tải gần nhất.'
              : 'Chưa tải được dữ liệu từ backend. Hãy kiểm tra kết nối và nhấn Làm mới.'}
          </div>
        )}

        {/* THE 5 CORE METRICS ON ONE PAGE (Always visible & scoped to System / User / Session) */}
        {activeSummary ? (
          <KpiStrip
            summary={activeSummary}
            latencyByAction={activeLatencyByAction}
            toolMetrics={activeToolMetrics}
            activeFocus={tab === 'runs' ? focus : undefined}
            onSelectFocus={handleSelectFocus}
          />
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
            {Array.from({ length: 5 }).map((_, i) => (
              <div
                key={i}
                className="h-36 animate-pulse rounded-2xl border border-border-strong bg-surface"
              />
            ))}
          </div>
        )}

        {/* Workspace Tabs (System / User level) */}
        {scope.level !== 'session' && (
          <div
            role="tablist"
            aria-label="Chế độ xem phân cấp"
            className="flex flex-wrap gap-1.5 border-b border-border-strong pb-2"
          >
            {availableTabs.map(({ id, label, count, icon: Icon }) => {
              const selected = tab === id;
              return (
                <button
                  key={id}
                  role="tab"
                  type="button"
                  aria-selected={selected}
                  onClick={() => setTab(id)}
                  className={`inline-flex min-h-10 items-center gap-2 rounded-xl px-3.5 py-2 text-sm font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
                    selected
                      ? 'bg-primary text-primary-foreground'
                      : 'bg-surface text-muted hover:bg-surface-hover hover:text-foreground'
                  }`}
                >
                  <Icon className="size-4" aria-hidden="true" />
                  <span>{label}</span>
                  {count !== undefined && (
                    <span
                      className={`rounded-full px-2 py-0.5 text-xs tabular-nums ${
                        selected
                          ? 'bg-primary-foreground/20 text-primary-foreground'
                          : 'bg-secondary text-foreground'
                      }`}
                    >
                      {formatInt(count)}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        )}

        {/* Active View Body */}
        {scope.level === 'session' ? (
          <SessionTimelineView
            detail={sessionDetail}
            loading={sessionDetailLoading}
            onInspectRun={setInspectedRun}
          />
        ) : tab === 'overview' && snapshot ? (
          <ChartsSection
            snapshot={snapshot}
            selectedAction={action}
            onSelectFocus={handleSelectFocus}
            onJumpToApprovals={jumpToApprovals}
          />
        ) : tab === 'users' && scope.level === 'system' ? (
          <UsersTable
            users={users}
            loading={usersLoading}
            search={userSearch}
            sort={userSort}
            onSearchChange={setUserSearch}
            onSortChange={setUserSort}
            onSelectUser={drillIntoUser}
          />
        ) : tab === 'sessions' ? (
          <SessionsTable
            sessions={sessions}
            loading={sessionsLoading}
            hideOwnerColumn={scope.level === 'user'}
            statusFilter={sessionStatus}
            search={sessionSearch}
            sort={sessionSort}
            onStatusChange={setSessionStatus}
            onSearchChange={setSessionSearch}
            onSortChange={setSessionSort}
            onSelectSession={drillIntoSession}
          />
        ) : (
          <RunsLogPanel
            snapshot={snapshot}
            loading={snapshotLoading}
            error={snapshotError}
            focus={focus}
            selectedTool={selectedTool}
            selectedModel={selectedModel}
            selectedReason={selectedReason}
            onSelectFocus={handleSelectFocus}
            onModelChange={(val) => {
              setSelectedModel(val);
              setPage(1);
            }}
            onReasonChange={(val) => {
              setSelectedReason(val);
              setPage(1);
            }}
            onPageChange={setPage}
            onInspectRun={setInspectedRun}
          />
        )}

        {/* Slide-over Level 4 Inspector for any clicked Turn/Run */}
        {inspectedRun && <RunInspector run={inspectedRun} onClose={() => setInspectedRun(null)} />}
      </main>
    </>
  );
}
