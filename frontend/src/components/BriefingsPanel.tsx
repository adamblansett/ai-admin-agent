import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { BookOpen, CheckSquare, FilePlus2, Share2, Sparkles } from 'lucide-react';
import {
  apiGet,
  apiPost,
  type CalendarEvent,
  type ContextDocument,
  type MeetingBriefing,
} from '../api/client';

interface BriefingsPanelProps {
  onRefreshOverview: () => void;
}

export default function BriefingsPanel({ onRefreshOverview }: BriefingsPanelProps) {
  const [briefings, setBriefings] = useState<MeetingBriefing[]>([]);
  const [documents, setDocuments] = useState<ContextDocument[]>([]);
  const [events, setEvents] = useState<CalendarEvent[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Generate form
  const [selectedEventId, setSelectedEventId] = useState<string>('');
  const [customTitle, setCustomTitle] = useState('');
  const [keywords, setKeywords] = useState('board, soc2, renewal');
  const [generating, setGenerating] = useState(false);

  // Ingest doc form
  const [docTitle, setDocTitle] = useState('');
  const [docUri, setDocUri] = useState('sharepoint://exec/new-note.md');
  const [docTags, setDocTags] = useState('board, strategy');
  const [docContent, setDocContent] = useState('');

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [brfs, docs, evts] = await Promise.all([
        apiGet<MeetingBriefing[]>('/api/v1/briefings'),
        apiGet<ContextDocument[]>('/api/v1/briefings/documents'),
        apiGet<CalendarEvent[]>('/api/v1/scheduling/events'),
      ]);
      setBriefings(brfs);
      setDocuments(docs);
      setEvents(evts);
      setSelectedId((prev) => prev || brfs[0]?.id || null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load briefings workspace.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const activeBriefing = briefings.find((b) => b.id === selectedId) || briefings[0] || null;

  async function handleGenerateBriefing(e: FormEvent) {
    e.preventDefault();
    if (!selectedEventId && !customTitle.trim()) return;
    setGenerating(true);
    setError(null);
    setNotice(null);
    try {
      const created = await apiPost<MeetingBriefing>('/api/v1/briefings/generate', {
        calendar_event_id: selectedEventId || null,
        meeting_title: customTitle.trim() || null,
        topic_keywords: keywords
          .split(',')
          .map((item) => item.trim())
          .filter(Boolean),
      });
      setCustomTitle('');
      setNotice(
        `Synthesized '${created.meeting_title}' with ${created.citations_json.length} cited source(s).`
      );
      await loadData();
      setSelectedId(created.id);
      onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to generate briefing.');
    } finally {
      setGenerating(false);
    }
  }

  async function handleShareApproval(briefingId: string) {
    setError(null);
    setNotice(null);
    try {
      const updated = await apiPost<MeetingBriefing>(`/api/v1/briefings/${briefingId}/share`);
      setNotice(`Queued external dossier share for '${updated.meeting_title}' in HITL Approvals.`);
      await loadData();
      onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to queue share approval.');
    }
  }

  async function handleIngestDoc(e: FormEvent) {
    e.preventDefault();
    if (!docTitle.trim() || !docContent.trim()) return;
    setError(null);
    try {
      const created = await apiPost<ContextDocument>('/api/v1/briefings/documents', {
        title: docTitle.trim(),
        doc_type: 'memo',
        source_uri: docUri.trim(),
        tags: docTags
          .split(',')
          .map((t) => t.trim())
          .filter(Boolean),
        content: docContent.trim(),
      });
      setDocTitle('');
      setDocContent('');
      setNotice(`Indexed context document '${created.title}'.`);
      await loadData();
      onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to ingest document.');
    }
  }

  if (loading && briefings.length === 0) {
    return <div className="p-6 text-xs text-slate-500">Loading meeting briefings workspace...</div>;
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
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-indigo-600" />
              <h3 className="text-sm font-semibold text-slate-900">Synthesize Briefing Dossier</h3>
            </div>
            <form onSubmit={(e) => void handleGenerateBriefing(e)} className="mt-3 space-y-3">
              <div>
                <label htmlFor="briefing-event" className="block text-xs font-medium text-slate-700">
                  Link Calendar Event (Optional)
                </label>
                <select
                  id="briefing-event"
                  value={selectedEventId}
                  onChange={(e) => setSelectedEventId(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                >
                  <option value="">Custom Meeting Topic</option>
                  {events.map((ev) => (
                    <option key={ev.id} value={ev.id}>
                      {ev.title}
                    </option>
                  ))}
                </select>
              </div>
              {!selectedEventId && (
                <input
                  type="text"
                  placeholder="Custom meeting title"
                  aria-label="Custom meeting title"
                  value={customTitle}
                  onChange={(e) => setCustomTitle(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                  required
                />
              )}
              <div>
                <label htmlFor="briefing-kw" className="block text-xs font-medium text-slate-700">
                  Topic Keywords
                </label>
                <input
                  id="briefing-kw"
                  type="text"
                  value={keywords}
                  onChange={(e) => setKeywords(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                />
              </div>
              <button
                type="submit"
                disabled={generating}
                className="w-full rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
              >
                {generating ? 'Synthesizing...' : 'Generate Cited Dossier'}
              </button>
            </form>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h3 className="text-sm font-semibold text-slate-900">
              Dossiers ({briefings.length})
            </h3>
            <div className="mt-3 space-y-2">
              {briefings.map((briefing) => (
                <button
                  key={briefing.id}
                  type="button"
                  onClick={() => setSelectedId(briefing.id)}
                  className={`w-full rounded-lg border p-3 text-left text-xs transition ${
                    activeBriefing?.id === briefing.id
                      ? 'border-indigo-400 bg-indigo-50'
                      : 'border-slate-200 hover:bg-slate-50'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">{briefing.meeting_title}</span>
                    <span className="rounded bg-white px-1.5 py-0.5 text-[10px] font-medium uppercase text-slate-700">
                      {briefing.status}
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-500">
                    {briefing.citations_json.length} citations ·{' '}
                    {briefing.open_action_items_json.length} open actions
                  </p>
                </button>
              ))}
            </div>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex items-center gap-2">
              <FilePlus2 className="h-4 w-4 text-slate-700" />
              <h3 className="text-sm font-semibold text-slate-900">
                Ingest Context Document ({documents.length})
              </h3>
            </div>
            <form onSubmit={(e) => void handleIngestDoc(e)} className="mt-3 space-y-2.5">
              <input
                type="text"
                placeholder="Document title"
                aria-label="Context document title"
                value={docTitle}
                onChange={(e) => setDocTitle(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                required
              />
              <input
                type="text"
                placeholder="Source URI"
                aria-label="Context source URI"
                value={docUri}
                onChange={(e) => setDocUri(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
              />
              <input
                type="text"
                placeholder="Comma-separated tags"
                aria-label="Context document tags"
                value={docTags}
                onChange={(e) => setDocTags(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
              />
              <textarea
                rows={3}
                placeholder="Notes, risks, and ACTION: lines..."
                aria-label="Context document content"
                value={docContent}
                onChange={(e) => setDocContent(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                required
              />
              <button
                type="submit"
                className="w-full rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
              >
                Index Document
              </button>
            </form>
          </section>
        </div>

        <div className="lg:col-span-2">
          {activeBriefing ? (
            <article className="space-y-5 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 pb-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <BookOpen className="h-4 w-4 text-indigo-600" />
                    <h2 className="text-lg font-bold text-slate-900">
                      {activeBriefing.meeting_title}
                    </h2>
                    <span className="rounded-full bg-indigo-100 px-2.5 py-0.5 text-[11px] font-medium text-indigo-800">
                      {activeBriefing.llm_provider_used}
                    </span>
                    {activeBriefing.pii_redacted && (
                      <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-[11px] font-medium text-emerald-800">
                        PII Guarded
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    Status: <span className="font-semibold uppercase">{activeBriefing.status}</span>{' '}
                    · Attendees:{' '}
                    {activeBriefing.attendees_json.map((a) => a.name || a.email).join(', ') || 'Internal'}
                  </p>
                </div>
                {activeBriefing.status !== 'shared' && (
                  <button
                    type="button"
                    onClick={() => void handleShareApproval(activeBriefing.id)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <Share2 className="h-3.5 w-3.5" />
                    Request Share Approval
                  </button>
                )}
              </div>

              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Executive Summary
                </h4>
                <p className="mt-1.5 text-sm leading-relaxed text-slate-800">
                  {activeBriefing.executive_summary}
                </p>
              </div>

              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Key Talking Points
                </h4>
                <ul className="mt-1.5 list-disc space-y-1 pl-5 text-xs text-slate-700">
                  {activeBriefing.talking_points_json.map((point, idx) => (
                    <li key={idx}>{point}</li>
                  ))}
                </ul>
              </div>

              <div>
                <h4 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  <CheckSquare className="h-3.5 w-3.5 text-indigo-600" />
                  Open Action Items ({activeBriefing.open_action_items_json.length})
                </h4>
                {activeBriefing.open_action_items_json.length === 0 ? (
                  <p className="mt-1.5 text-xs text-slate-500">No open actions extracted.</p>
                ) : (
                  <div className="mt-2 space-y-1.5">
                    {activeBriefing.open_action_items_json.map((action, idx) => (
                      <div
                        key={idx}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
                      >
                        <span className="text-slate-800">{action.item}</span>
                        <span className="font-medium text-indigo-700">
                          Owner: {action.owner}
                          {action.due_date ? ` · Due ${action.due_date}` : ''}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Risks &amp; Sensitivities
                </h4>
                <ul className="mt-1.5 list-disc space-y-1 pl-5 text-xs text-amber-800">
                  {activeBriefing.risks_and_sensitivities_json.map((risk, idx) => (
                    <li key={idx}>{risk}</li>
                  ))}
                </ul>
              </div>

              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Source Citations ({activeBriefing.citations_json.length})
                </h4>
                <div className="mt-2 space-y-2">
                  {activeBriefing.citations_json.map((cite) => (
                    <div
                      key={cite.document_id}
                      className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-slate-900">{cite.title}</span>
                        <span className="text-[11px] font-medium text-indigo-700">
                          Score {cite.relevance_score} · {cite.source_uri}
                        </span>
                      </div>
                      <p className="mt-1 italic text-slate-600">&ldquo;{cite.excerpt}&rdquo;</p>
                    </div>
                  ))}
                </div>
              </div>
            </article>
          ) : (
            <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-xs text-slate-500">
              Select or synthesize a pre-meeting dossier to inspect grounded citations.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
