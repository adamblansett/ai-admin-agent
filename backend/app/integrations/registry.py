from typing import TypedDict

from fastapi import Request

from app.core.config import Settings
from app.integrations.calendar_adapter import (
    CalendarAdapter,
    GoogleCalendarAdapter,
    MicrosoftGraphCalendarAdapter,
    MockCalendarAdapter,
)
from app.integrations.email_adapter import (
    EmailAdapter,
    GmailApiEmailAdapter,
    MockEmailAdapter,
    SmtpEmailAdapter,
)
from app.integrations.travel_adapter import (
    MockTravelAdapter,
    TravelAdapter,
    WebhookTravelAdapter,
)


class ChannelStatusEntry(TypedDict):
    """Typed status payload for an external adapter channel."""

    channel: str
    provider: str
    configured: bool
    live_mode: bool


class IntegrationRegistry:
    """Holds active external calendar, email, and travel provider adapters."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.calendar: CalendarAdapter = self._build_calendar_adapter(settings)
        self.email: EmailAdapter = self._build_email_adapter(settings)
        self.travel: TravelAdapter = self._build_travel_adapter(settings)

    @staticmethod
    def _build_calendar_adapter(settings: Settings) -> CalendarAdapter:
        if settings.calendar_provider == "google":
            return GoogleCalendarAdapter(settings)
        if settings.calendar_provider == "microsoft_graph":
            return MicrosoftGraphCalendarAdapter(settings)
        return MockCalendarAdapter()

    @staticmethod
    def _build_email_adapter(settings: Settings) -> EmailAdapter:
        if settings.email_provider == "smtp":
            return SmtpEmailAdapter(settings)
        if settings.email_provider == "gmail":
            return GmailApiEmailAdapter(settings)
        return MockEmailAdapter()

    @staticmethod
    def _build_travel_adapter(settings: Settings) -> TravelAdapter:
        if settings.travel_provider == "webhook":
            return WebhookTravelAdapter(settings)
        return MockTravelAdapter()

    def status_summary(self) -> list[ChannelStatusEntry]:
        """Return safe adapter status metadata without exposing secrets."""
        return [
            {
                "channel": "calendar",
                "provider": self.calendar.provider_name,
                "configured": self.calendar.is_configured,
                "live_mode": self.calendar.provider_name != "mock",
            },
            {
                "channel": "email",
                "provider": self.email.provider_name,
                "configured": self.email.is_configured,
                "live_mode": self.email.provider_name != "mock",
            },
            {
                "channel": "travel",
                "provider": self.travel.provider_name,
                "configured": self.travel.is_configured,
                "live_mode": self.travel.provider_name != "mock",
            },
        ]


def get_integrations(request: Request) -> IntegrationRegistry:
    """FastAPI dependency returning app-scoped IntegrationRegistry."""
    registry: IntegrationRegistry = request.app.state.integrations
    return registry
