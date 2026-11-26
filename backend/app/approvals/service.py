from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.approvals.schemas import AuditChainVerificationRead
from app.core.observability import MetricsRegistry
from app.core.time_utils import ensure_utc, utc_now
from app.db.models import (
    ApprovalRequest,
    AuditEvent,
    CalendarEvent,
    InboxMessage,
    MeetingBriefing,
    TravelItinerary,
)

if TYPE_CHECKING:
    from app.integrations.registry import IntegrationRegistry

_GENESIS_HASH = "0" * 64


def compute_event_hash(
    *,
    sequence: int,
    event_type: str,
    domain: str,
    entity_id: str,
    actor: str,
    details_json: dict[str, Any],
    previous_hash: str,
) -> str:
    """Compute canonical SHA-256 digest for an append-only audit event."""
    payload = {
        "sequence": sequence,
        "event_type": event_type,
        "domain": domain,
        "entity_id": entity_id,
        "actor": actor,
        "details_json": details_json,
        "previous_hash": previous_hash,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


async def record_audit_event(
    db: AsyncSession,
    *,
    event_type: str,
    domain: str,
    entity_id: str,
    actor: str,
    details: dict[str, Any],
    request_id: str | None = None,
) -> AuditEvent:
    """Append a hash-chained audit event linking to the prior latest sequence."""
    latest = await db.scalar(select(AuditEvent).order_by(desc(AuditEvent.sequence)).limit(1))
    next_sequence = 1 if latest is None else latest.sequence + 1
    previous_hash = _GENESIS_HASH if latest is None else latest.event_hash

    event_hash = compute_event_hash(
        sequence=next_sequence,
        event_type=event_type,
        domain=domain,
        entity_id=entity_id,
        actor=actor,
        details_json=details,
        previous_hash=previous_hash,
    )
    event = AuditEvent(
        sequence=next_sequence,
        event_type=event_type,
        domain=domain,
        entity_id=entity_id,
        actor=actor,
        request_id=request_id,
        details_json=details,
        previous_hash=previous_hash,
        event_hash=event_hash,
        created_at=utc_now(),
    )
    db.add(event)
    await db.flush()
    return event


async def verify_audit_chain(db: AsyncSession) -> AuditChainVerificationRead:
    """Verify sequential linkage and SHA-256 hashes across every audit event."""
    rows = (await db.scalars(select(AuditEvent).order_by(AuditEvent.sequence.asc()))).all()
    if not rows:
        return AuditChainVerificationRead(valid=True, total_events=0)

    expected_prev = _GENESIS_HASH
    expected_seq = 1
    for row in rows:
        if row.sequence != expected_seq:
            return AuditChainVerificationRead(
                valid=False,
                total_events=len(rows),
                broken_at_sequence=row.sequence,
                reason=f"Sequence gap detected: expected {expected_seq}, got {row.sequence}.",
            )
        if row.previous_hash != expected_prev:
            return AuditChainVerificationRead(
                valid=False,
                total_events=len(rows),
                broken_at_sequence=row.sequence,
                reason="Previous hash mismatch detected in audit chain.",
            )
        recomputed = compute_event_hash(
            sequence=row.sequence,
            event_type=row.event_type,
            domain=row.domain,
            entity_id=row.entity_id,
            actor=row.actor,
            details_json=row.details_json,
            previous_hash=row.previous_hash,
        )
        if row.event_hash != recomputed:
            return AuditChainVerificationRead(
                valid=False,
                total_events=len(rows),
                broken_at_sequence=row.sequence,
                reason="Event hash digest mismatch (tampering detected).",
            )
        expected_prev = row.event_hash
        expected_seq += 1

    return AuditChainVerificationRead(valid=True, total_events=len(rows))


async def create_approval_request(
    db: AsyncSession,
    *,
    domain: str,
    action_type: str,
    target_id: str,
    title: str,
    summary: str,
    payload: dict[str, Any],
    risk_level: str = "medium",
    requested_by: str = "ai-admin-agent",
    request_id: str | None = None,
) -> ApprovalRequest:
    """Create a pending HITL approval request and record an audit event."""
    approval = ApprovalRequest(
        domain=domain,
        action_type=action_type,
        target_id=target_id,
        title=title,
        summary=summary,
        payload_json=payload,
        risk_level=risk_level,
        status="pending",
        requested_by=requested_by,
    )
    db.add(approval)
    await db.flush()

    await record_audit_event(
        db,
        event_type="approval.requested",
        domain=domain,
        entity_id=approval.id,
        actor=requested_by,
        request_id=request_id,
        details={
            "action_type": action_type,
            "target_id": target_id,
            "risk_level": risk_level,
        },
    )
    return approval


async def _apply_approved_action(
    db: AsyncSession,
    approval: ApprovalRequest,
    integrations: IntegrationRegistry | None = None,
) -> dict[str, Any]:
    """Execute the domain side effect and external adapter call on approval."""
    action = approval.action_type
    target_id = approval.target_id
    payload = approval.payload_json or {}

    if approval.domain == "scheduling" and action == "send_calendar_invite":
        event = await db.get(CalendarEvent, target_id)
        if event is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Target calendar event {target_id} no longer exists.",
            )
        dispatch_info: dict[str, Any] = {}
        if integrations is not None:
            cal_res = await integrations.calendar.send_invite(
                event_id=event.id,
                title=event.title,
                start_utc=ensure_utc(event.start_utc),
                end_utc=ensure_utc(event.end_utc),
                attendees=event.attendees_json or [],
                location=event.location,
            )
            dispatch_info = {
                "provider": cal_res.provider,
                "external_ref": cal_res.external_ref,
                "dispatched_live": cal_res.dispatched_live,
            }
        event.external_invite_sent = True
        event.status = "confirmed"
        return {"calendar_event_id": event.id, "external_invite_sent": True, **dispatch_info}

    if approval.domain == "travel" and action == "book_travel_itinerary":
        itinerary = await db.get(TravelItinerary, target_id)
        if itinerary is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Target travel itinerary {target_id} no longer exists.",
            )
        booking_info: dict[str, Any] = {}
        if integrations is not None:
            book_res = await integrations.travel.book_itinerary(
                itinerary_id=itinerary.id,
                trip_title=itinerary.trip_title,
                origin=itinerary.origin,
                destination=itinerary.destination,
                total_estimated_usd=itinerary.total_estimated_usd,
            )
            booking_info = {
                "provider": book_res.provider,
                "external_ref": book_res.external_ref,
                "booked_live": book_res.booked_live,
            }
        itinerary.status = "booked"
        return {"itinerary_id": itinerary.id, "status": itinerary.status, **booking_info}

    if approval.domain == "briefings" and action == "share_briefing_dossier":
        briefing = await db.get(MeetingBriefing, target_id)
        if briefing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Target meeting briefing {target_id} no longer exists.",
            )
        briefing.status = "shared"
        return {"briefing_id": briefing.id, "status": briefing.status}

    if approval.domain == "triage" and action == "send_email_reply":
        message = await db.get(InboxMessage, target_id)
        if message is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Target inbox message {target_id} no longer exists.",
            )
        if "draft_subject" in payload and payload["draft_subject"]:
            message.draft_subject = str(payload["draft_subject"])
        if "draft_reply" in payload and payload["draft_reply"]:
            message.draft_reply = str(payload["draft_reply"])

        mail_info: dict[str, Any] = {}
        if integrations is not None:
            mail_res = await integrations.email.send_reply(
                message_id=message.id,
                recipient_email=message.sender_email,
                subject=message.draft_subject or f"Re: {message.subject}",
                body=message.draft_reply or "",
            )
            mail_info = {
                "provider": mail_res.provider,
                "external_ref": mail_res.external_ref,
                "dispatched_live": mail_res.dispatched_live,
            }
        message.triage_status = "sent"
        message.sla_breached = False
        return {"message_id": message.id, "triage_status": message.triage_status, **mail_info}

    return {"target_id": target_id, "action_type": action}


async def _revert_rejected_action(db: AsyncSession, approval: ApprovalRequest) -> None:
    """Safely return target entity state after a reviewer rejects an approval."""
    action = approval.action_type
    target_id = approval.target_id

    if approval.domain == "scheduling" and action == "send_calendar_invite":
        event = await db.get(CalendarEvent, target_id)
        if event is not None:
            event.status = "tentative"
            event.external_invite_sent = False
    elif approval.domain == "travel" and action == "book_travel_itinerary":
        itinerary = await db.get(TravelItinerary, target_id)
        if itinerary is not None:
            itinerary.status = "draft"
    elif approval.domain == "briefings" and action == "share_briefing_dossier":
        briefing = await db.get(MeetingBriefing, target_id)
        if briefing is not None:
            briefing.status = "ready"
    elif approval.domain == "triage" and action == "send_email_reply":
        message = await db.get(InboxMessage, target_id)
        if message is not None:
            message.triage_status = "triaged"


async def review_approval_request(
    db: AsyncSession,
    *,
    approval_id: str,
    decision: str,
    reviewed_by: str,
    review_note: str = "",
    request_id: str | None = None,
    integrations: IntegrationRegistry | None = None,
    metrics: MetricsRegistry | None = None,
) -> ApprovalRequest:
    """Process an approval or rejection decision and emit hash-chained audit events."""
    approval = await db.get(ApprovalRequest, approval_id)
    if approval is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Approval request {approval_id} not found.",
        )
    if approval.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Approval request {approval_id} is already '{approval.status}'.",
        )

    now = utc_now()
    approval.reviewed_by = reviewed_by
    approval.review_note = review_note or None
    approval.reviewed_at = now

    if decision == "approve":
        execution_result = await _apply_approved_action(db, approval, integrations=integrations)
        approval.status = "executed"
        approval.executed_at = now

        await record_audit_event(
            db,
            event_type="approval.approved",
            domain=approval.domain,
            entity_id=approval.id,
            actor=reviewed_by,
            request_id=request_id,
            details={
                "action_type": approval.action_type,
                "target_id": approval.target_id,
                "review_note": review_note,
            },
        )
        await record_audit_event(
            db,
            event_type="approval.executed",
            domain=approval.domain,
            entity_id=approval.target_id,
            actor=reviewed_by,
            request_id=request_id,
            details=execution_result,
        )
    else:
        await _revert_rejected_action(db, approval)
        approval.status = "rejected"
        await record_audit_event(
            db,
            event_type="approval.rejected",
            domain=approval.domain,
            entity_id=approval.id,
            actor=reviewed_by,
            request_id=request_id,
            details={
                "action_type": approval.action_type,
                "target_id": approval.target_id,
                "review_note": review_note,
            },
        )

    if metrics is not None:
        metrics.record_approval(approval.domain, decision)

    await db.commit()
    await db.refresh(approval)
    return approval
