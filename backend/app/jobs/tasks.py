from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.approvals.service import record_audit_event
from app.briefings.embeddings import EmbeddingService
from app.briefings.schemas import BriefingGenerateRequest
from app.briefings.service import generate_meeting_briefing
from app.core.time_utils import ensure_utc, utc_now
from app.db.models import (
    BackgroundJobRun,
    CalendarEvent,
    InboxMessage,
    MeetingBriefing,
    TravelItinerary,
)
from app.integrations.registry import IntegrationRegistry
from app.llm.router import LLMRouter
from app.travel.schemas import DisruptionReportRequest
from app.travel.service import report_itinerary_disruption
from app.triage.classifier import refresh_sla_status
from app.triage.schemas import DraftReplyRequest
from app.triage.service import generate_draft_reply

SUPPORTED_JOBS = {
    "sla_escalation_sweep",
    "auto_premeeting_briefings",
    "travel_disruption_poll",
}


async def run_sla_escalation_sweep(
    db: AsyncSession,
    llm_router: LLMRouter,
    *,
    triggered_by: str,
    trigger: str = "manual",
    request_id: str | None = None,
) -> BackgroundJobRun:
    """Refresh inbox SLA breaches and prepare guarded drafts for urgent threads."""
    started = utc_now()
    messages = list((await db.scalars(select(InboxMessage))).all())

    breached_count = 0
    drafts_prepared = 0
    for msg in messages:
        if msg.triage_status in {"sent", "archived"}:
            continue
        is_breached = refresh_sla_status(msg)
        if is_breached:
            breached_count += 1
        near_due = ensure_utc(msg.sla_due_utc) <= (utc_now() + timedelta(minutes=30))
        if (
            msg.priority in {"p0_critical", "p1_high"}
            and (is_breached or near_due)
            and not msg.draft_reply
            and msg.triage_status == "triaged"
        ):
            await generate_draft_reply(
                db,
                llm_router,
                msg.id,
                DraftReplyRequest(tone="executive_concise"),
                actor=f"job:sla_escalation_sweep ({triggered_by})",
                request_id=request_id,
            )
            drafts_prepared += 1

    run = BackgroundJobRun(
        job_name="sla_escalation_sweep",
        status="completed",
        trigger=trigger,
        triggered_by=triggered_by,
        summary=(
            f"Evaluated {len(messages)} inbox threads: {breached_count} SLA breached, "
            f"{drafts_prepared} guarded draft(s) prepared."
        ),
        metrics_json={
            "evaluated_messages": len(messages),
            "sla_breached": breached_count,
            "drafts_prepared": drafts_prepared,
        },
        started_at=started,
        completed_at=utc_now(),
    )
    db.add(run)
    await db.flush()

    await record_audit_event(
        db,
        event_type="jobs.sla_escalation_sweep",
        domain="triage",
        entity_id=run.id,
        actor=triggered_by,
        request_id=request_id,
        details=run.metrics_json,
    )
    await db.commit()
    await db.refresh(run)
    return run


async def run_auto_premeeting_briefings(
    db: AsyncSession,
    llm_router: LLMRouter,
    embedding_service: EmbeddingService,
    *,
    triggered_by: str,
    trigger: str = "manual",
    request_id: str | None = None,
) -> BackgroundJobRun:
    """Generate cited dossiers for upcoming meetings within 48h lacking briefings."""
    started = utc_now()
    horizon = started + timedelta(hours=48)
    events = list((await db.scalars(select(CalendarEvent))).all())
    existing_event_ids = {
        eid
        for eid in (await db.scalars(select(MeetingBriefing.calendar_event_id))).all()
        if eid is not None
    }

    generated_count = 0
    for ev in events:
        if ev.status == "cancelled" or ev.is_protected or ev.priority == "focus_block":
            continue
        ev_start = ensure_utc(ev.start_utc)
        if not (started - timedelta(hours=1) <= ev_start <= horizon):
            continue
        if ev.id in existing_event_ids:
            continue

        await generate_meeting_briefing(
            db,
            llm_router,
            BriefingGenerateRequest(calendar_event_id=ev.id),
            embedding_service=embedding_service,
            actor=f"job:auto_premeeting_briefings ({triggered_by})",
            request_id=request_id,
        )
        generated_count += 1

    run = BackgroundJobRun(
        job_name="auto_premeeting_briefings",
        status="completed",
        trigger=trigger,
        triggered_by=triggered_by,
        summary=(
            f"Scanned {len(events)} calendar events; synthesized {generated_count} new "
            "pre-meeting dossier(s)."
        ),
        metrics_json={
            "scanned_events": len(events),
            "briefings_generated": generated_count,
        },
        started_at=started,
        completed_at=utc_now(),
    )
    db.add(run)
    await db.flush()

    await record_audit_event(
        db,
        event_type="jobs.auto_premeeting_briefings",
        domain="briefings",
        entity_id=run.id,
        actor=triggered_by,
        request_id=request_id,
        details=run.metrics_json,
    )
    await db.commit()
    await db.refresh(run)
    return run


async def run_travel_disruption_poll(
    db: AsyncSession,
    llm_router: LLMRouter,
    integrations: IntegrationRegistry,
    *,
    triggered_by: str,
    trigger: str = "manual",
    request_id: str | None = None,
) -> BackgroundJobRun:
    """Poll active travel adapter for disruption advisories across upcoming trips."""
    started = utc_now()
    itineraries = list((await db.scalars(select(TravelItinerary))).all())
    advisories_logged = 0

    for trip in itineraries:
        if trip.status == "cancelled":
            continue
        advisories = await integrations.travel.check_disruptions(
            itinerary_id=trip.id,
            origin=trip.origin,
            destination=trip.destination,
        )
        for adv in advisories:
            sev = adv.severity if adv.severity in {"info", "warning", "critical"} else "warning"
            await report_itinerary_disruption(
                db,
                llm_router,
                trip.id,
                DisruptionReportRequest(
                    severity=sev,  # type: ignore[arg-type]
                    source=adv.source,
                    message=adv.message,
                ),
                actor=f"job:travel_disruption_poll ({triggered_by})",
                request_id=request_id,
            )
            advisories_logged += 1

    run = BackgroundJobRun(
        job_name="travel_disruption_poll",
        status="completed",
        trigger=trigger,
        triggered_by=triggered_by,
        summary=(
            f"Polled {len(itineraries)} itinerary(ies) via '{integrations.travel.provider_name}'; "
            f"logged {advisories_logged} new advisory(ies)."
        ),
        metrics_json={
            "checked_itineraries": len(itineraries),
            "advisories_logged": advisories_logged,
            "travel_provider": integrations.travel.provider_name,
        },
        started_at=started,
        completed_at=utc_now(),
    )
    db.add(run)
    await db.flush()

    await record_audit_event(
        db,
        event_type="jobs.travel_disruption_poll",
        domain="travel",
        entity_id=run.id,
        actor=triggered_by,
        request_id=request_id,
        details=run.metrics_json,
    )
    await db.commit()
    await db.refresh(run)
    return run


async def execute_named_job(
    job_name: str,
    *,
    db: AsyncSession,
    llm_router: LLMRouter,
    embedding_service: EmbeddingService,
    integrations: IntegrationRegistry,
    triggered_by: str,
    trigger: str = "manual",
    request_id: str | None = None,
) -> BackgroundJobRun:
    """Dispatch a supported background automation sweep by name."""
    if job_name not in SUPPORTED_JOBS:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown background job '{job_name}'. Supported: {sorted(SUPPORTED_JOBS)}.",
        )
    if job_name == "sla_escalation_sweep":
        return await run_sla_escalation_sweep(
            db,
            llm_router,
            triggered_by=triggered_by,
            trigger=trigger,
            request_id=request_id,
        )
    if job_name == "auto_premeeting_briefings":
        return await run_auto_premeeting_briefings(
            db,
            llm_router,
            embedding_service,
            triggered_by=triggered_by,
            trigger=trigger,
            request_id=request_id,
        )
    return await run_travel_disruption_poll(
        db,
        llm_router,
        integrations,
        triggered_by=triggered_by,
        trigger=trigger,
        request_id=request_id,
    )
