from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.llm.pii import PiiRedactor
from app.llm.router import LLMRequest, LLMRouter


def test_pii_redactor_scrubs_and_restores_sensitive_tokens() -> None:
    redactor = PiiRedactor()
    sample = (
        "Contact Maya Lin at maya.lin@acme-exec.example or +1-415-555-0199. "
        "SSN: 123-45-6789, Card: 4111 2222 3333 4444, Passport # P984210."
    )
    result = redactor.redact(sample)
    assert result.redaction_count == 5
    assert "maya.lin@acme-exec.example" not in result.redacted_text
    assert "415-555-0199" not in result.redacted_text
    assert "123-45-6789" not in result.redacted_text
    assert "4111 2222 3333 4444" not in result.redacted_text
    assert "P984210" not in result.redacted_text
    assert set(result.redacted_types) >= {"EMAIL", "PHONE", "SSN", "CARD", "ID"}
    assert redactor.restore(result.redacted_text, result.token_map) == sample


@pytest.mark.asyncio
async def test_gemini_provider_redacts_pii_before_outbound_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_payloads: list[dict[str, Any]] = []

    class _FakeResponse:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": "Reply drafted for [REDACTED_EMAIL_1]."}]
                        }
                    }
                ]
            }

    async def _fake_post(
        self: httpx.AsyncClient,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
    ) -> _FakeResponse:
        assert "generativelanguage.googleapis.com" in url
        assert headers and headers.get("x-goog-api-key") == "test-gemini-key"
        assert json is not None
        captured_payloads.append(json)
        return _FakeResponse()

    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_post)

    router = LLMRouter(
        Settings(
            llm_default_provider="gemini",
            llm_fallback_providers="mock",
            llm_redact_pii_for_cloud=True,
            gemini_api_key="test-gemini-key",
        )
    )
    res = await router.generate(
        LLMRequest(
            task="triage_reply",
            system_prompt="Executive email assistant for maya.lin@acme-exec.example",
            prompt="Respond to priya.patel@meridian.example regarding SSN 123-45-6789.",
        )
    )

    assert len(captured_payloads) == 1
    sent_str = str(captured_payloads[0])
    assert "priya.patel@meridian.example" not in sent_str
    assert "maya.lin@acme-exec.example" not in sent_str
    assert "123-45-6789" not in sent_str
    assert "[REDACTED_EMAIL_1]" in sent_str
    assert res.provider == "gemini"
    assert res.pii_redacted is True
    assert res.redaction_count >= 3
    assert "priya.patel@meridian.example" in res.text


@pytest.mark.asyncio
async def test_router_falls_back_from_unavailable_ollama_to_mock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _failing_post(
        self: httpx.AsyncClient,
        url: str,
        *,
        json: dict[str, Any] | None = None,
    ) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", _failing_post)

    router = LLMRouter(
        Settings(
            llm_default_provider="ollama",
            llm_fallback_providers="mock",
        )
    )
    res = await router.generate(
        LLMRequest(
            task="briefing_summary",
            prompt="Summarize board memo",
            context={"meeting_title": "Q4 Board Sync", "doc_titles": ["Memo"], "action_count": 1},
        )
    )
    assert res.provider == "mock"
    assert res.fallback_used is True
    assert "Q4 Board Sync" in res.text
