import {
  AlertTriangle,
  ArrowRight,
  CalendarClock,
  CheckCircle2,
  Cpu,
  FileText,
  Inbox,
  Plane,
  ShieldCheck,
} from 'lucide-react';
import type { OverviewMetrics } from '../api/client';

export type WorkspaceTab =
  | 'overview'
  | 'scheduling'
  | 'travel'
  | 'briefings'
  | 'triage'
  | 'operations'
  | 'approvals';

interface OverviewPanelProps {
  overview: OverviewMetrics | null;
  offline: boolean;
  onNavigate: (tab: WorkspaceTab) => void;
}

const CAPABILITY_CARDS: Array<{
  tab: WorkspaceTab;
  title: string;
  summary: string;
  buttonLabel: string;
}> = [
  {
    tab: 'scheduling',
    title: 'Executive Scheduling',
    summary: 'Time-zone aware calendar conflict resolution and priority block protection.',
    buttonLabel: 'Open Scheduling',
  },
  {
    tab: 'travel',
    title: 'Travel Logistics',
    summary: 'Itinerary assembly, policy-compliant fare comparison, and disruption contingency plans.',
    buttonLabel: 'Open Travel',
  },
  {
    tab: 'briefings',
    title: 'Meeting Briefings',
    summary: 'Pre-meeting dossiers combining attendee history, open action items, and shared docs.',
    buttonLabel: 'Open Briefings',
  },
  {
    tab: 'triage',
    title: 'Correspondence Triage',
    summary: 'Inbox classification, SLA follow-up reminders, and human-reviewed reply drafts.',
    buttonLabel: 'Open Triage',
  },
];

export default function OverviewPanel({ overview, offline, onNavigate }: OverviewPanelProps) {
  return (
    <div className="space-y-6">
      {overview && (
        <section aria-label="Executive KPIs" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500">
              <span>Calendar &amp; Conflicts</span>
              <CalendarClock className="h-4 w-4 text-indigo-600" />
            </div>
            <div className="mt-2 flex items-baseline gap-2">
              <span className="text-2xl font-bold text-slate-900">
                {overview.upcoming_events_count}
              </span>
              <span className="text-xs text-slate-500">active events ({overview.executive_timezone})</span>
            </div>
            <p className="mt-1 text-xs font-medium text-amber-700">
              {overview.scheduling_conflicts_count} conflict alert(s) detected
            </p>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500">
              <span>Travel &amp; Disruptions</span>
              <Plane className="h-4 w-4 text-indigo-600" />
            </div>
            <div className="mt-2 flex items-baseline gap-2">
              <span className="text-2xl font-bold text-slate-900">
                {overview.itineraries_count}
              </span>
              <span className="text-xs text-slate-500">tracked itineraries</span>
            </div>
            <p className="mt-1 text-xs font-medium text-amber-700">
              {overview.active_disruptions_count} active disruption advisory
            </p>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500">
              <span>Briefings &amp; Citations</span>
              <FileText className="h-4 w-4 text-indigo-600" />
            </div>
            <div className="mt-2 flex items-baseline gap-2">
              <span className="text-2xl font-bold text-slate-900">
                {overview.briefings_count}
              </span>
              <span className="text-xs text-slate-500">dossiers ready</span>
            </div>
            <p className="mt-1 text-xs text-slate-600">
              Grounded by {overview.context_documents_count} indexed context documents
            </p>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500">
              <span>Correspondence &amp; SLAs</span>
              <Inbox className="h-4 w-4 text-indigo-600" />
            </div>
            <div className="mt-2 flex items-baseline gap-2">
              <span className="text-2xl font-bold text-slate-900">
                {overview.open_messages_count}
              </span>
              <span className="text-xs text-slate-500">open inbox threads</span>
            </div>
            <p className="mt-1 text-xs font-medium text-rose-700">
              {overview.sla_breached_count} SLA deadline(s) breached
            </p>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500">
              <span>HITL Approval Queue</span>
              <AlertTriangle className="h-4 w-4 text-amber-600" />
            </div>
            <div className="mt-2 flex items-baseline gap-2">
              <span className="text-2xl font-bold text-slate-900">
                {overview.pending_approvals_count}
              </span>
              <span className="text-xs text-slate-500">pending human sign-off</span>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('approvals')}
              className="mt-1 inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-700"
            >
              Review queue <ArrowRight className="h-3 w-3" />
            </button>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="flex items-center justify-between text-xs font-medium text-slate-500">
              <span>Audit Chain Integrity</span>
              <CheckCircle2
                className={`h-4 w-4 ${
                  overview.audit_chain_valid ? 'text-emerald-600' : 'text-rose-600'
                }`}
              />
            </div>
            <div className="mt-2 flex items-baseline gap-2">
              <span className="text-2xl font-bold text-slate-900">
                {overview.audit_events_count}
              </span>
              <span className="text-xs text-slate-500">hash-chained events</span>
            </div>
            <p
              className={`mt-1 text-xs font-medium ${
                overview.audit_chain_valid ? 'text-emerald-700' : 'text-rose-700'
              }`}
            >
              {overview.audit_chain_valid
                ? 'SHA-256 Chain Verified'
                : 'Audit Integrity Alert'}
            </p>
          </div>
        </section>
      )}

      {offline && !overview && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-800">
          Backend API unreachable. Displaying workspace capability overview in offline preview mode.
        </div>
      )}

      <section className="grid gap-4 sm:grid-cols-2">
        {CAPABILITY_CARDS.map((item) => (
          <article
            key={item.title}
            className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
          >
            <div>
              <h2 className="text-sm font-semibold text-slate-900">{item.title}</h2>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-600">{item.summary}</p>
            </div>
            <div className="mt-4">
              <button
                type="button"
                onClick={() => onNavigate(item.tab)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-700"
              >
                {item.buttonLabel}
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </article>
        ))}
      </section>

      <section className="grid gap-4 sm:grid-cols-2">
        <div className="flex items-start gap-3 rounded-xl border border-slate-200 bg-white p-5">
          <Cpu className="mt-0.5 h-5 w-5 shrink-0 text-indigo-600" />
          <div>
            <h3 className="text-sm font-semibold text-slate-900">Local-First LLM Routing</h3>
            <p className="mt-1 text-xs text-slate-600">
              Supports offline deterministic mock execution, local Ollama inference, and guarded
              cloud fallback with automatic outbound PII redaction.
            </p>
          </div>
        </div>
        <div className="flex items-start gap-3 rounded-xl border border-slate-200 bg-white p-5">
          <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />
          <div>
            <h3 className="text-sm font-semibold text-slate-900">Production Security Baseline</h3>
            <p className="mt-1 text-xs text-slate-600">
              Ships with fail-fast production secret validation, ASGI security headers, SHA-256
              audit chaining, and human-in-the-loop review boundaries.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}
