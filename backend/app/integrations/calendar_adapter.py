from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

import httpx

from app.core.config import Settings


@dataclass(slots=True)
class CalendarDispatchResult:
    """Result from dispatching an approved external calendar invite."""

    provider: str
    external_ref: str
    dispatched_live: bool
    details: str


class CalendarAdapter(Protocol):
    """Protocol for external calendar invite dispatch and busy-time queries."""

    provider_name: str

    @property
    def is_configured(self) -> bool:
        """Return True when required provider credentials are configured."""

    async def send_invite(
        self,
        *,
        event_id: str,
        title: str,
        start_utc: datetime,
        end_utc: datetime,
        attendees: list[dict[str, Any]],
        location: str,
    ) -> CalendarDispatchResult:
        """Send an external calendar invitation for an approved event."""

    async def fetch_busy_intervals(
        self,
        *,
        window_start_utc: datetime,
        window_end_utc: datetime,
    ) -> list[tuple[datetime, datetime]]:
        """Query external busy windows for the executive."""


class MockCalendarAdapter:
    """Deterministic local calendar adapter used in mock/offline mode."""

    provider_name = "mock"
    is_configured = True

    async def send_invite(
        self,
        *,
        event_id: str,
        title: str,
        start_utc: datetime,
        end_utc: datetime,
        attendees: list[dict[str, Any]],
        location: str,
    ) -> CalendarDispatchResult:
        return CalendarDispatchResult(
            provider=self.provider_name,
            external_ref=f"mock-cal-{event_id[:8]}",
            dispatched_live=False,
            details=(
                f"Simulated invite '{title}' ({start_utc.isoformat()} -> {end_utc.isoformat()}) "
                f"to {len(attendees)} attendee(s) at '{location}'."
            ),
        )

    async def fetch_busy_intervals(
        self,
        *,
        window_start_utc: datetime,
        window_end_utc: datetime,
    ) -> list[tuple[datetime, datetime]]:
        return []


class GoogleCalendarAdapter:
    """Google Calendar REST v3 adapter using OAuth bearer access token."""

    provider_name = "google"

    def __init__(self, settings: Settings) -> None:
        self.access_token = settings.google_calendar_access_token.strip()
        self.calendar_id = settings.google_calendar_id.strip() or "primary"

    @property
    def is_configured(self) -> bool:
        return bool(self.access_token)

    async def send_invite(
        self,
        *,
        event_id: str,
        title: str,
        start_utc: datetime,
        end_utc: datetime,
        attendees: list[dict[str, Any]],
        location: str,
    ) -> CalendarDispatchResult:
        if not self.is_configured:
            raise RuntimeError("GOOGLE_CALENDAR_ACCESS_TOKEN is not configured.")
        url = (
            f"https://www.googleapis.com/calendar/v3/calendars/{self.calendar_id}/events"
            "?sendUpdates=all"
        )
        body = {
            "summary": title,
            "location": location,
            "start": {"dateTime": start_utc.isoformat()},
            "end": {"dateTime": end_utc.isoformat()},
            "attendees": [
                {"email": str(att.get("email", ""))} for att in attendees if att.get("email")
            ],
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                url,
                headers={"Authorization": f"Bearer {self.access_token}"},
                json=body,
            )
            resp.raise_for_status()
            payload = resp.json()
        return CalendarDispatchResult(
            provider=self.provider_name,
            external_ref=str(payload.get("id", event_id)),
            dispatched_live=True,
            details="Dispatched live invite via Google Calendar API.",
        )

    async def fetch_busy_intervals(
        self,
        *,
        window_start_utc: datetime,
        window_end_utc: datetime,
    ) -> list[tuple[datetime, datetime]]:
        return []


class MicrosoftGraphCalendarAdapter:
    """Microsoft Graph Calendar adapter using OAuth bearer access token."""

    provider_name = "microsoft_graph"

    def __init__(self, settings: Settings) -> None:
        self.access_token = settings.ms_graph_access_token.strip()

    @property
    def is_configured(self) -> bool:
        return bool(self.access_token)

    async def send_invite(
        self,
        *,
        event_id: str,
        title: str,
        start_utc: datetime,
        end_utc: datetime,
        attendees: list[dict[str, Any]],
        location: str,
    ) -> CalendarDispatchResult:
        if not self.is_configured:
            raise RuntimeError("MS_GRAPH_ACCESS_TOKEN is not configured.")
        body = {
            "subject": title,
            "location": {"displayName": location},
            "start": {"dateTime": start_utc.isoformat(), "timeZone": "UTC"},
            "end": {"dateTime": end_utc.isoformat(), "timeZone": "UTC"},
            "attendees": [
                {
                    "emailAddress": {"address": str(att.get("email", ""))},
                    "type": "required",
                }
                for att in attendees
                if att.get("email")
            ],
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                "https://graph.microsoft.com/v1.0/me/events",
                headers={"Authorization": f"Bearer {self.access_token}"},
                json=body,
            )
            resp.raise_for_status()
            payload = resp.json()
        return CalendarDispatchResult(
            provider=self.provider_name,
            external_ref=str(payload.get("id", event_id)),
            dispatched_live=True,
            details="Dispatched live invite via Microsoft Graph API.",
        )

    async def fetch_busy_intervals(
        self,
        *,
        window_start_utc: datetime,
        window_end_utc: datetime,
    ) -> list[tuple[datetime, datetime]]:
        return []
