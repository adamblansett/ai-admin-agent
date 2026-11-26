from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.approvals.service import create_approval_request, record_audit_event
from app.core.time_utils import ensure_utc, utc_now
from app.db.models import InboxMessage
from app.llm.router import LLMRequest, LLMRouter
from app.triage.classifier import classify_message, refresh_sla_status
from app.triage.schemas import (
    DraftReplyRequest,
    InboxMessageCreate,
    RequestSendApprovalPayload,
)

_PRIORITY_ORDER = {
    "p0_critical": 0,
    "p1_high": 1,
    "p2_normal": 2,
    "p3_low": 3,
}


async def list_messages(
    db: AsyncSession,
    *,
    priority: str | None = None,
    category: str | None = None,
    triage_status: str | None = None,
) -> list[InboxMessage]:
    """List inbox messages with live SLA evaluation sorted by urgency."""
    stmt = select(InboxMessage)
    if priority:
        stmt = stmt.where(InboxMessage.priority == priority)
    if category:
        stmt = stmt.where(InboxMessage.category == category)
    if triage_status:
        stmt = stmt.where(InboxMessage.triage_status == triage_status)

    messages = list((await db.scalars(stmt)).all())
    for msg in messages:
        refresh_sla_status(msg)

    messages.sort(
        key=lambda item: (
            _PRIORITY_ORDER.get(item.priority, 9),
            ensure_utc(item.sla_due_utc),
        )
    )
    return messages


async def ingest_message(
    db: AsyncSession,
    payload: InboxMessageCreate,
    actor: str = "ai-admin-agent",
    request_id: str | None = None,
) -> InboxMessage:
    """Ingest an inbound email, classify priority/SLA, and persist without replying."""
    received = payload.received_utc or utc_now()
    classification = classify_message(
        subject=payload.subject,
        body=payload.body,
        sender_email=payload.sender_email,
        received_utc=received,
    )

    msg = InboxMessage(
        sender_name=payload.sender_name,
        sender_email=payload.sender_email,
        recipient_email=payload.recipient_email,
        subject=payload.subject,
        body=payload.body,
        received_utc=received,
        category=classification["category"],
        priority=classification["priority"],
        sla_due_utc=classification["sla_due_utc"],
        sla_breached=classification["sla_breached"],
        triage_status="triaged",
        ai_rationale=classification["ai_rationale"],
        suggested_actions_json=classification["suggested_actions_json"],
    )
    db.add(msg)
    await db.flush()

    await record_audit_event(
        db,
        event_type="triage.message_ingested",
        domain="triage",
        entity_id=msg.id,
        actor=actor,
        request_id=request_id,
        details={
            "category": msg.category,
            "priority": msg.priority,
            "sla_breached": msg.sla_breached,
        },
    )
    await db.commit()
    await db.refresh(msg)
    return msg


async def generate_draft_reply(
    db: AsyncSession,
    llm_router: LLMRouter,
    message_id: str,
    payload: DraftReplyRequest,
    actor: str = "ai-admin-agent",
    request_id: str | None = None,
) -> InboxMessage:
    """Generate a guarded AI reply draft; never auto-sends external email."""
    msg = await db.get(InboxMessage, message_id)
    if msg is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Inbox message {message_id} not found.",
        )
    if msg.triage_status == "sent":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Reply has already been approved and sent for this message.",
        )

    guidance_note = (
        f"\nAdditional executive guidance: {payload.additional_guidance.strip()}"
        if payload.additional_guidance.strip()
        else ""
    )
    llm_resp = await llm_router.generate(
        LLMRequest(
            task="triage_reply",
            system_prompt=(
                f"Draft a {payload.tone} executive email reply. Do not commit to binding legal or "
                "financial terms without explicit review."
            ),
            prompt=(
                f"From: {msg.sender_name} <{msg.sender_email}>\n"
                f"Subject: {msg.subject}\n"
                f"Message:\n{msg.body}{guidance_note}"
            ),
            context={
                "sender_name": msg.sender_name,
                "subject": msg.subject,
                "category": msg.category,
                "tone": payload.tone,
            },
        )
    )

    msg.draft_subject = (
        msg.subject if msg.subject.lower().startswith("re:") else f"Re: {msg.subject}"
    )
    msg.draft_reply = (
        f"{llm_resp.text}\n\nNote: {payload.additional_guidance.strip()}"
        if payload.additional_guidance.strip() and llm_resp.provider == "mock"
        else llm_resp.text
    )
    msg.llm_provider_used = llm_resp.provider
    msg.pii_redacted = llm_resp.pii_redacted
    if msg.triage_status == "new":
        msg.triage_status = "triaged"
    refresh_sla_status(msg)

    await record_audit_event(
        db,
        event_type="triage.draft_generated",
        domain="triage",
        entity_id=msg.id,
        actor=actor,
        request_id=request_id,
        details={
            "llm_provider": llm_resp.provider,
            "pii_redacted": llm_resp.pii_redacted,
            "tone": payload.tone,
        },
    )
    await db.commit()
    await db.refresh(msg)
    return msg


async def request_send_approval(
    db: AsyncSession,
    message_id: str,
    payload: RequestSendApprovalPayload,
    requested_by: str = "ai-admin-agent",
    request_id: str | None = None,
) -> InboxMessage:
    """Queue a drafted email reply into the HITL approval gate before dispatch."""
    msg = await db.get(InboxMessage, message_id)
    if msg is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Inbox message {message_id} not found.",
        )
    if msg.triage_status == "sent":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email reply has already been sent.",
        )
    if msg.triage_status == "draft_pending_approval":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email reply is already pending human approval.",
        )

    if payload.draft_subject is not None:
        msg.draft_subject = payload.draft_subject
    if payload.draft_reply is not None:
        msg.draft_reply = payload.draft_reply

    if not msg.draft_reply or not msg.draft_reply.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Generate or provide a draft_reply before requesting send approval.",
        )

    subject_line = msg.draft_subject or f"Re: {msg.subject}"
    risk_level = "high" if msg.priority in {"p0_critical", "p1_high"} else "medium"

    approval = await create_approval_request(
        db,
        domain="triage",
        action_type="send_email_reply",
        target_id=msg.id,
        title=f"Send Email Reply: {subject_line}",
        summary=(
            f"Outbound reply to {msg.sender_name} <{msg.sender_email}> "
            f"({msg.priority.upper()})."
        ),
        payload={
            "message_id": msg.id,
            "recipient": msg.sender_email,
            "draft_subject": subject_line,
            "draft_reply": msg.draft_reply,
        },
        risk_level=risk_level,
        requested_by=requested_by,
        request_id=request_id,
    )
    msg.draft_subject = subject_line
    msg.triage_status = "draft_pending_approval"
    msg.approval_id = approval.id
    refresh_sla_status(msg)
    await db.commit()
    await db.refresh(msg)
    return msg


async def archive_message(
    db: AsyncSession,
    message_id: str,
    actor: str = "executive",
    request_id: str | None = None,
) -> InboxMessage:
    """Archive an inbox message and clear active SLA alerts."""
    msg = await db.get(InboxMessage, message_id)
    if msg is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Inbox message {message_id} not found.",
        )
    msg.triage_status = "archived"
    msg.sla_breached = False
    await record_audit_event(
        db,
        event_type="triage.message_archived",
        domain="triage",
        entity_id=msg.id,
        actor=actor,
        request_id=request_id,
        details={"subject": msg.subject},
    )
    await db.commit()
    await db.refresh(msg)
    return msg
