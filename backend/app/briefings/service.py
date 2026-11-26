from datetime import datetime

from fastapi import HTTPException, Request, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.approvals.service import create_approval_request, record_audit_event
from app.briefings.embeddings import EmbeddingService
from app.briefings.schemas import BriefingGenerateRequest, ContextDocumentCreate
from app.briefings.synthesizer import retrieve_relevant_documents, synthesize_briefing
from app.db.models import CalendarEvent, ContextDocument, MeetingBriefing
from app.llm.router import LLMRouter


def get_embedding_service(request: Request) -> EmbeddingService:
    """FastAPI dependency returning the app-scoped EmbeddingService."""
    service: EmbeddingService = request.app.state.embedding_service
    return service


async def list_context_documents(db: AsyncSession) -> list[ContextDocument]:
    """List ingested context documents newest first."""
    stmt = select(ContextDocument).order_by(desc(ContextDocument.created_at))
    return list((await db.scalars(stmt)).all())


async def create_context_document(
    db: AsyncSession,
    payload: ContextDocumentCreate,
    embedding_service: EmbeddingService | None = None,
    actor: str = "executive",
    request_id: str | None = None,
) -> ContextDocument:
    """Persist a context document and compute its dense vector embedding."""
    tags = [tag.strip().lower() for tag in payload.tags if tag.strip()]
    vector: list[float] | None = None
    if embedding_service is not None:
        vector = await embedding_service.embed_text(
            f"{payload.title} {' '.join(tags)} {payload.content}"
        )

    doc = ContextDocument(
        title=payload.title,
        doc_type=payload.doc_type,
        source_uri=payload.source_uri,
        author=payload.author,
        attendee_emails_json=[
            email.strip().lower() for email in payload.attendee_emails if email.strip()
        ],
        tags_json=tags,
        content=payload.content,
        embedding_json=vector,
    )
    db.add(doc)
    await db.flush()

    await record_audit_event(
        db,
        event_type="briefings.document_ingested",
        domain="briefings",
        entity_id=doc.id,
        actor=actor,
        request_id=request_id,
        details={
            "title": doc.title,
            "source_uri": doc.source_uri,
            "vector_indexed": vector is not None,
        },
    )
    await db.commit()
    await db.refresh(doc)
    return doc


async def list_briefings(db: AsyncSession) -> list[MeetingBriefing]:
    """List synthesized meeting briefings newest first."""
    stmt = select(MeetingBriefing).order_by(desc(MeetingBriefing.created_at))
    return list((await db.scalars(stmt)).all())


async def get_briefing(db: AsyncSession, briefing_id: str) -> MeetingBriefing:
    """Fetch a meeting briefing by ID or raise 404."""
    briefing = await db.get(MeetingBriefing, briefing_id)
    if briefing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Meeting briefing {briefing_id} not found.",
        )
    return briefing


async def generate_meeting_briefing(
    db: AsyncSession,
    llm_router: LLMRouter,
    payload: BriefingGenerateRequest,
    embedding_service: EmbeddingService | None = None,
    actor: str = "ai-admin-agent",
    request_id: str | None = None,
) -> MeetingBriefing:
    """Synthesize a meeting briefing dossier with hybrid vector/lexical citations."""
    meeting_title = payload.meeting_title or ""
    meeting_time_utc: datetime | None = payload.meeting_time_utc
    attendees: list[dict[str, str]] = [
        {
            "name": email.split("@")[0].replace(".", " ").title(),
            "email": email,
            "role": "Participant",
        }
        for email in payload.attendee_emails
    ]
    attendee_emails = list(payload.attendee_emails)

    if payload.calendar_event_id:
        event = await db.get(CalendarEvent, payload.calendar_event_id)
        if event is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Calendar event {payload.calendar_event_id} not found.",
            )
        if not meeting_title:
            meeting_title = event.title
        if meeting_time_utc is None:
            meeting_time_utc = event.start_utc
        if not attendees and event.attendees_json:
            attendees = [
                {
                    "name": str(att.get("name", "")),
                    "email": str(att.get("email", "")),
                    "role": "Attendee",
                }
                for att in event.attendees_json
            ]
            attendee_emails.extend(str(att.get("email", "")) for att in event.attendees_json)

    query_embedding: list[float] | None = None
    if embedding_service is not None:
        query_embedding = await embedding_service.embed_text(
            f"{meeting_title} {' '.join(payload.topic_keywords)} {' '.join(attendee_emails)}"
        )

    docs = await list_context_documents(db)
    scored_docs = retrieve_relevant_documents(
        docs,
        meeting_title=meeting_title,
        attendee_emails=attendee_emails,
        topic_keywords=payload.topic_keywords,
        query_embedding=query_embedding,
        max_docs=payload.max_citations,
    )

    synthesized = await synthesize_briefing(
        llm_router,
        meeting_title=meeting_title,
        meeting_time_utc=meeting_time_utc,
        attendees=attendees,
        scored_docs=scored_docs,
    )

    briefing = MeetingBriefing(
        calendar_event_id=payload.calendar_event_id,
        meeting_title=meeting_title,
        meeting_time_utc=meeting_time_utc,
        attendees_json=attendees,
        executive_summary=synthesized["executive_summary"],
        talking_points_json=synthesized["talking_points_json"],
        open_action_items_json=synthesized["open_action_items_json"],
        risks_and_sensitivities_json=synthesized["risks_and_sensitivities_json"],
        citations_json=synthesized["citations_json"],
        llm_provider_used=synthesized["llm_provider_used"],
        pii_redacted=synthesized["pii_redacted"],
        status="ready",
    )
    db.add(briefing)
    await db.flush()

    await record_audit_event(
        db,
        event_type="briefings.dossier_generated",
        domain="briefings",
        entity_id=briefing.id,
        actor=actor,
        request_id=request_id,
        details={
            "meeting_title": briefing.meeting_title,
            "citations_count": len(briefing.citations_json),
            "llm_provider": briefing.llm_provider_used,
            "hybrid_vector_enabled": query_embedding is not None,
        },
    )
    await db.commit()
    await db.refresh(briefing)
    return briefing


async def request_briefing_share_approval(
    db: AsyncSession,
    briefing_id: str,
    requested_by: str = "ai-admin-agent",
    request_id: str | None = None,
) -> MeetingBriefing:
    """Queue external distribution of a briefing dossier for HITL approval."""
    briefing = await get_briefing(db, briefing_id)
    if briefing.status == "shared":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Briefing dossier has already been shared.",
        )

    approval = await create_approval_request(
        db,
        domain="briefings",
        action_type="share_briefing_dossier",
        target_id=briefing.id,
        title=f"Share Briefing Dossier: {briefing.meeting_title}",
        summary=(
            f"Distribute synthesized dossier ({len(briefing.citations_json)} source citations) "
            f"to {len(briefing.attendees_json)} participant(s)."
        ),
        payload={
            "briefing_id": briefing.id,
            "meeting_title": briefing.meeting_title,
            "attendees": briefing.attendees_json,
        },
        risk_level="medium",
        requested_by=requested_by,
        request_id=request_id,
    )
    briefing.approval_id = approval.id
    await db.commit()
    await db.refresh(briefing)
    return briefing
