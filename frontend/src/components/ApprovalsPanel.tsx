import { useCallback, useEffect, useState } from 'react';
import { Check, CheckCircle2, FileCheck2, ShieldAlert, X } from 'lucide-react';
import {
  apiGet,
  apiPost,
  type ApprovalRequest,
  type AuditChainVerification,
  type AuditEvent,
  type UserAccount,
} from '../api/client';

interface ApprovalsPanelProps {
  currentUser: UserAccount;
  onRefreshOverview: () => void;
}

export default function ApprovalsPanel({
  currentUser,
  onRefreshOverview,
}: ApprovalsPanelProps) {
  const [approvals, setApprovals] = useState<ApprovalRequest[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [verification, setVerification] = useState<AuditChainVerification | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [domainFilter, setDomainFilter] = useState<string>('');
  const [reviewNotes, setReviewNotes] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const canReview = ['executive', 'chief_of_staff', 'admin'].includes(
    currentUser.role.toLowerCase()
  );

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const appQuery = statusFilter ? `?status=${encodeURIComponent(statusFilter)}` : '';
      const audQuery = domainFilter ? `?domain=${encodeURIComponent(domainFilter)}` : '';
      const [apps, evts, verifyRes] = await Promise.all([
        apiGet<ApprovalRequest[]>(`/api/v1/approvals${appQuery}`),
        apiGet<AuditEvent[]>(`/api/v1/audit${audQuery}`),
        apiGet<AuditChainVerification>('/api/v1/audit/verify'),
      ]);
      setApprovals(apps);
      setAuditEvents(evts);
      setVerification(verifyRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load approvals and audit ledger.');
    } finally {
      setLoading(false);
    }
  }, [statusFilter, domainFilter]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleDecision(approvalId: string, decision: 'approve' | 'reject') {
    setError(null);
    setNotice(null);
    try {
      const updated = await apiPost<ApprovalRequest>(
        `/api/v1/approvals/${approvalId}/decision`,
        {
          decision,
          review_note: reviewNotes[approvalId] || '',
        }
      );
      setNotice(
        decision === 'approve'
          ? `Approved & executed '${updated.title}'.`
          : `Rejected '${updated.title}'. Target state reverted safely.`
      );
      await loadData();
      onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Approval decision failed.');
    }
  }

  async function handleVerifyChain() {
    setError(null);
    try {
      const res = await apiGet<AuditChainVerification>('/api/v1/audit/verify');
      setVerification(res);
      setNotice(
        res.valid
          ? `SHA-256 audit chain verified intact across ${res.total_events} event(s).`
          : `Audit chain broken at sequence #${res.broken_at_sequence}!`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Chain verification failed.');
    }
  }

  if (loading && approvals.length === 0 && auditEvents.length === 0) {
    return <div className="p-6 text-xs text-slate-500">Loading approvals &amp; audit ledger...</div>;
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

      {!canReview && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-800">
          Read-only RBAC mode: your role (&lsquo;{currentUser.role}&rsquo;) cannot approve or
          reject queued actions. Sign in as Executive or Chief of Staff to sign off.
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <FileCheck2 className="h-4 w-4 text-indigo-600" />
              <h2 className="text-sm font-semibold text-slate-900">
                Human-in-the-Loop Approvals ({approvals.length})
              </h2>
            </div>
            <select
              aria-label="Filter approvals by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs"
            >
              <option value="">All Statuses</option>
              <option value="pending">Pending</option>
              <option value="executed">Executed</option>
              <option value="rejected">Rejected</option>
            </select>
          </div>

          <div className="mt-4 space-y-3">
            {approvals.length === 0 ? (
              <p className="text-xs text-slate-500">No approval records match this filter.</p>
            ) : (
              approvals.map((app) => (
                <article
                  key={app.id}
                  className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="rounded bg-indigo-100 px-2 py-0.5 text-[10px] font-semibold uppercase text-indigo-800">
                        {app.domain}
                      </span>
                      <span
                        className={`rounded px-2 py-0.5 text-[10px] font-semibold uppercase ${
                          app.risk_level === 'high'
                            ? 'bg-rose-100 text-rose-800'
                            : 'bg-amber-100 text-amber-800'
                        }`}
                      >
                        {app.risk_level} risk
                      </span>
                      <span
                        className={`rounded px-2 py-0.5 text-[10px] font-semibold uppercase ${
                          app.status === 'executed'
                            ? 'bg-emerald-100 text-emerald-800'
                            : app.status === 'rejected'
                            ? 'bg-slate-200 text-slate-700'
                            : 'bg-amber-100 text-amber-900'
                        }`}
                      >
                        {app.status}
                      </span>
                    </div>
                    <span className="text-[11px] text-slate-500">{app.action_type}</span>
                  </div>

                  <h3 className="mt-2 font-semibold text-slate-900">{app.title}</h3>
                  <p className="mt-1 text-slate-600">{app.summary}</p>

                  <pre className="mt-2 max-h-28 overflow-auto rounded border border-slate-200 bg-white p-2 text-[11px] text-slate-700">
                    {JSON.stringify(app.payload_json, null, 2)}
                  </pre>

                  {app.status === 'pending' ? (
                    <div className="mt-3 space-y-2">
                      <input
                        type="text"
                        placeholder="Optional review note..."
                        aria-label={`Review note for ${app.title}`}
                        disabled={!canReview}
                        value={reviewNotes[app.id] || ''}
                        onChange={(e) =>
                          setReviewNotes((prev) => ({ ...prev, [app.id]: e.target.value }))
                        }
                        className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs disabled:opacity-60"
                      />
                      <div className="flex gap-2">
                        <button
                          type="button"
                          disabled={!canReview}
                          onClick={() => void handleDecision(app.id, 'approve')}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                        >
                          <Check className="h-3.5 w-3.5" /> Approve &amp; Execute
                        </button>
                        <button
                          type="button"
                          disabled={!canReview}
                          onClick={() => void handleDecision(app.id, 'reject')}
                          className="inline-flex items-center gap-1 rounded-lg border border-rose-300 bg-white px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-50"
                        >
                          <X className="h-3.5 w-3.5" /> Reject
                        </button>
                      </div>
                    </div>
                  ) : (
                    <p className="mt-2 text-[11px] text-slate-500">
                      Reviewed by {app.reviewed_by || 'System'}
                      {app.review_note ? ` — "${app.review_note}"` : ''}
                    </p>
                  )}
                </article>
              ))
            )}
          </div>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              {verification?.valid ? (
                <CheckCircle2 className="h-4 w-4 text-emerald-600" />
              ) : (
                <ShieldAlert className="h-4 w-4 text-rose-600" />
              )}
              <h2 className="text-sm font-semibold text-slate-900">
                Immutable SHA-256 Audit Ledger ({auditEvents.length})
              </h2>
            </div>
            <div className="flex items-center gap-2">
              <select
                aria-label="Filter audit events by domain"
                value={domainFilter}
                onChange={(e) => setDomainFilter(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-2 py-1 text-xs"
              >
                <option value="">All Domains</option>
                <option value="auth">auth</option>
                <option value="scheduling">scheduling</option>
                <option value="travel">travel</option>
                <option value="briefings">briefings</option>
                <option value="triage">triage</option>
                <option value="system">system</option>
              </select>
              <button
                type="button"
                onClick={() => void handleVerifyChain()}
                className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
              >
                Verify SHA-256 Chain
              </button>
            </div>
          </div>

          {verification && (
            <div
              className={`mt-3 rounded-lg border px-3 py-2 text-xs ${
                verification.valid
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                  : 'border-rose-200 bg-rose-50 text-rose-800'
              }`}
            >
              {verification.valid
                ? `Integrity Verified: ${verification.total_events} sequential event(s) linked via SHA-256.`
                : `Integrity Broken at #${verification.broken_at_sequence}: ${verification.reason || 'Hash mismatch'}`}
            </div>
          )}

          <div className="mt-4 space-y-2">
            {auditEvents.map((evt) => (
              <div
                key={evt.id}
                className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900">
                    #{evt.sequence} · {evt.event_type}
                  </span>
                  <span className="rounded bg-white px-2 py-0.5 text-[10px] font-medium uppercase text-slate-700">
                    {evt.domain}
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-slate-600">
                  Actor: {evt.actor} · Entity: {evt.entity_id}
                </p>
                <p className="mt-1 font-mono text-[10px] text-slate-500">
                  hash: {evt.event_hash.slice(0, 16)}… ← prev: {evt.previous_hash.slice(0, 12)}…
                </p>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
