from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
import structlog
from fastapi import Request

from app.core.config import Settings
from app.core.observability import MetricsRegistry
from app.llm.pii import PiiRedactor

logger = structlog.get_logger(__name__)


class ProviderUnavailableError(RuntimeError):
    """Raised when an LLM provider is unconfigured, offline, or returns an error."""


@dataclass(slots=True)
class LLMRequest:
    """Structured prompt input routed through the configured LLM provider chain."""

    task: str
    prompt: str
    system_prompt: str = ""
    context: dict[str, Any] | None = None


@dataclass(slots=True)
class LLMResponse:
    """Normalized LLM output including provenance and PII scrubbing metadata."""

    text: str
    provider: str
    model: str
    pii_redacted: bool
    redaction_count: int = 0
    redacted_types: list[str] = field(default_factory=list)
    fallback_used: bool = False


class LLMProvider(Protocol):
    """Protocol implemented by all local, mock, and cloud LLM providers."""

    name: str

    async def generate(self, request: LLMRequest) -> LLMResponse:
        """Generate completion text for the given request."""


class MockLLMProvider:
    """Deterministic offline provider for CI, local quickstart, and fallback."""

    name = "mock"

    async def generate(self, request: LLMRequest) -> LLMResponse:
        ctx = request.context or {}
        if request.task == "briefing_summary":
            title = str(ctx.get("meeting_title", "Executive Sync"))
            doc_titles = [str(item) for item in ctx.get("doc_titles", [])]
            attendees = [str(item) for item in ctx.get("attendees", [])]
            action_count = int(ctx.get("action_count", 0))
            sources_note = (
                f"Grounded across {len(doc_titles)} internal source(s): "
                + ", ".join(doc_titles[:3])
                if doc_titles
                else "Prepared from workspace scheduling and executive records"
            )
            attendee_note = (
                f" with {', '.join(attendees[:4])}" if attendees else ""
            )
            text = (
                f"Pre-meeting executive dossier for '{title}'{attendee_note}. "
                f"{sources_note}. "
                f"There are {action_count} open action item(s) requiring owner confirmation."
            )
        elif request.task == "triage_reply":
            sender_name = str(ctx.get("sender_name", "there"))
            subject = str(ctx.get("subject", "your message"))
            category = str(ctx.get("category", "general"))
            if category == "client_escalation":
                body_line = (
                    "Thank you for escalating this urgently. I have prioritized your request "
                    "with our security and account leads and will send the signed compliance "
                    "package today."
                )
            elif category == "scheduling_request":
                body_line = (
                    "Thank you for reaching out. I am reviewing cross-timezone availability and "
                    "will propose confirmed calendar slots shortly."
                )
            elif category == "travel_update":
                body_line = (
                    "Thank you for the travel advisory update. Our logistics team is verifying "
                    "contingency options and backup holds."
                )
            else:
                body_line = (
                    f"Thank you for your note regarding '{subject}'. I have reviewed the details "
                    "and queued next steps with our operations team."
                )
            text = (
                f"Hi {sender_name},\n\n"
                f"{body_line}\n\n"
                "Please let me know if any additional details are needed.\n\n"
                "Best regards,\nMaya Lin"
            )
        elif request.task == "travel_contingency":
            origin = str(ctx.get("origin", "Origin"))
            destination = str(ctx.get("destination", "Destination"))
            alert = str(ctx.get("alert_message", "Schedule disruption reported"))
            text = (
                f"Contingency guidance for {origin} -> {destination}: {alert}. "
                "Recommend holding a refundable backup flight within +3 hours and enabling "
                "encrypted remote conference fallback for key stakeholder meetings."
            )
        else:
            snippet = request.prompt.strip().splitlines()[0][:160] if request.prompt else ""
            text = f"[Mock deterministic output] {snippet}"

        return LLMResponse(
            text=text,
            provider=self.name,
            model="deterministic-mock-v1",
            pii_redacted=True,
            redaction_count=0,
            redacted_types=[],
            fallback_used=False,
        )


class OllamaLLMProvider:
    """Local open-weights LLM provider backed by Ollama HTTP API."""

    name = "ollama"

    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.ollama_base_url.rstrip("/")
        self.model = settings.ollama_default_model

    async def generate(self, request: LLMRequest) -> LLMResponse:
        full_prompt = (
            f"{request.system_prompt.strip()}\n\n{request.prompt}".strip()
            if request.system_prompt.strip()
            else request.prompt
        )
        url = f"{self.base_url}/api/generate"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(
                    url,
                    json={
                        "model": self.model,
                        "prompt": full_prompt,
                        "stream": False,
                    },
                )
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderUnavailableError(f"Ollama provider unavailable: {exc}") from exc

        text = str(payload.get("response", "")).strip()
        if not text:
            raise ProviderUnavailableError("Ollama returned an empty response.")

        return LLMResponse(
            text=text,
            provider=self.name,
            model=self.model,
            pii_redacted=False,
            redaction_count=0,
            redacted_types=[],
            fallback_used=False,
        )


class GeminiLLMProvider:
    """Cloud Gemini provider enforcing outbound PII redaction when enabled."""

    name = "gemini"

    def __init__(self, settings: Settings, redactor: PiiRedactor | None = None) -> None:
        self.api_key = settings.gemini_api_key.strip()
        self.model = settings.gemini_default_model
        self.redact_pii = settings.llm_redact_pii_for_cloud
        self.redactor = redactor or PiiRedactor()

    async def generate(self, request: LLMRequest) -> LLMResponse:
        if not self.api_key:
            raise ProviderUnavailableError("GEMINI_API_KEY is not configured.")

        prompt_text = request.prompt
        system_text = request.system_prompt
        token_map: dict[str, str] = {}
        redacted_types: list[str] = []
        redaction_count = 0

        if self.redact_pii:
            redacted = self.redactor.redact_many([prompt_text, system_text])
            prompt_text, system_text = redacted.redacted_texts
            token_map = redacted.token_map
            redaction_count = redacted.redaction_count
            redacted_types = redacted.redacted_types

        body: dict[str, Any] = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt_text}],
                }
            ]
        }
        if system_text.strip():
            body["systemInstruction"] = {"parts": [{"text": system_text}]}

        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent"
        )
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(
                    url,
                    headers={"x-goog-api-key": self.api_key},
                    json=body,
                )
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderUnavailableError(f"Gemini provider unavailable: {exc}") from exc

        candidates = payload.get("candidates") or []
        parts = (
            candidates[0].get("content", {}).get("parts", [])
            if candidates and isinstance(candidates[0], dict)
            else []
        )
        raw_text = "".join(str(part.get("text", "")) for part in parts if isinstance(part, dict))
        cleaned = raw_text.strip()
        if not cleaned:
            raise ProviderUnavailableError("Gemini returned an empty candidate response.")

        if self.redact_pii and token_map:
            cleaned = self.redactor.restore(cleaned, token_map)

        return LLMResponse(
            text=cleaned,
            provider=self.name,
            model=self.model,
            pii_redacted=self.redact_pii,
            redaction_count=redaction_count,
            redacted_types=redacted_types,
            fallback_used=False,
        )


class LLMRouter:
    """Routes LLM requests through local-first providers with resilient fallback."""

    def __init__(self, settings: Settings, metrics: MetricsRegistry | None = None) -> None:
        self.settings = settings
        self.metrics = metrics
        self.redactor = PiiRedactor()
        self._providers: dict[str, LLMProvider] = {
            "mock": MockLLMProvider(),
            "ollama": OllamaLLMProvider(settings),
            "gemini": GeminiLLMProvider(settings, redactor=self.redactor),
        }

    def provider_order(self) -> list[str]:
        """Return deduplicated provider sequence starting with default provider."""
        order: list[str] = []
        for candidate in [self.settings.llm_default_provider, *self.settings.llm_fallback_list]:
            normalized = candidate.strip().lower()
            if normalized in self._providers and normalized not in order:
                order.append(normalized)
        if "mock" not in order:
            order.append("mock")
        return order

    async def generate(self, request: LLMRequest) -> LLMResponse:
        """Execute LLM request across ordered providers until one succeeds."""
        order = self.provider_order()
        last_error: Exception | None = None
        for idx, provider_name in enumerate(order):
            provider = self._providers[provider_name]
            try:
                response = await provider.generate(request)
                response.fallback_used = idx > 0
                if self.metrics is not None:
                    self.metrics.record_llm(provider_name, "success")
                return response
            except ProviderUnavailableError as exc:
                last_error = exc
                if self.metrics is not None:
                    self.metrics.record_llm(provider_name, "unavailable")
                logger.warning(
                    "llm_provider_fallback",
                    failed_provider=provider_name,
                    task=request.task,
                    reason=str(exc),
                )
        raise ProviderUnavailableError(f"All LLM providers failed: {last_error}")


def get_llm_router(request: Request) -> LLMRouter:
    """FastAPI dependency returning the app-scoped LLMRouter."""
    router: LLMRouter = request.app.state.llm_router
    return router
