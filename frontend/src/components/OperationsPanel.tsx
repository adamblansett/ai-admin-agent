import { useCallback, useEffect, useState } from 'react';
import { Activity, Play, PlugZap, RefreshCw } from 'lucide-react';
import {
  apiGet,
  apiGetText,
  apiPost,
  type BackgroundJobRun,
  type IntegrationChannelStatus,
  type UserAccount,
} from '../api/client';

interface OperationsPanelProps {
  currentUser: UserAccount;
  onRefreshOverview: () => void;
}

const JOB_CATALOG = [
  {
    name: 'sla_escalation_sweep',
    label: 'SLA Escalation Sweep',
    description: 'Re-evaluate inbox SLA breaches and prepare guarded drafts for urgent threads.',
  },
  {
    name: 'auto_premeeting_briefings',
    label: 'Auto Pre-Meeting Briefings',
    description: 'Synthesize cited dossiers for upcoming meetings within 48 hours.',
  },
  {
    name: 'travel_disruption_poll',
    label: 'Travel Disruption Poll',
    description: 'Query active travel adapter for flight advisories and update contingencies.',
  },
];

export default function OperationsPanel({
  currentUser,
  onRefreshOverview,
}: OperationsPanelProps) {
  const [channels, setChannels] = useState<IntegrationChannelStatus[]>([]);
  const [runs, setRuns] = useState<BackgroundJobRun[]>([]);
  const [metricsText, setMetricsText] = useState<string>('');
  const [runningJob, setRunningJob] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const canManageOps = ['executive', 'chief_of_staff', 'admin'].includes(
    currentUser.role.toLowerCase()
  );

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [statusList, jobRuns] = await Promise.all([
        apiGet<IntegrationChannelStatus[]>('/api/v1/integrations/status'),
        apiGet<BackgroundJobRun[]>('/api/v1/jobs/runs'),
      ]);
      setChannels(statusList);
      setRuns(jobRuns);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load operations workspace.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleRunJob(jobName: string) {
    setRunningJob(jobName);
    setError(null);
    setNotice(null);
    try {
      const run = await apiPost<BackgroundJobRun>(`/api/v1/jobs/run/${jobName}`);
      setNotice(`${run.job_name}: ${run.summary}`);
      await loadData();
      onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to execute ${jobName}.`);
    } finally {
      setRunningJob(null);
    }
  }

  async function handleFetchMetrics() {
    setError(null);
    try {
      const text = await apiGetText('/api/v1/metrics');
      setMetricsText(text);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to fetch Prometheus metrics.');
    }
  }

  if (loading && channels.length === 0) {
    return <div className="p-6 text-xs text-slate-500">Loading operations &amp; adapters...</div>;
  }

  return (
    <div className="space-y-6">
      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-800">
          {notice}
        </div>
      )}

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex items-center gap-2">
          <PlugZap className="h-4 w-4 text-indigo-600" />
          <h2 className="text-sm font-semibold text-slate-900">
            External Integration Adapters
          </h2>
        </div>
        <div className="mt-3 grid gap-3 sm:grid-cols-3">
          {channels.map((ch) => (
            <div
              key={ch.channel}
              className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs"
            >
              <div className="flex items-center justify-between">
                <span className="font-semibold uppercase text-slate-800">{ch.channel}</span>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                    ch.live_mode
                      ? 'bg-indigo-100 text-indigo-800'
                      : 'bg-slate-200 text-slate-700'
                  }`}
                >
                  {ch.provider}
                </span>
              </div>
              <p className="mt-1.5 text-[11px] text-slate-600">
                Status:{' '}
                <span className={ch.configured ? 'font-medium text-emerald-700' : 'text-amber-700'}>
                  {ch.configured ? 'Configured & Ready' : 'Missing Credentials'}
                </span>
              </p>
            </div>
          ))}
        </div>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-slate-900">
            Background Automation Sweeps
          </h2>
          {!canManageOps && (
            <span className="rounded bg-amber-100 px-2.5 py-1 text-[11px] font-medium text-amber-800">
              RBAC: Role &lsquo;{currentUser.role}&rsquo; cannot trigger automation sweeps
            </span>
          )}
        </div>

        <div className="mt-3 grid gap-3 md:grid-cols-3">
          {JOB_CATALOG.map((job) => (
            <div
              key={job.name}
              className="flex flex-col justify-between rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs"
            >
              <div>
                <h3 className="font-semibold text-slate-900">{job.label}</h3>
                <p className="mt-1 text-slate-600">{job.description}</p>
              </div>
              <button
                type="button"
                disabled={!canManageOps || runningJob !== null}
                onClick={() => void handleRunJob(job.name)}
                className="mt-3 inline-flex items-center justify-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                {runningJob === job.name ? 'Running...' : 'Run Sweep Now'}
              </button>
            </div>
          ))}
        </div>

        <div className="mt-5 border-t border-slate-200 pt-4">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Recent Job Executions ({runs.length})
            </h3>
            <button
              type="button"
              onClick={() => void loadData()}
              className="inline-flex items-center gap-1 text-xs font-medium text-slate-600 hover:text-slate-900"
            >
              <RefreshCw className="h-3 w-3" /> Refresh
            </button>
          </div>
          {runs.length === 0 ? (
            <p className="mt-2 text-xs text-slate-500">No background job runs recorded yet.</p>
          ) : (
            <div className="mt-2 space-y-2">
              {runs.map((run) => (
                <div
                  key={run.id}
                  className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">{run.job_name}</span>
                    <span className="rounded bg-emerald-100 px-2 py-0.5 text-[10px] font-semibold uppercase text-emerald-800">
                      {run.status} · {run.trigger}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-700">{run.summary}</p>
                  <p className="mt-1 text-[11px] text-slate-500">
                    Triggered by: {run.triggered_by} · {new Date(run.started_at).toLocaleString()}
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-indigo-600" />
            <h2 className="text-sm font-semibold text-slate-900">
              Prometheus Telemetry (/api/v1/metrics)
            </h2>
          </div>
          <button
            type="button"
            onClick={() => void handleFetchMetrics()}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Load Telemetry Snapshot
          </button>
        </div>
        {metricsText && (
          <pre className="mt-3 max-h-56 overflow-auto rounded-lg border border-slate-200 bg-slate-900 p-3 font-mono text-[11px] text-slate-100">
            {metricsText}
          </pre>
        )}
      </section>
    </div>
  );
}
