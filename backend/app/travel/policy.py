from datetime import datetime
from typing import Any

from app.core.time_utils import ensure_utc, utc_now
from app.db.models import TravelPolicy
from app.travel.schemas import (
    FareComparisonRequest,
    FareComparisonResponse,
    FareComparisonResult,
    TravelSegment,
)


def evaluate_itinerary_policy(
    policy: TravelPolicy,
    segments: list[TravelSegment],
    departure_utc: datetime,
) -> tuple[bool, list[str], float]:
    """Validate itinerary segments against spending caps, cabins, and advance booking."""
    violations: list[str] = []
    now = utc_now()
    lead_days = (ensure_utc(departure_utc) - now).total_seconds() / 86400.0
    if policy.advance_booking_days > 0 and lead_days < policy.advance_booking_days:
        violations.append(
            f"Booked {max(0, int(lead_days))} day(s) ahead; policy requires at least "
            f"{policy.advance_booking_days} day(s) advance notice."
        )

    allowed_cabins = {c.strip().lower() for c in policy.allowed_cabin_classes_json}
    total_cost = 0.0

    for seg in segments:
        total_cost += seg.cost_usd
        if seg.segment_type == "flight":
            if seg.cost_usd > policy.max_flight_usd:
                violations.append(
                    f"Flight {seg.carrier} {seg.reference} (${seg.cost_usd:.0f}) exceeds "
                    f"${policy.max_flight_usd:.0f} flight cap."
                )
            if seg.cabin_class and allowed_cabins and seg.cabin_class.lower() not in allowed_cabins:
                violations.append(
                    f"Cabin class '{seg.cabin_class}' on {seg.carrier} is outside allowed classes "
                    f"({', '.join(sorted(allowed_cabins))})."
                )
        elif seg.segment_type == "hotel":
            nights = seg.nights or 1
            nightly = (
                seg.nightly_rate_usd
                if seg.nightly_rate_usd is not None
                else seg.cost_usd / nights
            )
            if nightly > policy.max_hotel_nightly_usd:
                violations.append(
                    f"Hotel {seg.carrier} (${nightly:.0f}/night) exceeds "
                    f"${policy.max_hotel_nightly_usd:.0f}/night policy cap."
                )

    return len(violations) == 0, violations, round(total_cost, 2)


def compare_fare_options(
    policy: TravelPolicy,
    req: FareComparisonRequest,
) -> FareComparisonResponse:
    """Evaluate and rank candidate fare quotes against corporate policy rules."""
    highest_price = max(opt.price_usd for opt in req.options)
    preferred_set = {airline.strip().lower() for airline in policy.preferred_airlines_json}
    allowed_cabins = {c.strip().lower() for c in policy.allowed_cabin_classes_json}
    lead_days = (ensure_utc(req.departure_utc) - utc_now()).total_seconds() / 86400.0
    advance_violation = (
        f"Departure is in {max(0, int(lead_days))} day(s) "
        f"(< {policy.advance_booking_days}d policy)."
        if policy.advance_booking_days > 0 and lead_days < policy.advance_booking_days
        else None
    )

    evaluated: list[FareComparisonResult] = []
    for opt in req.options:
        violations: list[str] = []
        if advance_violation:
            violations.append(advance_violation)
        if opt.price_usd > policy.max_flight_usd:
            violations.append(
                f"Fare ${opt.price_usd:.0f} exceeds ${policy.max_flight_usd:.0f} flight cap."
            )
        if allowed_cabins and opt.cabin_class.strip().lower() not in allowed_cabins:
            violations.append(f"Cabin '{opt.cabin_class}' is not allowed by policy.")

        is_preferred = opt.carrier.strip().lower() in preferred_set
        evaluated.append(
            FareComparisonResult(
                carrier=opt.carrier,
                flight_number=opt.flight_number,
                cabin_class=opt.cabin_class,
                price_usd=round(opt.price_usd, 2),
                stops=opt.stops,
                refundable=opt.refundable,
                policy_compliant=len(violations) == 0,
                violations=violations,
                preferred_carrier=is_preferred,
                savings_vs_highest_usd=round(highest_price - opt.price_usd, 2),
                recommended=False,
            )
        )

    evaluated.sort(
        key=lambda item: (
            not item.policy_compliant,
            item.price_usd,
            item.stops,
            not item.preferred_carrier,
            not item.refundable,
        )
    )

    recommended: FareComparisonResult | None = None
    for item in evaluated:
        if item.policy_compliant:
            item.recommended = True
            recommended = item
            break

    return FareComparisonResponse(
        policy_name=policy.name,
        results=evaluated,
        recommended_option=recommended,
    )


def build_default_contingencies(
    origin: str,
    destination: str,
    ai_guidance: str | None = None,
) -> list[dict[str, Any]]:
    """Build structured backup transport and remote fallback contingency options."""
    plans: list[dict[str, Any]] = [
        {
            "option_type": "backup_flight",
            "title": f"Same-day later departure ({origin} -> {destination})",
            "details": (
                ai_guidance
                if ai_guidance
                else (
                    f"Hold refundable backup seat on alternate carrier for "
                    f"{origin} -> {destination}."
                )
            ),
            "estimated_extra_usd": 140.0,
        },
        {
            "option_type": "remote_fallback",
            "title": "Virtual executive attendance fallback",
            "details": (
                "Pre-stage encrypted video link and delegate local boardroom moderation if "
                "transit delay exceeds 2 hours."
            ),
            "estimated_extra_usd": 0.0,
        },
    ]
    return plans
