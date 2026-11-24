from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.time_utils import ensure_utc


class ContextDocumentCreate(BaseModel):
    """Ingest payload for internal memos, notes, or attendee dossiers."""

    title: str = Field(min_length=1, max_length=255)
    doc_type: str = Field(default="memo", min_length=1, max_length=48)
    source_uri: str = Field(min_length=1, max_length=255)
    author: str = Field(default="Executive Staff", min_length=1, max_length=120)
    attendee_emails: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    content: str = Field(min_length=1)


class ContextDocumentRead(BaseModel):
    """Serialized shared context document."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    doc_type: str
    source_uri: str
    author: str
    attendee_emails_json: list[str]
    tags_json: list[str]
    content: str
    created_at: datetime
    updated_at: datetime


class BriefingCitation(BaseModel):
    """Cited document excerpt grounding a briefing dossier."""

    document_id: str
    title: str
    source_uri: str
    relevance_score: float
    excerpt: str


class BriefingActionItem(BaseModel):
    """Extracted open action item linked to its source document."""

    owner: str
    item: str
    due_date: str | None = None
    status: str = "open"
    source_doc_id: str


class AttendeeContext(BaseModel):
    """Attendee summary attached to a meeting briefing."""

    name: str
    email: str
    role: str = "Participant"


class BriefingGenerateRequest(BaseModel):
    """Request to synthesize a meeting dossier from calendar/context documents."""

    calendar_event_id: str | None = None
    meeting_title: str | None = Field(default=None, max_length=255)
    meeting_time_utc: datetime | None = None
    attendee_emails: list[str] = Field(default_factory=list)
    topic_keywords: list[str] = Field(default_factory=list)
    max_citations: int = Field(default=5, ge=1, le=10)

    @field_validator("meeting_time_utc")
    @classmethod
    def _normalize_utc(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value) if value is not None else None

    @model_validator(mode="after")
    def _ensure_subject(self) -> "BriefingGenerateRequest":
        if not self.calendar_event_id and not (self.meeting_title and self.meeting_title.strip()):
            raise ValueError("Provide either calendar_event_id or meeting_title.")
        return self


class MeetingBriefingRead(BaseModel):
    """Serialized pre-meeting dossier with citations and open action items."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    calendar_event_id: str | None
    meeting_title: str
    meeting_time_utc: datetime | None
    attendees_json: list[dict[str, Any]]
    executive_summary: str
    talking_points_json: list[str]
    open_action_items_json: list[dict[str, Any]]
    risks_and_sensitivities_json: list[str]
    citations_json: list[dict[str, Any]]
    llm_provider_used: str
    pii_redacted: bool
    status: str
    approval_id: str | None
    created_at: datetime
    updated_at: datetime
