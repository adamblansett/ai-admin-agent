from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.db.session import DatabaseManager

router = APIRouter(prefix="/health", tags=["health"])


class HealthResponse(BaseModel):
    """Service liveness, readiness, and runtime guardrail status."""

    status: str
    service: str
    app_name: str
    version: str
    environment: str
    llm_provider: str
    database: str
    pii_redaction_enabled: bool


@router.get("", response_model=HealthResponse)
@router.get("/live", response_model=HealthResponse)
async def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return service liveness and runtime configuration summary."""
    return HealthResponse(
        status="ok",
        service=settings.app_slug,
        app_name=settings.app_name,
        version="0.1.0",
        environment=settings.app_env,
        llm_provider=settings.llm_default_provider,
        database="configured",
        pii_redaction_enabled=settings.llm_redact_pii_for_cloud,
    )


@router.get("/ready", response_model=HealthResponse)
async def readiness_check(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    """Verify database connectivity before marking the service ready for traffic."""
    db: DatabaseManager | None = getattr(request.app.state, "db", None)
    if db is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database manager is not initialized.",
        )
    try:
        await db.check_connection()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database readiness check failed: {exc}",
        ) from exc

    return HealthResponse(
        status="ok",
        service=settings.app_slug,
        app_name=settings.app_name,
        version="0.1.0",
        environment=settings.app_env,
        llm_provider=settings.llm_default_provider,
        database="ok",
        pii_redaction_enabled=settings.llm_redact_pii_for_cloud,
    )
