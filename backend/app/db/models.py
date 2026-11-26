from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time_utils import utc_now
from app.db.base import Base, TimestampMixin, UTCDateTime, new_uuid


class ApprovalRequest(TimestampMixin, Base):
    """Human-in-the-loop approval record gating external side effects."""

    __tablename__ = "approval_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    domain: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(16), default="medium", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True, nullable=False)
    requested_by: Mapped[str] = mapped_column(
        String(120), default="ai-admin-agent", nullable=False
    )
    reviewed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class AuditEvent(Base):
    """Append-only, SHA-256 hash-chained audit trail record."""

    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    sequence: Mapped[int] = mapped_column(Integer, unique=True, index=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    domain: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    previous_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)


class ExecutiveProfile(TimestampMixin, Base):
    """Executive scheduling preferences, working hours, and protected focus blocks."""

    __tablename__ = "executive_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="America/New_York", nullable=False)
    workday_start_hour: Mapped[int] = mapped_column(Integer, default=9, nullable=False)
    workday_end_hour: Mapped[int] = mapped_column(Integer, default=17, nullable=False)
    buffer_minutes: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    protected_blocks_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )


class CalendarEvent(TimestampMixin, Base):
    """Executive calendar commitment or protected focus block."""

    __tablename__ = "calendar_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    executive_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("executive_profiles.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    start_utc: Mapped[datetime] = mapped_column(UTCDateTime(), index=True, nullable=False)
    end_utc: Mapped[datetime] = mapped_column(UTCDateTime(), index=True, nullable=False)
    organizer_timezone: Mapped[str] = mapped_column(
        String(64), default="America/New_York", nullable=False
    )
    attendees_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    location: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    priority: Mapped[str] = mapped_column(String(24), default="normal", nullable=False)
    is_protected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="confirmed", nullable=False)
    external_invite_sent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    approval_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class TravelPolicy(TimestampMixin, Base):
    """Corporate travel spending caps and approval guardrails."""

    __tablename__ = "travel_policies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    max_flight_usd: Mapped[float] = mapped_column(Float, default=1200.0, nullable=False)
    max_hotel_nightly_usd: Mapped[float] = mapped_column(Float, default=350.0, nullable=False)
    allowed_cabin_classes_json: Mapped[list[str]] = mapped_column(
        JSON, default=list, nullable=False
    )
    advance_booking_days: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    require_approval_above_usd: Mapped[float] = mapped_column(Float, default=500.0, nullable=False)
    preferred_airlines_json: Mapped[list[str]] = mapped_column(
        JSON, default=list, nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class TravelItinerary(TimestampMixin, Base):
    """Multi-segment business travel itinerary with policy checks and contingencies."""

    __tablename__ = "travel_itineraries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    traveler_name: Mapped[str] = mapped_column(String(120), nullable=False)
    trip_title: Mapped[str] = mapped_column(String(255), nullable=False)
    origin: Mapped[str] = mapped_column(String(64), nullable=False)
    destination: Mapped[str] = mapped_column(String(64), nullable=False)
    departure_utc: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    return_utc: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    purpose: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="draft", index=True, nullable=False)
    total_estimated_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    policy_compliant: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    policy_violations_json: Mapped[list[str]] = mapped_column(
        JSON, default=list, nullable=False
    )
    segments_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    contingency_plan_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    disruption_alerts_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    approval_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class ContextDocument(TimestampMixin, Base):
    """Shared document, memo, or attendee record used as cited briefing context."""

    __tablename__ = "context_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(48), default="memo", nullable=False)
    source_uri: Mapped[str] = mapped_column(String(255), nullable=False)
    author: Mapped[str] = mapped_column(String(120), default="Executive Staff", nullable=False)
    attendee_emails_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    tags_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding_json: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)


class MeetingBriefing(TimestampMixin, Base):
    """Pre-meeting briefing dossier synthesized with cited source excerpts."""

    __tablename__ = "meeting_briefings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    calendar_event_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("calendar_events.id", ondelete="SET NULL"),
        nullable=True,
    )
    meeting_title: Mapped[str] = mapped_column(String(255), nullable=False)
    meeting_time_utc: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    attendees_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    executive_summary: Mapped[str] = mapped_column(Text, nullable=False)
    talking_points_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    open_action_items_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    risks_and_sensitivities_json: Mapped[list[str]] = mapped_column(
        JSON, default=list, nullable=False
    )
    citations_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    llm_provider_used: Mapped[str] = mapped_column(String(32), default="mock", nullable=False)
    pii_redacted: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="ready", nullable=False)
    approval_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class InboxMessage(TimestampMixin, Base):
    """Inbound correspondence item triaged with SLA tracking and guarded draft replies."""

    __tablename__ = "inbox_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    sender_name: Mapped[str] = mapped_column(String(120), nullable=False)
    sender_email: Mapped[str] = mapped_column(String(255), nullable=False)
    recipient_email: Mapped[str] = mapped_column(
        String(255), default="maya.lin@acme-exec.example", nullable=False
    )
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    received_utc: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)
    category: Mapped[str] = mapped_column(String(48), default="internal_fyi", nullable=False)
    priority: Mapped[str] = mapped_column(
        String(24), default="p2_normal", index=True, nullable=False
    )
    sla_due_utc: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    sla_breached: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    triage_status: Mapped[str] = mapped_column(
        String(32), default="triaged", index=True, nullable=False
    )
    ai_rationale: Mapped[str] = mapped_column(Text, default="", nullable=False)
    suggested_actions_json: Mapped[list[str]] = mapped_column(
        JSON, default=list, nullable=False
    )
    draft_subject: Mapped[str | None] = mapped_column(String(255), nullable=True)
    draft_reply: Mapped[str | None] = mapped_column(Text, nullable=True)
    llm_provider_used: Mapped[str | None] = mapped_column(String(32), nullable=True)
    pii_redacted: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    approval_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class UserAccount(TimestampMixin, Base):
    """Authenticated workspace operator with RBAC role assignment."""

    __tablename__ = "user_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="assistant", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class BackgroundJobRun(TimestampMixin, Base):
    """Execution record for scheduled and manual automation sweeps."""

    __tablename__ = "background_job_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    job_name: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="completed", nullable=False)
    trigger: Mapped[str] = mapped_column(String(24), default="manual", nullable=False)
    triggered_by: Mapped[str] = mapped_column(String(120), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
