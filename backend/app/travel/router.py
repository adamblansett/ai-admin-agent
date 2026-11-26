from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import AuthenticatedUser, get_current_user, require_roles
from app.db.models import TravelItinerary, TravelPolicy
from app.db.session import get_db_session
from app.llm.router import LLMRouter, get_llm_router
from app.travel.schemas import (
    DisruptionReportRequest,
    FareComparisonRequest,
    FareComparisonResponse,
    TravelItineraryCreate,
    TravelItineraryRead,
    TravelPolicyRead,
    TravelPolicyUpdate,
)
from app.travel.service import (
    create_itinerary,
    get_or_create_travel_policy,
    list_itineraries,
    report_itinerary_disruption,
    run_fare_comparison,
    submit_itinerary_for_approval,
    update_travel_policy,
)

router = APIRouter(prefix="/travel", tags=["travel"])


@router.get("/policy", response_model=TravelPolicyRead)
async def get_policy(
    _current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> TravelPolicy:
    """Retrieve the active corporate travel policy."""
    return await get_or_create_travel_policy(db)


@router.put("/policy", response_model=TravelPolicyRead)
async def put_policy(
    payload: TravelPolicyUpdate,
    request: Request,
    reviewer: AuthenticatedUser = Depends(require_roles("executive", "chief_of_staff", "admin")),
    db: AsyncSession = Depends(get_db_session),
) -> TravelPolicy:
    """Update corporate travel spending caps and approval thresholds."""
    request_id = getattr(request.state, "request_id", None)
    return await update_travel_policy(
        db, payload, actor=reviewer.actor_label, request_id=request_id
    )


@router.get("/itineraries", response_model=list[TravelItineraryRead])
async def get_itineraries(
    _current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> list[TravelItinerary]:
    """List travel itineraries with policy compliance and contingency plans."""
    return await list_itineraries(db)


@router.post(
    "/itineraries",
    response_model=TravelItineraryRead,
    status_code=status.HTTP_201_CREATED,
)
async def post_itinerary(
    payload: TravelItineraryCreate,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> TravelItinerary:
    """Create a travel itinerary and evaluate policy compliance."""
    request_id = getattr(request.state, "request_id", None)
    return await create_itinerary(
        db, payload, actor=current_user.actor_label, request_id=request_id
    )


@router.post("/itineraries/{itinerary_id}/submit-approval", response_model=TravelItineraryRead)
async def submit_for_approval(
    itinerary_id: str,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> TravelItinerary:
    """Submit a travel itinerary to the HITL approval queue before booking."""
    request_id = getattr(request.state, "request_id", None)
    return await submit_itinerary_for_approval(
        db,
        itinerary_id,
        requested_by=current_user.actor_label,
        request_id=request_id,
    )


@router.post("/itineraries/{itinerary_id}/disruptions", response_model=TravelItineraryRead)
async def post_disruption(
    itinerary_id: str,
    payload: DisruptionReportRequest,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
    llm_router: LLMRouter = Depends(get_llm_router),
) -> TravelItinerary:
    """Log a live travel disruption alert and generate updated contingencies."""
    request_id = getattr(request.state, "request_id", None)
    return await report_itinerary_disruption(
        db,
        llm_router,
        itinerary_id,
        payload,
        actor=current_user.actor_label,
        request_id=request_id,
    )


@router.post("/compare-fares", response_model=FareComparisonResponse)
async def compare_fares(
    payload: FareComparisonRequest,
    _current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> FareComparisonResponse:
    """Compare candidate airfare options under the active travel policy."""
    return await run_fare_comparison(db, payload)
