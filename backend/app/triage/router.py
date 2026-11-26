from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import AuthenticatedUser, get_current_user
from app.db.models import InboxMessage
from app.db.session import get_db_session
from app.llm.router import LLMRouter, get_llm_router
from app.triage.schemas import (
    DraftReplyRequest,
    InboxMessageCreate,
    InboxMessageRead,
    RequestSendApprovalPayload,
)
from app.triage.service import (
    archive_message,
    generate_draft_reply,
    ingest_message,
    list_messages,
    request_send_approval,
)

router = APIRouter(prefix="/triage", tags=["triage"])


@router.get("/messages", response_model=list[InboxMessageRead])
async def get_messages(
    priority: str | None = Query(default=None),
    category: str | None = Query(default=None),
    triage_status: str | None = Query(default=None),
    _current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> list[InboxMessage]:
    """List triaged correspondence ordered by priority and SLA deadline."""
    return await list_messages(
        db,
        priority=priority,
        category=category,
        triage_status=triage_status,
    )


@router.post("/messages", response_model=InboxMessageRead, status_code=status.HTTP_201_CREATED)
async def post_message(
    payload: InboxMessageCreate,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> InboxMessage:
    """Ingest and automatically classify an inbound message."""
    request_id = getattr(request.state, "request_id", None)
    return await ingest_message(
        db, payload, actor=current_user.actor_label, request_id=request_id
    )


@router.post("/messages/{message_id}/draft", response_model=InboxMessageRead)
async def draft_reply(
    message_id: str,
    payload: DraftReplyRequest,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
    llm_router: LLMRouter = Depends(get_llm_router),
) -> InboxMessage:
    """Generate a guarded AI reply draft without sending externally."""
    request_id = getattr(request.state, "request_id", None)
    return await generate_draft_reply(
        db,
        llm_router,
        message_id,
        payload,
        actor=current_user.actor_label,
        request_id=request_id,
    )


@router.post("/messages/{message_id}/request-send", response_model=InboxMessageRead)
async def submit_draft_for_approval(
    message_id: str,
    payload: RequestSendApprovalPayload,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> InboxMessage:
    """Queue a drafted reply into the HITL approval gate."""
    request_id = getattr(request.state, "request_id", None)
    return await request_send_approval(
        db,
        message_id,
        payload,
        requested_by=current_user.actor_label,
        request_id=request_id,
    )


@router.post("/messages/{message_id}/archive", response_model=InboxMessageRead)
async def archive_inbox_message(
    message_id: str,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> InboxMessage:
    """Archive an inbox message."""
    request_id = getattr(request.state, "request_id", None)
    return await archive_message(
        db, message_id, actor=current_user.actor_label, request_id=request_id
    )
