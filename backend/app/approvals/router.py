from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.approvals.schemas import (
    ApprovalDecisionRequest,
    ApprovalRequestRead,
    AuditChainVerificationRead,
    AuditEventRead,
)
from app.approvals.service import review_approval_request, verify_audit_chain
from app.auth.dependencies import AuthenticatedUser, get_current_user, require_roles
from app.core.observability import MetricsRegistry
from app.db.models import ApprovalRequest, AuditEvent
from app.db.session import get_db_session
from app.integrations.registry import IntegrationRegistry, get_integrations

router = APIRouter(tags=["approvals", "audit"])


@router.get("/approvals", response_model=list[ApprovalRequestRead])
async def list_approvals(
    status_filter: str | None = Query(default=None, alias="status"),
    domain: str | None = Query(default=None),
    _current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> list[ApprovalRequest]:
    """List human-in-the-loop approval requests ordered newest first."""
    stmt = select(ApprovalRequest).order_by(desc(ApprovalRequest.created_at))
    if status_filter:
        stmt = stmt.where(ApprovalRequest.status == status_filter)
    if domain:
        stmt = stmt.where(ApprovalRequest.domain == domain)
    return list((await db.scalars(stmt)).all())


@router.get("/approvals/{approval_id}", response_model=ApprovalRequestRead)
async def get_approval(
    approval_id: str,
    _current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> ApprovalRequest:
    """Retrieve a single approval request by ID."""
    approval = await db.get(ApprovalRequest, approval_id)
    if approval is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Approval request {approval_id} not found.",
        )
    return approval


@router.post("/approvals/{approval_id}/decision", response_model=ApprovalRequestRead)
async def decide_approval(
    approval_id: str,
    payload: ApprovalDecisionRequest,
    request: Request,
    reviewer: AuthenticatedUser = Depends(require_roles("executive", "chief_of_staff", "admin")),
    db: AsyncSession = Depends(get_db_session),
    integrations: IntegrationRegistry = Depends(get_integrations),
) -> ApprovalRequest:
    """Approve and execute, or reject, a pending HITL approval (reviewer roles only)."""
    request_id = getattr(request.state, "request_id", None)
    metrics: MetricsRegistry | None = getattr(request.app.state, "metrics", None)
    return await review_approval_request(
        db,
        approval_id=approval_id,
        decision=payload.decision,
        reviewed_by=reviewer.actor_label,
        review_note=payload.review_note,
        request_id=request_id,
        integrations=integrations,
        metrics=metrics,
    )


@router.get("/audit", response_model=list[AuditEventRead])
async def list_audit_events(
    domain: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> list[AuditEvent]:
    """List append-only audit events ordered most recent first."""
    stmt = select(AuditEvent).order_by(desc(AuditEvent.sequence)).limit(limit)
    if domain:
        stmt = stmt.where(AuditEvent.domain == domain)
    return list((await db.scalars(stmt)).all())


@router.get("/audit/verify", response_model=AuditChainVerificationRead)
async def verify_audit_ledger(
    _current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> AuditChainVerificationRead:
    """Verify cryptographic hash-chain integrity across all audit events."""
    return await verify_audit_chain(db)
