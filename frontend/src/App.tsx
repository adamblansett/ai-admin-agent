import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  CalendarClock,
  Cog,
  FileCheck2,
  FileText,
  Inbox,
  LayoutDashboard,
  LogOut,
  Plane,
  ShieldCheck,
} from 'lucide-react';
import {
  apiGet,
  clearAuthToken,
  getAuthToken,
  type HealthStatus,
  type OverviewMetrics,
  type TokenResponse,
  type UserAccount,
} from './api/client';
import ApprovalsPanel from './components/ApprovalsPanel';
import AuthGate from './components/AuthGate';
import BriefingsPanel from './components/BriefingsPanel';
import OperationsPanel from './components/OperationsPanel';
import OverviewPanel, { type WorkspaceTab } from './components/OverviewPanel';
import SchedulingPanel from './components/SchedulingPanel';
import TravelPanel from './components/TravelPanel';
import TriagePanel from './components/TriagePanel';

export default function App() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [currentUser, setCurrentUser] = useState<UserAccount | null>(null);
  const [overview, setOverview] = useState<OverviewMetrics | null>(null);
  const [offline, setOffline] = useState(false);
  const [activeTab, setActiveTab] = useState<WorkspaceTab>('overview');

  const refreshOverview = useCallback(async () => {
    try {
      const metrics = await apiGet<OverviewMetrics>('/api/v1/overview');
      setOverview(metrics);
    } catch {
      // Keep prior overview state if transient fetch fails
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function bootstrap() {
      try {
        const response = await fetch('/api/v1/health');
        if (!response.ok) {
          if (!cancelled) setOffline(true);
          return;
        }
        const payload = (await response.json()) as HealthStatus;
        if (!cancelled) {
          setHealth(payload);
          setOffline(false);
        }

        if (getAuthToken()) {
          try {
            const me = await apiGet<UserAccount>('/api/v1/auth/me');
            if (!cancelled) {
              setCurrentUser(me);
            }
            const metrics = await apiGet<OverviewMetrics>('/api/v1/overview');
            if (!cancelled) {
              setOverview(metrics);
            }
          } catch {
            clearAuthToken();
            if (!cancelled) {
              setCurrentUser(null);
            }
          }
        }
      } catch {
        if (!cancelled) setOffline(true);
      }
    }
    void bootstrap();
    return () => {
      cancelled = true;
    };
  }, []);

  function handleAuthenticated(auth: TokenResponse) {
    setCurrentUser(auth.user);
    setActiveTab('overview');
    void refreshOverview();
  }

  function handleSignOut() {
    clearAuthToken();
    setCurrentUser(null);
    setOverview(null);
    setActiveTab('overview');
  }

  const tabs: Array<{
    id: WorkspaceTab;
    label: string;
    icon: typeof LayoutDashboard;
    badge?: number;
  }> = [
    { id: 'overview', label: 'Overview', icon: LayoutDashboard },
    { id: 'scheduling', label: 'Scheduling', icon: CalendarClock },
    { id: 'travel', label: 'Travel', icon: Plane },
    { id: 'briefings', label: 'Briefings', icon: FileText },
    { id: 'triage', label: 'Triage', icon: Inbox },
    { id: 'operations', label: 'Operations', icon: Cog },
    {
      id: 'approvals',
      label: 'Approvals & Audit',
      icon: FileCheck2,
      badge: overview?.pending_approvals_count,
    },
  ];

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-5">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-indigo-600">
              Autonomous AI Operations Workspace
            </p>
            <h1 className="mt-1 text-2xl font-bold tracking-tight text-slate-900">
              AI Administrative Agent
            </h1>
            <p className="mt-1 text-sm text-slate-600">
              Open-source, self-hosted AI administrative agent platform for executive scheduling,
              travel logistics, meeting briefing preparation, and correspondence triage.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {health?.pii_redaction_enabled && (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-medium text-emerald-700">
                <ShieldCheck className="h-3.5 w-3.5" />
                Cloud PII Redaction Active
              </span>
            )}
            <div className="flex items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3.5 py-1.5 text-xs font-medium">
              <Activity
                className={`h-3.5 w-3.5 ${
                  health?.status === 'ok'
                    ? 'text-emerald-600'
                    : offline
                    ? 'text-amber-600'
                    : 'text-slate-400'
                }`}
              />
              <span>
                {health?.status === 'ok'
                  ? `API Healthy (${health.llm_provider})`
                  : offline
                  ? 'Offline Starter Preview'
                  : 'Checking API...'}
              </span>
            </div>
            {currentUser && (
              <div className="flex items-center gap-2 rounded-full border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs">
                <span className="font-semibold text-indigo-900">
                  {currentUser.name} ({currentUser.role})
                </span>
                <button
                  type="button"
                  onClick={handleSignOut}
                  aria-label="Sign out"
                  className="inline-flex items-center gap-1 text-indigo-700 hover:text-indigo-900"
                >
                  <LogOut className="h-3.5 w-3.5" />
                </button>
              </div>
            )}
          </div>
        </div>

        {currentUser && (
          <nav
            aria-label="Workspace Sections"
            className="mx-auto flex max-w-6xl gap-1 overflow-x-auto px-6"
          >
            {tabs.map((tab) => {
              const Icon = tab.icon;
              const active = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setActiveTab(tab.id)}
                  className={`inline-flex items-center gap-2 whitespace-nowrap border-b-2 px-4 py-3 text-xs font-semibold transition ${
                    active
                      ? 'border-indigo-600 text-indigo-600'
                      : 'border-transparent text-slate-600 hover:border-slate-300 hover:text-slate-900'
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  <span>{tab.label}</span>
                  {tab.badge !== undefined && tab.badge > 0 && (
                    <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-800">
                      {tab.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        )}
      </header>

      <main className="mx-auto max-w-6xl px-6 py-8">
        {!currentUser ? (
          <AuthGate offline={offline} onAuthenticated={handleAuthenticated} />
        ) : (
          <>
            {activeTab === 'overview' && (
              <OverviewPanel
                overview={overview}
                offline={offline}
                onNavigate={(tab) => setActiveTab(tab)}
              />
            )}
            {activeTab === 'scheduling' && (
              <SchedulingPanel onRefreshOverview={() => void refreshOverview()} />
            )}
            {activeTab === 'travel' && (
              <TravelPanel onRefreshOverview={() => void refreshOverview()} />
            )}
            {activeTab === 'briefings' && (
              <BriefingsPanel onRefreshOverview={() => void refreshOverview()} />
            )}
            {activeTab === 'triage' && (
              <TriagePanel onRefreshOverview={() => void refreshOverview()} />
            )}
            {activeTab === 'operations' && (
              <OperationsPanel
                currentUser={currentUser}
                onRefreshOverview={() => void refreshOverview()}
              />
            )}
            {activeTab === 'approvals' && (
              <ApprovalsPanel
                currentUser={currentUser}
                onRefreshOverview={() => void refreshOverview()}
              />
            )}
          </>
        )}
      </main>
    </div>
  );
}
