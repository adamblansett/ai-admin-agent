from fastapi import HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.approvals.service import create_approval_request, record_audit_event
from app.core.time_utils import utc_now
from app.db.models import TravelItinerary, TravelPolicy
from app.llm.router import LLMRequest, LLMRouter
from app.travel.policy import (
    build_default_contingencies,
    compare_fare_options,
    evaluate_itinerary_policy,
)
from app.travel.schemas import (
    DisruptionReportRequest,
    FareComparisonRequest,
    FareComparisonResponse,
    TravelItineraryCreate,
    TravelPolicyUpdate,
)


async def get_or_create_travel_policy(db: AsyncSession) -> TravelPolicy:
    """Return the active corporate travel policy, creating default rules if missing."""
    policy = await db.scalar(
        select(TravelPolicy).where(TravelPolicy.is_active.is_(True)).limit(1)
    )
    if policy is not None:
        return policy

    policy = TravelPolicy(
        name="Executive Global Travel Standard 2026",
        max_flight_usd=1600.0,
        max_hotel_nightly_usd=400.0,
        allowed_cabin_classes_json=["economy", "premium_economy", "business"],
        advance_booking_days=7,
        require_approval_above_usd=750.0,
        preferred_airlines_json=["Delta", "British Airways", "United", "ANA"],
        is_active=True,
    )
    db.add(policy)
    await db.commit()
    await db.refresh(policy)
    return policy


async def update_travel_policy(
    db: AsyncSession,
    payload: TravelPolicyUpdate,
    actor: str = "executive",
    request_id: str | None = None,
) -> TravelPolicy:
    """Update corporate travel policy thresholds and preferred carriers."""
    policy = await get_or_create_travel_policy(db)
    if payload.name is not None:
        policy.name = payload.name
    if payload.max_flight_usd is not None:
        policy.max_flight_usd = payload.max_flight_usd
    if payload.max_hotel_nightly_usd is not None:
        policy.max_hotel_nightly_usd = payload.max_hotel_nightly_usd
    if payload.allowed_cabin_classes_json is not None:
        policy.allowed_cabin_classes_json = [
            item.strip().lower() for item in payload.allowed_cabin_classes_json if item.strip()
        ]
    if payload.advance_booking_days is not None:
        policy.advance_booking_days = payload.advance_booking_days
    if payload.require_approval_above_usd is not None:
        policy.require_approval_above_usd = payload.require_approval_above_usd
    if payload.preferred_airlines_json is not None:
        policy.preferred_airlines_json = [
            item.strip() for item in payload.preferred_airlines_json if item.strip()
        ]

    await record_audit_event(
        db,
        event_type="travel.policy_updated",
        domain="travel",
        entity_id=policy.id,
        actor=actor,
        request_id=request_id,
        details={
            "max_flight_usd": policy.max_flight_usd,
            "max_hotel_nightly_usd": policy.max_hotel_nightly_usd,
        },
    )
    await db.commit()
    await db.refresh(policy)
    return policy


async def list_itineraries(db: AsyncSession) -> list[TravelItinerary]:
    """List travel itineraries ordered by creation date."""
    stmt = select(TravelItinerary).order_by(desc(TravelItinerary.created_at))
    return list((await db.scalars(stmt)).all())


async def create_itinerary(
    db: AsyncSession,
    payload: TravelItineraryCreate,
    actor: str = "ai-admin-agent",
    request_id: str | None = None,
) -> TravelItinerary:
    """Assemble a new itinerary and run policy compliance evaluation."""
    policy = await get_or_create_travel_policy(db)
    compliant, violations, total_cost = evaluate_itinerary_policy(
        policy,
        payload.segments,
        payload.departure_utc,
    )

    serialized_segments = [seg.model_dump(mode="json") for seg in payload.segments]
    contingencies = build_default_contingencies(payload.origin, payload.destination)

    itinerary = TravelItinerary(
        traveler_name=payload.traveler_name,
        trip_title=payload.trip_title,
        origin=payload.origin,
        destination=payload.destination,
        departure_utc=payload.departure_utc,
        return_utc=payload.return_utc,
        purpose=payload.purpose,
        status="draft",
        total_estimated_usd=total_cost,
        policy_compliant=compliant,
        policy_violations_json=violations,
        segments_json=serialized_segments,
        contingency_plan_json=contingencies,
        disruption_alerts_json=[],
    )
    db.add(itinerary)
    await db.flush()

    await record_audit_event(
        db,
        event_type="travel.itinerary_created",
        domain="travel",
        entity_id=itinerary.id,
        actor=actor,
        request_id=request_id,
        details={
            "trip_title": itinerary.trip_title,
            "total_estimated_usd": total_cost,
            "policy_compliant": compliant,
        },
    )
    await db.commit()
    await db.refresh(itinerary)
    return itinerary


async def submit_itinerary_for_approval(
    db: AsyncSession,
    itinerary_id: str,
    requested_by: str = "ai-admin-agent",
    request_id: str | None = None,
) -> TravelItinerary:
    """Queue a travel itinerary booking for human-in-the-loop approval."""
    itinerary = await db.get(TravelItinerary, itinerary_id)
    if itinerary is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Travel itinerary {itinerary_id} not found.",
        )
    if itinerary.status == "booked":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Travel itinerary is already booked.",
        )
    if itinerary.status == "pending_approval":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Travel itinerary is already awaiting approval.",
        )

    policy = await get_or_create_travel_policy(db)
    high_risk = (
        not itinerary.policy_compliant
        or itinerary.total_estimated_usd > policy.require_approval_above_usd
    )
    risk_level = "high" if high_risk else "medium"
    violation_summary = (
        f" Policy violations: {'; '.join(itinerary.policy_violations_json)}"
        if itinerary.policy_violations_json
        else " Policy compliant."
    )

    approval = await create_approval_request(
        db,
        domain="travel",
        action_type="book_travel_itinerary",
        target_id=itinerary.id,
        title=f"Book Travel: {itinerary.trip_title} (${itinerary.total_estimated_usd:.0f})",
        summary=(
            f"{itinerary.traveler_name}: {itinerary.origin} -> {itinerary.destination} "
            f"(${itinerary.total_estimated_usd:.2f}).{violation_summary}"
        ),
        payload={
            "itinerary_id": itinerary.id,
            "trip_title": itinerary.trip_title,
            "total_estimated_usd": itinerary.total_estimated_usd,
            "policy_compliant": itinerary.policy_compliant,
            "policy_violations": itinerary.policy_violations_json,
        },
        risk_level=risk_level,
        requested_by=requested_by,
        request_id=request_id,
    )

    itinerary.status = "pending_approval"
    itinerary.approval_id = approval.id
    await db.commit()
    await db.refresh(itinerary)
    return itinerary


async def report_itinerary_disruption(
    db: AsyncSession,
    llm_router: LLMRouter,
    itinerary_id: str,
    payload: DisruptionReportRequest,
    actor: str = "ai-admin-agent",
    request_id: str | None = None,
) -> TravelItinerary:
    """Attach a live disruption alert and synthesize updated contingency options."""
    itinerary = await db.get(TravelItinerary, itinerary_id)
    if itinerary is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Travel itinerary {itinerary_id} not found.",
        )

    alert_entry = {
        "severity": payload.severity,
        "source": payload.source,
        "message": payload.message,
        "reported_utc": utc_now().isoformat(),
    }
    alerts = list(itinerary.disruption_alerts_json or [])
    alerts.append(alert_entry)
    itinerary.disruption_alerts_json = alerts
    itinerary.status = "disrupted"

    llm_resp = await llm_router.generate(
        LLMRequest(
            task="travel_contingency",
            prompt=(
                f"Generate contingency actions for trip '{itinerary.trip_title}' "
                f"({itinerary.origin} -> {itinerary.destination}) after alert: {payload.message}"
            ),
            context={
                "origin": itinerary.origin,
                "destination": itinerary.destination,
                "alert_message": payload.message,
            },
        )
    )

    contingencies = list(itinerary.contingency_plan_json or [])
    contingencies.insert(
        0,
        {
            "option_type": "disruption_rebook",
            "title": f"AI Contingency ({llm_resp.provider}): Mitigate {payload.source} alert",
            "details": llm_resp.text,
            "estimated_extra_usd": 175.0,
        },
    )
    itinerary.contingency_plan_json = contingencies

    await record_audit_event(
        db,
        event_type="travel.disruption_reported",
        domain="travel",
        entity_id=itinerary.id,
        actor=actor,
        request_id=request_id,
        details={
            "severity": payload.severity,
            "source": payload.source,
            "llm_provider": llm_resp.provider,
        },
    )
    await db.commit()
    await db.refresh(itinerary)
    return itinerary


async def run_fare_comparison(
    db: AsyncSession,
    payload: FareComparisonRequest,
) -> FareComparisonResponse:
    """Compare candidate airfare options against the active corporate policy."""
    policy = await get_or_create_travel_policy(db)
    return compare_fare_options(policy, payload)
