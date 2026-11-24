from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.time_utils import ensure_utc


class TravelPolicyRead(BaseModel):
    """Serialized corporate travel policy rules."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    max_flight_usd: float
    max_hotel_nightly_usd: float
    allowed_cabin_classes_json: list[str]
    advance_booking_days: int
    require_approval_above_usd: float
    preferred_airlines_json: list[str]
    is_active: bool
    created_at: datetime
    updated_at: datetime


class TravelPolicyUpdate(BaseModel):
    """Update payload for the active corporate travel policy."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    max_flight_usd: float | None = Field(default=None, gt=0)
    max_hotel_nightly_usd: float | None = Field(default=None, gt=0)
    allowed_cabin_classes_json: list[str] | None = None
    advance_booking_days: int | None = Field(default=None, ge=0, le=90)
    require_approval_above_usd: float | None = Field(default=None, ge=0)
    preferred_airlines_json: list[str] | None = None


class TravelSegment(BaseModel):
    """Individual flight, hotel, rail, or ground transport segment."""

    segment_type: Literal["flight", "hotel", "rail", "ground"]
    carrier: str = Field(min_length=1, max_length=120)
    reference: str = Field(default="", max_length=64)
    origin: str = Field(min_length=1, max_length=64)
    destination: str = Field(min_length=1, max_length=64)
    depart_utc: datetime
    arrive_utc: datetime
    cabin_class: str | None = None
    nightly_rate_usd: float | None = Field(default=None, ge=0)
    nights: int | None = Field(default=None, ge=1)
    cost_usd: float = Field(ge=0)

    @field_validator("depart_utc", "arrive_utc")
    @classmethod
    def _normalize_utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)


class ContingencyOption(BaseModel):
    """Backup routing or accommodation plan for travel disruptions."""

    option_type: str
    title: str
    details: str
    estimated_extra_usd: float = 0.0


class DisruptionAlert(BaseModel):
    """Disruption event attached to a travel itinerary."""

    severity: Literal["info", "warning", "critical"]
    source: str
    message: str
    reported_utc: datetime


class TravelItineraryCreate(BaseModel):
    """Create payload for a travel itinerary evaluated against corporate policy."""

    traveler_name: str = Field(default="Maya Lin", min_length=1, max_length=120)
    trip_title: str = Field(min_length=1, max_length=255)
    origin: str = Field(min_length=2, max_length=64)
    destination: str = Field(min_length=2, max_length=64)
    departure_utc: datetime
    return_utc: datetime
    purpose: str = Field(default="", max_length=2000)
    segments: list[TravelSegment] = Field(default_factory=list)

    @field_validator("departure_utc", "return_utc")
    @classmethod
    def _normalize_utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)

    @model_validator(mode="after")
    def _validate_dates(self) -> "TravelItineraryCreate":
        if self.return_utc <= self.departure_utc:
            raise ValueError("return_utc must be after departure_utc.")
        return self


class TravelItineraryRead(BaseModel):
    """Serialized travel itinerary including policy checks and disruption alerts."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    traveler_name: str
    trip_title: str
    origin: str
    destination: str
    departure_utc: datetime
    return_utc: datetime
    purpose: str
    status: str
    total_estimated_usd: float
    policy_compliant: bool
    policy_violations_json: list[str]
    segments_json: list[dict[str, Any]]
    contingency_plan_json: list[dict[str, Any]]
    disruption_alerts_json: list[dict[str, Any]]
    approval_id: str | None
    created_at: datetime
    updated_at: datetime


class DisruptionReportRequest(BaseModel):
    """Payload to report a live flight, weather, or strike disruption."""

    severity: Literal["info", "warning", "critical"] = "warning"
    source: str = Field(default="Operations Desk", min_length=1, max_length=120)
    message: str = Field(min_length=3, max_length=2000)


class FareOptionInput(BaseModel):
    """Candidate airfare option to compare against corporate travel policy."""

    carrier: str = Field(min_length=1, max_length=120)
    flight_number: str = Field(min_length=1, max_length=32)
    cabin_class: str = "economy"
    price_usd: float = Field(gt=0)
    stops: int = Field(default=0, ge=0, le=5)
    refundable: bool = False


class FareComparisonRequest(BaseModel):
    """Request to evaluate and rank multiple airfare quotes."""

    origin: str = Field(min_length=2, max_length=64)
    destination: str = Field(min_length=2, max_length=64)
    departure_utc: datetime
    options: list[FareOptionInput] = Field(min_length=1)

    @field_validator("departure_utc")
    @classmethod
    def _normalize_utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)


class FareComparisonResult(BaseModel):
    """Evaluated fare quote with policy compliance and savings calculation."""

    carrier: str
    flight_number: str
    cabin_class: str
    price_usd: float
    stops: int
    refundable: bool
    policy_compliant: bool
    violations: list[str]
    preferred_carrier: bool
    savings_vs_highest_usd: float
    recommended: bool


class FareComparisonResponse(BaseModel):
    """Ranked fare comparison results under the active corporate policy."""

    policy_name: str
    results: list[FareComparisonResult]
    recommended_option: FareComparisonResult | None
