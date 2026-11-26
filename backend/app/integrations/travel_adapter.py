import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.config import Settings


@dataclass(slots=True)
class TravelBookingResult:
    """Result from executing an approved travel itinerary booking."""

    provider: str
    external_ref: str
    booked_live: bool
    details: str


@dataclass(slots=True)
class TravelAdvisory:
    """External disruption advisory emitted by a travel feed."""

    severity: str
    source: str
    message: str


def compute_webhook_signature(raw_body: bytes, secret: str) -> str:
    """Compute HMAC-SHA256 hex signature for outbound/inbound travel webhooks."""
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


def verify_webhook_signature(
    raw_body: bytes,
    signature_header: str | None,
    secret: str,
) -> bool:
    """Verify HMAC-SHA256 signature header in constant time."""
    if not signature_header or not secret:
        return False
    cleaned = signature_header.strip()
    if cleaned.lower().startswith("sha256="):
        cleaned = cleaned[7:]
    expected = compute_webhook_signature(raw_body, secret)
    return hmac.compare_digest(cleaned.lower(), expected.lower())


class TravelAdapter(Protocol):
    """Protocol for travel booking dispatch and disruption advisory polling."""

    provider_name: str

    @property
    def is_configured(self) -> bool:
        """Return True when required provider credentials are configured."""

    async def book_itinerary(
        self,
        *,
        itinerary_id: str,
        trip_title: str,
        origin: str,
        destination: str,
        total_estimated_usd: float,
    ) -> TravelBookingResult:
        """Confirm booking for an approved travel itinerary."""

    async def check_disruptions(
        self,
        *,
        itinerary_id: str,
        origin: str,
        destination: str,
    ) -> list[TravelAdvisory]:
        """Poll external advisories for an active travel itinerary."""


class MockTravelAdapter:
    """Deterministic local travel adapter used in mock/offline mode."""

    provider_name = "mock"
    is_configured = True

    async def book_itinerary(
        self,
        *,
        itinerary_id: str,
        trip_title: str,
        origin: str,
        destination: str,
        total_estimated_usd: float,
    ) -> TravelBookingResult:
        return TravelBookingResult(
            provider=self.provider_name,
            external_ref=f"mock-pnr-{itinerary_id[:8]}",
            booked_live=False,
            details=(
                f"Simulated booking confirmation for '{trip_title}' "
                f"({origin}->{destination}, ${total_estimated_usd:.2f})."
            ),
        )

    async def check_disruptions(
        self,
        *,
        itinerary_id: str,
        origin: str,
        destination: str,
    ) -> list[TravelAdvisory]:
        return []


class WebhookTravelAdapter:
    """Signed webhook integration for corporate travel TMC booking and polling."""

    provider_name = "webhook"

    def __init__(self, settings: Settings) -> None:
        self.webhook_url = settings.travel_webhook_url.strip()
        self.webhook_secret = settings.travel_webhook_secret

    @property
    def is_configured(self) -> bool:
        return bool(self.webhook_url and self.webhook_secret)

    async def book_itinerary(
        self,
        *,
        itinerary_id: str,
        trip_title: str,
        origin: str,
        destination: str,
        total_estimated_usd: float,
    ) -> TravelBookingResult:
        if not self.is_configured:
            raise RuntimeError("TRAVEL_WEBHOOK_URL and TRAVEL_WEBHOOK_SECRET must be configured.")
        body_bytes = json.dumps(
            {
                "event": "travel.book",
                "itinerary_id": itinerary_id,
                "trip_title": trip_title,
                "origin": origin,
                "destination": destination,
                "total_estimated_usd": total_estimated_usd,
            },
            separators=(",", ":"),
        ).encode("utf-8")
        sig = compute_webhook_signature(body_bytes, self.webhook_secret)
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                self.webhook_url,
                headers={
                    "Content-Type": "application/json",
                    "X-Webhook-Signature": f"sha256={sig}",
                },
                content=body_bytes,
            )
            resp.raise_for_status()
            payload = resp.json()
        return TravelBookingResult(
            provider=self.provider_name,
            external_ref=str(payload.get("booking_reference", f"tmc-{itinerary_id[:8]}")),
            booked_live=True,
            details="Confirmed booking via signed travel TMC webhook.",
        )

    async def check_disruptions(
        self,
        *,
        itinerary_id: str,
        origin: str,
        destination: str,
    ) -> list[TravelAdvisory]:
        return []
