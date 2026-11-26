from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import AuthenticatedUser, get_current_user, require_roles
from app.db.models import CalendarEvent, ExecutiveProfile
from app.db.session import get_db_session
from app.scheduling.schemas import (
    CalendarEventCreate,
    CalendarEventRead,
    ExecutiveProfileRead,
    ExecutiveProfileUpdate,
    ScheduleConflictRead,
    SlotSolveRequest,
    SlotSolveResponse,
)
from app.scheduling.service import (
    create_calendar_event,
    delete_calendar_event,
    get_or_create_executive_profile,
    list_calendar_events,
    list_schedule_conflicts,
    solve_slots_for_executive,
    update_executive_profile,
)

router = APIRouter(prefix="/scheduling", tags=["scheduling"])


@router.get("/profile", response_model=ExecutiveProfileRead)
async def get_profile(
    _current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> ExecutiveProfile:
    """Retrieve the executive's scheduling preferences and protected blocks."""
    return await get_or_create_executive_profile(db)


@router.put("/profile", response_model=ExecutiveProfileRead)
async def put_profile(
    payload: ExecutiveProfileUpdate,
    request: Request,
    reviewer: AuthenticatedUser = Depends(require_roles("executive", "chief_of_staff", "admin")),
    db: AsyncSession = Depends(get_db_session),
) -> ExecutiveProfile:
    """Update executive timezone, work hours, buffer minutes, or protected blocks."""
    request_id = getattr(request.state, "request_id", None)
    return await update_executive_profile(
        db, payload, actor=reviewer.actor_label, request_id=request_id
    )


@router.get("/events", response_model=list[CalendarEventRead])
async def get_events(
    _current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> list[CalendarEvent]:
    """List scheduled executive calendar events."""
    return await list_calendar_events(db)


@router.post("/events", response_model=CalendarEventRead, status_code=status.HTTP_201_CREATED)
async def post_event(
    payload: CalendarEventCreate,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> CalendarEvent:
    """Create a calendar event with protected-block enforcement and HITL invite gating."""
    request_id = getattr(request.state, "request_id", None)
    return await create_calendar_event(
        db, payload, actor=current_user.actor_label, request_id=request_id
    )


@router.delete("/events/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_event(
    event_id: str,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    """Delete a calendar event by ID."""
    request_id = getattr(request.state, "request_id", None)
    await delete_calendar_event(
        db, event_id, actor=current_user.actor_label, request_id=request_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/conflicts", response_model=list[ScheduleConflictRead])
async def get_conflicts(
    _current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> list[ScheduleConflictRead]:
    """Detect schedule overlaps, buffer breaches, and focus block intrusions."""
    return await list_schedule_conflicts(db)


@router.post("/solve", response_model=SlotSolveResponse)
async def solve_slots(
    payload: SlotSolveRequest,
    _current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> SlotSolveResponse:
    """Solve for optimal multi-party meeting times across global IANA timezones."""
    return await solve_slots_for_executive(db, payload)
