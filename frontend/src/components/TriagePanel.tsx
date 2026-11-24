import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { Archive, Clock, Mail, Send, Sparkles } from 'lucide-react';
import { apiGet, apiPost, type InboxMessage } from '../api/client';

interface TriagePanelProps {
  onRefreshOverview: () => void;
}

const PRIORITY_STYLES: Record<string, string> = {
  p0_critical: 'bg-rose-100 text-rose-800 border-rose-200',
  p1_high: 'bg-amber-100 text-amber-800 border-amber-200',
  p2_normal: 'bg-slate-100 text-slate-800 border-slate-200',
  p3_low: 'bg-slate-50 text-slate-600 border-slate-200',
};

export default function TriagePanel({ onRefreshOverview }: TriagePanelProps) {
  const [messages, setMessages] = useState<InboxMessage[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [priorityFilter, setPriorityFilter] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Draft editor state
  const [draftSubject, setDraftSubject] = useState('');
  const [draftReply, setDraftReply] = useState('');
  const [drafting, setDrafting] = useState(false);

  // Ingest inbound email form
  const [senderName, setSenderName] = useState('');
  const [senderEmail, setSenderEmail] = useState('');
  const [subject, setSubject] = useState('');
  const [body, setBody] = useState('');

  const loadMessages = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const qs = priorityFilter ? `?priority=${encodeURIComponent(priorityFilter)}` : '';
      const rows = await apiGet<InboxMessage[]>(`/api/v1/triage/messages${qs}`);
      setMessages(rows);
      setSelectedId((prev) => {
        if (prev && rows.some((r) => r.id === prev)) return prev;
        return rows[0]?.id || null;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load inbox messages.');
    } finally {
      setLoading(false);
    }
  }, [priorityFilter]);

  useEffect(() => {
    void loadMessages();
  }, [loadMessages]);

  const activeMessage = messages.find((m) => m.id === selectedId) || messages[0] || null;

  useEffect(() => {
    if (activeMessage) {
      setDraftSubject(activeMessage.draft_subject || `Re: ${activeMessage.subject}`);
      setDraftReply(activeMessage.draft_reply || '');
    }
  }, [activeMessage?.id, activeMessage?.draft_reply, activeMessage?.draft_subject]);

  async function handleIngest(e: FormEvent) {
    e.preventDefault();
    if (!senderName.trim() || !senderEmail.trim() || !subject.trim() || !body.trim()) return;
    setError(null);
    setNotice(null);
    try {
      const created = await apiPost<InboxMessage>('/api/v1/triage/messages', {
        sender_name: senderName.trim(),
        sender_email: senderEmail.trim(),
        subject: subject.trim(),
        body: body.trim(),
      });
      setSenderName('');
      setSenderEmail('');
      setSubject('');
      setBody('');
      setNotice(`Ingested and classified as ${created.priority.toUpperCase()} (${created.category}).`);
      await loadMessages();
      setSelectedId(created.id);
      onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to ingest email.');
    }
  }

  async function handleGenerateDraft() {
    if (!activeMessage) return;
    setDrafting(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiPost<InboxMessage>(
        `/api/v1/triage/messages/${activeMessage.id}/draft`,
        { tone: 'executive_concise' }
      );
      setDraftSubject(updated.draft_subject || `Re: ${updated.subject}`);
      setDraftReply(updated.draft_reply || '');
      setNotice(
        `Generated guarded reply via ${updated.llm_provider_used}. Message stays unsent until approved.`
      );
      await loadMessages();
      onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Draft synthesis failed.');
    } finally {
      setDrafting(false);
    }
  }

  async function handleRequestSendApproval() {
    if (!activeMessage) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await apiPost<InboxMessage>(
        `/api/v1/triage/messages/${activeMessage.id}/request-send`,
        {
          draft_subject: draftSubject,
          draft_reply: draftReply,
        }
      );
      setNotice(`Queued reply for '${updated.subject}' in Human-in-the-Loop Approvals.`);
      await loadMessages();
      onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to queue send approval.');
    }
  }

  async function handleArchive(messageId: string) {
    setError(null);
    try {
      await apiPost<InboxMessage>(`/api/v1/triage/messages/${messageId}/archive`);
      setNotice('Message archived.');
      await loadMessages();
      onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to archive message.');
    }
  }

  if (loading && messages.length === 0) {
    return <div className="p-6 text-xs text-slate-500">Loading correspondence triage...</div>;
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

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6">
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-slate-900">
                Triaged Inbox ({messages.length})
              </h3>
              <select
                aria-label="Filter by priority"
                value={priorityFilter}
                onChange={(e) => setPriorityFilter(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-2 py-1 text-xs"
              >
                <option value="">All Priorities</option>
                <option value="p0_critical">P0 Critical</option>
                <option value="p1_high">P1 High</option>
                <option value="p2_normal">P2 Normal</option>
                <option value="p3_low">P3 Low</option>
              </select>
            </div>
            <div className="mt-3 space-y-2">
              {messages.map((msg) => (
                <button
                  key={msg.id}
                  type="button"
                  onClick={() => setSelectedId(msg.id)}
                  className={`w-full rounded-lg border p-3 text-left text-xs transition ${
                    activeMessage?.id === msg.id
                      ? 'border-indigo-400 bg-indigo-50'
                      : 'border-slate-200 hover:bg-slate-50'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-1">
                    <span
                      className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                        PRIORITY_STYLES[msg.priority] || PRIORITY_STYLES.p2_normal
                      }`}
                    >
                      {msg.priority.replace('_', ' ')}
                    </span>
                    {msg.sla_breached ? (
                      <span className="rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-semibold text-rose-800">
                        SLA Breached
                      </span>
                    ) : (
                      <span className="text-[10px] text-slate-500">{msg.triage_status}</span>
                    )}
                  </div>
                  <p className="mt-1.5 font-semibold text-slate-900">{msg.subject}</p>
                  <p className="mt-0.5 text-[11px] text-slate-600">
                    {msg.sender_name} · {msg.category}
                  </p>
                </button>
              ))}
            </div>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h3 className="text-sm font-semibold text-slate-900">Ingest Inbound Message</h3>
            <form onSubmit={(e) => void handleIngest(e)} className="mt-3 space-y-2.5">
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="text"
                  placeholder="Sender name"
                  aria-label="Sender name"
                  value={senderName}
                  onChange={(e) => setSenderName(e.target.value)}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                  required
                />
                <input
                  type="email"
                  placeholder="Sender email"
                  aria-label="Sender email"
                  value={senderEmail}
                  onChange={(e) => setSenderEmail(e.target.value)}
                  className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                  required
                />
              </div>
              <input
                type="text"
                placeholder="Subject"
                aria-label="Message subject"
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                required
              />
              <textarea
                rows={3}
                placeholder="Email body..."
                aria-label="Message body"
                value={body}
                onChange={(e) => setBody(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                required
              />
              <button
                type="submit"
                className="w-full rounded-lg bg-slate-900 px-4 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
              >
                Classify &amp; Triage
              </button>
            </form>
          </section>
        </div>

        <div className="lg:col-span-2">
          {activeMessage ? (
            <article className="space-y-5 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 pb-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Mail className="h-4 w-4 text-indigo-600" />
                    <h2 className="text-base font-bold text-slate-900">{activeMessage.subject}</h2>
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                      {activeMessage.triage_status}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-600">
                    From: {activeMessage.sender_name} &lt;{activeMessage.sender_email}&gt;
                  </p>
                  <p className="mt-1 flex items-center gap-1 text-xs text-slate-500">
                    <Clock className="h-3.5 w-3.5" />
                    SLA Deadline: {new Date(activeMessage.sla_due_utc).toLocaleString()}
                    {activeMessage.sla_breached ? ' (BREACHED)' : ''}
                  </p>
                </div>
                {activeMessage.triage_status !== 'archived' && (
                  <button
                    type="button"
                    onClick={() => void handleArchive(activeMessage.id)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <Archive className="h-3.5 w-3.5" /> Archive
                  </button>
                )}
              </div>

              <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs leading-relaxed text-slate-800">
                {activeMessage.body}
              </div>

              <div className="rounded-lg border border-indigo-200 bg-indigo-50 p-3.5 text-xs text-indigo-900">
                <p className="font-semibold">AI Triage Rationale</p>
                <p className="mt-1">{activeMessage.ai_rationale}</p>
                {activeMessage.suggested_actions_json.length > 0 && (
                  <ul className="mt-2 list-disc pl-5">
                    {activeMessage.suggested_actions_json.map((act, idx) => (
                      <li key={idx}>{act}</li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="space-y-3 border-t border-slate-200 pt-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 className="text-sm font-semibold text-slate-900">
                    Guarded Reply Draft (Human Approval Required Before Send)
                  </h4>
                  <button
                    type="button"
                    disabled={drafting || activeMessage.triage_status === 'sent'}
                    onClick={() => void handleGenerateDraft()}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
                  >
                    <Sparkles className="h-3.5 w-3.5" />
                    {drafting ? 'Generating Draft...' : 'Generate AI Draft Reply'}
                  </button>
                </div>

                <div>
                  <label htmlFor="draft-subject" className="block text-xs font-medium text-slate-700">
                    Draft Subject
                  </label>
                  <input
                    id="draft-subject"
                    type="text"
                    value={draftSubject}
                    onChange={(e) => setDraftSubject(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                  />
                </div>
                <div>
                  <label htmlFor="draft-body" className="block text-xs font-medium text-slate-700">
                    Draft Body
                  </label>
                  <textarea
                    id="draft-body"
                    rows={6}
                    value={draftReply}
                    onChange={(e) => setDraftReply(e.target.value)}
                    placeholder="Generate an AI draft or write a reply..."
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                  />
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3">
                  <span className="text-[11px] text-slate-500">
                    {activeMessage.llm_provider_used
                      ? `Synthesized via ${activeMessage.llm_provider_used} · PII Redacted: ${String(
                          activeMessage.pii_redacted
                        )}`
                      : 'External emails never dispatch without explicit HITL sign-off.'}
                  </span>
                  <button
                    type="button"
                    disabled={
                      !draftReply.trim() ||
                      activeMessage.triage_status === 'draft_pending_approval' ||
                      activeMessage.triage_status === 'sent'
                    }
                    onClick={() => void handleRequestSendApproval()}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
                  >
                    <Send className="h-3.5 w-3.5" />
                    Queue Draft for Human Approval
                  </button>
                </div>
              </div>
            </article>
          ) : (
            <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-xs text-slate-500">
              Select a message from the triaged inbox to review SLAs and draft a guarded reply.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
