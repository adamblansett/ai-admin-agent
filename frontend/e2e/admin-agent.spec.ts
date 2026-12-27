import { expect, test, type Page } from '@playwright/test';

interface MockInboxMessage {
  id: string;
  sender_name: string;
  sender_email: string;
  recipient_email: string;
  subject: string;
  body: string;
  received_utc: string;
  category: string;
  priority: string;
  sla_due_utc: string;
  sla_breached: boolean;
  triage_status: string;
  ai_rationale: string;
  suggested_actions_json: string[];
  draft_subject: string | null;
  draft_reply: string | null;
  llm_provider_used: string | null;
  pii_redacted: boolean;
  approval_id: string | null;
}

interface MockApprovalRequest {
  id: string;
  domain: string;
  action_type: string;
  target_id: string;
  title: string;
  summary: string;
  payload_json: Record<string, unknown>;
  risk_level: string;
  status: string;
  requested_by: string;
  reviewed_by: string | null;
  review_note: string | null;
  reviewed_at: string | null;
  executed_at: string | null;
  created_at: string;
}

interface MockAuditEvent {
  id: string;
  sequence: number;
  event_type: string;
  domain: string;
  entity_id: string;
  actor: string;
  request_id: string | null;
  details_json: Record<string, unknown>;
  previous_hash: string;
  event_hash: string;
  created_at: string;
}

async function installMockAdminAgentApi(page: Page) {
  let activeUser = {
    id: 'user-exec-1',
    name: 'Maya Lin',
    email: 'maya.lin@acme-exec.example',
    role: 'executive',
    is_active: true,
    created_at: '2026-12-20T00:00:00Z',
  };

  const messages: MockInboxMessage[] = [
    {
      id: 'msg-1',
      sender_name: 'Oliver Grant',
      sender_email: 'oliver.grant@ukpartners.example',
      recipient_email: 'maya.lin@acme-exec.example',
      subject: 'Rescheduling UK Partner Legal Hold Sync',
      body: 'Could we lock in a 45-minute window that works for both New York and London?',
      received_utc: '2026-12-27T14:00:00Z',
      category: 'scheduling_request',
      priority: 'p1_high',
      sla_due_utc: '2026-12-27T18:00:00Z',
      sla_breached: true,
      triage_status: 'triaged',
      ai_rationale: 'Classified P1 High: cross-timezone executive legal coordination request.',
      suggested_actions_json: ['Run multi-timezone slot solver', 'Prepare guarded reply'],
      draft_subject: null,
      draft_reply: null,
      llm_provider_used: null,
      pii_redacted: true,
      approval_id: null,
    },
    {
      id: 'msg-2',
      sender_name: 'Elena Vance',
      sender_email: 'elena.vance@northstar-board.example',
      recipient_email: 'maya.lin@acme-exec.example',
      subject: 'Q4 Board Audit Committee Pre-Read Confirmation',
      body: 'Confirming all risk metrics are finalized ahead of Tuesday prep.',
      received_utc: '2026-12-27T15:30:00Z',
      category: 'board_governance',
      priority: 'p0_critical',
      sla_due_utc: '2026-12-27T16:30:00Z',
      sla_breached: false,
      triage_status: 'triaged',
      ai_rationale: 'Classified P0 Critical: board committee chair governance check-in.',
      suggested_actions_json: ['Attach Q4 briefing dossier'],
      draft_subject: null,
      draft_reply: null,
      llm_provider_used: null,
      pii_redacted: true,
      approval_id: null,
    },
  ];

  const approvals: MockApprovalRequest[] = [
    {
      id: 'app-existing-1',
      domain: 'travel',
      action_type: 'book_travel_itinerary',
      target_id: 'trip-1',
      title: 'Book London Board Summit Itinerary',
      summary: 'Policy-compliant transatlantic flight + hotel ($1,980).',
      payload_json: { origin: 'JFK', destination: 'LHR', total_estimated_usd: 1980 },
      risk_level: 'medium',
      status: 'pending',
      requested_by: 'ai-admin-agent',
      reviewed_by: null,
      review_note: null,
      reviewed_at: null,
      executed_at: null,
      created_at: '2026-12-27T12:00:00Z',
    },
  ];

  const auditEvents: MockAuditEvent[] = [
    {
      id: 'aud-1',
      sequence: 1,
      event_type: 'workspace.seeded',
      domain: 'system',
      entity_id: 'exec-1',
      actor: 'system:seed',
      request_id: null,
      details_json: { version: '1.1.0' },
      previous_hash: '0'.repeat(64),
      event_hash: 'a'.repeat(64),
      created_at: '2026-12-27T12:00:00Z',
    },
  ];

  const calendarEvents = [
    {
      id: 'evt-1',
      executive_id: 'exec-1',
      title: 'Q4 Board Audit & Risk Committee Prep',
      description: 'Executive pre-board alignment',
      start_utc: '2026-12-29T15:00:00Z',
      end_utc: '2026-12-29T16:00:00Z',
      organizer_timezone: 'America/New_York',
      attendees_json: [
        { name: 'Elena Vance', email: 'elena.vance@northstar-board.example', timezone: 'America/New_York' },
      ],
      location: 'Boardroom A',
      priority: 'critical',
      is_protected: true,
      status: 'confirmed',
      external_invite_sent: true,
      approval_id: null,
    },
  ];

  await page.route('**/api/v1/**', async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname;
    const method = req.method();

    if (path === '/api/v1/health') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          status: 'ok',
          service: 'ai-admin-agent',
          app_name: 'AI Administrative Agent',
          version: '1.1.0',
          environment: 'test',
          llm_provider: 'mock',
          database: 'ok',
          pii_redaction_enabled: true,
        }),
      });
    }

    if (path === '/api/v1/auth/demo-info') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          auth_required: true,
          demo_accounts_enabled: true,
          demo_passcode: 'AdminDemo2026!',
          demo_accounts: [
            { name: 'Maya Lin', email: 'maya.lin@acme-exec.example', role: 'executive' },
            { name: 'Jordan Brooks', email: 'jordan.cos@acme-exec.example', role: 'chief_of_staff' },
            { name: 'Alex Rivera', email: 'alex.assistant@acme-exec.example', role: 'assistant' },
          ],
        }),
      });
    }

    if (path === '/api/v1/auth/login' && method === 'POST') {
      const body = req.postDataJSON() as { email?: string };
      if (body.email?.includes('assistant')) {
        activeUser = {
          id: 'user-asst-1',
          name: 'Alex Rivera',
          email: 'alex.assistant@acme-exec.example',
          role: 'assistant',
          is_active: true,
          created_at: '2026-12-20T00:00:00Z',
        };
      } else {
        activeUser = {
          id: 'user-exec-1',
          name: 'Maya Lin',
          email: 'maya.lin@acme-exec.example',
          role: 'executive',
          is_active: true,
          created_at: '2026-12-20T00:00:00Z',
        };
      }
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          access_token: 'e2e-mock-jwt-token',
          token_type: 'bearer',
          expires_in_seconds: 28800,
          user: activeUser,
        }),
      });
    }

    if (path === '/api/v1/auth/me') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(activeUser),
      });
    }

    if (path === '/api/v1/overview') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          executive_name: 'Maya Lin',
          executive_timezone: 'America/New_York',
          upcoming_events_count: calendarEvents.length,
          scheduling_conflicts_count: 1,
          itineraries_count: 2,
          active_disruptions_count: 1,
          briefings_count: 1,
          context_documents_count: 5,
          open_messages_count: messages.filter((m) => m.triage_status !== 'sent').length,
          sla_breached_count: messages.filter((m) => m.sla_breached && m.triage_status !== 'sent').length,
          pending_approvals_count: approvals.filter((a) => a.status === 'pending').length,
          audit_events_count: auditEvents.length,
          audit_chain_valid: true,
          llm_provider: 'mock',
          pii_redaction_enabled: true,
        }),
      });
    }

    if (path === '/api/v1/scheduling/profile') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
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
        }),
      });
    }

    if (path === '/api/v1/scheduling/events' && method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(calendarEvents),
      });
    }

    if (path === '/api/v1/scheduling/conflicts') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([
          {
            conflict_type: 'overlap',
            severity: 'high',
            event_id: 'evt-1',
            event_title: 'Q4 Board Audit & Risk Committee Prep',
            conflicting_event_id: 'evt-2',
            conflicting_title: 'UK Partner Legal Hold Sync',
            start_utc: '2026-12-29T15:30:00Z',
            end_utc: '2026-12-29T16:00:00Z',
            message:
              "'Q4 Board Audit & Risk Committee Prep' overlaps with 'UK Partner Legal Hold Sync'.",
          },
        ]),
      });
    }

    if (path === '/api/v1/scheduling/solve' && method === 'POST') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          executive_timezone: 'America/New_York',
          evaluated_slots: 28,
          suggestions: [
            {
              start_utc: '2026-12-30T15:00:00Z',
              end_utc: '2026-12-30T15:45:00Z',
              score: 97.5,
              rationale: 'Respects 15m buffer & protected blocks across 2 timezone(s).',
              localized_views: [
                {
                  participant: 'Maya Lin',
                  email: 'maya.lin@acme-exec.example',
                  timezone: 'America/New_York',
                  local_start: 'Wed 2026-12-30 10:00 EST',
                  local_end: 'Wed 2026-12-30 10:45 EST',
                  within_workday: true,
                },
                {
                  participant: 'Oliver Grant',
                  email: 'oliver.grant@ukpartners.example',
                  timezone: 'Europe/London',
                  local_start: 'Wed 2026-12-30 15:00 GMT',
                  local_end: 'Wed 2026-12-30 15:45 GMT',
                  within_workday: true,
                },
              ],
            },
          ],
        }),
      });
    }

    if (path === '/api/v1/triage/messages' && method === 'GET') {
      const priority = url.searchParams.get('priority');
      const filtered = priority ? messages.filter((m) => m.priority === priority) : messages;
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(filtered),
      });
    }

    const draftMatch = path.match(/^\/api\/v1\/triage\/messages\/([^/]+)\/draft$/);
    if (draftMatch && method === 'POST') {
      const msg = messages.find((m) => m.id === draftMatch[1]);
      if (msg) {
        msg.draft_subject = `Re: ${msg.subject}`;
        msg.draft_reply =
          'Hi Oliver, Wednesday 10:00 EST / 15:00 GMT works cleanly for our executive team.';
        msg.llm_provider_used = 'mock';
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(msg),
        });
      }
    }

    const reqSendMatch = path.match(/^\/api\/v1\/triage\/messages\/([^/]+)\/request-send$/);
    if (reqSendMatch && method === 'POST') {
      const msg = messages.find((m) => m.id === reqSendMatch[1]);
      const body = req.postDataJSON() as { draft_subject?: string; draft_reply?: string };
      if (msg) {
        const approvalId = `app-draft-${approvals.length + 1}`;
        msg.draft_subject = body.draft_subject || msg.draft_subject;
        msg.draft_reply = body.draft_reply || msg.draft_reply;
        msg.triage_status = 'draft_pending_approval';
        msg.approval_id = approvalId;

        approvals.unshift({
          id: approvalId,
          domain: 'triage',
          action_type: 'send_email_reply',
          target_id: msg.id,
          title: `Send Reply: ${msg.subject}`,
          summary: `Guarded external reply to ${msg.sender_email} awaiting HITL approval.`,
          payload_json: {
            recipient: msg.sender_email,
            draft_subject: msg.draft_subject,
            draft_reply: msg.draft_reply,
          },
          risk_level: 'high',
          status: 'pending',
          requested_by: `${activeUser.name} <${activeUser.email}>`,
          reviewed_by: null,
          review_note: null,
          reviewed_at: null,
          executed_at: null,
          created_at: '2026-12-27T16:10:00Z',
        });

        auditEvents.unshift({
          id: `aud-${auditEvents.length + 1}`,
          sequence: auditEvents.length + 1,
          event_type: 'approval.requested',
          domain: 'triage',
          entity_id: approvalId,
          actor: `${activeUser.name} <${activeUser.email}>`,
          request_id: null,
          details_json: { action_type: 'send_email_reply', target_id: msg.id },
          previous_hash: auditEvents[0]?.event_hash ?? '0'.repeat(64),
          event_hash: 'b'.repeat(64),
          created_at: '2026-12-27T16:10:00Z',
        });

        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(msg),
        });
      }
    }

    if (path === '/api/v1/approvals' && method === 'GET') {
      const statusFilter = url.searchParams.get('status');
      const filtered = statusFilter ? approvals.filter((a) => a.status === statusFilter) : approvals;
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(filtered),
      });
    }

    const decisionMatch = path.match(/^\/api\/v1\/approvals\/([^/]+)\/decision$/);
    if (decisionMatch && method === 'POST') {
      const body = req.postDataJSON() as { decision: 'approve' | 'reject'; review_note?: string };
      const target = approvals.find((a) => a.id === decisionMatch[1]);
      if (target) {
        target.status = body.decision === 'approve' ? 'executed' : 'rejected';
        target.reviewed_by = `${activeUser.name} <${activeUser.email}>`;
        target.review_note = body.review_note || null;
        target.reviewed_at = '2026-12-27T16:15:00Z';
        target.executed_at = body.decision === 'approve' ? '2026-12-27T16:15:00Z' : null;

        if (body.decision === 'approve' && target.domain === 'triage') {
          const linkedMsg = messages.find((m) => m.id === target.target_id);
          if (linkedMsg) {
            linkedMsg.triage_status = 'sent';
            linkedMsg.sla_breached = false;
          }
        }

        auditEvents.unshift({
          id: `aud-${auditEvents.length + 1}`,
          sequence: auditEvents.length + 1,
          event_type: body.decision === 'approve' ? 'approval.executed' : 'approval.rejected',
          domain: target.domain,
          entity_id: target.target_id,
          actor: `${activeUser.name} <${activeUser.email}>`,
          request_id: null,
          details_json: { approval_id: target.id, review_note: target.review_note },
          previous_hash: auditEvents[0]?.event_hash ?? '0'.repeat(64),
          event_hash: 'c'.repeat(64),
          created_at: '2026-12-27T16:15:00Z',
        });

        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(target),
        });
      }
    }

    if (path === '/api/v1/audit/verify') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          valid: true,
          total_events: auditEvents.length,
          broken_at_sequence: null,
          reason: null,
        }),
      });
    }

    if (path === '/api/v1/audit') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(auditEvents),
      });
    }

    return route.fulfill({
      status: 404,
      contentType: 'application/json',
      body: JSON.stringify({ detail: `Unhandled mock route: ${method} ${path}` }),
    });
  });
}

test.describe('AI Administrative Agent E2E Workflows', () => {
  test('authenticates executive persona and renders dashboard overview KPIs', async ({ page }) => {
    await installMockAdminAgentApi(page);
    await page.goto('/');

    await expect(page.getByRole('heading', { name: 'AI Administrative Agent' })).toBeVisible();
    await expect(page.getByText('API Healthy (mock)')).toBeVisible();

    await page.getByRole('button', { name: /Maya Lin/i }).click();

    await expect(page.getByText('Maya Lin (executive)')).toBeVisible();
    await expect(page.getByText(/SHA-256 Chain Verified/i)).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Executive Scheduling' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Correspondence Triage' })).toBeVisible();
  });

  test('navigates scheduling view, inspects calendar conflicts, and solves multi-timezone slots', async ({
    page,
  }) => {
    await installMockAdminAgentApi(page);
    await page.goto('/');

    await page.getByRole('button', { name: /Maya Lin/i }).click();
    await page.getByRole('tab', { name: /Scheduling/i }).click();

    await expect(page.getByText(/Executive Calendar Profile — Maya Lin/i)).toBeVisible();
    await expect(page.getByText(/1 Active Calendar Conflict/i)).toBeVisible();

    await page.getByRole('button', { name: /Find Optimal Slots/i }).click();
    await expect(page.getByText(/Score 97\.5\/100/i)).toBeVisible();
    await expect(page.getByText(/Wed 2026-12-30 15:00 GMT/i)).toBeVisible();
  });

  test('drafts guarded correspondence reply and completes HITL approval gate with SHA-256 verification', async ({
    page,
  }) => {
    await installMockAdminAgentApi(page);
    await page.goto('/');

    await page.getByRole('button', { name: /Maya Lin/i }).click();

    // Triage view: inspect SLA-breached P1 message, synthesize guarded draft, queue for HITL
    await page.getByRole('tab', { name: /Triage/i }).click();
    await expect(page.getByText('Triaged Inbox (2)')).toBeVisible();
    await expect(page.getByText('SLA Breached')).toBeVisible();

    await page.getByRole('button', { name: /Generate AI Draft Reply/i }).click();
    await expect(page.locator('#draft-body')).toHaveValue(/Wednesday 10:00 EST \/ 15:00 GMT/);
    await expect(page.getByText(/Message stays unsent until approved/i)).toBeVisible();

    await page.getByRole('button', { name: /Queue Draft for Human Approval/i }).click();
    await expect(
      page.getByText(/Queued reply for 'Rescheduling UK Partner Legal Hold Sync'/i),
    ).toBeVisible();

    // Approvals & Audit view: review, approve, and verify SHA-256 ledger integrity
    await page.getByRole('tab', { name: /Approvals & Audit/i }).click();
    await expect(
      page.getByRole('heading', { name: 'Send Reply: Rescheduling UK Partner Legal Hold Sync' }),
    ).toBeVisible();

    const noteInput = page.getByLabel(
      'Review note for Send Reply: Rescheduling UK Partner Legal Hold Sync',
    );
    await noteInput.fill('Approved executive slot proposal for UK partner sync.');
    await page.getByRole('button', { name: /Approve & Execute/i }).first().click();

    await expect(
      page.getByText(/Approved & executed 'Send Reply: Rescheduling UK Partner Legal Hold Sync'/i),
    ).toBeVisible();

    await page.getByRole('button', { name: /Verify SHA-256 Chain/i }).click();
    await expect(page.getByText(/SHA-256 audit chain verified intact across/i)).toBeVisible();
  });

  test('enforces read-only RBAC guard in Approvals view for assistant role', async ({ page }) => {
    await installMockAdminAgentApi(page);
    await page.goto('/');

    await page.getByRole('button', { name: /Alex Rivera/i }).click();
    await expect(page.getByText('Alex Rivera (assistant)')).toBeVisible();

    await page.getByRole('tab', { name: /Approvals & Audit/i }).click();
    await expect(page.getByText(/Read-only RBAC mode/i)).toBeVisible();
    await expect(page.getByRole('button', { name: /Approve & Execute/i }).first()).toBeDisabled();
  });
});
