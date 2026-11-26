export interface HealthStatus {
  status: string;
  service: string;
  app_name: string;
  version: string;
  environment: string;
  llm_provider: string;
  database?: string;
  pii_redaction_enabled?: boolean;
}

export interface UserAccount {
  id: string;
  name: string;
  email: string;
  role: 'executive' | 'chief_of_staff' | 'assistant' | 'admin' | string;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in_seconds: number;
  user: UserAccount;
}

export interface DemoAccountHint {
  name: string;
  email: string;
  role: string;
}

export interface DemoAuthInfo {
  auth_required: boolean;
  demo_accounts_enabled: boolean;
  demo_passcode?: string | null;
  demo_accounts: DemoAccountHint[];
}

export interface OverviewMetrics {
  executive_name: string;
  executive_timezone: string;
  upcoming_events_count: number;
  scheduling_conflicts_count: number;
  itineraries_count: number;
  active_disruptions_count: number;
  briefings_count: number;
  context_documents_count: number;
  open_messages_count: number;
  sla_breached_count: number;
  pending_approvals_count: number;
  audit_events_count: number;
  audit_chain_valid: boolean;
  llm_provider: string;
  pii_redaction_enabled: boolean;
}

export interface ProtectedBlock {
  label: string;
  days: string[];
  start_hour: number;
  start_minute: number;
  end_hour: number;
  end_minute: number;
}

export interface ExecutiveProfile {
  id: string;
  name: string;
  email: string;
  timezone: string;
  workday_start_hour: number;
  workday_end_hour: number;
  buffer_minutes: number;
  protected_blocks_json: ProtectedBlock[];
}

export interface CalendarEvent {
  id: string;
  executive_id: string;
  title: string;
  description: string;
  start_utc: string;
  end_utc: string;
  organizer_timezone: string;
  attendees_json: Array<{ name: string; email: string; timezone?: string }>;
  location: string;
  priority: string;
  is_protected: boolean;
  status: string;
  external_invite_sent: boolean;
  approval_id: string | null;
}

export interface ScheduleConflict {
  conflict_type: 'overlap' | 'buffer_breach' | 'protected_block_intrusion';
  severity: 'high' | 'medium';
  event_id: string;
  event_title: string;
  conflicting_event_id: string | null;
  conflicting_title: string;
  start_utc: string;
  end_utc: string;
  message: string;
}

export interface LocalizedSlotView {
  participant: string;
  email: string;
  timezone: string;
  local_start: string;
  local_end: string;
  within_workday: boolean;
}

export interface SlotSuggestion {
  start_utc: string;
  end_utc: string;
  score: number;
  rationale: string;
  localized_views: LocalizedSlotView[];
}

export interface SlotSolveResponse {
  executive_timezone: string;
  suggestions: SlotSuggestion[];
  evaluated_slots: number;
}

export interface TravelPolicy {
  id: string;
  name: string;
  max_flight_usd: number;
  max_hotel_nightly_usd: number;
  allowed_cabin_classes_json: string[];
  advance_booking_days: number;
  require_approval_above_usd: number;
  preferred_airlines_json: string[];
  is_active: boolean;
}

export interface TravelSegment {
  segment_type: 'flight' | 'hotel' | 'rail' | 'ground';
  carrier: string;
  reference: string;
  origin: string;
  destination: string;
  depart_utc: string;
  arrive_utc: string;
  cabin_class?: string | null;
  nightly_rate_usd?: number | null;
  nights?: number | null;
  cost_usd: number;
}

export interface ContingencyOption {
  option_type: string;
  title: string;
  details: string;
  estimated_extra_usd: number;
}

export interface DisruptionAlert {
  severity: 'info' | 'warning' | 'critical';
  source: string;
  message: string;
  reported_utc: string;
}

export interface TravelItinerary {
  id: string;
  traveler_name: string;
  trip_title: string;
  origin: string;
  destination: string;
  departure_utc: string;
  return_utc: string;
  purpose: string;
  status: string;
  total_estimated_usd: number;
  policy_compliant: boolean;
  policy_violations_json: string[];
  segments_json: TravelSegment[];
  contingency_plan_json: ContingencyOption[];
  disruption_alerts_json: DisruptionAlert[];
  approval_id: string | null;
}

export interface FareComparisonResult {
  carrier: string;
  flight_number: string;
  cabin_class: string;
  price_usd: number;
  stops: number;
  refundable: boolean;
  policy_compliant: boolean;
  violations: string[];
  preferred_carrier: boolean;
  savings_vs_highest_usd: number;
  recommended: boolean;
}

export interface FareComparisonResponse {
  policy_name: string;
  results: FareComparisonResult[];
  recommended_option: FareComparisonResult | null;
}

export interface ContextDocument {
  id: string;
  title: string;
  doc_type: string;
  source_uri: string;
  author: string;
  attendee_emails_json: string[];
  tags_json: string[];
  content: string;
  created_at: string;
}

export interface BriefingCitation {
  document_id: string;
  title: string;
  source_uri: string;
  relevance_score: number;
  excerpt: string;
}

export interface BriefingActionItem {
  owner: string;
  item: string;
  due_date: string | null;
  status: string;
  source_doc_id: string;
}

export interface MeetingBriefing {
  id: string;
  calendar_event_id: string | null;
  meeting_title: string;
  meeting_time_utc: string | null;
  attendees_json: Array<{ name: string; email: string; role?: string }>;
  executive_summary: string;
  talking_points_json: string[];
  open_action_items_json: BriefingActionItem[];
  risks_and_sensitivities_json: string[];
  citations_json: BriefingCitation[];
  llm_provider_used: string;
  pii_redacted: boolean;
  status: string;
  approval_id: string | null;
  created_at: string;
}

export interface InboxMessage {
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

export interface ApprovalRequest {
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

export interface AuditEvent {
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

export interface AuditChainVerification {
  valid: boolean;
  total_events: number;
  broken_at_sequence: number | null;
  reason: string | null;
}

export interface BackgroundJobRun {
  id: string;
  job_name: string;
  status: string;
  trigger: string;
  triggered_by: string;
  summary: string;
  metrics_json: Record<string, unknown>;
  started_at: string;
  completed_at: string | null;
  created_at: string;
}

export interface IntegrationChannelStatus {
  channel: string;
  provider: string;
  configured: boolean;
  live_mode: boolean;
}

const TOKEN_STORAGE_KEY = 'ai_admin_auth_token';
let memoryToken: string | null = null;

export function getAuthToken(): string | null {
  if (memoryToken) return memoryToken;
  try {
    const stored = window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
    if (stored) {
      memoryToken = stored;
      return stored;
    }
  } catch {
    // Ignore storage access errors in restricted environments
  }
  return null;
}

export function setAuthToken(token: string): void {
  memoryToken = token;
  try {
    window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
  } catch {
    // Ignore storage errors
  }
}

export function clearAuthToken(): void {
  memoryToken = null;
  try {
    window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // Ignore storage errors
  }
}

async function parseErrorDetail(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { detail?: unknown };
    if (typeof data.detail === 'string') {
      return data.detail;
    }
    if (Array.isArray(data.detail)) {
      return data.detail
        .map((item) =>
          typeof item === 'object' && item !== null && 'msg' in item
            ? String((item as { msg: unknown }).msg)
            : JSON.stringify(item)
        )
        .join('; ');
    }
  } catch {
    // Fall back to HTTP status text
  }
  return `Request failed with status ${response.status}`;
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  const token = getAuthToken();
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  const response = await fetch(url, { ...init, headers });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export function apiGet<T>(path: string): Promise<T> {
  return requestJson<T>(path);
}

export async function apiGetText(path: string): Promise<string> {
  const headers = new Headers();
  const token = getAuthToken();
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  const response = await fetch(path, { headers });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response));
  }
  return response.text();
}

export function apiPost<T>(path: string, body?: unknown): Promise<T> {
  return requestJson<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export function apiPut<T>(path: string, body: unknown): Promise<T> {
  return requestJson<T>(path, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

export function apiDelete(path: string): Promise<void> {
  return requestJson<void>(path, { method: 'DELETE' });
}
