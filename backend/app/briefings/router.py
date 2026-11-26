from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import AuthenticatedUser, get_current_user
from app.briefings.embeddings import EmbeddingService
from app.briefings.schemas import (
    BriefingGenerateRequest,
    ContextDocumentCreate,
    ContextDocumentRead,
    MeetingBriefingRead,
)
from app.briefings.service import (
    create_context_document,
    generate_meeting_briefing,
    get_briefing,
    get_embedding_service,
    list_briefings,
    list_context_documents,
    request_briefing_share_approval,
)
from app.db.models import ContextDocument, MeetingBriefing
from app.db.session import get_db_session
from app.llm.router import LLMRouter, get_llm_router

router = APIRouter(prefix="/briefings", tags=["briefings"])


@router.get("/documents", response_model=list[ContextDocumentRead])
async def get_documents(
    _current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> list[ContextDocument]:
    """List context documents indexed for briefing citations."""
    return await list_context_documents(db)


@router.post("/documents", response_model=ContextDocumentRead, status_code=status.HTTP_201_CREATED)
async def post_document(
    payload: ContextDocumentCreate,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
) -> ContextDocument:
    """Ingest a context memo, bio, or action log with dense vector embedding."""
    request_id = getattr(request.state, "request_id", None)
    return await create_context_document(
        db,
        payload,
        embedding_service=embedding_service,
        actor=current_user.actor_label,
        request_id=request_id,
    )


@router.get("", response_model=list[MeetingBriefingRead])
async def get_all_briefings(
    _current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> list[MeetingBriefing]:
    """List synthesized pre-meeting briefing dossiers."""
    return await list_briefings(db)


@router.get("/{briefing_id}", response_model=MeetingBriefingRead)
async def get_single_briefing(
    briefing_id: str,
    _current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> MeetingBriefing:
    """Retrieve a meeting briefing dossier by ID."""
    return await get_briefing(db, briefing_id)


@router.post("/generate", response_model=MeetingBriefingRead, status_code=status.HTTP_201_CREATED)
async def generate_briefing(
    payload: BriefingGenerateRequest,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
    llm_router: LLMRouter = Depends(get_llm_router),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
) -> MeetingBriefing:
    """Synthesize a new pre-meeting dossier with extracted action items and citations."""
    request_id = getattr(request.state, "request_id", None)
    return await generate_meeting_briefing(
        db,
        llm_router,
        payload,
        embedding_service=embedding_service,
        actor=current_user.actor_label,
        request_id=request_id,
    )


@router.post("/{briefing_id}/share", response_model=MeetingBriefingRead)
async def share_briefing(
    briefing_id: str,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> MeetingBriefing:
    """Queue sharing a briefing dossier for HITL approval."""
    request_id = getattr(request.state, "request_id", None)
    return await request_briefing_share_approval(
        db,
        briefing_id,
        requested_by=current_user.actor_label,
        request_id=request_id,
    )
