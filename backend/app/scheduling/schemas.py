from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.time_utils import ensure_utc, validate_iana_timezone

_VALID_DAYS = {
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
}


class ProtectedBlock(BaseModel):
    """Recurring protected focus block defined in the executive's local timezone."""

    label: str = Field(min_length=1, max_length=120)
    days: list[str] = Field(min_length=1)
    start_hour: int = Field(ge=0, le=23)
    start_minute: int = Field(default=0, ge=0, le=59)
    end_hour: int = Field(ge=0, le=23)
    end_minute: int = Field(default=0, ge=0, le=59)

    @field_validator("days")
    @classmethod
    def _validate_days(cls, value: list[str]) -> list[str]:
        normalized = [item.strip().lower() for item in value if item.strip()]
        invalid = [d for d in normalized if d not in _VALID_DAYS]
        if invalid:
            raise ValueError(f"Invalid day name(s): {invalid}")
        return normalized

    @model_validator(mode="after")
    def _validate_time_order(self) -> "ProtectedBlock":
        if (self.end_hour, self.end_minute) <= (self.start_hour, self.start_minute):
            raise ValueError("Protected block end time must be after start time.")
        return self


class BusyInterval(BaseModel):
    """External busy window for a meeting participant."""

    start_utc: datetime
    end_utc: datetime

    @field_validator("start_utc", "end_utc")
    @classmethod
    def _normalize_utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)

    @model_validator(mode="after")
    def _validate_order(self) -> "BusyInterval":
        if self.end_utc <= self.start_utc:
            raise ValueError("Busy interval end_utc must be after start_utc.")
        return self


class AttendeeInput(BaseModel):
    """Attendee metadata and timezone preferences for scheduling."""

    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    timezone: str = "UTC"
    workday_start_hour: int = Field(default=9, ge=0, le=23)
    workday_end_hour: int = Field(default=17, ge=1, le=24)
    busy_intervals: list[BusyInterval] = Field(default_factory=list)

    @field_validator("timezone")
    @classmethod
    def _check_timezone(cls, value: str) -> str:
        validate_iana_timezone(value)
        return value.strip()


class ExecutiveProfileRead(BaseModel):
    """Serialized executive scheduling profile."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    email: str
    timezone: str
    workday_start_hour: int
    workday_end_hour: int
    buffer_minutes: int
    protected_blocks_json: list[ProtectedBlock]
    created_at: datetime
    updated_at: datetime


class ExecutiveProfileUpdate(BaseModel):
    """Update payload for the executive scheduling profile."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    timezone: str | None = None
    workday_start_hour: int | None = Field(default=None, ge=0, le=23)
    workday_end_hour: int | None = Field(default=None, ge=1, le=24)
    buffer_minutes: int | None = Field(default=None, ge=0, le=120)
    protected_blocks_json: list[ProtectedBlock] | None = None

    @field_validator("timezone")
    @classmethod
    def _check_timezone(cls, value: str | None) -> str | None:
        if value is not None:
            validate_iana_timezone(value)
            return value.strip()
        return None


class CalendarEventCreate(BaseModel):
    """Payload to schedule a calendar event or protected focus block."""

    title: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=4000)
    start_utc: datetime
    end_utc: datetime
    organizer_timezone: str = "America/New_York"
    attendees: list[AttendeeInput] = Field(default_factory=list)
    location: str = Field(default="", max_length=255)
    priority: Literal["critical", "high", "normal", "low", "focus_block"] = "normal"
    is_protected: bool = False
    override_protected: bool = False
    send_external_invites: bool = False

    @field_validator("start_utc", "end_utc")
    @classmethod
    def _normalize_utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)

    @field_validator("organizer_timezone")
    @classmethod
    def _check_timezone(cls, value: str) -> str:
        validate_iana_timezone(value)
        return value.strip()

    @model_validator(mode="after")
    def _validate_order(self) -> "CalendarEventCreate":
        if self.end_utc <= self.start_utc:
            raise ValueError("Event end_utc must be after start_utc.")
        return self


class CalendarEventRead(BaseModel):
    """Serialized executive calendar event."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    executive_id: str
    title: str
    description: str
    start_utc: datetime
    end_utc: datetime
    organizer_timezone: str
    attendees_json: list[dict[str, str]]
    location: str
    priority: str
    is_protected: bool
    status: str
    external_invite_sent: bool
    approval_id: str | None
    created_at: datetime
    updated_at: datetime


class ScheduleConflictRead(BaseModel):
    """Detected scheduling conflict, buffer violation, or focus block intrusion."""

    conflict_type: Literal["overlap", "buffer_breach", "protected_block_intrusion"]
    severity: Literal["high", "medium"]
    event_id: str
    event_title: str
    conflicting_event_id: str | None = None
    conflicting_title: str
    start_utc: datetime
    end_utc: datetime
    message: str


class SlotSolveRequest(BaseModel):
    """Multi-party, timezone-aware meeting slot search criteria."""

    title: str = Field(default="Executive Sync", min_length=1, max_length=255)
    duration_minutes: int = Field(default=45, ge=15, le=240)
    search_start_utc: datetime
    search_end_utc: datetime
    attendees: list[AttendeeInput] = Field(default_factory=list)
    respect_protected_blocks: bool = True
    max_suggestions: int = Field(default=5, ge=1, le=15)

    @field_validator("search_start_utc", "search_end_utc")
    @classmethod
    def _normalize_utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)

    @model_validator(mode="after")
    def _validate_window(self) -> "SlotSolveRequest":
        if self.search_end_utc <= self.search_start_utc:
            raise ValueError("search_end_utc must be after search_start_utc.")
        if (self.search_end_utc - self.search_start_utc).total_seconds() > 14 * 86400:
            raise ValueError("Slot search window cannot exceed 14 days.")
        return self


class LocalizedSlotView(BaseModel):
    """Candidate slot rendered in an individual participant's local IANA timezone."""

    participant: str
    email: str
    timezone: str
    local_start: str
    local_end: str
    within_workday: bool


class SlotSuggestionRead(BaseModel):
    """Ranked multi-party meeting slot recommendation."""

    start_utc: datetime
    end_utc: datetime
    score: float
    rationale: str
    localized_views: list[LocalizedSlotView]


class SlotSolveResponse(BaseModel):
    """Result set returned by the timezone-aware constraint solver."""

    executive_timezone: str
    suggestions: list[SlotSuggestionRead]
    evaluated_slots: int
