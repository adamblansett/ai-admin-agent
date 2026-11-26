from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.db.models import TravelItinerary
from app.db.session import get_db_session
from app.integrations.registry import IntegrationRegistry, get_integrations
from app.integrations.travel_adapter import verify_webhook_signature
from app.llm.router import LLMRouter, get_llm_router
from app.travel.schemas import DisruptionReportRequest, TravelItineraryRead
from app.travel.service import report_itinerary_disruption

router = APIRouter(prefix="/integrations", tags=["integrations"])


class IntegrationChannelStatus(BaseModel):
    """Safe status view of an external integration adapter channel."""

    channel: str
    provider: str
    configured: bool
    live_mode: bool


class TravelDisruptionWebhookPayload(BaseModel):
    """Inbound signed webhook payload notifying of a travel disruption."""

    itinerary_id: str = Field(min_length=1, max_length=64)
    severity: Literal["info", "warning", "critical"] = "warning"
    source: str = Field(default="TMC Webhook", min_length=1, max_length=120)
    message: str = Field(min_length=3, max_length=2000)


@router.get("/status", response_model=list[IntegrationChannelStatus])
async def get_integration_status(
    _current_user: AuthenticatedUser = Depends(get_current_user),
    integrations: IntegrationRegistry = Depends(get_integrations),
) -> list[IntegrationChannelStatus]:
    """Return active external adapter configuration state across all channels."""
    return [IntegrationChannelStatus(**item) for item in integrations.status_summary()]


@router.post("/webhooks/travel-disruption", response_model=TravelItineraryRead)
async def ingest_travel_disruption_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
    llm_router: LLMRouter = Depends(get_llm_router),
) -> TravelItinerary:
    """Ingest HMAC-SHA256 signed travel disruption webhook events."""
    raw_body = await request.body()
    signature = request.headers.get("x-webhook-signature")
    if not verify_webhook_signature(raw_body, signature, settings.travel_webhook_secret):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-Webhook-Signature header.",
        )

    try:
        payload = TravelDisruptionWebhookPayload.model_validate_json(raw_body)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid webhook JSON payload: {exc}",
        ) from exc

    request_id = getattr(request.state, "request_id", None)
    return await report_itinerary_disruption(
        db,
        llm_router,
        payload.itinerary_id,
        DisruptionReportRequest(
            severity=payload.severity,
            source=payload.source,
            message=payload.message,
        ),
        request_id=request_id,
    )
