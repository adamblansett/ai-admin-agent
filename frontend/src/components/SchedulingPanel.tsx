import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { AlertTriangle, Calendar, Clock, Globe2, Lock, Plus, Trash2 } from 'lucide-react';
import {
  apiDelete,
  apiGet,
  apiPost,
  apiPut,
  type CalendarEvent,
  type ExecutiveProfile,
  type ScheduleConflict,
  type SlotSolveResponse,
} from '../api/client';

interface SchedulingPanelProps {
  onRefreshOverview: () => void;
}

interface AttendeeDraft {
  name: string;
  email: string;
  timezone: string;
}

export default function SchedulingPanel({ onRefreshOverview }: SchedulingPanelProps) {
  const [profile, setProfile] = useState<ExecutiveProfile | null>(null);
  const [events, setEvents] = useState<CalendarEvent[]>([]);
  const [conflicts, setConflicts] = useState<ScheduleConflict[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Solver state
  const [solveTitle, setSolveTitle] = useState('Cross-Border Executive Sync');
  const [durationMinutes, setDurationMinutes] = useState(45);
  const [attendees, setAttendees] = useState<AttendeeDraft[]>([
    { name: 'Oliver Grant', email: 'oliver.grant@ukpartners.example', timezone: 'Europe/London' },
    { name: 'Elena Vance', email: 'elena.vance@northstar-board.example', timezone: 'America/New_York' },
  ]);
  const [sendExternalInvites, setSendExternalInvites] = useState(true);
  const [solveResult, setSolveResult] = useState<SlotSolveResponse | null>(null);
  const [solving, setSolving] = useState(false);

  // Manual event creation
  const [newTitle, setNewTitle] = useState('');
  const [newStart, setNewStart] = useState(() => {
    const dt = new Date(Date.now() + 2 * 86400_000);
    dt.setUTCHours(16, 0, 0, 0);
    return dt.toISOString().slice(0, 16);
  });
  const [newEnd, setNewEnd] = useState(() => {
    const dt = new Date(Date.now() + 2 * 86400_000);
    dt.setUTCHours(16, 45, 0, 0);
    return dt.toISOString().slice(0, 16);
  });
  const [newLocation, setNewLocation] = useState('Secure Video Bridge');
  const [overrideProtected, setOverrideProtected] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [prof, evts, confs] = await Promise.all([
        apiGet<ExecutiveProfile>('/api/v1/scheduling/profile'),
        apiGet<CalendarEvent[]>('/api/v1/scheduling/events'),
        apiGet<ScheduleConflict[]>('/api/v1/scheduling/conflicts'),
      ]);
      setProfile(prof);
      setEvents(evts);
      setConflicts(confs);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load scheduling workspace.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleBufferChange(newBuffer: number) {
    setError(null);
    try {
      const updated = await apiPut<ExecutiveProfile>('/api/v1/scheduling/profile', {
        buffer_minutes: newBuffer,
      });
      setProfile(updated);
      setNotice(`Updated meeting buffer to ${updated.buffer_minutes} minutes.`);
      await loadData();
      onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update profile.');
    }
  }

  async function handleSolveSlots(e: FormEvent) {
    e.preventDefault();
    setSolving(true);
    setError(null);
    setNotice(null);
    try {
      const startUtc = new Date(Date.now() + 3600_000);
      const endUtc = new Date(startUtc.getTime() + 5 * 86400_000);
      const result = await apiPost<SlotSolveResponse>('/api/v1/scheduling/solve', {
        title: solveTitle,
        duration_minutes: durationMinutes,
        search_start_utc: startUtc.toISOString(),
        search_end_utc: endUtc.toISOString(),
        attendees: attendees.map((att) => ({
          name: att.name,
          email: att.email,
          timezone: att.timezone,
          workday_start_hour: 8,
          workday_end_hour: 22,
        })),
        respect_protected_blocks: true,
        max_suggestions: 5,
      });
      setSolveResult(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Slot solver failed.');
    } finally {
      setSolving(false);
    }
  }

  async function handleBookSuggestion(startUtc: string, endUtc: string) {
    setError(null);
    setNotice(null);
    try {
      const created = await apiPost<CalendarEvent>('/api/v1/scheduling/events', {
        title: solveTitle,
        start_utc: startUtc,
        end_utc: endUtc,
        organizer_timezone: profile?.timezone || 'America/New_York',
        attendees,
        location: 'Multi-Timezone Video Room',
        priority: 'high',
        send_external_invites: sendExternalInvites,
      });
      setNotice(
        created.approval_id
          ? `Booked '${created.title}' as proposed and queued external invites for HITL approval.`
          : `Confirmed '${created.title}' on executive calendar.`
      );
      await loadData();
      onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to book slot.');
    }
  }

  async function handleAddManualEvent(e: FormEvent) {
    e.preventDefault();
    if (!newTitle.trim()) return;
    setError(null);
    setNotice(null);
    try {
      const created = await apiPost<CalendarEvent>('/api/v1/scheduling/events', {
        title: newTitle.trim(),
        start_utc: `${newStart}:00Z`,
        end_utc: `${newEnd}:00Z`,
        organizer_timezone: profile?.timezone || 'America/New_York',
        location: newLocation,
        priority: 'normal',
        override_protected: overrideProtected,
      });
      setNewTitle('');
      setNotice(`Added event '${created.title}'.`);
      await loadData();
      onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create calendar event.');
    }
  }

  async function handleDeleteEvent(eventId: string) {
    setError(null);
    try {
      await apiDelete(`/api/v1/scheduling/events/${eventId}`);
      setNotice('Calendar event removed.');
      await loadData();
      onRefreshOverview();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to remove event.');
    }
  }

  if (loading && !profile) {
    return <div className="p-6 text-xs text-slate-500">Loading scheduling workspace...</div>;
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

      {profile && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Executive Calendar Profile — {profile.name}
              </h2>
              <p className="mt-0.5 text-xs text-slate-600">
                Home Timezone: <span className="font-medium">{profile.timezone}</span> · Working
                Hours: {profile.workday_start_hour}:00–{profile.workday_end_hour}:00 · Protected
                Blocks: {profile.protected_blocks_json.length}
              </p>
            </div>
            <div className="flex items-center gap-2 text-xs">
              <label htmlFor="buffer-select" className="font-medium text-slate-700">
                Meeting Buffer:
              </label>
              <select
                id="buffer-select"
                value={profile.buffer_minutes}
                onChange={(e) => void handleBufferChange(Number(e.target.value))}
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-800"
              >
                <option value={0}>0 min</option>
                <option value={15}>15 min</option>
                <option value={30}>30 min</option>
              </select>
            </div>
          </div>

          {profile.protected_blocks_json.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-2">
              {profile.protected_blocks_json.map((block) => (
                <span
                  key={block.label}
                  className="inline-flex items-center gap-1.5 rounded-full border border-indigo-200 bg-indigo-50 px-3 py-1 text-xs font-medium text-indigo-700"
                >
                  <Lock className="h-3 w-3" />
                  {block.label} ({block.days.join(', ')} {block.start_hour}:00–{block.end_hour}:00)
                </span>
              ))}
            </div>
          )}
        </section>
      )}

      {conflicts.length > 0 && (
        <section
          aria-label="Scheduling Conflicts"
          className="rounded-xl border border-amber-300 bg-amber-50 p-4"
        >
          <div className="flex items-center gap-2 text-xs font-semibold text-amber-900">
            <AlertTriangle className="h-4 w-4 text-amber-600" />
            <span>{conflicts.length} Active Calendar Conflict(s)</span>
          </div>
          <ul className="mt-2 space-y-1.5 text-xs text-amber-800">
            {conflicts.map((conflict, idx) => (
              <li key={`${conflict.event_id}-${idx}`}>
                <span className="font-semibold uppercase">[{conflict.conflict_type}]</span>{' '}
                {conflict.message}
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center gap-2">
            <Globe2 className="h-4 w-4 text-indigo-600" />
            <h3 className="text-sm font-semibold text-slate-900">
              Multi-Party Timezone Slot Solver
            </h3>
          </div>
          <form onSubmit={(e) => void handleSolveSlots(e)} className="mt-4 space-y-3">
            <div>
              <label htmlFor="solve-title" className="block text-xs font-medium text-slate-700">
                Meeting Title
              </label>
              <input
                id="solve-title"
                type="text"
                value={solveTitle}
                onChange={(e) => setSolveTitle(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                required
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="solve-duration" className="block text-xs font-medium text-slate-700">
                  Duration
                </label>
                <select
                  id="solve-duration"
                  value={durationMinutes}
                  onChange={(e) => setDurationMinutes(Number(e.target.value))}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                >
                  <option value={30}>30 minutes</option>
                  <option value={45}>45 minutes</option>
                  <option value={60}>60 minutes</option>
                </select>
              </div>
              <div className="flex items-end pb-1.5">
                <label className="flex items-center gap-2 text-xs text-slate-700">
                  <input
                    type="checkbox"
                    checked={sendExternalInvites}
                    onChange={(e) => setSendExternalInvites(e.target.checked)}
                    className="rounded border-slate-300"
                  />
                  Gate external invites via HITL
                </label>
              </div>
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-700">Participants &amp; Timezones</span>
                <button
                  type="button"
                  onClick={() =>
                    setAttendees((prev) => [
                      ...prev,
                      { name: 'New Guest', email: 'guest@partner.example', timezone: 'America/Los_Angeles' },
                    ])
                  }
                  className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:text-indigo-700"
                >
                  <Plus className="h-3 w-3" /> Add Guest
                </button>
              </div>
              {attendees.map((att, idx) => (
                <div key={idx} className="grid grid-cols-3 gap-2">
                  <input
                    type="text"
                    aria-label={`Attendee ${idx + 1} name`}
                    value={att.name}
                    onChange={(e) =>
                      setAttendees((prev) =>
                        prev.map((item, i) => (i === idx ? { ...item, name: e.target.value } : item))
                      )
                    }
                    className="rounded border border-slate-300 px-2 py-1 text-xs"
                  />
                  <input
                    type="email"
                    aria-label={`Attendee ${idx + 1} email`}
                    value={att.email}
                    onChange={(e) =>
                      setAttendees((prev) =>
                        prev.map((item, i) => (i === idx ? { ...item, email: e.target.value } : item))
                      )
                    }
                    className="rounded border border-slate-300 px-2 py-1 text-xs"
                  />
                  <select
                    aria-label={`Attendee ${idx + 1} timezone`}
                    value={att.timezone}
                    onChange={(e) =>
                      setAttendees((prev) =>
                        prev.map((item, i) =>
                          i === idx ? { ...item, timezone: e.target.value } : item
                        )
                      )
                    }
                    className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                  >
                    <option value="America/New_York">America/New_York</option>
                    <option value="America/Los_Angeles">America/Los_Angeles</option>
                    <option value="Europe/London">Europe/London</option>
                    <option value="Europe/Berlin">Europe/Berlin</option>
                    <option value="Asia/Tokyo">Asia/Tokyo</option>
                    <option value="UTC">UTC</option>
                  </select>
                </div>
              ))}
            </div>

            <button
              type="submit"
              disabled={solving}
              className="w-full rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
            >
              {solving ? 'Solving Multi-Timezone Slots...' : 'Find Optimal Slots'}
            </button>
          </form>

          {solveResult && (
            <div className="mt-4 space-y-3 border-t border-slate-200 pt-4">
              <p className="text-xs font-medium text-slate-600">
                Evaluated {solveResult.evaluated_slots} candidate windows · Ranked recommendations:
              </p>
              {solveResult.suggestions.length === 0 ? (
                <p className="text-xs text-amber-700">
                  No conflict-free slots found within all participant workdays.
                </p>
              ) : (
                solveResult.suggestions.map((slot) => (
                  <div
                    key={slot.start_utc}
                    className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900">
                        Score {slot.score}/100 · {new Date(slot.start_utc).toUTCString()}
                      </span>
                      <button
                        type="button"
                        onClick={() => void handleBookSuggestion(slot.start_utc, slot.end_utc)}
                        className="rounded-md bg-emerald-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-emerald-700"
                      >
                        Book Slot
                      </button>
                    </div>
                    <p className="mt-1 text-slate-600">{slot.rationale}</p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {slot.localized_views.map((view) => (
                        <span
                          key={view.email}
                          className="rounded border border-slate-200 bg-white px-2 py-0.5 text-[11px] text-slate-700"
                        >
                          {view.participant} ({view.timezone}): {view.local_start}
                        </span>
                      ))}
                    </div>
                  </div>
                ))
              )}
            </div>
          )}
        </section>

        <div className="space-y-6">
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex items-center gap-2">
              <Calendar className="h-4 w-4 text-indigo-600" />
              <h3 className="text-sm font-semibold text-slate-900">
                Upcoming Calendar Commitments ({events.length})
              </h3>
            </div>
            <div className="mt-3 space-y-2.5">
              {events.map((ev) => (
                <div
                  key={ev.id}
                  className="flex items-start justify-between gap-3 rounded-lg border border-slate-200 p-3 text-xs"
                >
                  <div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-semibold text-slate-900">{ev.title}</span>
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium uppercase text-slate-700">
                        {ev.priority}
                      </span>
                      {ev.is_protected && (
                        <span className="rounded bg-indigo-100 px-1.5 py-0.5 text-[10px] font-medium text-indigo-700">
                          Protected
                        </span>
                      )}
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                          ev.status === 'confirmed'
                            ? 'bg-emerald-100 text-emerald-800'
                            : 'bg-amber-100 text-amber-800'
                        }`}
                      >
                        {ev.status}
                      </span>
                    </div>
                    <p className="mt-1 flex items-center gap-1 text-slate-600">
                      <Clock className="h-3 w-3" />
                      {new Date(ev.start_utc).toLocaleString()} ({ev.organizer_timezone})
                    </p>
                    {ev.location && <p className="mt-0.5 text-slate-500">{ev.location}</p>}
                  </div>
                  <button
                    type="button"
                    aria-label={`Delete ${ev.title}`}
                    onClick={() => void handleDeleteEvent(ev.id)}
                    className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h3 className="text-sm font-semibold text-slate-900">Add Calendar Event</h3>
            <form onSubmit={(e) => void handleAddManualEvent(e)} className="mt-3 space-y-3">
              <input
                type="text"
                placeholder="Event title"
                aria-label="New event title"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                required
              />
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="datetime-local"
                  aria-label="Event start UTC"
                  value={newStart}
                  onChange={(e) => setNewStart(e.target.value)}
                  className="rounded-lg border border-slate-300 px-2 py-1.5 text-xs"
                />
                <input
                  type="datetime-local"
                  aria-label="Event end UTC"
                  value={newEnd}
                  onChange={(e) => setNewEnd(e.target.value)}
                  className="rounded-lg border border-slate-300 px-2 py-1.5 text-xs"
                />
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <input
                  type="text"
                  aria-label="Event location"
                  value={newLocation}
                  onChange={(e) => setNewLocation(e.target.value)}
                  className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                />
                <label className="flex items-center gap-1.5 text-xs text-slate-600">
                  <input
                    type="checkbox"
                    checked={overrideProtected}
                    onChange={(e) => setOverrideProtected(e.target.checked)}
                  />
                  Override protected block
                </label>
              </div>
              <button
                type="submit"
                className="rounded-lg border border-slate-300 bg-slate-900 px-4 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
              >
                Schedule Event
              </button>
            </form>
          </section>
        </div>
      </div>
    </div>
  );
}
