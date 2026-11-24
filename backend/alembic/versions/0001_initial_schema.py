"""Initial schema for AI Administrative Agent.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-11-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "approval_requests",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("domain", sa.String(length=32), nullable=False),
        sa.Column("action_type", sa.String(length=64), nullable=False),
        sa.Column("target_id", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("risk_level", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("requested_by", sa.String(length=120), nullable=False),
        sa.Column("reviewed_by", sa.String(length=120), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_approval_requests_domain"), "approval_requests", ["domain"])
    op.create_index(op.f("ix_approval_requests_status"), "approval_requests", ["status"])
    op.create_index(op.f("ix_approval_requests_target_id"), "approval_requests", ["target_id"])

    op.create_table(
        "audit_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("domain", sa.String(length=32), nullable=False),
        sa.Column("entity_id", sa.String(length=64), nullable=False),
        sa.Column("actor", sa.String(length=120), nullable=False),
        sa.Column("request_id", sa.String(length=128), nullable=True),
        sa.Column("details_json", sa.JSON(), nullable=False),
        sa.Column("previous_hash", sa.String(length=64), nullable=False),
        sa.Column("event_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sequence"),
    )
    op.create_index(op.f("ix_audit_events_domain"), "audit_events", ["domain"])
    op.create_index(op.f("ix_audit_events_entity_id"), "audit_events", ["entity_id"])
    op.create_index(op.f("ix_audit_events_event_type"), "audit_events", ["event_type"])
    op.create_index(op.f("ix_audit_events_sequence"), "audit_events", ["sequence"], unique=True)

    op.create_table(
        "context_documents",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("doc_type", sa.String(length=48), nullable=False),
        sa.Column("source_uri", sa.String(length=255), nullable=False),
        sa.Column("author", sa.String(length=120), nullable=False),
        sa.Column("attendee_emails_json", sa.JSON(), nullable=False),
        sa.Column("tags_json", sa.JSON(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "executive_profiles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("workday_start_hour", sa.Integer(), nullable=False),
        sa.Column("workday_end_hour", sa.Integer(), nullable=False),
        sa.Column("buffer_minutes", sa.Integer(), nullable=False),
        sa.Column("protected_blocks_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )

    op.create_table(
        "inbox_messages",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("sender_name", sa.String(length=120), nullable=False),
        sa.Column("sender_email", sa.String(length=255), nullable=False),
        sa.Column("recipient_email", sa.String(length=255), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("received_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("category", sa.String(length=48), nullable=False),
        sa.Column("priority", sa.String(length=24), nullable=False),
        sa.Column("sla_due_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sla_breached", sa.Boolean(), nullable=False),
        sa.Column("triage_status", sa.String(length=32), nullable=False),
        sa.Column("ai_rationale", sa.Text(), nullable=False),
        sa.Column("suggested_actions_json", sa.JSON(), nullable=False),
        sa.Column("draft_subject", sa.String(length=255), nullable=True),
        sa.Column("draft_reply", sa.Text(), nullable=True),
        sa.Column("llm_provider_used", sa.String(length=32), nullable=True),
        sa.Column("pii_redacted", sa.Boolean(), nullable=False),
        sa.Column("approval_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_inbox_messages_priority"), "inbox_messages", ["priority"])
    op.create_index(op.f("ix_inbox_messages_triage_status"), "inbox_messages", ["triage_status"])

    op.create_table(
        "travel_itineraries",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("traveler_name", sa.String(length=120), nullable=False),
        sa.Column("trip_title", sa.String(length=255), nullable=False),
        sa.Column("origin", sa.String(length=64), nullable=False),
        sa.Column("destination", sa.String(length=64), nullable=False),
        sa.Column("departure_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("return_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("total_estimated_usd", sa.Float(), nullable=False),
        sa.Column("policy_compliant", sa.Boolean(), nullable=False),
        sa.Column("policy_violations_json", sa.JSON(), nullable=False),
        sa.Column("segments_json", sa.JSON(), nullable=False),
        sa.Column("contingency_plan_json", sa.JSON(), nullable=False),
        sa.Column("disruption_alerts_json", sa.JSON(), nullable=False),
        sa.Column("approval_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_travel_itineraries_status"), "travel_itineraries", ["status"])

    op.create_table(
        "travel_policies",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("max_flight_usd", sa.Float(), nullable=False),
        sa.Column("max_hotel_nightly_usd", sa.Float(), nullable=False),
        sa.Column("allowed_cabin_classes_json", sa.JSON(), nullable=False),
        sa.Column("advance_booking_days", sa.Integer(), nullable=False),
        sa.Column("require_approval_above_usd", sa.Float(), nullable=False),
        sa.Column("preferred_airlines_json", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "calendar_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("executive_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("start_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("organizer_timezone", sa.String(length=64), nullable=False),
        sa.Column("attendees_json", sa.JSON(), nullable=False),
        sa.Column("location", sa.String(length=255), nullable=False),
        sa.Column("priority", sa.String(length=24), nullable=False),
        sa.Column("is_protected", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("external_invite_sent", sa.Boolean(), nullable=False),
        sa.Column("approval_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["executive_id"], ["executive_profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_calendar_events_end_utc"), "calendar_events", ["end_utc"])
    op.create_index(op.f("ix_calendar_events_executive_id"), "calendar_events", ["executive_id"])
    op.create_index(op.f("ix_calendar_events_start_utc"), "calendar_events", ["start_utc"])

    op.create_table(
        "meeting_briefings",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("calendar_event_id", sa.String(length=36), nullable=True),
        sa.Column("meeting_title", sa.String(length=255), nullable=False),
        sa.Column("meeting_time_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attendees_json", sa.JSON(), nullable=False),
        sa.Column("executive_summary", sa.Text(), nullable=False),
        sa.Column("talking_points_json", sa.JSON(), nullable=False),
        sa.Column("open_action_items_json", sa.JSON(), nullable=False),
        sa.Column("risks_and_sensitivities_json", sa.JSON(), nullable=False),
        sa.Column("citations_json", sa.JSON(), nullable=False),
        sa.Column("llm_provider_used", sa.String(length=32), nullable=False),
        sa.Column("pii_redacted", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("approval_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["calendar_event_id"], ["calendar_events.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("meeting_briefings")
    op.drop_index(op.f("ix_calendar_events_start_utc"), table_name="calendar_events")
    op.drop_index(op.f("ix_calendar_events_executive_id"), table_name="calendar_events")
    op.drop_index(op.f("ix_calendar_events_end_utc"), table_name="calendar_events")
    op.drop_table("calendar_events")
    op.drop_table("travel_policies")
    op.drop_index(op.f("ix_travel_itineraries_status"), table_name="travel_itineraries")
    op.drop_table("travel_itineraries")
    op.drop_index(op.f("ix_inbox_messages_triage_status"), table_name="inbox_messages")
    op.drop_index(op.f("ix_inbox_messages_priority"), table_name="inbox_messages")
    op.drop_table("inbox_messages")
    op.drop_table("executive_profiles")
    op.drop_table("context_documents")
    op.drop_index(op.f("ix_audit_events_sequence"), table_name="audit_events")
    op.drop_index(op.f("ix_audit_events_event_type"), table_name="audit_events")
    op.drop_index(op.f("ix_audit_events_entity_id"), table_name="audit_events")
    op.drop_index(op.f("ix_audit_events_domain"), table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_index(op.f("ix_approval_requests_target_id"), table_name="approval_requests")
    op.drop_index(op.f("ix_approval_requests_status"), table_name="approval_requests")
    op.drop_index(op.f("ix_approval_requests_domain"), table_name="approval_requests")
    op.drop_table("approval_requests")
