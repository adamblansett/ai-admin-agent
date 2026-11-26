from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ApprovalRequestRead(BaseModel):
    """Serialized human-in-the-loop approval record."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    domain: str
    action_type: str
    target_id: str
    title: str
    summary: str
    payload_json: dict[str, Any]
    risk_level: str
    status: str
    requested_by: str
    reviewed_by: str | None
    review_note: str | None
    reviewed_at: datetime | None
    executed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ApprovalDecisionRequest(BaseModel):
    """Reviewer decision payload for approving or rejecting a queued action."""

    decision: Literal["approve", "reject"]
    reviewed_by: str | None = Field(default=None, max_length=120)
    review_note: str = Field(default="", max_length=2000)


class AuditEventRead(BaseModel):
    """Serialized append-only hash-chained audit ledger entry."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    sequence: int
    event_type: str
    domain: str
    entity_id: str
    actor: str
    request_id: str | None
    details_json: dict[str, Any]
    previous_hash: str
    event_hash: str
    created_at: datetime


class AuditChainVerificationRead(BaseModel):
    """Integrity verification summary across the audit event hash chain."""

    valid: bool
    total_events: int
    broken_at_sequence: int | None = None
    reason: str | None = None
