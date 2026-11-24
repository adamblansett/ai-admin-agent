from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.time_utils import ensure_utc


class InboxMessageCreate(BaseModel):
    """Inbound correspondence message to ingest and classify."""

    sender_name: str = Field(min_length=1, max_length=120)
    sender_email: str = Field(min_length=3, max_length=255)
    recipient_email: str = Field(default="maya.lin@acme-exec.example", min_length=3, max_length=255)
    subject: str = Field(min_length=1, max_length=255)
    body: str = Field(min_length=1)
    received_utc: datetime | None = None

    @field_validator("received_utc")
    @classmethod
    def _normalize_utc(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value) if value is not None else None


class InboxMessageRead(BaseModel):
    """Serialized correspondence triage message with SLA and draft reply state."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    sender_name: str
    sender_email: str
    recipient_email: str
    subject: str
    body: str
    received_utc: datetime
    category: str
    priority: str
    sla_due_utc: datetime
    sla_breached: bool
    triage_status: str
    ai_rationale: str
    suggested_actions_json: list[str]
    draft_subject: str | None
    draft_reply: str | None
    llm_provider_used: str | None
    pii_redacted: bool
    approval_id: str | None
    created_at: datetime
    updated_at: datetime


class DraftReplyRequest(BaseModel):
    """Parameters guiding guarded AI reply synthesis."""

    tone: Literal["executive_concise", "warm_collaborative", "formal_escalation"] = (
        "executive_concise"
    )
    additional_guidance: str = Field(default="", max_length=1000)


class RequestSendApprovalPayload(BaseModel):
    """Optional edits applied when queueing a draft reply for human approval."""

    draft_subject: str | None = Field(default=None, min_length=1, max_length=255)
    draft_reply: str | None = Field(default=None, min_length=1)
