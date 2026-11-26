import asyncio
import base64
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

import httpx

from app.core.config import Settings


@dataclass(slots=True)
class EmailDispatchResult:
    """Result from sending an approved outbound email reply."""

    provider: str
    external_ref: str
    dispatched_live: bool
    details: str


class EmailAdapter(Protocol):
    """Protocol for outbound email reply delivery."""

    provider_name: str

    @property
    def is_configured(self) -> bool:
        """Return True when required provider credentials are configured."""

    async def send_reply(
        self,
        *,
        message_id: str,
        recipient_email: str,
        subject: str,
        body: str,
    ) -> EmailDispatchResult:
        """Send an approved email reply."""


class MockEmailAdapter:
    """Deterministic local email adapter used in mock/offline mode."""

    provider_name = "mock"
    is_configured = True

    async def send_reply(
        self,
        *,
        message_id: str,
        recipient_email: str,
        subject: str,
        body: str,
    ) -> EmailDispatchResult:
        return EmailDispatchResult(
            provider=self.provider_name,
            external_ref=f"mock-mail-{message_id[:8]}",
            dispatched_live=False,
            details=f"Simulated email dispatch to {recipient_email} ('{subject}').",
        )


class SmtpEmailAdapter:
    """SMTP email delivery adapter executed off the asyncio event loop."""

    provider_name = "smtp"

    def __init__(self, settings: Settings) -> None:
        self.host = settings.smtp_host.strip()
        self.port = settings.smtp_port
        self.username = settings.smtp_username.strip()
        self.password = settings.smtp_password
        self.from_email = settings.smtp_from_email.strip()
        self.use_tls = settings.smtp_use_tls

    @property
    def is_configured(self) -> bool:
        return bool(self.host and self.from_email)

    def _send_sync(self, msg: EmailMessage) -> None:
        with smtplib.SMTP(self.host, self.port, timeout=15) as server:
            if self.use_tls:
                server.starttls()
            if self.username and self.password:
                server.login(self.username, self.password)
            server.send_message(msg)

    async def send_reply(
        self,
        *,
        message_id: str,
        recipient_email: str,
        subject: str,
        body: str,
    ) -> EmailDispatchResult:
        if not self.is_configured:
            raise RuntimeError("SMTP_HOST and SMTP_FROM_EMAIL must be configured.")
        msg = EmailMessage()
        msg["From"] = self.from_email
        msg["To"] = recipient_email
        msg["Subject"] = subject
        msg.set_content(body)
        await asyncio.to_thread(self._send_sync, msg)
        return EmailDispatchResult(
            provider=self.provider_name,
            external_ref=f"smtp-{message_id[:8]}",
            dispatched_live=True,
            details=f"Delivered via SMTP ({self.host}:{self.port}) to {recipient_email}.",
        )


class GmailApiEmailAdapter:
    """Gmail REST API adapter using OAuth bearer access token."""

    provider_name = "gmail"

    def __init__(self, settings: Settings) -> None:
        self.access_token = settings.gmail_access_token.strip()
        self.from_email = settings.smtp_from_email.strip()

    @property
    def is_configured(self) -> bool:
        return bool(self.access_token)

    async def send_reply(
        self,
        *,
        message_id: str,
        recipient_email: str,
        subject: str,
        body: str,
    ) -> EmailDispatchResult:
        if not self.is_configured:
            raise RuntimeError("GMAIL_ACCESS_TOKEN is not configured.")
        msg = EmailMessage()
        msg["From"] = self.from_email
        msg["To"] = recipient_email
        msg["Subject"] = subject
        msg.set_content(body)
        raw_b64 = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                headers={"Authorization": f"Bearer {self.access_token}"},
                json={"raw": raw_b64},
            )
            resp.raise_for_status()
            payload = resp.json()
        return EmailDispatchResult(
            provider=self.provider_name,
            external_ref=str(payload.get("id", message_id)),
            dispatched_live=True,
            details=f"Delivered via Gmail API to {recipient_email}.",
        )
