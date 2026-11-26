from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.approvals.service import verify_audit_chain
from app.auth.dependencies import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.db.models import (
    ApprovalRequest,
    ContextDocument,
    InboxMessage,
    MeetingBriefing,
    TravelItinerary,
)
from app.db.session import get_db_session
from app.scheduling.service import get_or_create_executive_profile, list_calendar_events
from app.scheduling.solver import detect_conflicts
from app.triage.classifier import refresh_sla_status

router = APIRouter(prefix="/overview", tags=["overview"])


class OverviewResponse(BaseModel):
    """Live executive operations summary aggregated across all domain modules."""

    executive_name: str
    executive_timezone: str
    upcoming_events_count: int
    scheduling_conflicts_count: int
    itineraries_count: int
    active_disruptions_count: int
    briefings_count: int
    context_documents_count: int
    open_messages_count: int
    sla_breached_count: int
    pending_approvals_count: int
    audit_events_count: int
    audit_chain_valid: bool
    llm_provider: str
    pii_redaction_enabled: bool


@router.get("", response_model=OverviewResponse)
async def get_executive_overview(
    _current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> OverviewResponse:
    """Aggregate cross-domain operational metrics and safety status."""
    profile = await get_or_create_executive_profile(db)
    events = await list_calendar_events(db)
    active_events = [ev for ev in events if ev.status != "cancelled"]
    conflicts = detect_conflicts(events, profile)

    itineraries = list((await db.scalars(select(TravelItinerary))).all())
    active_disruptions = sum(
        1 for it in itineraries if it.status == "disrupted" or bool(it.disruption_alerts_json)
    )

    briefings_count = int(
        (await db.scalar(select(func.count()).select_from(MeetingBriefing))) or 0
    )
    docs_count = int(
        (await db.scalar(select(func.count()).select_from(ContextDocument))) or 0
    )

    messages = list((await db.scalars(select(InboxMessage))).all())
    open_messages = [m for m in messages if m.triage_status not in {"sent", "archived"}]
    sla_breached = sum(1 for m in open_messages if refresh_sla_status(m))

    pending_approvals = int(
        (
            await db.scalar(
                select(func.count())
                .select_from(ApprovalRequest)
                .where(ApprovalRequest.status == "pending")
            )
        )
        or 0
    )
    audit_verification = await verify_audit_chain(db)

    return OverviewResponse(
        executive_name=profile.name,
        executive_timezone=profile.timezone,
        upcoming_events_count=len(active_events),
        scheduling_conflicts_count=len(conflicts),
        itineraries_count=len(itineraries),
        active_disruptions_count=active_disruptions,
        briefings_count=briefings_count,
        context_documents_count=docs_count,
        open_messages_count=len(open_messages),
        sla_breached_count=sla_breached,
        pending_approvals_count=pending_approvals,
        audit_events_count=audit_verification.total_events,
        audit_chain_valid=audit_verification.valid,
        llm_provider=settings.llm_default_provider,
        pii_redaction_enabled=settings.llm_redact_pii_for_cloud,
    )
