import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { clearAuthToken } from '../api/client';
import App from '../App';

function jsonResponse(data: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => data,
    text: async () => JSON.stringify(data),
  } as Response;
}

function createApiMock() {
  let approvalStatus = 'pending';
  let currentRole = 'executive';
  let currentName = 'Maya Lin';
  let currentEmail = 'maya.lin@acme-exec.example';
  const jobRuns: Array<Record<string, unknown>> = [];

  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input.toString();
    const method = (init?.method || 'GET').toUpperCase();

    if (url === '/api/v1/health') {
      return jsonResponse({
        status: 'ok',
        service: 'ai-admin-agent',
        app_name: 'AI Administrative Agent',
        version: '0.1.0',
        environment: 'test',
        llm_provider: 'mock',
        database: 'ok',
        pii_redaction_enabled: true,
      });
    }

    if (url === '/api/v1/auth/demo-info') {
      return jsonResponse({
        auth_required: true,
        demo_accounts_enabled: true,
        demo_passcode: 'AdminDemo2026!',
        demo_accounts: [
          { name: 'Maya Lin', email: 'maya.lin@acme-exec.example', role: 'executive' },
          { name: 'Alex Rivera', email: 'alex.assistant@acme-exec.example', role: 'assistant' },
        ],
      });
    }

    if (url === '/api/v1/auth/login' && method === 'POST') {
      const body = JSON.parse(String(init?.body || '{}')) as { email?: string };
      if (body.email?.includes('assistant')) {
        currentRole = 'assistant';
        currentName = 'Alex Rivera';
        currentEmail = 'alex.assistant@acme-exec.example';
      } else {
        currentRole = 'executive';
        currentName = 'Maya Lin';
        currentEmail = 'maya.lin@acme-exec.example';
      }
      return jsonResponse({
        access_token: 'mock-jwt-token',
        token_type: 'bearer',
        expires_in_seconds: 28800,
        user: {
          id: 'user-1',
          name: currentName,
          email: currentEmail,
          role: currentRole,
          is_active: true,
          created_at: '2026-11-26T00:00:00Z',
        },
      });
    }

    if (url === '/api/v1/auth/me') {
      return jsonResponse({
        id: 'user-1',
        name: currentName,
        email: currentEmail,
        role: currentRole,
        is_active: true,
        created_at: '2026-11-26T00:00:00Z',
      });
    }

    if (url === '/api/v1/overview') {
      return jsonResponse({
        executive_name: 'Maya Lin',
        executive_timezone: 'America/New_York',
        upcoming_events_count: 5,
        scheduling_conflicts_count: 1,
        itineraries_count: 2,
        active_disruptions_count: 1,
        briefings_count: 1,
        context_documents_count: 5,
        open_messages_count: 5,
        sla_breached_count: 1,
        pending_approvals_count: approvalStatus === 'pending' ? 1 : 0,
        audit_events_count: 2,
        audit_chain_valid: true,
        llm_provider: 'mock',
        pii_redaction_enabled: true,
      });
    }

    if (url === '/api/v1/scheduling/profile') {
      return jsonResponse({
        id: 'exec-1',
        name: 'Maya Lin',
        email: 'maya.lin@acme-exec.example',
        timezone: 'America/New_York',
        workday_start_hour: 9,
        workday_end_hour: 17,
        buffer_minutes: 15,
        protected_blocks_json: [
          {
            label: 'Morning Deep Strategy Block',
            days: ['tuesday', 'thursday'],
            start_hour: 9,
            start_minute: 0,
            end_hour: 11,
            end_minute: 0,
          },
        ],
      });
    }

    if (url === '/api/v1/scheduling/events' && method === 'GET') {
      return jsonResponse([
        {
          id: 'evt-1',
          executive_id: 'exec-1',
          title: 'Q4 Board Audit & Risk Committee Prep',
          description: 'Prep meeting',
          start_utc: '2026-12-01T15:00:00Z',
          end_utc: '2026-12-01T16:00:00Z',
          organizer_timezone: 'America/New_York',
          attendees_json: [],
          location: 'Boardroom A',
          priority: 'critical',
          is_protected: true,
          status: 'confirmed',
          external_invite_sent: true,
          approval_id: null,
        },
      ]);
    }

    if (url === '/api/v1/scheduling/conflicts') {
      return jsonResponse([
        {
          conflict_type: 'overlap',
          severity: 'high',
          event_id: 'evt-1',
          event_title: 'Q4 Board Audit & Risk Committee Prep',
          conflicting_event_id: 'evt-2',
          conflicting_title: 'UK Partner Legal Hold Sync',
          start_utc: '2026-12-01T15:30:00Z',
          end_utc: '2026-12-01T16:00:00Z',
          message: "'Q4 Board Audit & Risk Committee Prep' overlaps with 'UK Partner Legal Hold Sync'.",
        },
      ]);
    }

    if (url === '/api/v1/scheduling/solve' && method === 'POST') {
      return jsonResponse({
        executive_timezone: 'America/New_York',
        evaluated_slots: 32,
        suggestions: [
          {
            start_utc: '2026-12-02T15:00:00Z',
            end_utc: '2026-12-02T15:45:00Z',
            score: 96.5,
            rationale: 'Respects 15m buffer & protected blocks across 2 timezone(s).',
            localized_views: [
              {
                participant: 'Maya Lin',
                email: 'maya.lin@acme-exec.example',
                timezone: 'America/New_York',
                local_start: 'Wed 2026-12-02 10:00 EST',
                local_end: 'Wed 2026-12-02 10:45 EST',
                within_workday: true,
              },
              {
                participant: 'Oliver Grant',
                email: 'oliver.grant@ukpartners.example',
                timezone: 'Europe/London',
                local_start: 'Wed 2026-12-02 15:00 GMT',
                local_end: 'Wed 2026-12-02 15:45 GMT',
                within_workday: true,
              },
            ],
          },
        ],
      });
    }

    if (url === '/api/v1/travel/policy') {
      return jsonResponse({
        id: 'pol-1',
        name: 'Executive Global Travel Standard 2026',
        max_flight_usd: 1600,
        max_hotel_nightly_usd: 400,
        allowed_cabin_classes_json: ['economy', 'premium_economy'],
        advance_booking_days: 7,
        require_approval_above_usd: 750,
        preferred_airlines_json: ['Delta'],
        is_active: true,
      });
    }

    if (url === '/api/v1/travel/itineraries') {
      return jsonResponse([
        {
          id: 'trip-1',
          traveler_name: 'Maya Lin',
          trip_title: 'London Board Summit',
          origin: 'JFK',
          destination: 'LHR',
          departure_utc: '2026-12-05T19:00:00Z',
          return_utc: '2026-12-08T15:00:00Z',
          purpose: 'Board Summit',
          status: 'disrupted',
          total_estimated_usd: 1980,
          policy_compliant: true,
          policy_violations_json: [],
          segments_json: [],
          contingency_plan_json: [],
          disruption_alerts_json: [],
          approval_id: null,
        },
      ]);
    }

    if (url === '/api/v1/briefings') {
      return jsonResponse([
        {
          id: 'brf-1',
          calendar_event_id: 'evt-1',
          meeting_title: 'Q4 Board Audit & Risk Committee Prep',
          meeting_time_utc: '2026-12-01T15:00:00Z',
          attendees_json: [{ name: 'Elena Vance', email: 'elena@northstar.example', role: 'Chair' }],
          executive_summary: 'Gross margin ahead by 180 bps with zero critical SOC2 findings.',
          talking_points_json: ['Review SOC2 monitoring'],
          open_action_items_json: [],
          risks_and_sensitivities_json: ['EMEA vendor concentration'],
          citations_json: [
            {
              document_id: 'doc-1',
              title: 'Q4 Board Audit Memo',
              source_uri: 'sharepoint://board/memo.md',
              relevance_score: 0.96,
              excerpt: 'Q4 gross margin reached 74.2%.',
            },
          ],
          llm_provider_used: 'mock',
          pii_redacted: true,
          status: 'ready',
          approval_id: null,
          created_at: '2026-11-24T12:00:00Z',
        },
      ]);
    }

    if (url === '/api/v1/briefings/documents') {
      return jsonResponse([]);
    }

    if (url.startsWith('/api/v1/triage/messages') && method === 'GET') {
      return jsonResponse([
        {
          id: 'msg-1',
          sender_name: 'Oliver Grant',
          sender_email: 'oliver.grant@ukpartners.example',
          recipient_email: 'maya.lin@acme-exec.example',
          subject: 'Rescheduling UK Partner Legal Hold Sync',
          body: 'Could we find a 45-minute window for NY and London?',
          received_utc: '2026-11-24T14:00:00Z',
          category: 'scheduling_request',
          priority: 'p1_high',
          sla_due_utc: '2026-11-24T18:00:00Z',
          sla_breached: false,
          triage_status: 'triaged',
          ai_rationale: 'Classified P1 High: cross-timezone coordination request.',
          suggested_actions_json: ['Run slot solver'],
          draft_subject: null,
          draft_reply: null,
          llm_provider_used: null,
          pii_redacted: true,
          approval_id: null,
        },
      ]);
    }

    if (url === '/api/v1/triage/messages/msg-1/draft' && method === 'POST') {
      return jsonResponse({
        id: 'msg-1',
        sender_name: 'Oliver Grant',
        sender_email: 'oliver.grant@ukpartners.example',
        recipient_email: 'maya.lin@acme-exec.example',
        subject: 'Rescheduling UK Partner Legal Hold Sync',
        body: 'Could we find a 45-minute window for NY and London?',
        received_utc: '2026-11-24T14:00:00Z',
        category: 'scheduling_request',
        priority: 'p1_high',
        sla_due_utc: '2026-11-24T18:00:00Z',
        sla_breached: false,
        triage_status: 'triaged',
        ai_rationale: 'Classified P1 High: cross-timezone coordination request.',
        suggested_actions_json: ['Run slot solver'],
        draft_subject: 'Re: Rescheduling UK Partner Legal Hold Sync',
        draft_reply: 'Hi Oliver, proposing Wednesday 10:00 EST / 15:00 GMT.',
        llm_provider_used: 'mock',
        pii_redacted: true,
        approval_id: null,
      });
    }

    if (url === '/api/v1/integrations/status') {
      return jsonResponse([
        { channel: 'calendar', provider: 'mock', configured: true, live_mode: false },
        { channel: 'email', provider: 'mock', configured: true, live_mode: false },
        { channel: 'travel', provider: 'mock', configured: true, live_mode: false },
      ]);
    }

    if (url === '/api/v1/jobs/runs') {
      return jsonResponse(jobRuns);
    }

    if (url === '/api/v1/jobs/run/sla_escalation_sweep' && method === 'POST') {
      const run = {
        id: 'job-1',
        job_name: 'sla_escalation_sweep',
        status: 'completed',
        trigger: 'manual',
        triggered_by: 'Maya Lin <maya.lin@acme-exec.example>',
        summary: 'Evaluated 5 inbox threads: 1 SLA breached, 1 guarded draft(s) prepared.',
        metrics_json: { evaluated_messages: 5, sla_breached: 1, drafts_prepared: 1 },
        started_at: '2026-11-26T12:00:00Z',
        completed_at: '2026-11-26T12:00:01Z',
        created_at: '2026-11-26T12:00:01Z',
      };
      jobRuns.unshift(run);
      return jsonResponse(run);
    }

    if (url.startsWith('/api/v1/approvals') && method === 'GET') {
      return jsonResponse([
        {
          id: 'app-1',
          domain: 'triage',
          action_type: 'send_email_reply',
          target_id: 'msg-99',
          title: 'Send Reply: Meridian Security Attestation',
          summary: 'External email to priya.patel@meridian-corp.example.',
          payload_json: { recipient: 'priya.patel@meridian-corp.example' },
          risk_level: 'high',
          status: approvalStatus,
          requested_by: 'ai-admin-agent',
          reviewed_by:
            approvalStatus === 'executed' ? 'Maya Lin <maya.lin@acme-exec.example>' : null,
          review_note: null,
          reviewed_at: null,
          executed_at: null,
          created_at: '2026-11-24T12:00:00Z',
        },
      ]);
    }

    if (url === '/api/v1/approvals/app-1/decision' && method === 'POST') {
      approvalStatus = 'executed';
      return jsonResponse({
        id: 'app-1',
        domain: 'triage',
        action_type: 'send_email_reply',
        target_id: 'msg-99',
        title: 'Send Reply: Meridian Security Attestation',
        summary: 'External email to priya.patel@meridian-corp.example.',
        payload_json: { recipient: 'priya.patel@meridian-corp.example' },
        risk_level: 'high',
        status: 'executed',
        requested_by: 'ai-admin-agent',
        reviewed_by: 'Maya Lin <maya.lin@acme-exec.example>',
        review_note: null,
        reviewed_at: '2026-11-24T18:00:00Z',
        executed_at: '2026-11-24T18:00:00Z',
        created_at: '2026-11-24T12:00:00Z',
      });
    }

    if (url.startsWith('/api/v1/audit/verify')) {
      return jsonResponse({
        valid: true,
        total_events: 3,
        broken_at_sequence: null,
        reason: null,
      });
    }

    if (url.startsWith('/api/v1/audit')) {
      return jsonResponse([
        {
          id: 'aud-1',
          sequence: 1,
          event_type: 'workspace.seeded',
          domain: 'system',
          entity_id: 'exec-1',
          actor: 'system:seed',
          request_id: null,
          details_json: {},
          previous_hash: '0'.repeat(64),
          event_hash: 'a'.repeat(64),
          created_at: '2026-11-24T12:00:00Z',
        },
      ]);
    }

    return jsonResponse({ detail: `Unhandled mock URL: ${method} ${url}` }, 404);
  });
}

describe('AI Administrative Agent production workspace', () => {
  afterEach(() => {
    clearAuthToken();
    vi.unstubAllGlobals();
  });

  it('requires sign-in, authenticates executive demo persona, and renders overview KPIs', async () => {
    const user = userEvent.setup();
    const mockFetch = createApiMock();
    vi.stubGlobal('fetch', mockFetch);

    render(<App />);

    expect(screen.getByRole('heading', { name: 'AI Administrative Agent' })).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText(/API Healthy \(mock\)/i)).toBeInTheDocument();
    });

    await user.click(await screen.findByRole('button', { name: /Maya Lin/i }));

    expect(await screen.findByText(/SHA-256 Chain Verified/i)).toBeInTheDocument();
    expect(screen.getByText('Executive Scheduling')).toBeInTheDocument();
    expect(screen.getByText('Travel Logistics')).toBeInTheDocument();
    expect(screen.getByText('Meeting Briefings')).toBeInTheDocument();
    expect(screen.getByText('Correspondence Triage')).toBeInTheDocument();
  });

  it('navigates all domain tabs, runs slot solver, triggers background job, and approves HITL item', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('fetch', createApiMock());

    render(<App />);
    await user.click(await screen.findByRole('button', { name: /Maya Lin/i }));

    await user.click(await screen.findByRole('tab', { name: /Scheduling/i }));
    expect(await screen.findByText(/1 Active Calendar Conflict/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Find Optimal Slots/i }));
    expect(await screen.findByText(/Score 96\.5\/100/i)).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: /Travel/i }));
    expect(await screen.findByText('London Board Summit')).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: /Briefings/i }));
    expect(await screen.findByText(/Q4 Board Audit Memo/i)).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: /Triage/i }));
    expect(await screen.findByText(/AI Triage Rationale/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Generate AI Draft Reply/i }));
    expect(
      await screen.findByDisplayValue(/Hi Oliver, proposing Wednesday 10:00 EST/i)
    ).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: /Operations/i }));
    expect(await screen.findByText(/External Integration Adapters/i)).toBeInTheDocument();
    const runButtons = await screen.findAllByRole('button', { name: /Run Sweep Now/i });
    fireEvent.click(runButtons[0]);
    expect(await screen.findByText(/Evaluated 5 inbox threads/i)).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: /Approvals & Audit/i }));
    expect(await screen.findByText(/Send Reply: Meridian Security Attestation/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Approve & Execute/i }));
    expect(
      await screen.findByText(/Approved & executed 'Send Reply: Meridian Security Attestation'/i)
    ).toBeInTheDocument();
  });

  it('enforces read-only RBAC guard in ApprovalsPanel for assistant role', async () => {
    const user = userEvent.setup();
    vi.stubGlobal('fetch', createApiMock());

    render(<App />);
    await user.click(await screen.findByRole('button', { name: /Alex Rivera/i }));

    await user.click(await screen.findByRole('tab', { name: /Approvals & Audit/i }));
    expect(await screen.findByText(/Read-only RBAC mode/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Approve & Execute/i })).toBeDisabled();
  });
});
