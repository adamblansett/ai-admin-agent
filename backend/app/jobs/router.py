from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import AuthenticatedUser, get_current_user, require_roles
from app.briefings.embeddings import EmbeddingService
from app.briefings.service import get_embedding_service
from app.db.models import BackgroundJobRun
from app.db.session import get_db_session
from app.integrations.registry import IntegrationRegistry, get_integrations
from app.jobs.schemas import BackgroundJobRunRead
from app.jobs.tasks import execute_named_job
from app.llm.router import LLMRouter, get_llm_router

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/runs", response_model=list[BackgroundJobRunRead])
async def list_job_runs(
    limit: int = Query(default=30, ge=1, le=200),
    _current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> list[BackgroundJobRun]:
    """List recent scheduled and manual background automation job runs."""
    stmt = select(BackgroundJobRun).order_by(desc(BackgroundJobRun.started_at)).limit(limit)
    return list((await db.scalars(stmt)).all())


@router.post("/run/{job_name}", response_model=BackgroundJobRunRead)
async def trigger_job(
    job_name: str,
    request: Request,
    reviewer: AuthenticatedUser = Depends(require_roles("executive", "chief_of_staff", "admin")),
    db: AsyncSession = Depends(get_db_session),
    llm_router: LLMRouter = Depends(get_llm_router),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
    integrations: IntegrationRegistry = Depends(get_integrations),
) -> BackgroundJobRun:
    """Manually execute an automation sweep (executive/chief_of_staff/admin only)."""
    request_id = getattr(request.state, "request_id", None)
    return await execute_named_job(
        job_name,
        db=db,
        llm_router=llm_router,
        embedding_service=embedding_service,
        integrations=integrations,
        triggered_by=reviewer.actor_label,
        trigger="manual",
        request_id=request_id,
    )
