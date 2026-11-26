from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.approvals.service import create_approval_request, record_audit_event
from app.core.time_utils import ensure_utc
from app.db.models import CalendarEvent, ExecutiveProfile
from app.scheduling.schemas import (
    CalendarEventCreate,
    ExecutiveProfileUpdate,
    ScheduleConflictRead,
    SlotSolveRequest,
    SlotSolveResponse,
)
from app.scheduling.solver import (
    detect_conflicts,
    expand_protected_blocks,
    intervals_overlap,
    solve_meeting_slots,
)


async def get_or_create_executive_profile(db: AsyncSession) -> ExecutiveProfile:
    """Return the primary executive profile, creating a sensible default if absent."""
    profile = await db.scalar(select(ExecutiveProfile).limit(1))
    if profile is not None:
        return profile

    profile = ExecutiveProfile(
        name="Maya Lin",
        email="maya.lin@acme-exec.example",
        timezone="America/New_York",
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
    db.add(profile)
    await db.commit()
    await db.refresh(profile)
    return profile


async def update_executive_profile(
    db: AsyncSession,
    payload: ExecutiveProfileUpdate,
    actor: str = "executive",
    request_id: str | None = None,
) -> ExecutiveProfile:
    """Update executive working hours, timezone, buffer, or protected blocks."""
    profile = await get_or_create_executive_profile(db)
    if payload.name is not None:
        profile.name = payload.name
    if payload.timezone is not None:
        profile.timezone = payload.timezone
    if payload.workday_start_hour is not None:
        profile.workday_start_hour = payload.workday_start_hour
    if payload.workday_end_hour is not None:
        profile.workday_end_hour = payload.workday_end_hour
    if payload.buffer_minutes is not None:
        profile.buffer_minutes = payload.buffer_minutes
    if payload.protected_blocks_json is not None:
        profile.protected_blocks_json = [
            block.model_dump() for block in payload.protected_blocks_json
        ]

    if profile.workday_end_hour <= profile.workday_start_hour:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="workday_end_hour must be greater than workday_start_hour.",
        )

    await record_audit_event(
        db,
        event_type="scheduling.profile_updated",
        domain="scheduling",
        entity_id=profile.id,
        actor=actor,
        request_id=request_id,
        details={"timezone": profile.timezone, "buffer_minutes": profile.buffer_minutes},
    )
    await db.commit()
    await db.refresh(profile)
    return profile


async def list_calendar_events(db: AsyncSession) -> list[CalendarEvent]:
    """List calendar events ordered chronologically."""
    stmt = select(CalendarEvent).order_by(CalendarEvent.start_utc.asc())
    return list((await db.scalars(stmt)).all())


async def create_calendar_event(
    db: AsyncSession,
    payload: CalendarEventCreate,
    actor: str = "ai-admin-agent",
    request_id: str | None = None,
) -> CalendarEvent:
    """Create a calendar event, enforcing protected blocks and HITL external invites."""
    profile = await get_or_create_executive_profile(db)
    existing = await list_calendar_events(db)

    if not payload.override_protected and not payload.is_protected:
        for ev in existing:
            if ev.status == "cancelled":
                continue
            if ev.is_protected and intervals_overlap(
                payload.start_utc,
                payload.end_utc,
                ensure_utc(ev.start_utc),
                ensure_utc(ev.end_utc),
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Conflicts with protected event '{ev.title}'. "
                        "Pass override_protected=true to force."
                    ),
                )

        protected_windows = expand_protected_blocks(profile, payload.start_utc, payload.end_utc)
        for label, b_start, b_end in protected_windows:
            if intervals_overlap(payload.start_utc, payload.end_utc, b_start, b_end):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Conflicts with recurring protected block '{label}'. "
                        "Pass override_protected=true to force."
                    ),
                )

    initial_status = "proposed" if payload.send_external_invites else "confirmed"
    event = CalendarEvent(
        executive_id=profile.id,
        title=payload.title,
        description=payload.description,
        start_utc=payload.start_utc,
        end_utc=payload.end_utc,
        organizer_timezone=payload.organizer_timezone,
        attendees_json=[
            {"name": att.name, "email": att.email, "timezone": att.timezone}
            for att in payload.attendees
        ],
        location=payload.location,
        priority=payload.priority,
        is_protected=payload.is_protected or payload.priority == "focus_block",
        status=initial_status,
        external_invite_sent=False,
    )
    db.add(event)
    await db.flush()

    if payload.send_external_invites:
        approval = await create_approval_request(
            db,
            domain="scheduling",
            action_type="send_calendar_invite",
            target_id=event.id,
            title=f"Send External Calendar Invites: {event.title}",
            summary=(
                f"Dispatch calendar invites to {len(payload.attendees)} attendee(s) for "
                f"{event.start_utc.isoformat()}."
            ),
            payload={
                "event_id": event.id,
                "title": event.title,
                "start_utc": event.start_utc.isoformat(),
                "attendees": event.attendees_json,
            },
            risk_level="medium",
            requested_by=actor,
            request_id=request_id,
        )
        event.approval_id = approval.id

    await record_audit_event(
        db,
        event_type="scheduling.event_created",
        domain="scheduling",
        entity_id=event.id,
        actor=actor,
        request_id=request_id,
        details={
            "title": event.title,
            "status": event.status,
            "send_external_invites": payload.send_external_invites,
        },
    )
    await db.commit()
    await db.refresh(event)
    return event


async def delete_calendar_event(
    db: AsyncSession,
    event_id: str,
    actor: str = "executive",
    request_id: str | None = None,
) -> None:
    """Delete a calendar event and emit an audit trail entry."""
    event = await db.get(CalendarEvent, event_id)
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Calendar event {event_id} not found.",
        )
    title = event.title
    await db.delete(event)
    await record_audit_event(
        db,
        event_type="scheduling.event_deleted",
        domain="scheduling",
        entity_id=event_id,
        actor=actor,
        request_id=request_id,
        details={"title": title},
    )
    await db.commit()


async def list_schedule_conflicts(db: AsyncSession) -> list[ScheduleConflictRead]:
    """Compute live schedule conflicts across all active events and protected blocks."""
    profile = await get_or_create_executive_profile(db)
    events = await list_calendar_events(db)
    return detect_conflicts(events, profile)


async def solve_slots_for_executive(
    db: AsyncSession,
    req: SlotSolveRequest,
) -> SlotSolveResponse:
    """Run the timezone-aware constraint solver against the executive's calendar."""
    profile = await get_or_create_executive_profile(db)
    events = await list_calendar_events(db)
    suggestions, evaluated = solve_meeting_slots(profile, events, req)
    return SlotSolveResponse(
        executive_timezone=profile.timezone,
        suggestions=suggestions,
        evaluated_slots=evaluated,
    )
