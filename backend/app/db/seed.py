from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import hash_password
from app.briefings.embeddings import EmbeddingService
from app.core.config import Settings
from app.core.time_utils import utc_now, validate_iana_timezone
from app.db.base import new_uuid
from app.db.models import (
    ApprovalRequest,
    CalendarEvent,
    ContextDocument,
    ExecutiveProfile,
    InboxMessage,
    MeetingBriefing,
    TravelItinerary,
    TravelPolicy,
    UserAccount,
)


def _next_weekday_utc(days_ahead: int, hour: int, minute: int, tz: ZoneInfo) -> datetime:
    """Return a future weekday timestamp at the requested executive local hour in UTC."""
    local_now = utc_now().astimezone(tz)
    candidate = (local_now + timedelta(days=days_ahead)).replace(
        hour=hour, minute=minute, second=0, microsecond=0
    )
    while candidate.weekday() >= 5:
        candidate += timedelta(days=1)
    return candidate.astimezone(ZoneInfo("UTC"))


async def _seed_demo_users(session: AsyncSession, settings: Settings) -> None:
    if settings.app_env.strip().lower() == "production":
        return
    existing_user = await session.scalar(select(UserAccount.id).limit(1))
    if existing_user is not None:
        return

    pw_hash = hash_password(settings.demo_seed_password)
    demo_users = [
        UserAccount(
            id=new_uuid(),
            name="Maya Lin",
            email="maya.lin@acme-exec.example",
            password_hash=pw_hash,
            role="executive",
            is_active=True,
        ),
        UserAccount(
            id=new_uuid(),
            name="Elena Reyes",
            email="elena.cos@acme-exec.example",
            password_hash=pw_hash,
            role="chief_of_staff",
            is_active=True,
        ),
        UserAccount(
            id=new_uuid(),
            name="Alex Rivera",
            email="alex.assistant@acme-exec.example",
            password_hash=pw_hash,
            role="assistant",
            is_active=True,
        ),
    ]
    for user in demo_users:
        session.add(user)


async def seed_demo_data(session: AsyncSession, settings: Settings) -> None:
    """Populate realistic interconnected demo records if the database is empty."""
    await _seed_demo_users(session, settings)

    existing_profile = await session.scalar(select(ExecutiveProfile.id).limit(1))
    if existing_profile is not None:
        await session.commit()
        return

    from app.approvals.service import record_audit_event

    tz = validate_iana_timezone(settings.default_executive_timezone)
    now = utc_now()
    embedding_svc = EmbeddingService(settings)

    exec_id = new_uuid()
    profile = ExecutiveProfile(
        id=exec_id,
        name="Maya Lin",
        email="maya.lin@acme-exec.example",
        timezone=tz.key,
        workday_start_hour=9,
        workday_end_hour=17,
        buffer_minutes=15,
        protected_blocks_json=[
            {
                "label": "Morning Deep Strategy Block",
                "days": ["tuesday", "thursday"],
                "start_hour": 9,
                "start_minute": 0,
                "end_hour": 11,
                "end_minute": 0,
            }
        ],
    )
    session.add(profile)

    base_day1 = _next_weekday_utc(1, 10, 0, tz)
    base_day2 = _next_weekday_utc(2, 13, 0, tz)
    base_day3 = _next_weekday_utc(3, 9, 30, tz)

    evt_board_prep_id = new_uuid()
    evt_focus_id = new_uuid()
    evt_apac_id = new_uuid()
    evt_london_conflict_id = new_uuid()
    evt_renewal_id = new_uuid()

    local_day1_focus = base_day1.astimezone(tz).replace(hour=8, minute=30, second=0, microsecond=0)
    events = [
        CalendarEvent(
            id=evt_focus_id,
            executive_id=exec_id,
            title="Executive Strategy Deep Work",
            description="Protected focus window for Q4 board narrative review.",
            start_utc=local_day1_focus.astimezone(ZoneInfo("UTC")),
            end_utc=(local_day1_focus + timedelta(minutes=75)).astimezone(ZoneInfo("UTC")),
            organizer_timezone=tz.key,
            attendees_json=[],
            location="Private Office / Focus Mode",
            priority="focus_block",
            is_protected=True,
            status="confirmed",
            external_invite_sent=False,
        ),
        CalendarEvent(
            id=evt_board_prep_id,
            executive_id=exec_id,
            title="Q4 Board Audit & Risk Committee Prep",
            description="Review Q4 operating metrics, SOC2 milestones, and travel budget variance.",
            start_utc=base_day1,
            end_utc=base_day1 + timedelta(minutes=60),
            organizer_timezone=tz.key,
            attendees_json=[
                {
                    "name": "Elena Vance",
                    "email": "elena.vance@northstar-board.example",
                    "timezone": "America/New_York",
                },
                {
                    "name": "Marcus Thorne",
                    "email": "marcus.thorne@acme-exec.example",
                    "timezone": "Europe/London",
                },
            ],
            location="Boardroom A / Secure Meet",
            priority="critical",
            is_protected=True,
            status="confirmed",
            external_invite_sent=True,
        ),
        CalendarEvent(
            id=evt_london_conflict_id,
            executive_id=exec_id,
            title="UK Partner Legal Hold Sync (Overlap Alert)",
            description="Tentative cross-border partner sync overlapping the Board Prep window.",
            start_utc=base_day1 + timedelta(minutes=30),
            end_utc=base_day1 + timedelta(minutes=75),
            organizer_timezone="Europe/London",
            attendees_json=[
                {
                    "name": "Oliver Grant",
                    "email": "oliver.grant@ukpartners.example",
                    "timezone": "Europe/London",
                }
            ],
            location="Zoom",
            priority="high",
            is_protected=False,
            status="tentative",
            external_invite_sent=False,
        ),
        CalendarEvent(
            id=evt_apac_id,
            executive_id=exec_id,
            title="Tokyo Subsidiary Ops Check-In",
            description="Monthly operational cadence with Tokyo engineering & logistics leads.",
            start_utc=base_day2,
            end_utc=base_day2 + timedelta(minutes=45),
            organizer_timezone="Asia/Tokyo",
            attendees_json=[
                {
                    "name": "Kenji Sato",
                    "email": "kenji.sato@acme-apac.example",
                    "timezone": "Asia/Tokyo",
                }
            ],
            location="Teams Secure Room",
            priority="normal",
            is_protected=False,
            status="confirmed",
            external_invite_sent=True,
        ),
        CalendarEvent(
            id=evt_renewal_id,
            executive_id=exec_id,
            title="Meridian Enterprise Renewal Alignment",
            description="Pre-signature executive check before Q4 commercial close.",
            start_utc=base_day3,
            end_utc=base_day3 + timedelta(minutes=45),
            organizer_timezone=tz.key,
            attendees_json=[
                {
                    "name": "Priya Patel",
                    "email": "priya.patel@meridian-corp.example",
                    "timezone": "America/Los_Angeles",
                }
            ],
            location="Google Meet",
            priority="high",
            is_protected=False,
            status="confirmed",
            external_invite_sent=True,
        ),
    ]
    for evt in events:
        session.add(evt)

    policy = TravelPolicy(
        id=new_uuid(),
        name="Executive Global Travel Standard 2026",
        max_flight_usd=1600.0,
        max_hotel_nightly_usd=400.0,
        allowed_cabin_classes_json=["economy", "premium_economy", "business"],
        advance_booking_days=7,
        require_approval_above_usd=750.0,
        preferred_airlines_json=["Delta", "British Airways", "United", "ANA"],
        is_active=True,
    )
    session.add(policy)

    lhr_dep = now + timedelta(days=9)
    lhr_ret = now + timedelta(days=12)
    itin_lhr = TravelItinerary(
        id=new_uuid(),
        traveler_name="Maya Lin",
        trip_title="London Board Summit & UK Partner Briefing",
        origin="JFK",
        destination="LHR",
        departure_utc=lhr_dep,
        return_utc=lhr_ret,
        purpose="Quarterly Board Summit and UK commercial expansion review.",
        status="disrupted",
        total_estimated_usd=1980.0,
        policy_compliant=True,
        policy_violations_json=[],
        segments_json=[
            {
                "segment_type": "flight",
                "carrier": "British Airways",
                "reference": "BA 174",
                "origin": "JFK",
                "destination": "LHR",
                "depart_utc": lhr_dep.isoformat(),
                "arrive_utc": (lhr_dep + timedelta(hours=7)).isoformat(),
                "cabin_class": "premium_economy",
                "nightly_rate_usd": None,
                "nights": None,
                "cost_usd": 1240.0,
            },
            {
                "segment_type": "hotel",
                "carrier": "The Rosewood Holborn",
                "reference": "CORP-LHR-882",
                "origin": "London",
                "destination": "London",
                "depart_utc": (lhr_dep + timedelta(hours=8)).isoformat(),
                "arrive_utc": lhr_ret.isoformat(),
                "cabin_class": None,
                "nightly_rate_usd": 370.0,
                "nights": 2,
                "cost_usd": 740.0,
            },
        ],
        contingency_plan_json=[
            {
                "option_type": "backup_flight",
                "title": "Rebook onto Virgin Atlantic VS 46 (2h15m later)",
                "details": (
                    "Hold refundable backup seat in Premium Economy via corporate desk; "
                    "preserves afternoon Board dinner."
                ),
                "estimated_extra_usd": 145.0,
            },
            {
                "option_type": "remote_fallback",
                "title": "Shift morning session to encrypted video bridge",
                "details": (
                    "Notify Elena Vance & Marcus Thorne 4h prior if North Atlantic storm "
                    "delays arrival past 13:00 GMT."
                ),
                "estimated_extra_usd": 0.0,
            },
        ],
        disruption_alerts_json=[
            {
                "severity": "warning",
                "source": "FAA / Heathrow Operations Feed",
                "message": "Forecast North Atlantic jet-stream turbulence (+90m arrival risk).",
                "reported_utc": (now - timedelta(hours=2)).isoformat(),
            }
        ],
    )

    sfo_dep = now + timedelta(days=18)
    sfo_ret = now + timedelta(days=20)
    itin_sfo = TravelItinerary(
        id=new_uuid(),
        traveler_name="Maya Lin",
        trip_title="San Francisco Customer Advisory Board",
        origin="EWR",
        destination="SFO",
        departure_utc=sfo_dep,
        return_utc=sfo_ret,
        purpose="Annual customer advisory council keynote and Meridian renewal dinner.",
        status="draft",
        total_estimated_usd=1120.0,
        policy_compliant=True,
        policy_violations_json=[],
        segments_json=[
            {
                "segment_type": "flight",
                "carrier": "United",
                "reference": "UA 412",
                "origin": "EWR",
                "destination": "SFO",
                "depart_utc": sfo_dep.isoformat(),
                "arrive_utc": (sfo_dep + timedelta(hours=6)).isoformat(),
                "cabin_class": "economy",
                "nightly_rate_usd": None,
                "nights": None,
                "cost_usd": 520.0,
            },
            {
                "segment_type": "hotel",
                "carrier": "Palace Hotel SF",
                "reference": "CORP-SFO-194",
                "origin": "San Francisco",
                "destination": "San Francisco",
                "depart_utc": (sfo_dep + timedelta(hours=7)).isoformat(),
                "arrive_utc": sfo_ret.isoformat(),
                "cabin_class": None,
                "nightly_rate_usd": 300.0,
                "nights": 2,
                "cost_usd": 600.0,
            },
        ],
        contingency_plan_json=[
            {
                "option_type": "backup_flight",
                "title": "Delta DL 308 JFK->SFO later departure",
                "details": "Alternate departure from JFK with same-day evening arrival.",
                "estimated_extra_usd": 95.0,
            }
        ],
        disruption_alerts_json=[],
    )
    session.add(itin_lhr)
    session.add(itin_sfo)

    doc_board_memo = ContextDocument(
        id=new_uuid(),
        title="Q4 Board Audit & Risk Committee Memo",
        doc_type="board_memo",
        source_uri="sharepoint://board/2026-q4-audit-memo.md",
        author="Marcus Thorne",
        attendee_emails_json=[
            "elena.vance@northstar-board.example",
            "marcus.thorne@acme-exec.example",
        ],
        tags_json=["board", "audit", "q4", "risk", "soc2"],
        content=(
            "Q4 gross margin reached 74.2%, exceeding plan by 180 bps. SOC2 Type II continuous "
            "monitoring passed with zero critical findings.\n"
            "ACTION: Maya Lin to sign off on the UK subsidiary data residency addendum by Friday.\n"
            "ACTION: Marcus Thorne to deliver updated 2027 travel budget variance breakdown.\n"
            "Sensitivity: External audit partner questioned vendor concentration in EMEA."
        ),
    )
    doc_elena_bio = ContextDocument(
        id=new_uuid(),
        title="Attendee Profile — Elena Vance (Audit Chair)",
        doc_type="attendee_profile",
        source_uri="crm://contacts/elena-vance",
        author="Chief of Staff",
        attendee_emails_json=["elena.vance@northstar-board.example"],
        tags_json=["board", "elena", "governance"],
        content=(
            "Elena Vance chairs the Northstar Audit & Risk Committee. Prefers concise 3-bullet "
            "executive summaries upfront followed by explicit risk mitigations. Previously raised "
            "questions about human-in-the-loop controls for automated AI email workflows."
        ),
    )
    doc_action_tracker = ContextDocument(
        id=new_uuid(),
        title="Executive Staff Action Tracker — Week 47",
        doc_type="action_tracker",
        source_uri="notion://exec-ops/action-tracker-w47",
        author="Chief of Staff",
        attendee_emails_json=[
            "maya.lin@acme-exec.example",
            "marcus.thorne@acme-exec.example",
            "kenji.sato@acme-apac.example",
        ],
        tags_json=["actions", "q4", "board", "apac"],
        content=(
            "Open executive commitments:\n"
            "ACTION: Confirm Heathrow contingency travel plan ahead of Board Summit "
            "(Owner: Maya).\n"
            "TODO: Share Tokyo latency benchmark summary before Thursday APAC ops cadence.\n"
            "[ ] Finalize Meridian Enterprise MSA redlines prior to Customer Advisory dinner."
        ),
    )
    doc_meridian = ContextDocument(
        id=new_uuid(),
        title="Meridian Enterprise $420k Renewal Brief",
        doc_type="account_brief",
        source_uri="crm://accounts/meridian-enterprise",
        author="Revenue Operations",
        attendee_emails_json=["priya.patel@meridian-corp.example"],
        tags_json=["meridian", "renewal", "enterprise", "escalation"],
        content=(
            "Meridian Enterprise (ARR $420,000) renewal window closes in 12 days. VP Priya Patel "
            "requested executive confirmation on PII redaction guarantees for cloud LLM usage.\n"
            "ACTION: Send signed security attestation summary to Priya Patel today."
        ),
    )
    doc_tokyo = ContextDocument(
        id=new_uuid(),
        title="APAC Logistics & Support Latency Note",
        doc_type="ops_note",
        source_uri="confluence://apac/q4-latency-note",
        author="Kenji Sato",
        attendee_emails_json=["kenji.sato@acme-apac.example"],
        tags_json=["tokyo", "apac", "ops"],
        content=(
            "Tokyo regional cluster maintained 99.98% uptime. Peak onboarding volume expected "
            "next month; cross-timezone escalation handoff between NYC and Tokyo improved by 34%."
        ),
    )
    for doc in [doc_board_memo, doc_elena_bio, doc_action_tracker, doc_meridian, doc_tokyo]:
        combined = f"{doc.title} {' '.join(doc.tags_json)} {doc.content}"
        doc.embedding_json = await embedding_svc.embed_text(combined)
        session.add(doc)

    briefing_id = new_uuid()
    seeded_briefing = MeetingBriefing(
        id=briefing_id,
        calendar_event_id=evt_board_prep_id,
        meeting_title="Q4 Board Audit & Risk Committee Prep",
        meeting_time_utc=base_day1,
        attendees_json=[
            {
                "name": "Elena Vance",
                "email": "elena.vance@northstar-board.example",
                "role": "Audit Chair",
            },
            {
                "name": "Marcus Thorne",
                "email": "marcus.thorne@acme-exec.example",
                "role": "CFO",
            },
        ],
        executive_summary=(
            "Synthesized across 3 internal governance records: Q4 gross margin is +180 bps ahead "
            "of plan at 74.2% with clean SOC2 Type II monitoring. Focus the discussion on UK data "
            "residency sign-off, travel variance, and HITL AI guardrails."
        ),
        talking_points_json=[
            "Lead with 74.2% Q4 gross margin and zero critical SOC2 Type II audit findings.",
            "Walk Elena Vance through HITL approval gates & SHA-256 audit ledger guarantees.",
            "Confirm UK subsidiary data residency addendum signature timeline with Marcus Thorne.",
        ],
        open_action_items_json=[
            {
                "owner": "Maya Lin",
                "item": "Sign off on the UK subsidiary data residency addendum by Friday.",
                "due_date": "Friday",
                "status": "open",
                "source_doc_id": doc_board_memo.id,
            },
            {
                "owner": "Marcus Thorne",
                "item": "Deliver updated 2027 travel budget variance breakdown.",
                "due_date": "This week",
                "status": "open",
                "source_doc_id": doc_board_memo.id,
            },
        ],
        risks_and_sensitivities_json=[
            "External audit partner questioned vendor concentration in EMEA.",
            "Elena Vance prefers concise 3-bullet metrics before deep dives.",
        ],
        citations_json=[
            {
                "document_id": doc_board_memo.id,
                "title": doc_board_memo.title,
                "source_uri": doc_board_memo.source_uri,
                "relevance_score": 0.96,
                "excerpt": (
                    "Q4 gross margin reached 74.2%, exceeding plan by 180 bps. SOC2 Type II "
                    "continuous monitoring passed with zero critical findings."
                ),
            },
            {
                "document_id": doc_elena_bio.id,
                "title": doc_elena_bio.title,
                "source_uri": doc_elena_bio.source_uri,
                "relevance_score": 0.88,
                "excerpt": (
                    "Elena Vance chairs the Northstar Audit & Risk Committee. Previously raised "
                    "questions about human-in-the-loop controls."
                ),
            },
        ],
        llm_provider_used="mock",
        pii_redacted=True,
        status="ready",
    )
    session.add(seeded_briefing)

    msg_escalation_id = new_uuid()
    approval_reply_id = new_uuid()
    draft_subject = "Re: URGENT: Meridian Enterprise Security Attestation & Renewal"
    draft_body = (
        "Hi Priya,\n\n"
        "Thank you for flagging this ahead of our Q4 close. I am attaching our signed SOC2 Type II "
        "summary and confirming that outbound cloud LLM routing enforces automatic PII redaction "
        "by default, with local-only Ollama support available for regulated workflows.\n\n"
        "I have also reserved time on our upcoming sync to finalize the redlines.\n\n"
        "Best regards,\nMaya Lin"
    )

    msg_escalation = InboxMessage(
        id=msg_escalation_id,
        sender_name="Priya Patel",
        sender_email="priya.patel@meridian-corp.example",
        recipient_email="maya.lin@acme-exec.example",
        subject="URGENT: Meridian Enterprise Security Attestation & Renewal",
        body=(
            "Hi Maya, our procurement legal team needs written confirmation on cloud LLM PII "
            "redaction controls and your SOC2 summary by end of day to release the $420k renewal."
        ),
        received_utc=now - timedelta(minutes=75),
        category="client_escalation",
        priority="p0_critical",
        sla_due_utc=now - timedelta(minutes=15),
        sla_breached=True,
        triage_status="draft_pending_approval",
        ai_rationale=(
            "Classified P0 Critical: Contains URGENT revenue-blocking renewal escalation from "
            "Meridian Enterprise VP; 1h SLA exceeded."
        ),
        suggested_actions_json=[
            "Review and approve pre-drafted reply with SOC2 & PII redaction confirmation.",
            "Confirm legal security packet attachment before dispatch.",
        ],
        draft_subject=draft_subject,
        draft_reply=draft_body,
        llm_provider_used="mock",
        pii_redacted=True,
        approval_id=approval_reply_id,
    )
    msg_scheduling = InboxMessage(
        id=new_uuid(),
        sender_name="Oliver Grant",
        sender_email="oliver.grant@ukpartners.example",
        recipient_email="maya.lin@acme-exec.example",
        subject="Rescheduling UK Partner Legal Hold Sync",
        body=(
            "Hi Maya, noticed our tentative call overlaps with your Board Committee prep. "
            "Could we find a 45-minute window that works for New York and London this week?"
        ),
        received_utc=now - timedelta(hours=2),
        category="scheduling_request",
        priority="p1_high",
        sla_due_utc=now + timedelta(hours=2),
        sla_breached=False,
        triage_status="triaged",
        ai_rationale=(
            "Classified P1 High: External partner requesting multi-timezone calendar resolution."
        ),
        suggested_actions_json=[
            "Run Multi-Party Timezone Solver for New York + London.",
            "Queue calendar invite change for approval.",
        ],
    )
    msg_travel = InboxMessage(
        id=new_uuid(),
        sender_name="Corporate Travel Desk",
        sender_email="alerts@corp-travel.example",
        recipient_email="maya.lin@acme-exec.example",
        subject="Weather Advisory: BA 174 JFK -> LHR Jet-Stream Delay Risk",
        body=(
            "Advisory for traveler Maya Lin: Forecast North Atlantic turbulence may add 90m to "
            "BA 174. Virgin Atlantic VS 46 backup hold is available."
        ),
        received_utc=now - timedelta(hours=3),
        category="travel_update",
        priority="p1_high",
        sla_due_utc=now + timedelta(hours=1),
        sla_breached=False,
        triage_status="triaged",
        ai_rationale="Classified P1 High: Active travel disruption notice impacting Board Summit.",
        suggested_actions_json=[
            "Verify VS 46 contingency option in Travel Logistics.",
            "Alert London attendees if delay probability increases.",
        ],
    )
    msg_billing = InboxMessage(
        id=new_uuid(),
        sender_name="Northstar Legal Billing",
        sender_email="billing@northstar-law.example",
        recipient_email="maya.lin@acme-exec.example",
        subject="Monthly Retainer Invoice #NL-2026-11 Ready for Review",
        body="Please confirm PO approval for November corporate counsel retainer ($8,500).",
        received_utc=now - timedelta(hours=6),
        category="vendor_billing",
        priority="p2_normal",
        sla_due_utc=now + timedelta(hours=18),
        sla_breached=False,
        triage_status="triaged",
        ai_rationale="Classified P2 Normal: Standard monthly vendor invoice confirmation.",
        suggested_actions_json=["Route PO confirmation to Finance Ops."],
    )
    msg_newsletter = InboxMessage(
        id=new_uuid(),
        sender_name="Cloud Security Weekly",
        sender_email="digest@cloudsecweekly.example",
        recipient_email="maya.lin@acme-exec.example",
        subject="Weekly Digest: Enterprise AI Governance Trends",
        body=(
            "Top stories this week in zero-trust architecture and compliance automation. "
            "Unsubscribe anytime."
        ),
        received_utc=now - timedelta(hours=12),
        category="newsletter",
        priority="p3_low",
        sla_due_utc=now + timedelta(hours=60),
        sla_breached=False,
        triage_status="triaged",
        ai_rationale=(
            "Classified P3 Low: Informational newsletter digest; no immediate action required."
        ),
        suggested_actions_json=["Archive after skimming."],
    )

    for msg in [msg_escalation, msg_scheduling, msg_travel, msg_billing, msg_newsletter]:
        session.add(msg)

    pending_approval = ApprovalRequest(
        id=approval_reply_id,
        domain="triage",
        action_type="send_email_reply",
        target_id=msg_escalation_id,
        title="Send Reply: Meridian Enterprise Security Attestation & Renewal",
        summary=(
            "External email to priya.patel@meridian-corp.example confirming SOC2 summary and "
            "outbound PII redaction guarantees."
        ),
        payload_json={
            "recipient": "priya.patel@meridian-corp.example",
            "draft_subject": draft_subject,
            "draft_reply": draft_body,
        },
        risk_level="high",
        status="pending",
        requested_by="ai-admin-agent",
    )
    session.add(pending_approval)
    await session.flush()

    await record_audit_event(
        session,
        event_type="workspace.seeded",
        domain="system",
        entity_id=exec_id,
        actor="system:seed",
        details={
            "executive_email": profile.email,
            "events_count": len(events),
            "itineraries_count": 2,
            "documents_count": 5,
            "messages_count": 5,
        },
    )
    await record_audit_event(
        session,
        event_type="approval.requested",
        domain="triage",
        entity_id=approval_reply_id,
        actor="ai-admin-agent",
        details={
            "action_type": "send_email_reply",
            "target_id": msg_escalation_id,
            "risk_level": "high",
        },
    )
    await session.commit()
